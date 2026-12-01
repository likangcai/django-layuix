# OAuth2 服务端接入指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.22.0+

## 结论（TL;DR）

【事实】本项目提供完整 OAuth2 服务端能力：授权码（含 PKCE）、隐式授权、客户端凭证、密码凭证、刷新令牌、令牌自省、令牌撤销与 RFC 8628 设备码流程。
【事实】所有 OAuth2 专用端点均返回 RFC 标准顶层字段与标准 `error` / `error_description`，不再套项目内部 `{code, msg, data}`。
【判断】OAuth2 access token 与项目自带 `AuthToken` 是两套凭证，`token_use` 严格隔离；默认不能用 OAuth2 token 调用既有 RBAC API。
【本期不做】OpenID Connect `id_token`、OIDC discovery（`/.well-known/openid-configuration`）、JWKS 文档（`/.well-known/jwks.json`）与任何非对称签名文档能力、动态客户端注册、租户级 OAuth2 客户端隔离。
【边界】不存在 `/oauth/token`、OIDC discovery 或 JWKS 路径；不要向这些路径发起请求。

---

## 0. 端点一览

| 方法 | 完整路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/oauth2/authorize/` | 授权端点；需已登录，校验 `response_type`、`state`、`redirect_uri`、`scope`、`grant_types` 与 PKCE；302 重定向到回调地址 |
| POST | `/admin/api/rbac/oauth2/authorize/` | 授权端点 JSON 兼容模式；返回标准顶层字段，不重定向 |
| POST | `/admin/api/rbac/oauth2/token/` | 令牌端点；支持全部允许的 `grant_type` |
| GET/POST | `/admin/api/rbac/oauth2/userinfo/` | 用 OAuth2 Bearer token 读取当前授权用户信息 |
| POST | `/admin/api/rbac/oauth2/introspect/` | RFC 7662 令牌自省 |
| POST | `/admin/api/rbac/oauth2/revoke/` | RFC 7009 令牌撤销；成功返回 200 空响应体 |
| POST | `/admin/api/rbac/oauth2/device_authorize/` | RFC 8628 设备授权请求 |
| POST | `/admin/api/rbac/oauth2/device/confirm/` | RFC 8628 用户确认/拒绝设备授权；需登录 |

【事实】OAuth2 协议端点自带客户端认证，已在 `rbac/urls.py` 中登记为公开写接口以避开后台 `AuthToken` 写保护；这并不代表端点免认证，所有 token/introspect/revoke/device_authorize 请求仍需按 OAuth2 规则认证客户端。
【判断】`authorize` 使用前必须先完成 RBAC 登录；OAuth2 不重复实现资源所有者账号密码校验。`password` grant 属于可选后端能力，使用 Django `authenticate()` 校验。

## 1. 通用约定

### 1.1 客户端认证

`client_id` / `client_secret` 支持两种传法：

- 请求体：`application/x-www-form-urlencoded` 或 `application/json`。
- HTTP Basic：`Authorization: Basic base64(client_id:client_secret)`，凭据需按 RFC 6749 做 URL 编码。

公开客户端可不配置 `client_secret_hash`；服务端只校验 `client_id` 与 `client.status`，并要求使用 PKCE。认证失败返回标准 `invalid_client`，HTTP 401，并带 `WWW-Authenticate: Basic realm="oauth2"`。

### 1.2 客户端配置字段

`OAuth2Client` 关键字段：

- `status`：停用客户端一律拒绝。
- `grant_types`：允许 `authorization_code`、`implicit`、`client_credentials`、`password`、`refresh_token`、`urn:ietf:params:oauth:grant-type:device_code`，越界返回 `unauthorized_client` 或 `unsupported_response_type`。
- `scopes`：请求 `scope` 必须是其子集，否则返回 `invalid_scope`。
- `redirect_uris`：精确白名单，未注册或空值均拒绝。

### 1.3 响应格式

- `token` / `authorize` / `userinfo` / `introspect` / 错误响应均为 OAuth2 标准顶层字段。
- `token` 成功响应包含 `access_token`、`token_type`、`expires_in`、`scope`，非隐式授权还包含 `refresh_token`、`refresh_expires_in`。
- `token` 响应带 `Cache-Control: no-store` 与 `Pragma: no-cache`。
- `introspect` 有效令牌返回 `active: true` 及 `scope`、`client_id`、`token_type`、`exp`、`iat`、`nbf`、`sub`、`jti`、`grant_type`、`tenant_id` 等；无效/已撤销令牌只返回 `{"active": false}`。
- `revoke` 成功返回 HTTP 200 与空响应体。
- `authorize` GET 授权码模式返回 `redirect_uri?code=...&state=...`；隐式模式返回 `redirect_uri#access_token=...&token_type=Bearer&expires_in=...&state=...`。

