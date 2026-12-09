# -*- coding: utf-8 -*-
"""场景③：运维（ops）—— RBAC + 服务器管理 + 批量执行 + 审计 + ARQ 定时任务。

适用：需要 SSH 主机管理、批量命令、操作审计、监控平台跳转。
使用：复制 settings_base.py + settings_ops.py 到项目，修改「必改」项。
初始化：migrate → init_menu → createsuperuser

依赖：pip install django-layuix[ops]   # 含 paramiko/webssh/arq
凭据加密：生成密钥并设环境变量 LAYUIX_OPS_FERNET_KEY（见 OPS_AI_INTEGRATION.md）
定时任务：需单独启动 ARQ worker（见 OPS_AI_INTEGRATION.md 第 9.4 节）
"""
from settings_rbac import *  # noqa: F401,F403

INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ops',                # 运维管理
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

# 审计输出摘要长度（0 = 不截断）
LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000

# 反代场景可开启（取 X-Forwarded-For 首段做登录限流）
LAYUIX_TRUST_X_FORWARDED_FOR = False

# ARQ Redis 地址（也可设环境变量 LAYUIX_ARQ_REDIS_URL）
LAYUIX_ARQ_REDIS_URL = os.environ.get('LAYUIX_ARQ_REDIS_URL', 'redis://127.0.0.1:6379/0')
