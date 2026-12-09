# -*- coding: utf-8 -*-
"""django-layuix 场景配置模板 — 基础部分（不要单独使用）。

用法：复制本目录下对应场景的 settings_*.py 到你的项目，按需修改标记为
「必改」的项。本文件只提供共用基础，场景模板会 from settings_base import *。
"""
import os
from pathlib import Path

# ============ 必改：项目路径与密钥 ============
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'CHANGE-ME-IN-PRODUCTION')
DEBUG = os.environ.get('DJANGO_DEBUG', '1') == '1'
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# ============ 必改：数据库（默认 SQLite，生产请改 MySQL/PostgreSQL） ============
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# ============ django-layuix 通用配置 ============
INSTALLED_APPS = []

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    # 注意：不要加 XFrameOptionsMiddleware，否则侧边菜单 iframe 无法显示
]

# 必改：把 'myproject' 换成你自己项目的包名（含 urls.py 的 Python 包）。
# 也可以通过环境变量 DJANGO_URLCONF 覆盖，无需改本文件。
ROOT_URLCONF = os.environ.get('DJANGO_URLCONF', 'myproject.urls')

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]

# 必改：同上，把 'myproject' 换成你自己项目的包名
WSGI_APPLICATION = 'myproject.wsgi.application'

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ============ django-layuix 行为配置（全部可选，均有默认值） ============
LAYUI_CONFIG = {
    'system_name': 'Django Layuix Admin',
}

# 提示：完整配置项清单见文档 CONFIG_REFERENCE.md
