# ==============================================================================
# ARCHIVO: apps/flota/views.py
# PROPÓSITO: Vistas de inventario de flota con filtros, Hoja de Vida del equipo,
# carga/aprobación de documentos HSEQ, asignaciones y gestión de contratos.
# ==============================================================================
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.core.middleware import get_current_ip
from apps.core.models import AuditoriaLog
from apps.core.views import generar_url_media_segura
from apps.cuentas.decorators import rol_requerido
from apps.flota.forms import (
    ContratoForm,
    EquipoForm,
    DocumentoEquipoForm,
    RevisionDocumentoForm,
    AsignacionEquipoForm,
)
from apps.flota.models import Equipo, Contrato, PautaPreventiva, DocumentoEquipo, AsignacionEquipo
from apps.flota.services import FlotaService


@login_required
def equipos_lista_view(request):
    # Lista de flota con búsqueda por código/patente/marca y filtros por estado/contrato
    q = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()
    contrato_id = request.GET.get('contrato', '').strip()

    equipos_base = Equipo.objects.select_related('tipo', 'contrato_actual').filter(activo=True)
    # RN-01: El operador solo ve equipos asignados a sus contratos autorizados
    if request.user.rol == 'operador':
        equipos_base = equipos_base.filter(contrato_actual__in=request.user.contratos.all())

    if q:
        equipos_base = equipos_base.filter(
            Q(codigo_interno__icontains=q)
            | Q(patente__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
        )
    if contrato_id:
        equipos_base = equipos_base.filter(contrato_actual_id=contrato_id)

    # Contadores tipo dashboard por categoría de estado (antes de filtrar por estado)
    resumen_estados = [
        {
            'codigo': '',
            'titulo': 'Total Flota',
            'total': equipos_base.count(),
            'color_borde': 'border-dark',
            'color_texto': 'text-dark',
        },
        {
            'codigo': 'DISPONIBLE',
            'titulo': 'Disponibles',
            'total': equipos_base.filter(estado='DISPONIBLE').count(),
            'color_borde': 'border-success',
            'color_texto': 'text-success',
        },
        {
            'codigo': 'ASIGNADO',
            'titulo': 'Asignados',
            'total': equipos_base.filter(estado='ASIGNADO').count(),
            'color_borde': 'border-info',
            'color_texto': 'text-info',
        },
        {
            'codigo': 'EN_OPERACION',
            'titulo': 'En Operación',
            'total': equipos_base.filter(estado='EN_OPERACION').count(),
            'color_borde': 'border-primary',
            'color_texto': 'text-primary',
        },
        {
            'codigo': 'EN_MANTENCION',
            'titulo': 'En Mantención',
            'total': equipos_base.filter(estado='EN_MANTENCION').count(),
            'color_borde': 'border-warning',
            'color_texto': 'text-warning',
        },
        {
            'codigo': 'BLOQUEADO_DOC',
            'titulo': 'Bloqueados HSEQ',
            'total': equipos_base.filter(estado='BLOQUEADO_DOC').count(),
            'color_borde': 'border-danger',
            'color_texto': 'text-danger',
        },
    ]

    equipos = equipos_base.filter(estado=estado) if estado else equipos_base

    contratos = Contrato.objects.filter(activo=True)
    if request.user.rol == 'operador':
        contratos = request.user.contratos.filter(activo=True)

    return render(request, 'flota/equipos_lista.html', {
        'equipos': equipos,
        'contratos': contratos,
        'estados_choices': Equipo.ESTADOS,
        'resumen_estados': resumen_estados,
        'q': q,
        'estado_filtro': estado,
        'contrato_filtro': contrato_id,
    })


@login_required
def equipo_detalle_view(request, pk):
    # Hoja de Vida integral del equipo (ficha técnica, pauta preventiva, carpeta HSEQ, asignaciones)
    equipo = get_object_or_404(Equipo.objects.select_related('tipo', 'contrato_actual'), pk=pk)
    # RN-01: Bloquea el acceso directo por URL si el operador no pertenece al contrato del equipo
    if request.user.rol == 'operador':
        if not equipo.contrato_actual or not request.user.contratos.filter(id=equipo.contrato_actual.id).exists():
            raise PermissionDenied("No tiene autorización para consultar equipos de otro contrato.")

    doc_ok, problemas_doc = equipo.documentacion_al_dia()
    documentos = equipo.documentos.select_related('tipo_documento', 'revisado_por').all()
    # RN-08: Genera URLs firmadas temporalmente (5 min) para cada documento privado
    docs_con_url = []
    for d in documentos:
        url_segura = generar_url_media_segura(d.archivo.name, request.user.id) if d.archivo else None
        docs_con_url.append((d, url_segura))

    foto_url = generar_url_media_segura(equipo.foto.name, request.user.id) if equipo.foto else None
    asignaciones = equipo.asignaciones.select_related('contrato').all()[:10]
    ots = equipo.ordenes_trabajo.select_related('contrato_imputado').all()[:10]
    reportes = equipo.reportes_entrega.select_related('operador', 'contrato').all()[:10]
    lecturas = equipo.lecturas.select_related('registrado_por').all()[:10]

    return render(request, 'flota/equipo_detalle.html', {
        'equipo': equipo,
        'foto_url': foto_url,
        'doc_ok': doc_ok,
        'problemas_doc': problemas_doc,
        'docs_con_url': docs_con_url,
        'asignaciones': asignaciones,
        'ots': ots,
        'reportes': reportes,
        'lecturas': lecturas,
        'revision_form': RevisionDocumentoForm(),
    })


@login_required
@rol_requerido('administracion', 'mantenimiento')
def equipo_crear_view(request):
    form = EquipoForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        equipo = form.save()
        # Crea automáticamente su pauta preventiva y evalúa si le falta documentación HSEQ
        PautaPreventiva.objects.create(
            equipo=equipo,
            descripcion=f"Pauta Preventiva {equipo.tipo.nombre}",
            intervalo=form.cleaned_data['intervalo_preventivo'],
            umbral_aviso=form.cleaned_data['umbral_preventivo'],
            lectura_ultima_mantencion=equipo.lectura_actual,
        )
        FlotaService.evaluar_bloqueo_documental(equipo)
        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Equipo',
            entidad_id=str(equipo.id),
            accion='CREAR_EQUIPO',
            valor_previo='-',
            valor_nuevo=f"{equipo.codigo_interno} ({equipo.patente})",
        )
        messages.success(request, f"Equipo {equipo.codigo_interno} registrado. Recuerde cargar y aprobar su carpeta HSEQ.")
        return redirect('flota:equipo_detalle', pk=equipo.id)

    return render(request, 'flota/equipo_form.html', {
        'form': form,
        'titulo': 'Registrar Nuevo Equipo en Flota',
    })


