# ==============================================================================
# ARCHIVO: sigma_emse/settings.py
# PROPÓSITO: Configuración global de SIGMA EMSE (aplicaciones, base de datos,
# seguridad de sesiones, zona horaria chilena, almacenamiento privado y correos).
# ==============================================================================
import os
from pathlib import Path
import dj_database_url

# Ruta absoluta de la carpeta raíz del proyecto (donde está manage.py)
BASE_DIR = Path(__file__).resolve().parent.parent

# RN-08: Lee la clave secreta, modo DEBUG y hosts permitidos desde variables de entorno
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'dev-insecure-key-sigma-emse-2026-cambiar-en-env')
DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('1', 'true', 'yes')
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', '.vercel.app', '*']
CSRF_TRUSTED_ORIGINS = ['https://*.vercel.app']

# Aplicaciones nativas de Django + las 5 aplicaciones modulares de SIGMA EMSE
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'apps.core.apps.CoreConfig',
    'apps.cuentas.apps.CuentasConfig',
    'apps.flota.apps.FlotaConfig',
    'apps.operaciones.apps.OperacionesConfig',
    'apps.notificaciones.apps.NotificacionesConfig',
]

# Capas intermedias que procesan cada petición HTTP
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.core.middleware.AuditoriaContextMiddleware',
]

ROOT_URLCONF = 'sigma_emse.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.sigma_global_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'sigma_emse.wsgi.application'

# Base de datos: PostgreSQL (Neon) si existe DATABASE_URL, SQLite en local
DATABASES = {
    'default': dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
        ssl_require=bool(os.environ.get('DATABASE_URL')),
    )
}

AUTH_USER_MODEL = 'cuentas.Usuario'

PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
    'django.contrib.auth.hashers.BCryptSHA256PasswordHasher',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'es-cl'
TIME_ZONE = os.environ.get('TIME_ZONE', 'America/Santiago')
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
WHITENOISE_USE_FINDERS = True
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

if os.environ.get('VERCEL'):
   if os.environ.get('VERCEL'):
    PRIVATE_MEDIA_ROOT = Path('/tmp/private_media')
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    CSRF_TRUSTED_ORIGINS = ['https://sigma-emse.vercel.app', 'https://*.vercel.app']
else:
    PRIVATE_MEDIA_ROOT = BASE_DIR / 'private_media'
MEDIA_ROOT = PRIVATE_MEDIA_ROOT
MEDIA_URL = '/media-protegida/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'cuentas:login'
LOGIN_REDIRECT_URL = 'core:inicio'
LOGOUT_REDIRECT_URL = 'cuentas:login'

SESSION_COOKIE_AGE = 1800
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '1025'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'False').lower() in ('1', 'true', 'yes')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'SIGMA EMSE <notificaciones@sigma-emse.cl>')
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000')