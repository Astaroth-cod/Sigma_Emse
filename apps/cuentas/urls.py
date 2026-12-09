# ==============================================================================
# ARCHIVO: apps/cuentas/urls.py
# PROPÓSITO: Rutas web del módulo de cuentas, sesiones, administración RBAC
# y gestión de correos institucionales @emse.cl.
# ==============================================================================
from django.urls import path
from apps.cuentas import views

app_name = 'cuentas'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('recuperar-password/', views.recuperar_password_view, name='recuperar_password'),
    path('perfil/', views.perfil_view, name='perfil'),
    path('usuarios/', views.lista_usuarios_view, name='lista_usuarios'),
    path('usuarios/nuevo/', views.crear_usuario_view, name='crear_usuario'),
    path('usuarios/<int:pk>/editar/', views.editar_usuario_view, name='editar_usuario'),
    path('usuarios/correos/', views.crear_correo_institucional_view, name='crear_correo_institucional'),
]