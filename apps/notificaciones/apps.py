# ==============================================================================
# ARCHIVO: apps/notificaciones/apps.py
# PROPÓSITO: Al arrancar Django, suscribe NotificacionObserver al bus de eventos
# (Patrón Observer) para escuchar automáticamente los sucesos de flota y taller.
# ==============================================================================
from django.apps import AppConfig


class NotificacionesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.notificaciones'
    verbose_name = 'Notificaciones Operativas y Buzón EMSE'

    def ready(self):
        from apps.core.patterns import EventoSistemaSubject
        from apps.notificaciones.services import NotificacionObserver
        EventoSistemaSubject.suscribir(NotificacionObserver())