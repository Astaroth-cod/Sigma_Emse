# ==============================================================================
# ARCHIVO: apps/operaciones/views.py
# PROPÓSITO: Controladores del módulo de operaciones y mantenimiento:
# - Panel operativo para conductores/operadores y registro de reportes diarios.
# - Listado, apertura, seguimiento técnico e imputación de costos T1-T5 en OTs.
# - Aprobación de sobrecostos >15% (solo Administración) y cierre técnico de OTs.
# - Centro de alertas operativas y descarga de reporte financiero Excel.
# ==============================================================================
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.core.middleware import get_current_ip
from apps.core.models import AuditoriaLog
from apps.core.patterns import EstadoEquipoState, EstadoOrdenTrabajoState, EventoSistemaSubject
from apps.core.views import generar_url_media_segura
from apps.cuentas.decorators import rol_requerido
from apps.flota.models import Equipo
from apps.operaciones.forms import (
    ReporteEntregaForm,
    OrdenTrabajoCrearForm,
    OrdenTrabajoEstadoForm,
    ItemCostoOTForm,
)
from apps.operaciones.models import ReporteEntrega, OrdenTrabajo, AlertaOperativa
from apps.operaciones.services import (
    RegistrarReporteEntregaTemplate,
    CerrarOrdenTrabajoTemplate,
    generar_excel_ots_costos,
)


@login_required
def operador_panel_view(request):
    # Pantalla principal para operadores en terreno: muestra solo equipos de sus contratos
    contratos_usuario = request.user.contratos.filter(activo=True)
    if request.user.rol == 'operador':
        equipos = Equipo.objects.filter(activo=True, contrato_actual__in=contratos_usuario).select_related('tipo', 'contrato_actual')
        reportes = ReporteEntrega.objects.filter(operador=request.user).select_related('equipo', 'contrato')[:15]
    else:
        equipos = Equipo.objects.filter(activo=True, contrato_actual__isnull=False).select_related('tipo', 'contrato_actual')
        reportes = ReporteEntrega.objects.select_related('equipo', 'contrato', 'operador')[:15]

    return render(request, 'operaciones/operador_panel.html', {
        'equipos': equipos,
        'reportes': reportes,
        'contratos_usuario': contratos_usuario,
    })


@login_required
def reportes_lista_view(request):
    reportes = ReporteEntrega.objects.select_related('equipo', 'contrato', 'operador').all()
    if request.user.rol == 'operador':
        reportes = reportes.filter(contrato__in=request.user.contratos.all())
    return render(request, 'operaciones/reportes_lista.html', {'reportes': reportes[:100]})


@login_required
def reporte_nuevo_view(request):
    equipo_id = request.GET.get('equipo')
    initial = {}
    if equipo_id:
        eq = Equipo.objects.filter(pk=equipo_id).first()
        if eq:
            initial['equipo'] = eq
            initial['lectura_final'] = eq.lectura_actual

    form = ReporteEntregaForm(request.user, request.POST or None, request.FILES or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        servicio = RegistrarReporteEntregaTemplate()
        try:
            reporte = servicio.ejecutar(
                usuario=request.user,
                ip_origen=get_current_ip(),
                equipo=form.cleaned_data['equipo'],
                lectura_final=form.cleaned_data['lectura_final'],
                horas_trabajadas=form.cleaned_data['horas_trabajadas'],
                estado_reportado=form.cleaned_data['estado_reportado'],
                observaciones=form.cleaned_data['observaciones'],
                foto=form.cleaned_data.get('foto'),
            )
            if reporte.estado_reportado == 'CON_FALLA':
                messages.warning(
                    request,
                    f"Reporte registrado con FALLA. Se abrió automáticamente una OT Correctiva y el equipo {reporte.equipo.codigo_interno} pasó a 'En mantención'."
                )
            else:
                messages.success(request, f"Reporte diario registrado para {reporte.equipo.codigo_interno}.")
            return redirect('operaciones:operador_panel')
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))

    return render(request, 'operaciones/reporte_form.html', {'form': form})


@login_required
def alertas_lista_view(request):
    if request.user.rol == 'bodega' and not request.user.is_superuser:
        alertas = AlertaOperativa.objects.none()
    else:
        alertas = AlertaOperativa.objects.select_related('equipo', 'equipo__contrato_actual').all()
        if request.user.rol == 'operador':
            alertas = alertas.filter(equipo__contrato_actual__in=request.user.contratos.all()).exclude(tipo='SOBRECOSTO')
        elif request.user.rol == 'hseq':
            alertas = alertas.filter(tipo='HSEQ')
    return render(request, 'operaciones/alertas_lista.html', {'alertas': alertas[:60]})


@login_required
def ots_lista_view(request):
    estado = request.GET.get('estado', '').strip()
    ots = OrdenTrabajo.objects.select_related('equipo', 'contrato_imputado').all()
    if request.user.rol == 'operador':
        ots = ots.filter(contrato_imputado__in=request.user.contratos.all())
    if estado:
        ots = ots.filter(estado=estado)

    return render(request, 'operaciones/ots_lista.html', {
        'ots': ots,
        'estados_choices': OrdenTrabajo.ESTADOS,
        'estado_filtro': estado,
    })


