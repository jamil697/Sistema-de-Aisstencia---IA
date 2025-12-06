from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = 'django-insecure-temp-key'
DEBUG = True
ALLOWED_HOSTS = ['192.168.0.104', 'localhost', '127.0.0.1']


INSTALLED_APPS = [
    'attendance_app',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'widget_tweaks',
    'django.contrib.staticfiles',
    
]
LOGIN_REDIRECT_URL = '/redirect-after-login/'
LOGOUT_REDIRECT_URL = '/login/'
LOGIN_URL = '/login/'


MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'attendproject.urls'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {
        'context_processors': [
            'django.template.context_processors.debug',
            'django.template.context_processors.request',
            'django.contrib.auth.context_processors.auth',
            'django.contrib.messages.context_processors.messages',
        ],
    },
}]

WSGI_APPLICATION = 'attendproject.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

LANGUAGE_CODE = 'es-es'
TIME_ZONE = 'America/Lima'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'attendance_app/static']
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# settings.py (ejemplo)
import os

# URL RTSP de la cámara; **mejor** guardarla en una variable de entorno
# Ejemplo (NO recomendar hardcodear en repo):
IPCAM_RTSP_URL = os.environ.get(
    "IPCAM_RTSP_URL",
    "rtsp://admin:Udh%402025@192.168.22.254:554/cam/realmonitor?channel=1&subtype=1"
)

# Opcional: control de FPS para el stream MJPEG servido por Django
IPCAM_RTSP_FPS = int(os.environ.get("IPCAM_RTSP_FPS", "6"))

IPCAM_SNAPSHOT_CANDIDATES = [
    "rtsp://admin:Udh%402025@192.168.22.254:554/cam/realmonitor?channel=1&subtype=1"
]
IPCAM_USER = os.environ.get("IPCAM_USER", None)
IPCAM_PASS = os.environ.get("IPCAM_PASS", None)
# Latencia / rendimiento RTSP tuning
IPCAM_RTSP_FPS = int(os.environ.get("IPCAM_RTSP_FPS", "8"))           # servir ~8 FPS (baja latencia)
IPCAM_RTSP_JPEG_QUALITY = int(os.environ.get("IPCAM_RTSP_JPEG_QUALITY", "65"))
IPCAM_RTSP_TARGET_WIDTH = int(os.environ.get("IPCAM_RTSP_TARGET_WIDTH", "800"))   # o 640 para más velocidad
IPCAM_RTSP_TARGET_HEIGHT = int(os.environ.get("IPCAM_RTSP_TARGET_HEIGHT", "600"))
IPCAM_USER = os.environ.get("IPCAM_USER", "")
IPCAM_PASS = os.environ.get("IPCAM_PASS", "")

ALLOWED_HOSTS = ['*']


