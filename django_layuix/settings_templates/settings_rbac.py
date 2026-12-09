# -*- coding: utf-8 -*-
"""场景②：核心 RBAC —— 用户/角色/菜单/权限、Token、组织人事、数据管理。

适用：需要完整的权限体系和配套管理页面（不装运维/AI）。
使用：复制 settings_base.py + settings_rbac.py 到项目，修改「必改」项。
初始化：migrate → init_menu → createsuperuser

依赖：pip install django-layuix
注意：AUTH_USER_MODEL 必须在项目创建之初设置，中途切换需数据迁移。
"""
from settings_base import *  # noqa: F401,F403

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

LAYUI_CONFIG = {
    'system_name': 'My Admin',
}

# 可选：允许注册
LAYUI_ALLOW_REGISTRATION = False
