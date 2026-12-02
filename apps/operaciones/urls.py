# ==============================================================================
# ARCHIVO: apps/operaciones/urls.py
# PROPÓSITO: Rutas web del módulo de operaciones, reportes diarios, OTs y alertas.
# ==============================================================================
from django.urls import path
from apps.operaciones import views

app_name = 'operaciones'

urlpatterns = [
    path('panel-operador/', views.operador_panel_view, name='operador_panel'),
    path('reporte/nuevo/', views.reporte_nuevo_view, name='reporte_nuevo'),
    path('reportes/', views.reportes_lista_view, name='reportes_lista'),
    path('ot/', views.ots_lista_view, name='ots_lista'),
    path('ot/nueva/', views.ot_crear_view, name='ot_crear'),
    path('ot/<int:pk>/', views.ot_detalle_view, name='ot_detalle'),
    path('ot/<int:pk>/aprobar-sobrecosto/', views.ot_aprobar_sobrecosto_view, name='ot_aprobar_sobrecosto'),
    path('ot/<int:pk>/cerrar/', views.ot_cerrar_view, name='ot_cerrar'),
    path('alertas/', views.alertas_lista_view, name='alertas_lista'),
    path('alertas/<int:pk>/resolver/', views.alerta_resolver_view, name='alerta_resolver'),
    path('exportar-excel/', views.exportar_reporte_excel_view, name='exportar_excel'),
]