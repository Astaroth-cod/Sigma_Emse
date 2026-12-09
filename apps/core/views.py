# ==============================================================================
# ARCHIVO: apps/core/views.py
# PROPÓSITO: Controladores del Dashboard ejecutivo, Buzón visual de correos,
# redacción/envío manual de correos EMSE, API de actualización en tiempo real,
# Pista de Auditoría y descarga segura.
# ==============================================================================
import os
import mimetypes
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render, redirect

from apps.core.middleware import get_current_ip
from apps.core.models import AuditoriaLog, CorreoSimulado
from apps.cuentas.decorators import rol_requerido
from apps.cuentas.models import Usuario
from apps.flota.models import Equipo, Contrato, DocumentoEquipo
from apps.notificaciones.services import NotificacionService
from apps.operaciones.models import OrdenTrabajo, AlertaOperativa, ReporteEntrega


def generar_url_media_segura(ruta_relativa: str, usuario_id: int) -> str:
    # RN-08: Firma criptográficamente el ID del usuario y la ruta del archivo privado
    signer = signing.TimestampSigner(salt='sigma-emse-media-segura')
    token = signer.sign(f"{usuario_id}:{ruta_relativa}")
    return f"/media-segura/{token}/"


@login_required
def descargar_media_segura(request, token):
    # RN-08: Verifica que el enlace firmado no tenga más de 300 segundos (5 minutos)
    signer = signing.TimestampSigner(salt='sigma-emse-media-segura')
    try:
        raw = signer.unsign(token, max_age=300)
        user_id_str, ruta_relativa = raw.split(':', 1)
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        raise PermissionDenied("El enlace temporal del archivo ha expirado o no es válido.")

    # Impide que un usuario comparta el enlace firmado con otro usuario
    if str(request.user.id) != user_id_str:
        raise PermissionDenied("Este enlace temporal pertenece a otra sesión de usuario.")

    # Evita ataques de Path Traversal (../)
    ruta_limpia = os.path.normpath(ruta_relativa).lstrip('/\\')
    if ruta_limpia.startswith('..'):
        raise PermissionDenied("Ruta de archivo no permitida.")

    # RN-01: Si es operador, valida que el archivo pertenezca a un equipo de sus contratos
    if request.user.rol == 'operador':
        contratos_ids = list(request.user.contratos.values_list('id', flat=True))
        permitido = (
            Equipo.objects.filter(foto=ruta_limpia, contrato_actual_id__in=contratos_ids).exists()
            or ReporteEntrega.objects.filter(foto=ruta_limpia, equipo__contrato_actual_id__in=contratos_ids).exists()
            or DocumentoEquipo.objects.filter(archivo=ruta_limpia, equipo__contrato_actual_id__in=contratos_ids).exists()
        )
        if not permitido:
            raise PermissionDenied("No tiene autorización para visualizar archivos de otro contrato.")

    full_path = os.path.join(settings.PRIVATE_MEDIA_ROOT, ruta_limpia)
    if not os.path.isfile(full_path):
        raise Http404("El archivo solicitado no existe en el repositorio privado.")

    content_type, _ = mimetypes.guess_type(full_path)
    return FileResponse(open(full_path, 'rb'), content_type=content_type or 'application/octet-stream')