## 2. 授权码 + PKCE S256

### 2.1 前端生成挑战并跳转

```js
function b64url(bytes) {
  return btoa(String.fromCharCode.apply(null, bytes))
    .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function randomVerifier() {
  return b64url(crypto.getRandomValues(new Uint8Array(32)));
}

async function pkceChallenge(verifier) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  return b64url(new Uint8Array(digest));
}

async function startAuthorize() {
  const verifier = randomVerifier();
  const challenge = await pkceChallenge(verifier);
  const state = b64url(crypto.getRandomValues(new Uint8Array(16)));
  sessionStorage.setItem('oauth_verifier', verifier);
  sessionStorage.setItem('oauth_state', state);

  const url = new URL('/admin/api/rbac/oauth2/authorize/', location.origin);
  url.search = new URLSearchParams({
    response_type: 'code',
    client_id: 'demo-spa',
    redirect_uri: location.origin + '/oauth/callback',
    scope: 'read',
    state: state,
    code_challenge: challenge,
    code_challenge_method: 'S256'
  }).toString();
  location.assign(url.toString());
}
```

### 2.2 回调校验 state

```js
function readCallback() {
  const params = new URLSearchParams(location.search);
  if (params.get('error')) {
    throw new Error(params.get('error_description') || params.get('error'));
  }
  if (params.get('state') !== sessionStorage.getItem('oauth_state')) {
    throw new Error('state 不匹配，拒绝处理回调');
  }
  return params.get('code');
}
```

【安全】客户端必须比对 `state` 后才能使用 `code`；授权码一次性且短期有效，`redirect_uri` 必须与注册值精确匹配。PKCE 支持 `plain` 与 `S256`，空方法按 RFC 默认 `plain`，其他方法返回 `invalid_request`。

### 2.3 后端换取 token

```bash
curl -X POST 'http://127.0.0.1:8000/admin/api/rbac/oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=authorization_code' \
  --data-urlencode 'code=<AUTHORIZATION_CODE>' \
  --data-urlencode 'redirect_uri=http://127.0.0.1:8000/oauth/callback' \
  --data-urlencode 'client_id=demo-spa' \
  --data-urlencode 'code_verifier=<VERIFIER_FROM_SESSION_STORAGE>'
```

成功响应示例：

```json
{
  "access_token": "<OAUTH_ACCESS_TOKEN>",
  "refresh_token": "<OAUTH_REFRESH_TOKEN>",
  "token_type": "Bearer",
  "expires_in": 3600,
  "refresh_expires_in": 2592000,
  "scope": "read"
}
```

【判断】机密客户端应在服务端保存 `client_secret`；SPA 等公开客户端只使用 PKCE，不分发 `client_secret`。

### 2.4 读取用户信息

```bash
curl -H 'Authorization: Bearer <OAUTH_ACCESS_TOKEN>' \
  'http://127.0.0.1:8000/admin/api/rbac/oauth2/userinfo/'
```

示例响应：

```json
{"sub": "7", "client_id": "demo-spa", "scope": "read", "user_id": 7, "username": "demo"}
```

