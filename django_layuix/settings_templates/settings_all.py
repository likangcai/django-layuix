"""Django settings for myproject project.

django-layuix 配置模板：全部功能（all）

【用法】复制本文件的全部内容替换你项目的 settings.py，修改「必改」项即可运行。
RBAC + ops + AI + 消息推送。依赖：pip install django-layuix[all]

【必改】ROOT_URLCONF / WSGI_APPLICATION；密钥与域名通过环境变量提供
（本文件以 django-admin startproject 官方配置为基准，只在必要处做最小改动。）
"""

import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# 必填：生产必须设置 DJANGO_SECRET_KEY；占位密钥不再静默可用。
from django.core.exceptions import ImproperlyConfigured

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    raise ImproperlyConfigured('请设置 DJANGO_SECRET_KEY 环境变量')

# 默认关闭调试；通过 DJANGO_DEBUG=1 显式开启。
DEBUG = os.environ.get('DJANGO_DEBUG', '0') == '1'

# 逗号分隔的域名列表；未配置时为空列表。
ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')
    if host.strip()
]


# Application definition

INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ops',
    'django_layuix.ai',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django_layuix.rbac.middleware.ForceUtf8Middleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    # SAMEORIGIN 只阻止跨站嵌套，同源侧边菜单 iframe 仍可显示
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
X_FRAME_OPTIONS = 'SAMEORIGIN'

ROOT_URLCONF = 'djangoproject.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates']
        ,
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'djangoproject.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'zh-hans'
LAYUIX_RESPECT_EXPLICIT_LANGUAGE = True

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = 'static/'


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# ============================================================
# django-layuix 核心 RBAC 配置（均有默认值，可按需删减）
# ============================================================
AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'

