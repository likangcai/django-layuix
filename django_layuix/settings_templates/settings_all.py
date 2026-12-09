# -*- coding: utf-8 -*-
"""场景⑤：全部功能 —— RBAC + ops + AI + 消息推送。

适用：需要所有能力。
使用：复制本目录全部 settings_*.py 到项目，修改「必改」项。
初始化：migrate → init_menu → createsuperuser

依赖：pip install django-layuix[all]
额外：凭据加密密钥 LAYUIX_OPS_FERNET_KEY；ARQ worker；WebSSH 服务（可选）
"""
from settings_rbac import *  # noqa: F401,F403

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

# LAYUI_CONFIG 与 Token 配置继承 settings_rbac（完整演示配置），这里只补充运维/AI 特有项。

# 审计与凭据
LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000
LAYUIX_TRUST_X_FORWARDED_FOR = False
LAYUIX_ARQ_REDIS_URL = os.environ.get('LAYUIX_ARQ_REDIS_URL', 'redis://127.0.0.1:6379/0')
LAYUI_AI_MODEL = 'gpt-4o-mini'
LAYUI_AI_API_KEY = os.environ.get('LAYUI_AI_API_KEY', '')

# 消息推送外发白名单（可选，限制 SSRF 目标）
# LAYUIX_MESSAGE_ALLOWED_HOSTS = ['hooks.example.com']
