# ==============================================================================
# ARCHIVO: apps/core/urls.py
# PROPÓSITO: Rutas web del módulo núcleo (Dashboard, Buzón, Redacción de Correos,
# API en tiempo real, Auditoría y Media).
# ==============================================================================
from django.urls import path
from apps.core import views

app_name = 'core'

urlpatterns = [
    path('', views.inicio_view, name='inicio'),
    path('buzon-correos/', views.buzon_correos_view, name='buzon_correos'),
    path('buzon-correos/redactar/', views.enviar_correo_view, name='enviar_correo'),
    path('api/estado-tiempo-real/', views.estado_tiempo_real_api, name='estado_tiempo_real_api'),
    path('auditoria/', views.auditoria_view, name='auditoria'),
    path('media-segura/<str:token>/', views.descargar_media_segura, name='descargar_media_segura'),
]