@login_required
@rol_requerido('administracion', 'mantenimiento')
def equipo_editar_view(request, pk):
    equipo = get_object_or_404(Equipo, pk=pk)
    pauta, _ = PautaPreventiva.objects.get_or_create(equipo=equipo)
    initial = {
        'intervalo_preventivo': pauta.intervalo,
        'umbral_preventivo': pauta.umbral_aviso,
    }
    form = EquipoForm(request.POST or None, request.FILES or None, instance=equipo, initial=initial)
    if request.method == 'POST' and form.is_valid():
        equipo = form.save()
        pauta.intervalo = form.cleaned_data['intervalo_preventivo']
        pauta.umbral_aviso = form.cleaned_data['umbral_preventivo']
        pauta.save()
        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Equipo',
            entidad_id=str(equipo.id),
            accion='EDITAR_EQUIPO',
            valor_previo='-',
            valor_nuevo=f"Actualizado {equipo.codigo_interno} ({equipo.patente})",
        )
        messages.success(request, f"Ficha del equipo {equipo.codigo_interno} actualizada.")
        return redirect('flota:equipo_detalle', pk=equipo.id)

    return render(request, 'flota/equipo_form.html', {
        'form': form,
        'titulo': f"Editar Equipo: {equipo.codigo_interno}",
        'equipo': equipo,
    })


