# 纯跨域 Token 认证接入指南

版本：v4.81　适用版本：django-layuix 3.1.170+

## 结论（TL;DR）
1. 1.9.0 起，后台 API 的写请求默认必须使用显式 Token，登录/注册除外。
2. `api_login_required` 与 `api_permission_required` 统一通过 `resolve_api_user()` 解析 Session 或 Bearer Token；显式 Token 优先于 Session。
3. 1.4.4 起签发标准 HS256 JWT，包含 `jti`，状态写入 `sys_auth_token` 与 Django cache（可配置为 Redis）。
4. 跨域前端推荐使用 Bearer Token，避免依赖会话 Cookie 的 SameSite 行为。
5. 1.22.0 起 OAuth2 / OpenID Connect 服务端已实现：项目自带 JWT（AuthToken）与 OAuth2 access token 两类凭证并存，`token_use` 严格隔离；端点见 `rbac/urls.py`，接入说明见 [OAUTH2_GUIDE.md](OAUTH2_GUIDE.md)。
6. 1.18.0 起登录签发 access/refresh 令牌对，支持刷新 Token 轮换。
7. 后台提供设备维度的 Token 管理页，用户可查看当前账户的令牌、设备、IP、User-Agent 并撤销指定令牌。
8. 过期 Token 可通过 management command、cron 或 Celery Beat 定期清理。
9. JWT 当前签发标准 `exp`/`iat`/`jti` 声明，`aud`/`nbf` 暂未启用。

---

## 1. 结论

`api_login_required` 与 `api_permission_required` 统一走 `resolve_api_user()`：显式 Token 优先于 Session；显式 Token 无效时不会回退到 Session。Vue/React 独立前端可以在不携带 Cookie 的情况下调用所有 RBAC API。

后台自带前端的写请求也已改为显式 Token：`POST/PUT/PATCH/DELETE` 必须携带 `Authorization: Bearer <token>` 或 `X-Token`，仅登录、注册等公共路径豁免。可通过 `LAYUIX_REQUIRE_TOKEN_FOR_WRITES=False` 临时关闭，但不建议长期关闭。

## 2. 获取 Token

```javascript
const res = await fetch('/admin/api/rbac/login/', {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({username: 'admin', password: '***'})
});
const data = (await res.json()).data;
const token = data.access_token;
const refreshToken = data.refresh_token;
```

Token 为三段式标准 JWT：

```text
base64url(header).base64url(payload).base64url(HMAC-SHA256)
```

access token 的 payload 包含 `sub / user_id / username / iat / exp / jti / token_use=access / iss`，以及可选 `active_roles`；多租户开启且有可用租户时还会写入可选 `tenant_id` 声明。多租户开启且用户无可用租户时不再回退首租户，令牌不含 `tenant_id`。`TOKEN_EXPIRE_SECONDS` 控制有效期，默认 24 小时；`iss` 由 `LAYUI_JWT_ISSUER` 配置。refresh token 使用独立 `jti`，payload 中 `token_use=refresh`，不能作为 access token 使用。

每次签发都会在 `sys_auth_token` 写入 `jti`、签发/过期时间和来源信息，并同步写入 Django cache。配置为 Redis 后，多实例共享撤销状态。撤销操作先验签并绑定当前用户，防止伪造 `jti` 吊销他人 Token；旧版两段式 Token 的撤销指纹同样落库。退出登录撤销当前 Token；修改密码、管理员重置密码、禁用用户会撤销该用户全部 Token。

### 刷新 Token

登录响应同时返回 `access_token`、`refresh_token`、`expires_in`、`refresh_expires_in`。`REFRESH_TOKEN_EXPIRE_SECONDS` 控制刷新令牌有效期，默认 30 天。

刷新接口：

```http
POST /admin/api/rbac/token/refresh/
Content-Type: application/json

{"refresh_token": "<refresh token>"}
```

成功响应返回新的 `access_token` 与 `refresh_token`。刷新采用轮换策略：旧 access token 会被撤销，旧 refresh token 立即失效；`active_roles` 从旧 refresh token 继承。刷新接口无需携带 Bearer Token，但会验签、校验 `token_use=refresh`、检查数据库状态与过期时间。轮换使用数据库条件原子更新，避免并发重放。

1.22.0 起内置后台会保存 `refresh_token`；API 返回 401 时自动刷新令牌对并重试原请求。退出登录会携带当前 access token 调用后端撤销，并清除本地访问/刷新令牌。

`cleanup_expired_tokens` 仅在 access token 与 refresh token 均已过期后清理记录，避免提前删除仍可刷新的会话。

### 设备维度管理

签发时通过 `X-Device-ID` 请求头或 `device` 扩展数据记录设备名；未提供时按 User-Agent 推断为 Windows / Android / iOS / macOS / Linux / Unknown，并写入 `sys_auth_token.device`。