LAYUI_CONFIG = {
    'system_name': 'My Admin',
    'system_description': '基于 django-layuix 的管理后台',
    'logo_icon': 'layui-icon-code-circle',
    'login_bg_type': 'gradient',
    'login_bg_value': 'linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)',
    'home_quick_links': [
        {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
        {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
    ],
    'home_stats_cards': [
        {'title': '系统用户', 'icon': 'layui-icon-user', 'color': '#1E9FFF', 'api_field': 'user_count'},
        {'title': '系统角色', 'icon': 'layui-icon-group', 'color': '#5FB878', 'api_field': 'role_count'},
        {'title': '菜单数量', 'icon': 'layui-icon-menu-fill', 'color': '#FFB800', 'api_field': 'menu_count'},
        {'title': '操作日志', 'icon': 'layui-icon-log', 'color': '#FF5722', 'api_field': 'log_count'},
    ],
}

TOKEN_EXPIRE_SECONDS = 24 * 60 * 60
LAYUI_JWT_ISSUER = 'django-layuix'
LAYUIX_ALLOW_LEGACY_TOKEN = False
LAYUIX_TOKEN_CACHE_PREFIX = 'layuix:auth:'
LAYUIX_REQUIRE_TOKEN_FOR_WRITES = True
LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS = False
LAYUI_ALLOW_REGISTRATION = False
# 多租户总开关：默认关闭；设为 True 后启用租户隔离与切换校验
LAYUIX_ENABLE_MULTI_TENANT = os.environ.get('LAYUIX_ENABLE_MULTI_TENANT', '0') == '1'
LAYUI_RBAC_SEED_VILLAGES = False

# 多实例部署可启用 Redis 共享缓存
# CACHES = {
#     'default': {
#         'BACKEND': 'django.core.cache.backends.redis.RedisCache',
#         'LOCATION': 'redis://127.0.0.1:6379/1',
#     }
# }

# ============================================================
# 全部功能特有配置
# ============================================================
LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000
LAYUIX_TRUST_X_FORWARDED_FOR = False
# 仅当上方开关为 True 且 REMOTE_ADDR 命中此白名单时才采用 XFF 首段
LAYUIX_TRUSTED_PROXY_IPS = ()
LAYUIX_ARQ_REDIS_URL = os.environ.get('LAYUIX_ARQ_REDIS_URL', 'redis://127.0.0.1:6379/0')
# 凭据加密密钥：从环境变量读取，不把密钥硬编码进文件。
# 主密钥用于加密；历史密钥仅用于解密，支持列表或逗号分隔字符串。
LAYUIX_OPS_FERNET_KEY = os.environ.get('LAYUIX_OPS_FERNET_KEY', '')
LAYUIX_OPS_FERNET_OLD_KEYS = [
    key.strip() for key in os.environ.get('LAYUIX_OPS_FERNET_OLD_KEYS', '').split(',')
    if key.strip()
]
LAYUI_AI_MODEL = 'gpt-4o-mini'
LAYUI_AI_BASE_URL = ''
LAYUI_AI_API_KEY = os.environ.get('LAYUI_AI_API_KEY', '')
# LAYUIX_MESSAGE_ALLOWED_HOSTS = ['hooks.example.com']

# 可调阈值（默认值与包内一致，按需覆盖；详见 docs/CONFIG_REFERENCE.md）
LAYUIX_DEFAULT_PAGE_SIZE = 10
LAYUIX_MAX_PAGE_SIZE = 100
LAYUIX_ROLE_PAGE_SIZE_DEFAULT = 20
LAYUIX_ROLE_PAGE_SIZE_MIN = 10
LAYUIX_ROLE_PAGE_SIZE_MAX = 200
LAYUIX_DATA_IMPORT_MAX_BYTES = 5 * 1024 * 1024
LAYUIX_DATA_IMPORT_MAX_ROWS = 10000
LAYUIX_DATA_BATCH_MAX_IDS = 500
LAYUIX_OPS_BATCH_MAX_SERVERS = 100
LAYUIX_OPS_BATCH_MAX_WORKERS = 10
LAYUIX_OPS_SSH_TIMEOUT_SECONDS = 30
LAYUIX_OPS_SSH_TIMEOUT_MAX_SECONDS = 300
LAYUIX_OPS_SSH_CONNECT_TIMEOUT_SECONDS = 10
LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS = 10
# 命令策略：黑名单之外的命令均允许执行；规则在后台「命令黑名单」维护。
LAYUIX_OPS_BLACKLIST_CACHE_TTL = 300
LAYUIX_OPS_IDEMPOTENCY_TTL = 300
LAYUIX_OPS_LOG_ALLOWED_DIRS = '/var/log,/var/logs,/data/logs,/opt/logs'
LAYUIX_OPS_SSH_OUTPUT_LIMIT = 1048576
# 后台内终端（Channels + Daphne）：同端口提供 HTTP/WS，票据与跨域配置
# WebSocket 需以 ASGI/Daphne 启动（runserver 不提供终端 WS）
LAYUIX_OPS_TERMINAL_WS_BASE_URL = ''
LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS = 60
LAYUIX_OPS_TERMINAL_MAX_SECONDS = 3600
LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS = ()
LAYUIX_MESSAGE_MAX_CONNECTIONS = 100
LAYUIX_MESSAGE_KEEPALIVE_CONNECTIONS = 20
LAYUIX_MESSAGE_KEEPALIVE_EXPIRY_SECONDS = 30
LAYUIX_MESSAGE_MAX_REDIRECTS = 5
LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS = 10
LAYUIX_AI_LOG_MAX_CHARS = 50000
LAYUIX_AI_ANALYSIS_TEMPERATURE = 0.3
# 日志分析系统提示词：留空使用内置提示词；非空时整体覆盖内置提示词。
# 页面选择已启用 Skill 时，会把该 Skill 的 prompt 追加到本次系统提示词。
LAYUIX_AI_LOG_ANALYSIS_PROMPT = ''
# 日志分析全局默认输出 Token；模型配置中的 max_tokens 优先，仅在无模型配置或字段时回退。
LAYUIX_AI_ANALYSIS_MAX_TOKENS = 8000
LAYUIX_OIDC_FALLBACK_BASE_URL = 'http://localhost:8000'
LAYUIX_JWT_CLOCK_SKEW_SECONDS = 60
LAYUIX_STREAM_TICKET_TTL_SECONDS = 60
OAUTH2_AUTH_CODE_EXPIRE_SECONDS = 600