`userinfo` 只回答“这个 token 代表谁”。权限判定仍由业务侧调用 `django_layuix.rbac.permissions.has_permission()`，不要把 `scope` 当作权限码。

## 3. 隐式授权

客户端需具备 `implicit` grant_type。GET `authorize` 传 `response_type=token`，成功回调使用 URL fragment：

```text
https://client.example/callback#access_token=...&token_type=Bearer&expires_in=3600&scope=read&state=...
```

【安全】隐式授权不下发 `refresh_token`；现代浏览器客户端优先使用授权码 + PKCE。

## 4. 其他 grant_type

### 4.1 client_credentials

```bash
curl -u 'server-app:secret' -X POST '.../oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=client_credentials' \
  --data-urlencode 'scope=read'
```

### 4.2 password

```bash
curl -u 'legacy-app:secret' -X POST '.../oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=password' \
  --data-urlencode 'username=demo' \
  --data-urlencode 'password=<PASSWORD>' \
  --data-urlencode 'scope=read'
```

【安全】密码凭证仅供受信任的第一方客户端迁移使用，新客户端请使用授权码 + PKCE。

### 4.3 refresh_token

```bash
curl -u 'demo-spa:secret' -X POST '.../oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=refresh_token' \
  --data-urlencode 'refresh_token=<REFRESH_TOKEN>'
```

【事实】refresh token 必须验签并校验客户端、状态与有效期；成功后轮换新旧令牌。可通过 `scope` 缩小权限，但不得超出原授权范围。

## 5. 令牌自省与撤销

### 5.1 introspect

```bash
curl -u 'demo-spa:secret' -X POST '.../oauth2/introspect/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'token=<ACCESS_OR_REFRESH_TOKEN>' \
  --data-urlencode 'token_type_hint=access_token'
```

【事实】`token_type_hint` 可为 `access_token`、`refresh_token` 或省略；省略时依次尝试。只能自省属于当前认证客户端的令牌。

### 5.2 revoke

```bash
curl -u 'demo-spa:secret' -X POST '.../oauth2/revoke/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'token=<REFRESH_TOKEN>' \
  --data-urlencode 'token_type_hint=refresh_token'
```

【事实】撤销 refresh token 会级联撤销同族 access token 与 refresh token；成功返回 200 空响应体。客户端应立即清除本地缓存并跳转登录页。

## 6. 设备码授权（RFC 8628）

### 6.1 设备请求

客户端需具备 `urn:ietf:params:oauth:grant-type:device_code` grant_type。

```bash
curl -u 'device-app:secret' -X POST '.../oauth2/device_authorize/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'scope=read' \
  --data-urlencode 'interval=5'
```

成功响应：

```json
{
  "device_code": "<DEVICE_CODE>",
  "user_code": "ABCD-EFGH",
  "verification_uri": "https://example.com/admin/api/rbac/oauth2/device/confirm/",
  "verification_uri_complete": "https://example.com/admin/api/rbac/oauth2/device/confirm/?user_code=ABCD-EFGH",
  "expires_in": 600,
  "interval": 5
}
```

### 6.2 用户确认

用户在浏览器登录后台后向 `/oauth2/device/confirm/` POST `user_code` 与 `action`（`approve` / `deny`）。确认成功后设备端再次轮询 token。

### 6.3 设备端轮询

```bash
curl -u 'device-app:secret' -X POST '.../oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=urn:ietf:params:oauth:grant-type:device_code' \
  --data-urlencode 'device_code=<DEVICE_CODE>'
```

标准中间态错误：`authorization_pending`、`slow_down`、`expired_token`、`access_denied`。收到 `slow_down` 后必须增大轮询间隔。

## 7. 与现有认证体系的关系

