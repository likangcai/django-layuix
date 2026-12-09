"""
django-layuix 配置模板：主题-only（theme）

【用法】复制本文件的全部内容替换你项目的 settings.py，修改「必改」项即可运行。
只替换 Django Admin 皮肤，保留你项目自己的用户模型。依赖：pip install django-layuix。菜单：仪表盘 + 系统管理 → 主题编辑器。

【必改】SECRET_KEY / DATABASES / ALLOWED_HOSTS / ROOT_URLCONF / WSGI_APPLICATION
完整配置项见 docs/CONFIG_REFERENCE.md。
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
# 场景配置（settings_theme）
# ============================================================
"""场景①：主题-only —— 只替换 Django Admin 皮肤，不启用 RBAC。

适用：已有自己的用户/权限体系，只想要 Layui 界面 + Dashboard 系统监控。
使用：把本目录的 settings_base.py 与 settings_theme.py 复制到你的项目，
     将 settings_theme.py 作为 DJANGO_SETTINGS_MODULE，并修改「必改」项。

依赖：pip install django-layuix
菜单：仪表盘 + 系统管理 → 主题编辑器（公共能力）
"""

INSTALLED_APPS = [
    'django_layuix',                    # 必须在 django.contrib.admin 之前
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

LAYUI_CONFIG = {
    'system_name': 'My Admin',
    'theme_only': True,                 # 关键：跳过 SystemConfig 表查询
}

# 主题-only 不需要 AUTH_USER_MODEL 和 migrate init_menu，
# 沿用你项目自己的用户模型即可。