@login_required
def inicio_view(request):
    user = request.user
    # Si el usuario tiene rol Operador, lo redirige directamente a su panel operativo de terreno
    if user.rol == 'operador':
        return redirect('operaciones:operador_panel')

    # Cálculo de KPIs ejecutivos de disponibilidad de flota
    equipos = Equipo.objects.select_related('tipo', 'contrato_actual').filter(activo=True)
    total_equipos = equipos.count()
    disponibles = equipos.filter(estado='DISPONIBLE').count()
    en_operacion = equipos.filter(estado__in=['ASIGNADO', 'EN_OPERACION']).count()
    en_mantencion = equipos.filter(estado='EN_MANTENCION').count()
    bloqueados = equipos.filter(estado='BLOQUEADO_DOC').count()

    tasa_disponibilidad = round(((disponibles + en_operacion) / total_equipos * 100), 1) if total_equipos else 100.0

    ots_abiertas = OrdenTrabajo.objects.exclude(estado='CERRADA').select_related('equipo', 'contrato_imputado')
    alertas = AlertaOperativa.objects.filter(resuelta=False).select_related('equipo')[:10]
    docs_pendientes = DocumentoEquipo.objects.filter(estado_revision='PENDIENTE').select_related('equipo', 'tipo_documento')

    # RN-05: Solo Administración y Mantenimiento ven costos financieros (Bodega y HSEQ excluidos)
    mostrar_costos = user.rol in ('administracion', 'mantenimiento')
    costo_acumulado = 0
    if mostrar_costos:
        for ot in OrdenTrabajo.objects.all():
            tot = ot.costo_total_real()
            if tot is not None:
                costo_acumulado += tot

    contratos_resumen = Contrato.objects.filter(activo=True).annotate(
        total_eq=Count('equipos', filter=Q(equipos__activo=True))
    )

    context = {
        'total_equipos': total_equipos,
        'disponibles': disponibles,
        'en_operacion': en_operacion,
        'en_mantencion': en_mantencion,
        'bloqueados': bloqueados,
        'tasa_disponibilidad': tasa_disponibilidad,
        'ots_abiertas': ots_abiertas,
        'alertas': alertas,
        'docs_pendientes': docs_pendientes,
        'mostrar_costos': mostrar_costos,
        'costo_acumulado': costo_acumulado,
        'contratos_resumen': contratos_resumen,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
def buzon_correos_view(request):
    # RN-01: Solo Administración audita todos los correos; el resto de roles
    # (Mantenimiento, Bodega, HSEQ, Operador) ve los recibidos y los enviados por su correo.
    evento_filtro = request.GET.get('evento', '')
    correos = CorreoSimulado.objects.all()
    if request.user.rol != 'administracion' and not request.user.is_superuser:
        if request.user.email:
            correos = correos.filter(
                Q(destinatarios__icontains=request.user.email)
                | Q(cuerpo_texto__icontains=request.user.email)
            )
        else:
            correos = correos.none()
    if evento_filtro:
        correos = correos.filter(evento=evento_filtro)
    return render(request, 'core/buzon_correos.html', {
        'correos': correos[:50],
        'eventos_choices': CorreoSimulado.EVENTOS,
        'evento_filtro': evento_filtro,
    })


@login_required
def enviar_correo_view(request):
    # Permite a cualquier colaborador con casilla @emse.cl activa enviar correos internos
    if not request.user.email or not request.user.correo_institucional_activo:
        messages.error(
            request,
            "Su cuenta no tiene un correo institucional @emse.cl activo. Solicite su habilitación a Administración."
        )
        return redirect('core:buzon_correos')

    usuarios_destino = (
        Usuario.objects.filter(is_active=True, correo_institucional_activo=True)
        .exclude(email='')
        .exclude(Q(is_superuser=True) | Q(username__iexact='master') | Q(first_name__iexact='master'))
        .order_by('rol', 'first_name', 'last_name')
    )

    if request.method == 'POST':
        ids_seleccionados = request.POST.getlist('destinatarios')
        asunto = (request.POST.get('asunto') or '').strip()
        mensaje = (request.POST.get('mensaje') or '').strip()

        destinatarios_qs = usuarios_destino.filter(id__in=ids_seleccionados)
        if not destinatarios_qs.exists():
            messages.error(request, "Debe seleccionar al menos un destinatario con correo @emse.cl activo.")
        elif not asunto or not mensaje:
            messages.error(request, "Debe completar tanto el asunto como el cuerpo del mensaje.")
        else:
            enviados = NotificacionService.enviar_correo_manual(
                remitente=request.user,
                destinatarios_usuarios=destinatarios_qs,
                asunto=asunto,
                mensaje=mensaje,
                contiene_costos=False,
            )
            AuditoriaLog.objects.create(
                usuario=request.user,
                nombre_usuario=request.user.username,
                ip_origen=get_current_ip(),
                entidad='CorreoSimulado',
                entidad_id='MANUAL',
                accion='ENVIAR_CORREO_MANUAL',
                valor_previo='-',
                valor_nuevo=f"Para: {', '.join(enviados)} | Asunto: {asunto}",
            )
            messages.success(request, f"Correo enviado correctamente a: {', '.join(enviados)}")
            return redirect('core:buzon_correos')

    return render(request, 'core/enviar_correo.html', {
        'usuarios_destino': usuarios_destino,
    })


@login_required
def estado_tiempo_real_api(request):
    # Endpoint ligero compatible con Vercel (sin WebSockets) para detectar cambios en vivo
    # entre sesiones simultáneas (Admin, Operador, Bodega, Mantenimiento, HSEQ).
    user = request.user
    correos_qs = CorreoSimulado.objects.all()
    if user.rol != 'administracion' and not user.is_superuser:
        if user.email:
            correos_qs = correos_qs.filter(
                Q(destinatarios__icontains=user.email)
                | Q(cuerpo_texto__icontains=user.email)
            )
        else:
            correos_qs = correos_qs.none()

    ultimo_correo = correos_qs.order_by('-id').values('id', 'asunto').first()
    total_correos = correos_qs.count()

    ultima_alerta = AlertaOperativa.objects.filter(resuelta=False).order_by('-id').values('id', 'titulo').first()
    total_alertas = AlertaOperativa.objects.filter(resuelta=False).count()

    ots_abiertas = OrdenTrabajo.objects.exclude(estado='CERRADA').count()
    ultima_ot = OrdenTrabajo.objects.order_by('-id').values('id', 'estado').first()

    if user.rol == 'operador':
        contratos_ids = sorted(user.contratos.values_list('id', flat=True))
        equipos_op = list(
            Equipo.objects.filter(activo=True, contrato_actual_id__in=contratos_ids)
            .order_by('id')
            .values_list('id', 'estado', 'contrato_actual_id')
        )
        firma_flota = f"op:{contratos_ids}:{equipos_op}"
    else:
        equipos_global = list(
            Equipo.objects.filter(activo=True)
            .order_by('id')
            .values_list('id', 'estado', 'contrato_actual_id')
        )
        firma_flota = f"adm:{len(equipos_global)}:{hash(tuple(equipos_global))}"

    return JsonResponse({
        'ultimo_correo_id': ultimo_correo['id'] if ultimo_correo else 0,
        'ultimo_correo_asunto': ultimo_correo['asunto'] if ultimo_correo else '',
        'total_correos': total_correos,
        'ultima_alerta_id': ultima_alerta['id'] if ultima_alerta else 0,
        'ultima_alerta_titulo': ultima_alerta['titulo'] if ultima_alerta else '',
        'total_alertas': total_alertas,
        'ots_abiertas': ots_abiertas,
        'ultima_ot': f"{ultima_ot['id']}:{ultima_ot['estado']}" if ultima_ot else '0',
        'firma_flota': firma_flota,
    })


@login_required
@rol_requerido('administracion', 'mantenimiento')
def auditoria_view(request):
    # Vista de solo lectura de la pista de auditoría inmutable (RN-02)
    logs = AuditoriaLog.objects.all()[:100]
    return render(request, 'core/auditoria.html', {'logs': logs})