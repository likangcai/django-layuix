# Django Channels 权限校验指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.22.0+（原待确认能力落地）

## 结论（TL;DR）

1. 项目已有统一认证桥接 `django_layuix.integrations.auth.authenticate_request()`、统一权限判定 `has_permission()`，以及用于 URL 短期票据的 `generate_stream_ticket()` / `verify_stream_ticket()`。
2. 1.20.0 中 Channels 权限校验示例属于待确认项；1.22.0+ 原待确认能力落地，给出文档化接入范式，核心包仍不绑定 channels 依赖。
3. WebSocket 必须在握手阶段完成认证与权限校验；连接建立后权限快照不能长期有效，敏感推送前应重新判定。
4. 不新增 `django_layuix.channels` 模块、不把 channels/daphne 加入核心依赖、不提供内置 Consumer。

---

## 0. 可复用的既有能力

| 能力 | 入口 | 说明 |
|---|---|---|
| 认证器注册表 | `django_layuix.integrations.auth.authenticate_request` | 遍历 session、项目 Bearer Token 与自定义认证器 |
| 权限判定 | `django_layuix.rbac.permissions.has_permission` | 未注册权限码默认拒绝 |
| 短期票据 | `django_layuix.rbac.token_auth.generate_stream_ticket` / `verify_stream_ticket` | 避免把 JWT 放进 URL |
| 票据签发接口 | `/admin/api/rbac/system/info/stream-ticket/` | 需登录且具备 `config:view` |

Channels 不需要第二套用户或权限数据；只需把 ASGI `scope` 映射成认证器可理解的请求对象，再复用上述函数。

## 1. 最小可运行配置

```bash
pip install channels daphne
```

```python
# settings.py
INSTALLED_APPS += ['channels']
ASGI_APPLICATION = 'myproject.asgi.application'

CHANNEL_LAYERS = {
    'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
}
```

```python
# myproject/asgi.py
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django_asgi_app = get_asgi_application()  # 必须先初始化 Django，再导入 Consumer

from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from demo.routing import websocket_urlpatterns

application = ProtocolTypeRouter({
    'http': django_asgi_app,
    'websocket': AuthMiddlewareStack(URLRouter(websocket_urlpatterns)),
})
```

生产多进程部署时把 `InMemoryChannelLayer` 换成 Redis 后端；这与本指南的权限判定无关。

## 2. 握手鉴权最小示例

浏览器 WebSocket 不能自定义请求头。推荐两种方式：

1. 短期票据：先调 `/admin/api/rbac/system/info/stream-ticket/`，把 `ticket` 放进 URL 查询参数。
2. 子协议：把 Bearer Token 放到 WebSocket 子协议，例如 `new WebSocket(url, ['bearer', token])`。

两种方式都在 `connect()` 里解析；票据只用于换取用户身份，权限仍要单独判定。

```python
# demo/channel_auth.py
from types import SimpleNamespace
from urllib.parse import parse_qs

from django_layuix.integrations.auth import authenticate_request


def build_request(scope):
    """把 ASGI scope 映射为认证器需要的轻量请求对象。"""
    headers = {
        key.decode().lower(): value.decode()
        for key, value in scope.get('headers', [])
    }
    meta = {
        'HTTP_AUTHORIZATION': headers.get('authorization', ''),
        'HTTP_X_TOKEN': headers.get('x-token', ''),
        'REMOTE_ADDR': (scope.get('client') or ('', 0))[0],
    }
    subprotocols = list(scope.get('subprotocols') or [])
    if len(subprotocols) >= 2 and subprotocols[0].lower() == 'bearer':
        meta['HTTP_AUTHORIZATION'] = 'Bearer ' + subprotocols[1]

    query = {
        key: values[0]
        for key, values in parse_qs(scope.get('query_string', b'').decode()).items()
    }
    return SimpleNamespace(
        META=meta,
        GET=query,
        path=scope.get('path', ''),
        user=None,  # 会话用户单独处理，避免异步上下文访问惰性对象
    )
```

