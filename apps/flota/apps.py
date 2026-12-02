# ==============================================================================
# ARCHIVO: apps/flota/apps.py
# PROPÓSITO: Configuración de metadatos de la aplicación de gestión de flota.
# ==============================================================================
from django.apps import AppConfig


class FlotaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.flota'
    verbose_name = 'Gestión de Flota, Documentos HSEQ y Contratos'