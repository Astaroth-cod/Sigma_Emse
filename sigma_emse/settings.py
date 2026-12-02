# ==============================================================================
# ARCHIVO: sigma_emse/settings.py
# PROPÓSITO: Configuración global de SIGMA EMSE (aplicaciones, base de datos,
# seguridad de sesiones, zona horaria chilena, almacenamiento privado y correos).
# ==============================================================================
import os
from pathlib import Path

# Ruta absoluta de la carpeta raíz del proyecto (donde está manage.py)
BASE_DIR = Path(__file__).resolve().parent.parent

# RN-08: Lee la clave secreta, modo DEBUG y hosts permitidos desde variables de entorno (.env)
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'dev-insecure-key-sigma-emse-2026-cambiar-en-env')
DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('1', 'true', 'yes')
ALLOWED_HOSTS = ['*']

# Aplicaciones nativas de Django + las 5 aplicaciones modulares de SIGMA EMSE
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',  # Permite formatear miles con puntos/comas en templates (intcomma)
    'apps.core.apps.CoreConfig',
    'apps.cuentas.apps.CuentasConfig',
    'apps.flota.apps.FlotaConfig',
    'apps.operaciones.apps.OperacionesConfig',
    'apps.notificaciones.apps.NotificacionesConfig',
]

# Capas intermedias que procesan cada petición HTTP (seguridad, sesiones, CSRF, IP auditoría)
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',  # Protección contra ataques Cross-Site Request Forgery
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.core.middleware.AuditoriaContextMiddleware',  # Captura la IP real del usuario para RN-02
]

# Archivo principal de enrutamiento de URLs
ROOT_URLCONF = 'sigma_emse.urls'

# Configuración del motor de plantillas HTML
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],  # Carpeta centralizada de plantillas HTML
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                # Inyecta hora de Chile, contador de correos y alertas en todas las vistas HTML
                'apps.core.context_processors.sigma_global_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'sigma_emse.wsgi.application'

# Motor de base de datos relacional (SQLite portátil para prototipo y evaluación)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Define nuestro modelo personalizado con RUT y 5 roles RBAC como usuario del sistema
AUTH_USER_MODEL = 'cuentas.Usuario'

# Algoritmos criptográficos seguros para almacenar contraseñas hasheadas
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
    'django.contrib.auth.hashers.BCryptSHA256PasswordHasher',
]

# Validadores de complejidad mínima para contraseñas de usuarios
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Localización oficial para Chile (idioma español chileno y hora oficial de Santiago)
LANGUAGE_CODE = 'es-cl'
TIME_ZONE = os.environ.get('TIME_ZONE', 'America/Santiago')
USE_I18N = True
USE_TZ = True

# Archivos estáticos (CSS, JS)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# RN-08: Carpeta privada fuera de static para guardar documentos HSEQ y fotos protegidas
PRIVATE_MEDIA_ROOT = BASE_DIR / 'private_media'
MEDIA_ROOT = PRIVATE_MEDIA_ROOT
MEDIA_URL = '/media-protegida/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Rutas de redirección para inicio y cierre de sesión
LOGIN_URL = 'cuentas:login'
LOGIN_REDIRECT_URL = 'core:inicio'
LOGOUT_REDIRECT_URL = 'cuentas:login'

# RN-04: Seguridad de sesión -> expiración automática a los 30 minutos (1800 segundos) de inactividad
SESSION_COOKIE_AGE = 1800
SESSION_SAVE_EVERY_REQUEST = True  # Renueva los 30 min cada vez que el usuario interactúa
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True  # Impide acceso a la cookie de sesión desde JavaScript (anti-XSS)
CSRF_COOKIE_HTTPONLY = True

# Parámetros de envío de correos electrónicos institucionales
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '1025'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'False').lower() in ('1', 'true', 'yes')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'SIGMA EMSE <notificaciones@sigma-emse.cl>')
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000')