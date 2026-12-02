# ==============================================================================
# ARCHIVO: apps/core/apps.py
# PROPÓSITO: Configuración de metadatos de la aplicación núcleo (core).
# ==============================================================================
from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.core'
    verbose_name = 'Núcleo, Validaciones y Auditoría SIGMA EMSE'