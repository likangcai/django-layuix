# -*- coding: utf-8 -*-
"""场景①：主题-only —— 只替换 Django Admin 皮肤，不启用 RBAC。

适用：已有自己的用户/权限体系，只想要 Layui 界面 + Dashboard 系统监控。
使用：把本目录的 settings_base.py 与 settings_theme.py 复制到你的项目，
     将 settings_theme.py 作为 DJANGO_SETTINGS_MODULE，并修改「必改」项。

依赖：pip install django-layuix
菜单：仪表盘 + 系统管理 → 主题编辑器（公共能力）
"""
from settings_base import *  # noqa: F401,F403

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
