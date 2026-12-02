# ==============================================================================
# ARCHIVO: apps/cuentas/apps.py
# PROPÓSITO: Configuración de metadatos de la aplicación de cuentas y roles RBAC.
# ==============================================================================
from django.apps import AppConfig


class CuentasConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.cuentas'
    verbose_name = 'Gestión de Usuarios y Roles RBAC'