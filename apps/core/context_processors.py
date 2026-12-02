# ==============================================================================
# ARCHIVO: apps/core/context_processors.py
# PROPÓSITO: Provee variables globales a todas las plantillas HTML (barra superior),
# respetando el alcance de información y permisos por rol (RN-01).
# ==============================================================================
from django.utils import timezone
from apps.core.models import CorreoSimulado


def sigma_global_context(request):
    ctx = {
        'ahora_chile': timezone.localtime(timezone.now()),
        'total_correos_buzon': 0,
        'alertas_activas_count': 0,
    }
    if request.user.is_authenticated:
        user = request.user
        # RN-01: Solo Administración ve el total global de correos; el resto de roles
        # cuenta únicamente los mensajes enviados explícitamente a su dirección.
        if user.rol == 'administracion' or user.is_superuser:
            ctx['total_correos_buzon'] = CorreoSimulado.objects.count()
        elif user.email:
            ctx['total_correos_buzon'] = CorreoSimulado.objects.filter(
                destinatarios__icontains=user.email
            ).count()

        from apps.operaciones.models import AlertaOperativa
        qs = AlertaOperativa.objects.filter(resuelta=False)
        if user.rol == 'operador':
            qs = qs.filter(equipo__contrato_actual__in=user.contratos.all())
        elif user.rol == 'hseq':
            qs = qs.filter(tipo='DOCUMENTAL')
        elif user.rol == 'bodega':
            qs = qs.none()
        ctx['alertas_activas_count'] = qs.count()
    return ctx