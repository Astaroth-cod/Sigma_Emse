# ==============================================================================
# ARCHIVO: sigma_emse/wsgi.py
# PROPÓSITO: Interfaz estándar WSGI para desplegar el proyecto en servidores web.
# ==============================================================================
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'sigma_emse.settings')
application = get_wsgi_application()