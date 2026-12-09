# -*- coding: utf-8 -*-
"""场景④：AI —— RBAC + AI 能力（模型配置/日志分析/提示词/Skill/MCP）。

适用：只需要 AI 功能，不需要服务器管理（ops）。
使用：复制 settings_base.py + settings_rbac.py + settings_ai.py 到项目。
初始化：migrate → init_menu → createsuperuser

依赖：pip install django-layuix[ai]   # 含 openai
注意：django_layuix.ai 是独立 App，必须在 INSTALLED_APPS 中显式启用。
"""
from settings_rbac import *  # noqa: F401,F403

INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ai',                 # AI 能力（独立 App）
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

# AI 默认模型配置（后台「AI 配置」页可覆盖，DB 仍为默认值时 settings 优先）
LAYUI_AI_MODEL = 'gpt-4o-mini'
LAYUI_AI_BASE_URL = ''
# API Key 建议只从环境变量读取，不要写进 settings 文件
LAYUI_AI_API_KEY = os.environ.get('LAYUI_AI_API_KEY', '')
