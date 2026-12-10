# -*- coding: utf-8 -*-
"""WebSocket 路由：WebSSH 交互式终端。"""
from django.urls import re_path

from django_layuix.ops.consumers import SshTerminalConsumer

websocket_urlpatterns = [
    re_path(r'ws/ops/ssh/(?P<server_id>\d+)/$', SshTerminalConsumer.as_asgi()),
]