- `GET /admin/api/rbac/tokens/`：查看当前账户的令牌列表，支持 `keyword`、`status`、`page`、`page_size`。
- `POST /admin/api/rbac/tokens/<id>/revoke/`：撤销当前账户的指定令牌。
- 后台页面：`/static/layui/pages/token.html`，位于「权限管理 → 访问令牌」。

### 过期 Token 清理

最小发布包提供清理命令：

```bash
python manage.py cleanup_expired_tokens --dry-run
python manage.py cleanup_expired_tokens --batch-size 1000
```

cron 示例：

```cron
0 3 * * * cd /path/to/project && python manage.py cleanup_expired_tokens --batch-size 5000
```

Celery Beat 示例已随包提供：

```python
from django_layuix.integrations.celery import CLEANUP_TOKEN_BEAT_SCHEDULE

CELERY_BEAT_SCHEDULE = {
    **CLEANUP_TOKEN_BEAT_SCHEDULE,
}
```

`django_layuix.integrations.celery.cleanup_expired_tokens_task` 在未安装 Celery 时仍可作为普通函数直接调用；安装 Celery 后自动注册为 `django_layuix.cleanup_expired_tokens` 任务。

## 3. 请求携带

```javascript
fetch('/admin/api/rbac/userinfo/', {
  headers: {Authorization: 'Bearer ' + token}
});
```

同时支持 `X-Token` 请求头。显式 Token 优先于 Session，避免同一请求携带两种身份时主体混淆。普通 API 不再从 POST body 读取 Token。

`?token=` 查询参数默认关闭。SSE 使用短时 `stream_ticket`：先调用 `/admin/api/rbac/system/info/stream-ticket/` 获取 60 秒票据，再用 `?stream_ticket=...` 建立 EventSource，避免把 JWT 写入 URL、浏览器历史或访问日志。

后台自带前端的恢复策略：

- 本地**没有** Token 但 Django Session 有效：写请求收到 401 后自动调用 `POST /admin/api/rbac/token/issue/` 换取新 Token 并重试一次，用于旧版本升级后的兼容。
- 本地**已有** Token 但被拒绝：视为 Token 过期，先调用 `POST /admin/api/rbac/logout/` 清除 Session，再跳转登录页。
- 两个恢复接口都受同源 Origin/Referer 校验，不属于公开接口。

## 4. 前端权限数据流

1. 用 Token 调 `/admin/api/rbac/userinfo/` 获取 `permissions` 与后台 `menus`。
2. 用 Token 调 `/admin/api/rbac/menus/frontend/` 获取前台菜单树。
3. 前端路由守卫按 `path`/`component` 映射到本地路由；按钮用权限码控制 `v-if` / `disabled`。
4. 所有业务 API 必须在服务端挂 `api_permission_required('模块:动作')`，前端隐藏不可替代后端校验。

## 5. DSD 激活角色

Token 场景下没有 Cookie，激活角色直接签入 JWT 的 `active_roles` 声明。切换后必须替换本地 Token，否则仍使用旧角色集合。

单实例默认使用 Django 本地内存缓存即可；多实例部署请配置 Redis，使 Token 撤销状态在所有实例间共享。

```python
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': 'redis://127.0.0.1:6379/1',
    }
}
```

## 6. 跨域配置

```python
CORS_ALLOWED_ORIGINS = ['http://localhost:5173']
CORS_ALLOW_HEADERS += ['authorization', 'x-token']
```

Token 模式不需要 `CORS_ALLOW_CREDENTIALS=True`；若同时保留 Session，才需要开启并配置 SameSite。

会话写请求必须携带 `Origin` 或 `Referer`。相关配置：

```python
TOKEN_EXPIRE_SECONDS = 86400
LAYUI_JWT_ISSUER = 'django-layuix'
LAYUIX_ALLOW_LEGACY_TOKEN = False  # 示例/模板默认关闭；不设置时库级兼容默认仍为 True
LAYUIX_TOKEN_CACHE_PREFIX = 'layuix:auth:'
LAYUIX_API_PREFIXES = ['/admin/api/']
LAYUIX_PUBLIC_API_PATHS = ['/admin/api/rbac/login/', '/admin/api/rbac/register/']
LAYUIX_API_ALLOWED_ORIGINS = ['admin.example.com']
```

`LAYUIX_DISABLE_API_ORIGIN_GUARD=True` 仅用于临时排障，生产不建议开启。

## 7. 安全边界

- 仅 HTTPS 传输 Token。
- 不把 Token 写入日志、URL 或 localStorage 之外的持久化位置（视安全要求可选内存存储）。
- 权限判定始终以服务端为准，前端权限码只用于体验优化。
