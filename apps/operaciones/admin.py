# ==============================================================================
# ARCHIVO: apps/operaciones/admin.py
# PROPÓSITO: Registro de modelos operativos y de taller en el panel admin de Django.
# ==============================================================================
from django.contrib import admin
from apps.operaciones.models import LecturaUso, ReporteEntrega, OrdenTrabajo, ItemCostoOT, AlertaOperativa

admin.site.register(LecturaUso)
admin.site.register(ReporteEntrega)
admin.site.register(OrdenTrabajo)
admin.site.register(ItemCostoOT)
admin.site.register(AlertaOperativa)