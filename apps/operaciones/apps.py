# ==============================================================================
# ARCHIVO: apps/operaciones/apps.py
# PROPÓSITO: Configuración de metadatos de la aplicación de operaciones y taller.
# ==============================================================================
from django.apps import AppConfig


class OperacionesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.operaciones'
    verbose_name = 'Operaciones en Terreno, OTs y Costos T1-T5'