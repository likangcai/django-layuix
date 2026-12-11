"""Django settings for myproject project.

django-layuix 配置模板：主题-only（theme）

【用法】复制本文件的全部内容替换你项目的 settings.py，修改「必改」项即可运行。
只替换 Django Admin 皮肤，保留你项目自己的用户模型。依赖：pip install django-layuix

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
    # 与其余模板保持一致：按请求激活语言。
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    # SAMEORIGIN 只阻止跨站嵌套，同源 iframe 子页面仍可显示。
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
# django-layuix 主题-only 配置
# ============================================================
LAYUI_CONFIG = {
    'system_name': 'My Admin',
    'theme_only': True,   # 关键：跳过 SystemConfig 表查询
}

# 主题-only 沿用你项目自己的用户模型，不需要 AUTH_USER_MODEL

# 可调阈值（默认值与包内一致，按需覆盖；仅在启用对应能力时生效）
LAYUIX_DEFAULT_PAGE_SIZE = 10
LAYUIX_MAX_PAGE_SIZE = 100
LAYUIX_ROLE_PAGE_SIZE_DEFAULT = 20
LAYUIX_ROLE_PAGE_SIZE_MIN = 10
LAYUIX_ROLE_PAGE_SIZE_MAX = 200