```python
# demo/consumers.py
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django_layuix.rbac.permissions import has_permission
from django_layuix.rbac.token_auth import verify_stream_ticket
from django_layuix.integrations.auth import authenticate_request
from demo.channel_auth import build_request

PERMISSION = 'config:view'  # 已注册权限码；可替换为业务自己的权限码


class SystemInfoConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        request = build_request(self.scope)
        ticket = request.GET.get('stream_ticket', '')

        if ticket:
            user = await database_sync_to_async(verify_stream_ticket)(ticket)
        else:
            user = await database_sync_to_async(authenticate_request)(request)
            if user is None:
                user = await database_sync_to_async(self._session_user)()

        if user is None or not getattr(user, 'is_authenticated', False):
            await self.close(code=4401)  # 自定义：未认证
            return

        if not await database_sync_to_async(has_permission)(user, PERMISSION, request):
            await self.close(code=4403)  # 自定义：无权限
            return

        self.user = user
        await self.accept()

    def _session_user(self):
        user = self.scope.get('user')
        if user is None:
            return None
        return user if getattr(user, 'is_authenticated', False) else None

    async def receive(self, text_data=None, bytes_data=None):
        # 敏感推送前复核；权限撤销后主动断开
        allowed = await database_sync_to_async(has_permission)(self.user, PERMISSION, self.scope)
        if not allowed:
            await self.close(code=4403)
            return
        await self.send(text_data='ok')
```

【注意】`has_permission()` 可能触发数据库查询，异步 Consumer 中必须用 `database_sync_to_async` 包裹；`verify_stream_ticket()` 和认证器同理。

```python
# demo/routing.py
from django.urls import re_path
from demo.consumers import SystemInfoConsumer

websocket_urlpatterns = [
    re_path(r'^ws/system/info/$', SystemInfoConsumer.as_asgi()),
]
```

## 3. 前端最小示例

```js
// 票据接口沿用现有 RBAC 路由，需登录且具备 config:view
async function connectSystemInfo() {
  const res = await fetch('/admin/api/rbac/system/info/stream-ticket/')
    .then(function (r) { return r.json(); });
  if (!res || res.code !== 200 || !res.data || !res.data.ticket) {
    throw new Error((res && res.msg) || '票据获取失败');
  }

  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  const url = scheme + '://' + location.host +
    '/ws/system/info/?stream_ticket=' + encodeURIComponent(res.data.ticket);
  const ws = new WebSocket(url);
  ws.onopen = function () { console.log('websocket connected'); };
  ws.onclose = function (event) {
    if (event.code === 4401 || event.code === 4403) {
      console.warn('认证失败或权限不足，不再自动重连');
    }
  };
  return ws;
}
```

【安全】票据一次性、短期有效；不要把 JWT 写入 URL。浏览器跨源场景使用 Bearer Token 时，可通过 WebSocket 子协议传递，并配合 `LAYUIX_API_ALLOWED_ORIGINS` 限制来源。

后台完整终端 `/ws/ops/ssh/<id>/` 复用相同安全口径，但权限码为 `server:terminal_shell`：`server:terminal` 仅用于白名单命令。终端票据默认 60 秒且一次性消费；3.1.54 起核销使用缓存原子占位标记（仅一个并发握手能成功消费），防止票据重放。WebSocket 缺少 `Origin` 头会被拒绝；跨域需用 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS` 显式放行。

## 4. 边界

1. 既有 SSE `/admin/api/rbac/system/info/stream/` 使用 `config:view` 与票据机制；Channels 示例复用同一口径，不替代 SSE。
2. 权限码必须在菜单/按钮管理中注册；`has_permission()` 对未注册码返回 False。
3. Channel Layer 消息级的行级过滤、按租户自动隔离连接、Consumer 级别的对象权限钩子。
4. 是否需要把 4401/4403 映射为统一前端错误码，由接入方 SPA 约定。

## 5. 验收清单

- [ ] 未登录连接返回 4401；无 `config:view` 用户返回 4403。
- [ ] 票据过期后重连失败，日志中无 JWT 泄露。
- [ ] 权限撤销后，下一条敏感推送前复核触发断连。
- [ ] 异步 Consumer 中所有可能访问数据库的调用都经 `database_sync_to_async`。
- [ ] 核心包未新增 channels/daphne 依赖，未提供内置 Consumer 路由。
