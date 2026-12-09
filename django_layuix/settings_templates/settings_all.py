"""
django-layuix 配置模板：全部功能（all）

【用法】复制本文件的全部内容替换你项目的 settings.py，修改「必改」项即可运行。
依赖见文件末尾场景配置段注释。完整配置项见 docs/CONFIG_REFERENCE.md。
"""


import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
# 建议改为：SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
SECRET_KEY = 'django-insecure-CHANGE-ME-IN-PRODUCTION'

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

ALLOWED_HOSTS = ['localhost', '127.0.0.1']


# Application definition
# 注意：django-layuix 场景模板会重新定义 INSTALLED_APPS，
#       'django_layuix' 必须放在 'django.contrib.admin' 之前。

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # 注意：启用 django-layuix 时不要加 XFrameOptionsMiddleware，
    #       否则侧边菜单 iframe 无法显示（场景模板已移除该行）。
]

# 必改：把 'myproject' 换成你自己项目的包名（含 urls.py 的 Python 包）
ROOT_URLCONF = 'myproject.urls'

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
            ],
        },
    },
]

# 必改：同上，换成你自己项目的包名
WSGI_APPLICATION = 'myproject.wsgi.application'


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

LANGUAGE_CODE = 'zh-hans'   # 官方默认 'en-us'；django-layuix 默认中文
TIME_ZONE = 'Asia/Shanghai' # 官方默认 'UTC'
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = 'static/'


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}


# ============================================================
# django-layuix 配置开始
# 以下配置项均有默认值，场景模板会按需覆盖一部分。
# 完整清单见安装后的 docs/CONFIG_REFERENCE.md（或项目仓库 docs/）。
# ============================================================

LAYUI_CONFIG = {
    'system_name': 'Django Layuix Admin',
}

# django-layuix 默认语言跟随 LANGUAGE_CODE（zh-hans / en）


# ============================================================
# 场景配置（settings_rbac）
# ============================================================
"""场景②：核心 RBAC —— 用户/角色/菜单/权限、Token、组织人事、数据管理。

适用：需要完整的权限体系和配套管理页面（不装运维/AI）。
使用：复制 settings_base.py + settings_rbac.py 到项目，修改「必改」项。
初始化：migrate → init_menu → createsuperuser

依赖：pip install django-layuix
注意：AUTH_USER_MODEL 必须在项目创建之初设置，中途切换需数据迁移。
"""

INSTALLED_APPS = [
    'django_layuix',                    # 必须在 django.contrib.admin 之前
    'django_layuix.rbac',               # RBAC 引擎
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django_layuix.rbac.middleware.ForceUtf8Middleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
]

# ============================================================
# django-layuix 界面配置（均有默认值，可按需删减）
# 数据库「系统配置」中后台改过的值优先级最高；DB 仍为默认值时这里生效。
# ============================================================
LAYUI_CONFIG = {
    'system_name': 'My Admin',
    'system_description': '基于 django-layuix 的管理后台',
    'logo_icon': 'layui-icon-code-circle',
    # 'logo_url': '/static/your-logo.png',        # 自定义 Logo 图片
    'login_bg_type': 'gradient',                  # gradient / color / image
    'login_bg_value': 'linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)',
    # 'copyright': 'Your Company © 2026',
    # 'frontend_url': 'http://localhost:3000/',   # 顶部「访问前台」按钮
    'webssh_url': 'http://localhost:8897/',       # WebSSH 服务地址（可选）

    # 首页快捷链接（注释掉即不显示）
    'home_quick_links': [
        {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
        {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
    ],

    # 首页统计卡片
    'home_stats_cards': [
        {'title': '系统用户', 'icon': 'layui-icon-user', 'color': '#1E9FFF', 'api_field': 'user_count'},
        {'title': '系统角色', 'icon': 'layui-icon-group', 'color': '#5FB878', 'api_field': 'role_count'},
        {'title': '菜单数量', 'icon': 'layui-icon-menu-fill', 'color': '#FFB800', 'api_field': 'menu_count'},
        {'title': '操作日志', 'icon': 'layui-icon-log', 'color': '#FF5722', 'api_field': 'log_count'},
    ],
}

# ============================================================
# Token / 多实例缓存（均有默认值，单实例无需改动）
# ============================================================
TOKEN_EXPIRE_SECONDS = 24 * 60 * 60
LAYUI_JWT_ISSUER = 'django-layuix'
LAYUIX_ALLOW_LEGACY_TOKEN = False
LAYUIX_TOKEN_CACHE_PREFIX = 'layuix:auth:'
# 后台 API 写请求必须使用 Authorization: Bearer 或 X-Token（登录/注册除外）
LAYUIX_REQUIRE_TOKEN_FOR_WRITES = True
LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS = False
LAYUI_ALLOW_REGISTRATION = False

# 默认不初始化 61 万条村/社区数据；需要完整数据时改为 True
LAYUI_RBAC_SEED_VILLAGES = False

# 多实例部署时把 Token 缓存改为 Redis（单实例用默认 LocMemCache 即可）
# CACHES = {
#     'default': {
#         'BACKEND': 'django.core.cache.backends.redis.RedisCache',
#         'LOCATION': 'redis://127.0.0.1:6379/1',
#     }
# }

# 数据权限（可选）：取消注释并配合角色 scope_node/scope_depth 启用层级展开
# LAYUIX_SCOPE_HIERARCHY = ['global', 'region', 'team']
# LAYUIX_SCOPE_TREE = {
#     'global': ['east_region', 'west_region'],
# }


# ============================================================
# 场景：全部功能（all）特有配置
# ============================================================

INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ops',                # 运维管理
    'django_layuix.ai',                 # AI 能力
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000
LAYUIX_TRUST_X_FORWARDED_FOR = False
LAYUIX_ARQ_REDIS_URL = os.environ.get('LAYUIX_ARQ_REDIS_URL', 'redis://127.0.0.1:6379/0')
LAYUI_AI_MODEL = 'gpt-4o-mini'
LAYUI_AI_API_KEY = os.environ.get('LAYUI_AI_API_KEY', '')
# LAYUIX_MESSAGE_ALLOWED_HOSTS = ['hooks.example.com']
