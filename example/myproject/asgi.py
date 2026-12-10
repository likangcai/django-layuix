# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-11
# @FileName  : asgi.py
# -----------------------------
"""ASGI 入口：Daphne 同端口提供 HTTP 与 WebSSH WebSocket。"""
import os

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')

# 必须在导入包含模型的 routing 之前完成 Django 初始化。
django_asgi_app = get_asgi_application()

import myproject.routing  # noqa: E402

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': AuthMiddlewareStack(
        URLRouter(myproject.routing.websocket_urlpatterns)
    ),
})