- 【事实】通用认证桥接 (`django_layuix.integrations.auth`) 的协议是 `func(request) -> user|None`，注册方式见 `INTEGRATION_GUIDE.md` 第 2 节。
- 【判断】只有显式注册 OAuth2 token 认证器后，OAuth2 token 才能访问 `/admin/api/rbac/userinfo/` 等既有 API；否则这些接口仍只接受 Session 与项目自带 Bearer Token。
- 【判断】不要在项目自带 Token 的 `Authorization: Bearer` 与 OAuth2 token 之间自动猜测类型；两类 token 的 `token_use` 分别为 `access`/`refresh` 与 `oauth2_access`/`oauth2_refresh`，误配会返回 401。
- 【安全】OAuth2 token 不要写入 localStorage；SPA 优先保存在内存，并在 `revoke` 或页面卸载时清理。

## 8. 错误约定

| 场景 | 标准 error |
|---|---|
| 客户端认证失败 | `invalid_client`（401，带 `WWW-Authenticate`） |
| `redirect_uri` 未注册 / PKCE 方法非法 | `invalid_request` |
| `response_type` 非法或客户端无对应 grant | `unsupported_response_type` |
| `scope` 超出客户端范围 | `invalid_scope` |
| 客户端不允许该 grant | `unauthorized_client` |
| 授权码重放、过期、PKCE 失败、refresh 验签失败 | `invalid_grant` |
| 未知 grant_type | `unsupported_grant_type` |
| `userinfo` 缺少/无效 Bearer token | `invalid_token`（401，带 `WWW-Authenticate`） |
| 设备未确认 / 轮询过快 / 过期 / 拒绝 | `authorization_pending` / `slow_down` / `expired_token` / `access_denied` |

【事实】标准错误响应形如 `{"error": "invalid_grant", "error_description": "..."}`；不含 `code`、`msg`、`data`。

## 9. 明确不做的边界

- 不做 OIDC discovery：不提供 `/.well-known/openid-configuration` 或任何 discovery 文档。
- 不做 JWKS：不提供 `/.well-known/jwks.json`、不发布公钥集合。
- 不签发 `id_token`，不支持 `openid` 作为 OIDC 身份声明。
- 不提供任何非对称签名文档能力；当前 JWT 仅使用 HS256 对称签名，且签名密钥与 `AuthToken` 体系隔离。
- 不做动态客户端注册；客户端由管理端写入 `OAuth2Client`。
- 不做租户级 OAuth2 客户端隔离；多租户仅作为可选 `tenant_id` 声明写入令牌。

## 10. 验收清单

- [ ] 端点路径均以 `/admin/api/rbac/oauth2/` 开头，包含 authorize/token/userinfo/introspect/revoke/device_authorize/device/confirm。
- [ ] 未登录访问 `authorize` 与 `device/confirm` 不会绕过 RBAC 登录流程。
- [ ] GET `authorize` 授权码模式 302 回传 `code` 与 `state`，隐式模式使用 fragment 回传 `access_token`。
- [ ] 授权码 + PKCE S256、plain PKCE 全流程可用；授权码一次性，PKCE 失败无法换 token。
- [ ] `client_credentials`、`password`、`refresh_token`、`device_code` 均能换 token，且校验客户端 `grant_types`。
- [ ] refresh token 验签通过才允许轮换；篡改签名返回 `invalid_grant`。
- [ ] `introspect` 对有效/撤销令牌分别返回标准字段与 `{"active": false}`。
- [ ] `revoke` 客户端认证成功后返回 200 空响应体；撤销 refresh 后同族 access 立即失效。
- [ ] 设备码从 `authorization_pending` 经确认后成功换 token，并支持 `slow_down` / `expired_token` / `access_denied`。
- [ ] 所有 OAuth2 专用端点使用标准顶层字段与标准错误；`token` 带防缓存头，`invalid_client` 带 `WWW-Authenticate`。
- [ ] OAuth2 token 不能调用项目自带 RBAC API，反向亦不成立。
- [ ] 不存在 OIDC discovery、JWKS、`id_token` 或非对称签名文档能力。
