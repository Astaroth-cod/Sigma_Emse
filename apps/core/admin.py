# ==============================================================================
# ARCHIVO: apps/core/admin.py
# PROPÓSITO: Registro de modelos del núcleo en el panel administrativo de Django.
# ==============================================================================
from django.contrib import admin
from apps.core.models import AuditoriaLog, CorreoSimulado, ConfiguracionOperativa

admin.site.register(AuditoriaLog)
admin.site.register(CorreoSimulado)
admin.site.register(ConfiguracionOperativa)