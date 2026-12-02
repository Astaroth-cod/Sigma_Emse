# ==============================================================================
# ARCHIVO: apps/flota/urls.py
# PROPÓSITO: Rutas web del módulo de flota, documentos HSEQ, asignaciones y contratos.
# ==============================================================================
from django.urls import path
from apps.flota import views

app_name = 'flota'

urlpatterns = [
    path('equipos/', views.equipos_lista_view, name='equipos_lista'),
    path('equipos/nuevo/', views.equipo_crear_view, name='equipo_crear'),
    path('equipos/<int:pk>/', views.equipo_detalle_view, name='equipo_detalle'),
    path('equipos/<int:pk>/editar/', views.equipo_editar_view, name='equipo_editar'),
    path('equipos/<int:equipo_pk>/documentos/nuevo/', views.documento_subir_view, name='documento_subir'),
    path('documentos/<int:doc_pk>/revisar/', views.documento_revisar_view, name='documento_revisar'),
    path('equipos/<int:equipo_pk>/asignar/', views.asignacion_crear_view, name='asignacion_crear'),
    path('asignaciones/<int:asig_pk>/suspender/', views.asignacion_suspender_view, name='asignacion_suspender'),
    path('contratos/', views.contratos_lista_view, name='contratos_lista'),
    path('contratos/nuevo/', views.contrato_crear_view, name='contrato_crear'),
]