# ==============================================================================
# ARCHIVO: apps/flota/admin.py
# PROPÓSITO: Registro de modelos de flota y HSEQ en el panel admin de Django.
# ==============================================================================
from django.contrib import admin
from apps.flota.models import Contrato, TipoDocumento, TipoEquipo, Equipo, PautaPreventiva, DocumentoEquipo, AsignacionEquipo

admin.site.register(Contrato)
admin.site.register(TipoDocumento)
admin.site.register(TipoEquipo)
admin.site.register(Equipo)
admin.site.register(PautaPreventiva)
admin.site.register(DocumentoEquipo)
admin.site.register(AsignacionEquipo)