from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin-django/', admin.site.urls),
    path('', include('apps.core.urls')),
    path('cuentas/', include('apps.cuentas.urls')),
    path('flota/', include('apps.flota.urls')),
    path('operaciones/', include('apps.operaciones.urls')),
]