@login_required
@rol_requerido('administracion', 'mantenimiento')
def ot_crear_view(request):
    form = OrdenTrabajoCrearForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        ot = form.save(commit=False)
        ot.con_contrato = form.cleaned_data['con_contrato']
        ot.contrato_imputado = form.cleaned_data['contrato_imputado'] if ot.con_contrato else None
        ot.abierta_por = request.user
        ot.save()
        if ot.equipo.estado not in ('EN_MANTENCION', 'BAJA'):
            EstadoEquipoState.transicionar(ot.equipo, 'EN_MANTENCION')

        modalidad_txt = f"Contrato {ot.contrato_imputado.codigo}" if ot.contrato_imputado else "Sin contrato (En bodega)"
        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='OrdenTrabajo',
            entidad_id=str(ot.id),
            accion='CREAR_ORDEN_TRABAJO',
            valor_previo='-',
            valor_nuevo=f"{ot.numero} ({ot.get_tipo_display()}) - Equipo {ot.equipo.codigo_interno} [{modalidad_txt}]",
        )
        messages.success(request, f"Orden de Trabajo {ot.numero} creada ({modalidad_txt}). Equipo {ot.equipo.codigo_interno} en mantención.")
        return redirect('operaciones:ot_detalle', pk=ot.id)

    equipos_qs = Equipo.objects.filter(activo=True).exclude(estado='BAJA')
    equipos_contratos_map = {
        str(eq.id): str(eq.contrato_actual_id or '')
        for eq in equipos_qs
    }
    return render(request, 'operaciones/ot_form.html', {
        'form': form,
        'equipos_contratos_json': json.dumps(equipos_contratos_map),
    })


@login_required
def ot_detalle_view(request, pk):
    # Detalle de OT: gestiona avance técnico e imputación de costos T1-T5 según rol
    ot = get_object_or_404(OrdenTrabajo.objects.select_related('equipo', 'contrato_imputado', 'abierta_por', 'cerrada_por'), pk=pk)
    if request.user.rol == 'operador':
        if not ot.contrato_imputado_id or not request.user.contratos.filter(id=ot.contrato_imputado_id).exists():
            raise PermissionDenied("No tiene autorización para consultar OTs de otro contrato.")

    puede_gestionar_ot = request.user.rol in ('administracion', 'mantenimiento') or request.user.is_superuser
    puede_agregar_costos = request.user.rol in ('administracion', 'mantenimiento', 'bodega') or request.user.is_superuser
    # RN-05: Determina si el usuario actual tiene permiso para ver montos financieros
    puede_ver_costos = request.user.puede_ver_costos

    estado_form = OrdenTrabajoEstadoForm(initial={'estado': ot.estado if ot.estado != 'CERRADA' else 'EN_PROCESO', 'diagnostico_tecnico': ot.diagnostico_tecnico})
    costo_form = ItemCostoOTForm()

    if request.method == 'POST':
        accion = request.POST.get('accion_post')
        if accion == 'actualizar_estado' and puede_gestionar_ot and ot.estado != 'CERRADA':
            estado_form = OrdenTrabajoEstadoForm(request.POST)
            if estado_form.is_valid():
                try:
                    prev = ot.get_estado_display()
                    EstadoOrdenTrabajoState.transicionar(ot, estado_form.cleaned_data['estado'])
                    ot.diagnostico_tecnico = estado_form.cleaned_data['diagnostico_tecnico']
                    ot.save()
                    AuditoriaLog.objects.create(
                        usuario=request.user,
                        nombre_usuario=request.user.username,
                        ip_origen=get_current_ip(),
                        entidad='OrdenTrabajo',
                        entidad_id=str(ot.id),
                        accion='CAMBIO_ESTADO_OT',
                        valor_previo=prev,
                        valor_nuevo=ot.get_estado_display(),
                    )
                    messages.success(request, f"Estado de {ot.numero} actualizado a {ot.get_estado_display()}.")
                    return redirect('operaciones:ot_detalle', pk=ot.id)
                except ValidationError as exc:
                    messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
            else:
                for campo, errores in estado_form.errors.items():
                    messages.error(request, f"Error en {campo}: {', '.join(errores)}")

        elif accion == 'agregar_costo' and puede_agregar_costos and ot.estado != 'CERRADA':
            costo_form = ItemCostoOTForm(request.POST)
            if costo_form.is_valid():
                item = costo_form.save(commit=False)
                item.orden_trabajo = ot
                item.registrado_por = request.user
                item.save()

                AuditoriaLog.objects.create(
                    usuario=request.user,
                    nombre_usuario=request.user.username,
                    ip_origen=get_current_ip(),
                    entidad='ItemCostoOT',
                    entidad_id=str(item.id),
                    accion='IMPUTAR_COSTO_OT',
                    valor_previo='-',
                    valor_nuevo=f"{ot.numero} | {item.categoria}: {item.descripcion} (${item.subtotal:,.0f})",
                )

                # Verifica si el nuevo ítem provocó un sobrecosto > 15% (RN-06 / Evento 5)
                if ot.requiere_aprobacion_sobrecosto():
                    if not AlertaOperativa.objects.filter(equipo=ot.equipo, tipo='SOBRECOSTO', resuelta=False, titulo__icontains=ot.numero).exists():
                        AlertaOperativa.objects.create(
                            equipo=ot.equipo,
                            tipo='SOBRECOSTO',
                            titulo=f"Sobrecosto +{ot.porcentaje_desviacion()}% en {ot.numero}",
                            detalle=f"Costo real ${ot.costo_total_real():,.0f} supera estimado ${ot.costo_estimado:,.0f}.",
                        )
                    EventoSistemaSubject.notificar('SOBRECOSTO_OT', {
                        'ot': ot,
                        'costo_real': ot.costo_total_real(),
                        'porcentaje': ot.porcentaje_desviacion(),
                    })
                    messages.warning(request, f"Ítem imputado. Atención: {ot.numero} superó el 15% de desviación y requiere aprobación de Administración.")
                else:
                    messages.success(request, "Ítem de costo imputado a la Orden de Trabajo.")
                return redirect('operaciones:ot_detalle', pk=ot.id)
            else:
                for campo, errores in costo_form.errors.items():
                    messages.error(request, f"Error en {campo}: {', '.join(errores)}")

    foto_reporte_url = None
    if ot.reporte_origen and ot.reporte_origen.foto:
        foto_reporte_url = generar_url_media_segura(ot.reporte_origen.foto.name, request.user.id)

    return render(request, 'operaciones/ot_detalle.html', {
        'ot': ot,
        'items_costo': ot.items_costo.all(),
        'estado_form': estado_form,
        'costo_form': costo_form,
        'puede_gestionar_ot': puede_gestionar_ot,
        'puede_agregar_costos': puede_agregar_costos,
        'puede_ver_costos': puede_ver_costos,
        'foto_reporte_url': foto_reporte_url,
    })


