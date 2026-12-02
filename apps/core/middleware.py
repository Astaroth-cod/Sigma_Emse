# ==============================================================================
# ARCHIVO: apps/core/middleware.py
# PROPÓSITO: Intercepta cada solicitud HTTP para extraer la dirección IP del
# cliente y dejarla disponible para los registros de auditoría (RN-02).
# ==============================================================================
import threading

_thread_locals = threading.local()


def get_current_ip():
    # Devuelve la IP almacenada en el hilo actual de ejecución
    return getattr(_thread_locals, 'ip_origen', '127.0.0.1')


class AuditoriaContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Si hay proxy inverso (ej. Render), toma la primera IP de HTTP_X_FORWARDED_FOR; si no, REMOTE_ADDR
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        ip = xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR', '127.0.0.1')
        _thread_locals.ip_origen = ip
        response = self.get_response(request)
        return response