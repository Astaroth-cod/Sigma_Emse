# ==============================================================================
# ARCHIVO: apps/cuentas/admin.py
# PROPÓSITO: Configuración del modelo Usuario en el panel admin de Django.
# ==============================================================================
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.cuentas.models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'rut', 'rol', 'is_active')
    list_filter = ('rol', 'is_active')
    fieldsets = UserAdmin.fieldsets + (
        ('Información Operativa EMSE', {'fields': ('rut', 'rol', 'telefono', 'contratos')}),
    )