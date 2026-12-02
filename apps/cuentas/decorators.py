# ==============================================================================
# ARCHIVO: apps/cuentas/decorators.py
# PROPÓSITO: Decorador @rol_requerido para proteger vistas según el rol del
# usuario (RN-01). Si el rol no está autorizado, devuelve HTTP 403 Forbidden.
# ==============================================================================
from functools import wraps
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def rol_requerido(*roles_permitidos):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('cuentas:login')
            if request.user.is_superuser or request.user.rol in roles_permitidos:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied(
                f"Acceso denegado: el rol '{request.user.get_rol_display()}' no tiene permisos para esta sección."
            )
        return _wrapped_view
    return decorator