@login_required
@rol_requerido('administracion', 'hseq', 'mantenimiento')
def documento_subir_view(request, equipo_pk):
    # Sube un certificado al repositorio privado en estado PENDIENTE hasta que HSEQ lo apruebe
    equipo = get_object_or_404(Equipo, pk=equipo_pk)
    form = DocumentoEquipoForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        doc = form.save(commit=False)
        doc.equipo = equipo
        doc.subido_por = request.user
        doc.estado_revision = 'PENDIENTE'
        doc.save()

        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='DocumentoEquipo',
            entidad_id=str(doc.id),
            accion='CARGAR_DOCUMENTO_HSEQ',
            valor_previo='-',
            valor_nuevo=f"{doc.tipo_documento.nombre} (Folio {doc.numero_folio}) - Pendiente revisión",
        )
        messages.success(request, "Documento cargado en repositorio privado. Queda pendiente de aprobación HSEQ.")
        return redirect('flota:equipo_detalle', pk=equipo.id)

    return render(request, 'flota/documento_form.html', {
        'form': form,
        'equipo': equipo,
    })


@login_required
@rol_requerido('administracion', 'hseq')
def documento_revisar_view(request, doc_pk):
    # Endpoint POST donde HSEQ o Administración aprueba, observa o rechaza un documento
    doc = get_object_or_404(DocumentoEquipo, pk=doc_pk)
    if request.method == 'POST':
        form = RevisionDocumentoForm(request.POST)
        if form.is_valid():
            FlotaService.revisar_documento_hseq(
                usuario=request.user,
                documento=doc,
                nuevo_estado=form.cleaned_data['estado_revision'],
                motivo=form.cleaned_data['motivo_revision'],
                ip_origen=get_current_ip(),
            )
            messages.success(request, f"Estado documental actualizado a: {doc.get_estado_revision_display()}.")
    return redirect('flota:equipo_detalle', pk=doc.equipo.id)


@login_required
@rol_requerido('administracion', 'mantenimiento')
def asignacion_crear_view(request, equipo_pk):
    equipo = get_object_or_404(Equipo, pk=equipo_pk)
    form = AsignacionEquipoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            FlotaService.asignar_equipo(
                usuario=request.user,
                equipo=equipo,
                contrato=form.cleaned_data['contrato'],
                fecha_inicio=form.cleaned_data['fecha_inicio'],
                fecha_fin=form.cleaned_data['fecha_fin'],
                observaciones=form.cleaned_data['observaciones'],
                ip_origen=get_current_ip(),
            )
            messages.success(request, f"Equipo {equipo.codigo_interno} asignado correctamente al contrato.")
            return redirect('flota:equipo_detalle', pk=equipo.id)
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))

    return render(request, 'flota/asignacion_form.html', {
        'form': form,
        'equipo': equipo,
    })


@login_required
@rol_requerido('administracion', 'mantenimiento')
def asignacion_suspender_view(request, asig_pk):
    asignacion = get_object_or_404(AsignacionEquipo, pk=asig_pk)
    if request.method == 'POST':
        FlotaService.suspender_asignacion(request.user, asignacion, ip_origen=get_current_ip())
        messages.warning(request, "Asignación suspendida y equipo liberado a estado Disponible.")
    return redirect('flota:equipo_detalle', pk=asignacion.equipo.id)


@login_required
@rol_requerido('administracion', 'mantenimiento', 'hseq')
def contratos_lista_view(request):
    contratos = Contrato.objects.prefetch_related('equipos').all()
    return render(request, 'flota/contratos_lista.html', {'contratos': contratos})


@login_required
@rol_requerido('administracion')
def contrato_crear_view(request):
    form = ContratoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        c = form.save()
        eq = form.cleaned_data.get('equipo')
        detalle_flota = ""

        if eq:
            hoy = timezone.localdate()
            eq.contrato_actual = c
            if eq.estado == 'DISPONIBLE':
                eq.estado = 'ASIGNADO'
            eq.save(update_fields=['contrato_actual', 'estado'])

            AsignacionEquipo.objects.create(
                equipo=eq,
                contrato=c,
                fecha_inicio=c.fecha_inicio or hoy,
                fecha_fin=c.fecha_fin or hoy,
                estado='ACTIVA',
                observaciones=f"Asociado al crear contrato {c.codigo}",
                creado_por=request.user,
            )
            detalle_flota = f" | Vehículo asociado: {eq.codigo_interno} ({eq.patente})"

        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Contrato',
            entidad_id=str(c.id),
            accion='CREAR_CONTRATO',
            valor_previo='-',
            valor_nuevo=f"{c.codigo} - {c.nombre}{detalle_flota}",
        )
        messages.success(request, f"Contrato {c.codigo} creado.{detalle_flota}")
        return redirect('flota:contratos_lista')
    return render(request, 'flota/contrato_form.html', {'form': form})