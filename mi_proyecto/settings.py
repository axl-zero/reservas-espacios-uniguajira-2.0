"""Configuración del proyecto.

En tu computador funciona sin configurar nada. Para publicarlo se usan variables de entorno: están en el README.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


def activado(nombre, por_defecto):
    return os.environ.get(nombre, por_defecto).strip().lower() in ('1', 'true', 'si', 'sí')


def lista(nombre):
    return [v.strip() for v in os.environ.get(nombre, '').split(',') if v.strip()]


def clave_secreta():
    """La clave firma las sesiones, así que nunca va en el repositorio: en desarrollo se crea sola."""
    if clave := os.environ.get('SECRET_KEY'):
        return clave
    if not DEBUG:
        raise ImproperlyConfigured('Con DEBUG=0 debes definir la variable de entorno SECRET_KEY.')
    archivo = BASE_DIR / '.clave-local'
    if not archivo.exists():
        archivo.write_text(get_random_secret_key(), encoding='utf-8')
    return archivo.read_text(encoding='utf-8').strip()


DEBUG = activado('DEBUG', '1')
SECRET_KEY = clave_secreta()
ALLOWED_HOSTS = lista('ALLOWED_HOSTS')
CSRF_TRUSTED_ORIGINS = lista('CSRF_TRUSTED_ORIGINS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.forms',
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'allauth.socialaccount.providers.google',
    'allauth.socialaccount.providers.github',
    'apps.reservas',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'mi_proyecto.cabeceras.politica_de_contenido',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'allauth.account.middleware.AccountMiddleware',
]

ROOT_URLCONF = 'mi_proyecto.urls'
WSGI_APPLICATION = 'mi_proyecto.wsgi.application'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.reservas.contexto.general',
            ],
        },
    },
]
# Los formularios usan templates/django/forms/field.html para dibujar cada campo.
FORM_RENDERER = 'django.forms.renderers.TemplatesSetting'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        # IMMEDIATE hace esperar a la segunda escritura desde el comienzo de la transacción.
        # Es lo que impide aprobar dos reservas cruzadas en el mismo instante.
        'OPTIONS': {'transaction_mode': 'IMMEDIATE', 'timeout': 20},
        'TEST': {'NAME': BASE_DIR / 'prueba.sqlite3'},
    }
}
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': f'django.contrib.auth.password_validation.{nombre}'}
    for nombre in (
        'UserAttributeSimilarityValidator',
        'MinimumLengthValidator',
        'CommonPasswordValidator',
        'NumericPasswordValidator',
    )
]

LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

if not DEBUG:  # en desarrollo los sirve runserver
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
    STORAGES = {
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
    }

if not DEBUG and activado('HTTPS', '1'):
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Correo ----------------------------------------------------------------------------
# Sin servidor de correo, los avisos se escriben en la consola.

EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
HAY_CORREO = bool(EMAIL_HOST)
EMAIL_BACKEND = f'django.core.mail.backends.{"smtp" if HAY_CORREO else "console"}.EmailBackend'
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'reservas@localhost')

# Cuentas (django-allauth) ------------------------------------------------------------

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]
LOGIN_URL = 'account_login'
LOGIN_REDIRECT_URL = 'inicio'
LOGOUT_REDIRECT_URL = 'inicio'
ACCOUNT_LOGIN_METHODS = {'username', 'email'}
ACCOUNT_SIGNUP_FIELDS = ['username*', 'email*', 'password1*', 'password2*']
ACCOUNT_FORMS = {
    'login': 'apps.reservas.cuentas.EntradaForm',
    'signup': 'apps.reservas.cuentas.RegistroForm',
    'change_password': 'apps.reservas.cuentas.CambiarClaveForm',
}
ACCOUNT_EMAIL_VERIFICATION = 'mandatory' if HAY_CORREO else 'none'

# Google y GitHub aparecen en la entrada solo si defines sus credenciales.
SOCIALACCOUNT_PROVIDERS = {
    proveedor: {
        'SCOPE': alcance,
        'APP': {
            'client_id': os.environ[f'{proveedor.upper()}_CLIENT_ID'],
            'secret': os.environ.get(f'{proveedor.upper()}_SECRET', ''),
        },
    }
    for proveedor, alcance in {'google': ['profile', 'email'], 'github': ['user:email']}.items()
    if os.environ.get(f'{proveedor.upper()}_CLIENT_ID')
}