@login_required
@rol_requerido('administracion')
def ot_aprobar_sobrecosto_view(request, pk):
    # Exclusivo de Administración: autoriza el sobrecosto >15% para desbloquear el cierre de la OT
    ot = get_object_or_404(OrdenTrabajo, pk=pk)
    if request.method == 'POST':
        ot.sobrecosto_aprobado = True
        ot.aprobado_sobrecosto_por = request.user
        ot.save(update_fields=['sobrecosto_aprobado', 'aprobado_sobrecosto_por'])
        AlertaOperativa.objects.filter(equipo=ot.equipo, tipo='SOBRECOSTO', resuelta=False, titulo__icontains=ot.numero).update(
            resuelta=True, resuelta_en=timezone.now()
        )
        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='OrdenTrabajo',
            entidad_id=str(ot.id),
            accion='APROBAR_SOBRECOSTO_OT',
            valor_previo='Pendiente aprobación (>15%)',
            valor_nuevo=f"Aprobado por {request.user.nombre_completo} (${ot.costo_total_real():,.0f})",
        )
        messages.success(request, f"Sobrecosto de {ot.numero} aprobado por Administración. Ya puede cerrarse la OT.")
    return redirect('operaciones:ot_detalle', pk=ot.id)


@login_required
@rol_requerido('administracion', 'mantenimiento')
def ot_cerrar_view(request, pk):
    ot = get_object_or_404(OrdenTrabajo, pk=pk)
    if request.method == 'POST':
        servicio = CerrarOrdenTrabajoTemplate()
        try:
            servicio.ejecutar(
                usuario=request.user,
                ip_origen=get_current_ip(),
                ot=ot,
                trabajo_realizado=request.POST.get('trabajo_realizado', ''),
            )
            messages.success(request, f"Orden de Trabajo {ot.numero} cerrada y equipo reincorporado según estado documental.")
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    return redirect('operaciones:ot_detalle', pk=ot.id)


@login_required
@rol_requerido('administracion', 'mantenimiento', 'hseq')
def alerta_resolver_view(request, pk):
    alerta = get_object_or_404(AlertaOperativa, pk=pk)
    if request.method == 'POST':
        alerta.resuelta = True
        alerta.resuelta_en = timezone.now()
        alerta.save(update_fields=['resuelta', 'resuelta_en'])
        messages.success(request, "Alerta marcada como gestionada/resuelta.")
    return redirect('operaciones:alertas_lista')


@login_required
@rol_requerido('administracion', 'mantenimiento', 'bodega')
def exportar_reporte_excel_view(request):
    # Descarga directa del archivo Excel con costos T1-T5 (prohibido para Operador y HSEQ)
    contenido = generar_excel_ots_costos()
    response = HttpResponse(
        contenido,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="SIGMA_EMSE_OTs_Costos.xlsx"'
    return response