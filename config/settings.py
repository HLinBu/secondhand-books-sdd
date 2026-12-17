"""
二手書交易平台的 Django 設定。

密鑰與開發選項從 repo 根目錄的 .env 讀取（範例見 .env.example），
程式碼與設定檔不提交任何密鑰（constitution v2.0.0 資料安全）。
"""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# .env.example 裡的範例值公開在 repo 中，照抄就等於沒有密鑰
EXAMPLE_SECRET_KEY = "replace-me-with-a-random-string"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "找不到 DJANGO_SECRET_KEY。請把 .env.example 複製成 .env 並填入密鑰。"
    )
if SECRET_KEY == EXAMPLE_SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY 還是 .env.example 的範例值，請換成自己產生的隨機字串（產生方式見 .env.example）。"
    )

DEBUG = os.environ.get("DJANGO_DEBUG", "False").strip().lower() in {"true", "1", "yes", "on"}



def _env_list(name, default=""):
    """逗號分隔的環境變數，例如 DJANGO_ALLOWED_HOSTS=example.pythonanywhere.com,localhost"""
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def _env_flag(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"true", "1", "yes", "on"}


# 正式環境在 .env 設定網站的網域；本機開發用預設值
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS")


# HTTPS 與 Cookie（DEBUG 關閉時預設開啟；本機開發用 http，不開）

# 網站放在會轉送 X-Forwarded-Proto 的 HTTPS 代理後面時（例如 PythonAnywhere）才設定，
# 否則任何人都能用這個標頭假裝是 https
TRUST_PROXY_HEADERS = _env_flag("DJANGO_BEHIND_HTTPS_PROXY", False)
if TRUST_PROXY_HEADERS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# 信件中的連結使用的網址，例如 https://example.pythonanywhere.com；沒有設定時依請求的網址產生
SITE_URL = os.environ.get("DJANGO_SITE_URL", "").rstrip("/")

SECURE_SSL_REDIRECT = _env_flag("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SESSION_COOKIE_SECURE = _env_flag("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0" if DEBUG else "2592000"))
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"


# Application definition

INSTALLED_APPS = [
    # 後台主題，必須放在 django.contrib.admin 之前（research R-08）
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.accounts",
    "apps.catalog",
    "apps.orders",
    "apps.messaging",
    "apps.favorites",
    "apps.backoffice",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.MaxRequestSizeMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.favorites.context_processors.unread_notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database：SQLite（research R-01）

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


# 使用者與登入

AUTH_USER_MODEL = "accounts.User"

# 後台權限由 User.role 推導（HW5 design review #1），不使用 superuser。
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.RolePermissionBackend"]

# 管理員只能檢視、不能新增修改刪除的 model（P-05、FR-030：操作紀錄只能由系統寫入）。
ADMIN_ROLE_VIEW_ONLY_MODELS = ["backoffice.adminlog"]

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Email：本機開發時驗證信存成檔案，不真的寄出（research R-01）；
# 正式環境在 .env 設定 EMAIL_HOST 等變數後改用 SMTP 寄出（例如 Gmail 的應用程式密碼）

EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = _env_flag("EMAIL_USE_TLS", True)
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_TIMEOUT = 15
else:
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = BASE_DIR / os.environ.get("EMAIL_FILE_PATH", "sent_emails")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "noreply@example.com")


# Internationalization

LANGUAGE_CODE = "zh-hant"
TIME_ZONE = "Asia/Taipei"
USE_I18N = True
USE_TZ = True


# Static files 與上傳檔案

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# collectstatic 的輸出位置；正式環境由網頁伺服器直接提供這個資料夾
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# 一次請求最多 10 個上傳檔案（刊登照片 5 張加封面 1 張）；Django 預設是 100
DATA_UPLOAD_MAX_NUMBER_FILES = 10


# 後台主題 django-unfold：與前台共用青綠色品牌色（research R-08）

UNFOLD = {
    "SITE_TITLE": "二手書交易平台 後台",
    "SITE_HEADER": "二手書交易平台",
    "SITE_SUBHEADER": "管理後台",
    "SITE_SYMBOL": "menu_book",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "COLORS": {
        "primary": {
            "50": "oklch(98.4% .014 180.72)",
            "100": "oklch(95.3% .051 180.801)",
            "200": "oklch(91% .096 180.426)",
            "300": "oklch(85.5% .138 181.071)",
            "400": "oklch(77.7% .152 181.912)",
            "500": "oklch(70.4% .14 182.503)",
            "600": "oklch(60% .118 184.704)",
            "700": "oklch(51.1% .096 186.391)",
            "800": "oklch(43.7% .078 188.216)",
            "900": "oklch(38.6% .063 188.416)",
            "950": "oklch(27.7% .046 192.524)",
        },
    },
}


DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Cache：登入失敗、註冊與寄信的次數限制存在這裡（apps/accounts/throttle.py）。
# 執行測試時改用不保存資料的 cache，前一個測試的計數才不會影響下一個；
# 測試次數限制的測試自己用 override_settings 換回 LocMemCache。
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
if sys.argv[1:2] == ["test"]:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}


# 錯誤紀錄：DEBUG 關閉時，Django 預設不會把錯誤印出來；這裡寫到標準錯誤，
# 正式環境（例如 PythonAnywhere 的 error log）才看得到 500 的原因
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        # 只記錄 500 等錯誤；403、404 是正常的拒絕，不寫進錯誤紀錄
        "django": {"handlers": ["console"], "level": "ERROR"},
        "apps": {"handlers": ["console"], "level": "WARNING"},
    },
}
