# OAuth2 服务端接入指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.22.0+

## 结论（TL;DR）

【事实】本项目提供完整 OAuth2 服务端能力：授权码（含 PKCE）、隐式授权、客户端凭证、密码凭证、刷新令牌、令牌自省、令牌撤销与 RFC 8628 设备码流程。
【事实】公开客户端以显式 `is_public=true` 标识（旧数据中空 `client_secret_hash` 由 0016 迁移回填，代码保留空 hash 兼容 fallback），其授权码流程强制 PKCE：缺少 `code_challenge` 返回 `invalid_request`，兑换时无 challenge 返回 `invalid_grant`；机密客户端维持原状。
【事实】所有 OAuth2 专用端点均返回 RFC 标准顶层字段与标准 `error` / `error_description`，不再套项目内部 `{code, msg, data}`。
【判断】OAuth2 access token 与项目自带 `AuthToken` 是两套凭证，`token_use` 严格隔离；默认不能用 OAuth2 token 调用既有 RBAC API。
【事实】OpenID Connect 已实现：discovery、JWKS、RS256 `id_token` 与 RSA 密钥轮换；`access_token` / `refresh_token` 继续保持 HS256 与 `token_use` 隔离。
【事实】授权码与设备码在授权/确认时记录租户；授权码兑换、设备轮询与 refresh 均沿用原租户声明，不随当前会话租户漂移。用户被禁用后 refresh 被拒绝；多租户开启且无租户上下文时，授权码请求被拒绝。
【本期不做】动态客户端注册、租户级 OAuth2 客户端隔离。
【边界】不存在 `/oauth/token` 路径；OIDC discovery 与 JWKS 位于 `/admin/api/rbac/oidc/` 前缀下。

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
| GET | `/admin/api/rbac/oidc/.well-known/openid-configuration` | OIDC discovery（公开） |
| GET | `/admin/api/rbac/oidc/jwks.json` | OIDC JWKS（公开，仅公钥字段） |
| GET | `/admin/api/rbac/oidc/settings/` | OIDC 配置与密钥摘要（需 `oidc:manage`） |
| POST | `/admin/api/rbac/oidc/keys/rotate/` | 轮换 RS256 签名密钥（需 `oidc:manage`） |

【事实】OAuth2 协议端点自带客户端认证，已在 `rbac/urls.py` 中登记为公开写接口以避开后台 `AuthToken` 写保护；这并不代表端点免认证，所有 token/introspect/revoke/device_authorize 请求仍需按 OAuth2 规则认证客户端。
【判断】`authorize` 使用前必须先完成 RBAC 登录；OAuth2 不重复实现资源所有者账号密码校验。`password` grant 属于可选后端能力，使用 Django `authenticate()` 校验。

## 1. 通用约定

### 1.1 客户端认证

`client_id` / `client_secret` 支持两种传法：

- 请求体：`application/x-www-form-urlencoded` 或 `application/json`。
- HTTP Basic：`Authorization: Basic base64(client_id:client_secret)`，凭据需按 RFC 6749 做 URL 编码。

公开客户端以显式 `is_public=true` 标识（`is_public_oauth2_client()` 判定；旧数据由 0016 迁移按空 `client_secret_hash` 回填，代码保留空 hash 兼容 fallback）；服务端只校验 `client_id` 与 `client.status`。公开客户端的授权码流程**必须**携带 `code_challenge`：缺少时授权端点返回 `invalid_request`，兑换授权码时若该授权码没有关联 challenge 则返回 `invalid_grant`；机密客户端维持原状，仍以 `client_secret` 认证。认证失败返回标准 `invalid_client`，HTTP 401，并带 `WWW-Authenticate: Basic realm="oauth2"`。

### 1.2 客户端配置字段

`OAuth2Client` 关键字段：

- `status`：停用客户端一律拒绝。
- `is_public`：显式公开标记（布尔，3.1.37+）。`true` 为公开客户端（如 SPA），无需 `client_secret`，授权码流程强制 PKCE；`false` 为机密客户端，必须配置并安全保存 `client_secret`。
- `client_secret_hash`：仅机密客户端保存 `client_secret` 的 SHA-256 哈希，公开客户端为空；旧数据中空 hash 由迁移回填为 `is_public=true`，代码保留空 hash 兼容 fallback。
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

【安全】客户端必须比对 `state` 后才能使用 `code`；授权码一次性且短期有效，`redirect_uri` 必须与注册值精确匹配。PKCE 支持 `plain` 与 `S256`，空方法按 RFC 默认 `plain`，其他方法返回 `invalid_request`。公开客户端（`is_public=true`，旧空 hash 兼容 fallback）的授权码请求必须带 `code_challenge`，缺少即返回 `invalid_request`；机密客户端维持原状。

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

【判断】机密客户端应在服务端保存 `client_secret`；SPA 等公开客户端设 `is_public=true`，只使用 PKCE，不分发也不配置 `client_secret`，且授权码流程必须携带 `code_challenge`，兑换时 challenge 缺失或校验失败返回 `invalid_grant`。

【事实】多租户开启时，授权码在 authorize 时记录当前用户已校验的租户 `tenant_id`；无租户上下文时 authorize 返回 `invalid_request`（`error_description: No tenant context`），不签发授权码。兑换时使用该授权码记录的租户，若该租户已不可访问则返回 `invalid_grant`；单租户下授权码租户为空。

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

【事实】refresh 沿用原令牌中的 `tenant_id`，不重新读取当前会话租户；原租户不可访问时返回 `invalid_grant`。用户被禁用后 refresh 同样被拒绝，返回 `invalid_grant`（`error_description: Resource owner disabled`）。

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

【事实】设备码在用户确认时记录当前租户；多租户开启且确认用户无可访问租户时，设备确认返回 `invalid_request`。设备端轮询与后续 refresh 沿用该租户声明，不读取设备端自身的租户上下文。

### 6.3 设备端轮询

```bash
curl -u 'device-app:secret' -X POST '.../oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=urn:ietf:params:oauth:grant-type:device_code' \
  --data-urlencode 'device_code=<DEVICE_CODE>'
```

标准中间态错误：`authorization_pending`、`slow_down`、`expired_token`、`access_denied`。收到 `slow_down` 后必须增大轮询间隔。

### 6.4 OIDC discovery、JWKS 与 id_token

【事实】`issuer` 默认按当前请求生成绝对 URL（路径为 `/admin/api/rbac/oidc`），可由 `settings.LAYUI_OIDC_ISSUER` 覆盖为绝对 URL；discovery 文档的 `issuer` 与 `id_token` 的 `iss` 使用同一解析结果，始终完全一致。无 request 的命令行/后台任务先使用 `LAYUI_PUBLIC_BASE_URL`，再回退 `LAYUIX_OIDC_FALLBACK_BASE_URL`（默认 `http://localhost:8000`）；生产环境应设置前者，避免把 localhost 写入 id_token。
【事实】discovery 文档包含 `authorization_endpoint`、`token_endpoint`、`userinfo_endpoint`、`jwks_uri`、`revocation_endpoint`、`introspection_endpoint`、`device_authorization_endpoint`、`response_types_supported`、`grant_types_supported`、`subject_types_supported`、`id_token_signing_alg_values_supported`（仅 `RS256`）、`scopes_supported`（含 `openid` / `profile` / `email`）、`token_endpoint_auth_methods_supported`、`claims_supported` 与 `code_challenge_methods_supported`。
【事实】仅当请求 `scope` 含 `openid` 时才签发 `id_token`；`access_token` / `refresh_token` 仍为 HS256，且 `token_use` 分别为 `oauth2_access` / `oauth2_refresh`，不会与 `id_token` 混用。

`id_token` 为 RS256 签名 JWT，头部包含 `alg=RS256`、`typ=JWT`、`kid`。claims 至少包含：

| claim | 说明 |
|---|---|
| `iss` | 与 discovery `issuer` 完全相同 |
| `sub` | 用户主键字符串；无用户时为 `client_id` |
| `aud` | `client_id` |
| `exp` / `iat` | 过期与签发时间；有效期由 `LAYUI_OIDC_ID_TOKEN_EXPIRE_SECONDS` 控制，默认 3600 秒 |
| `auth_time` | 授权认证时间 |
| `nonce` | authorize 请求携带时原样写入；授权码流程随授权码持久化 |
| `at_hash` | `access_token` 的 OIDC 截断 SHA-256 摘要（RS256 取左半部分） |
| `c_hash` | 授权码流程中的授权码截断哈希 |
| `preferred_username` / `name` / `email` | 请求 `profile` / `email` scope 时按可用信息写入 |

调用方式：

- 授权码流程：`GET /oauth2/authorize/?response_type=code&scope=openid...&nonce=...`，随后 `POST /oauth2/token/`；响应在标准 OAuth2 字段外追加 `id_token`。
- 隐式流程：`response_type=token id_token` 或 `response_type=id_token` 且 `scope` 含 `openid`；`id_token` 通过 URL fragment 返回，不返回 `refresh_token`。

【安全】RSA 私钥 PEM 只写入 `settings.LAYUI_OIDC_KEY_DIR` 指定目录（默认 `MEDIA_ROOT/oidc_keys`），文件权限尽量设置为 `0o600`；数据库只保存相对路径与公钥 PEM。`/oidc/jwks.json` 只返回 `kty` / `use` / `alg` / `kid` / `n` / `e`，`settings` / `rotate` 管理接口也不返回私钥内容或私钥路径。

【事实】首次需要签名时自动创建 active key。`POST /oidc/keys/rotate/` 生成新的 RSA 2048 密钥并立即置为当前 active key；旧 key 变为 `retired`，但公钥仍保留在 JWKS 中，因此轮换前签发的 `id_token` 仍可通过对应 `kid` 验签。

## 7. 与现有认证体系的关系

- 【事实】通用认证桥接 (`django_layuix.integrations.auth`) 的协议是 `func(request) -> user|None`，注册方式见 `INTEGRATION_GUIDE.md` 第 2 节。
- 【判断】只有显式注册 OAuth2 token 认证器后，OAuth2 token 才能访问 `/admin/api/rbac/userinfo/` 等既有 API；否则这些接口仍只接受 Session 与项目自带 Bearer Token。
- 【判断】不要在项目自带 Token 的 `Authorization: Bearer` 与 OAuth2 token 之间自动猜测类型；两类 token 的 `token_use` 分别为 `access`/`refresh` 与 `oauth2_access`/`oauth2_refresh`，误配会返回 401。
- 【安全】OAuth2 token 不要写入 localStorage；SPA 优先保存在内存，并在 `revoke` 或页面卸载时清理。

## 8. 错误约定

| 场景 | 标准 error |
|---|---|
| 客户端认证失败 | `invalid_client`（401，带 `WWW-Authenticate`） |
| `redirect_uri` 未注册 / PKCE 方法非法 / 公开客户端授权码流程缺少 `code_challenge` | `invalid_request` |
| `response_type` 非法或客户端无对应 grant | `unsupported_response_type` |
| `scope` 超出客户端范围 | `invalid_scope` |
| 客户端不允许该 grant | `unauthorized_client` |
| 授权码重放、过期、PKCE 失败（含公开客户端兑换时无 challenge）、refresh 验签失败、原租户不可访问 | `invalid_grant` |
| 多租户开启且授权码请求无租户上下文 / 设备确认无可访问租户 | `invalid_request` |
| 用户被禁用后的 refresh | `invalid_grant` |
| 未知 grant_type | `unsupported_grant_type` |
| `userinfo` 缺少/无效 Bearer token | `invalid_token`（401，带 `WWW-Authenticate`） |
| 设备未确认 / 轮询过快 / 过期 / 拒绝 | `authorization_pending` / `slow_down` / `expired_token` / `access_denied` |

【事实】标准错误响应形如 `{"error": "invalid_grant", "error_description": "..."}`；不含 `code`、`msg`、`data`。

## 9. 明确不做的边界

- 不做动态客户端注册；客户端由管理端写入 `OAuth2Client`。
- 不做租户级 OAuth2 客户端隔离；多租户仅作为可选 `tenant_id` 声明写入令牌，且该声明在授权时固定、后续沿用。
- 不做 OIDC 动态密钥发布/删除；轮换只新增密钥并保留旧公钥用于验签。

## 10. 验收清单

- [ ] 端点路径均以 `/admin/api/rbac/oauth2/` 开头，包含 authorize/token/userinfo/introspect/revoke/device_authorize/device/confirm。
- [ ] 未登录访问 `authorize` 与 `device/confirm` 不会绕过 RBAC 登录流程。
- [ ] GET `authorize` 授权码模式 302 回传 `code` 与 `state`，隐式模式使用 fragment 回传 `access_token`。
- [ ] 授权码 + PKCE S256、plain PKCE 全流程可用；授权码一次性，PKCE 失败无法换 token；公开客户端缺少 `code_challenge` 时 authorize 返回 `invalid_request`、兑换时无 challenge 返回 `invalid_grant`，机密客户端维持原状。
- [ ] `client_credentials`、`password`、`refresh_token`、`device_code` 均能换 token，且校验客户端 `grant_types`。
- [ ] refresh token 验签通过才允许轮换；篡改签名返回 `invalid_grant`。
- [ ] 多租户开启且无租户上下文时，授权码 authorize 请求返回 `invalid_request`，不签发授权码。
- [ ] 授权码与设备码在授权/确认时记录租户，兑换、轮询与 refresh 沿用原租户声明；原租户不可访问时返回 `invalid_grant`。
- [ ] 用户被禁用后 refresh 返回 `invalid_grant`。
- [ ] `introspect` 对有效/撤销令牌分别返回标准字段与 `{"active": false}`。
- [ ] `revoke` 客户端认证成功后返回 200 空响应体；撤销 refresh 后同族 access 立即失效。
- [ ] 设备码从 `authorization_pending` 经确认后成功换 token，并支持 `slow_down` / `expired_token` / `access_denied`。
- [ ] 所有 OAuth2 专用端点使用标准顶层字段与标准错误；`token` 带防缓存头，`invalid_client` 带 `WWW-Authenticate`。
- [ ] OAuth2 token 不能调用项目自带 RBAC API，反向亦不成立。
- [ ] discovery 的 `issuer` 与 `id_token` 的 `iss` 完全一致，JWKS 仅含公钥字段。
- [ ] 授权码与隐式流程在含 `openid` scope 时签发可用 JWKS 验签的 RS256 `id_token`，`nonce` / `at_hash` / `c_hash` 正确。
- [ ] 未含 `openid` scope 的 OAuth2 流程不返回 `id_token`。
- [ ] 轮换后新 `kid` 立即生效，旧公钥仍在 JWKS，旧 `id_token` 仍可验证；私钥从不通过 API/JWKS 暴露。
- [ ] `oidc:manage` 未授权用户访问 `oidc/settings/` 与 `oidc/keys/rotate/` 返回 403。

## 11. 管理 API 与界面（作者：影子（Yingzi））

管理端页面入口为「权限管理 → OAuth2 管理」，静态页面 `/static/layui/pages/oauth2-settings.html`；菜单前端路由 `/system/oauth2-settings` 由 `MENU_PATH_MAP` 与 SPA `menuPathMap` 同步映射。页面与全部管理 API 都要求 `oauth2:manage` 权限。

【事实】管理 API 均使用 `{code, msg, data}` 包装，成功 `code` 为 200；写接口仍受后台 `AuthToken` 与同源 `Origin/Referer` 防护，未加入公开路径白名单。

| 方法 | 完整路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/oauth2/admin/clients/` | 分页列出客户端；返回 `is_public`，`secret_hash` 仅为是否已配置的布尔值，禁止返回哈希原文 |
| POST | `/admin/api/rbac/oauth2/admin/clients/` | 创建客户端；`is_public=true` 为公开客户端（不传 `client_secret`，哈希置空），`false` 为机密客户端（必须提供 `client_secret`，经 `hash_client_secret` 哈希落库）；校验 `client_id` 唯一、数组字段类型与 `grant_types` 合法值 |
| POST | `/admin/api/rbac/oauth2/admin/clients/<client_id>/update/` | 更新 `redirect_uris` / `grant_types` / `scopes` / `status` / `is_public`；`is_public` 可在公开/机密间切换，切为公开时清空 `client_secret_hash`，切为机密须提供 `client_secret`；`client_secret` 留空不轮换，填写则替换哈希 |
| GET | `/admin/api/rbac/oauth2/admin/tokens/` | 分页列出令牌；返回 `client_id`、可空用户名、`scope`、过期/撤销时间与 `jti_prefix`，禁止返回完整 jti |
| POST | `/admin/api/rbac/oauth2/admin/tokens/<jti>/revoke/` | 按 `access_jti`、`refresh_jti` 或列表中唯一前缀定位并撤销，支持同族级联 |
| GET | `/admin/api/rbac/oauth2/admin/device-codes/` | 分页列出设备码；`user_code` 可展示，`device_code` 只返回 `device_code_prefix` |

【安全】`redirect_uris` / `grant_types` / `scopes` 必须是 JSON 数组；`grant_types` 只接受协议层已支持的六种值；`scopes` 元素不允许包含空白字符。`is_public` 必须为布尔值：公开客户端不能配置 `client_secret`，机密客户端必须配置 `client_secret`，否则返回 400；列表响应不返回密钥哈希原文、完整 jti 或完整 device_code。

界面包含客户端列表（表格 + 新建/编辑表单）、令牌列表（撤销按钮）与设备码列表（状态展示）。客户端表单提供「公开客户端」勾选（`is_public`）：勾选后无需也不允许填写 `client_secret`，未勾选则 `client_secret` 必填，编辑时可在公开/机密间切换（切为公开清空密钥），列表按 `is_public` 区分密钥状态。表单中的数组字段按行输入，也支持逗号分隔；创建/编辑/撤销均二次确认，请求中按钮禁用并通过 `role="status"` / `aria-live` 反馈，错误显示在 `role="alert"` 内联区域；复制 Client ID 与用户码提供 2 秒反馈。页面文案全部来自 `oauth2Settings.*` 中英文键，无动态键拼接。

- [ ] 未授予 `oauth2:manage` 的用户访问全部管理 API 返回 403。
- [ ] 以 `is_public=true` 创建公开客户端无需密钥且 `client_secret_hash` 为空；以 `is_public=false` 创建机密客户端必须提供 `client_secret`，数据库保存 SHA-256 哈希，列表不暴露哈希原文或密钥明文。
- [ ] 管理 API/页面可在公开与机密间切换 `is_public`：切为公开清空哈希，切为机密必须提供密钥；拒绝给公开客户端配置密钥。
- [ ] 更新客户端与密钥轮换生效，留空密钥时哈希保持不变。
- [ ] 撤销令牌后同族令牌 `revoked_at` 非空，列表只展示 jti 前缀。
- [ ] 设备码列表可展示 `user_code`，但只返回 `device_code` 前缀。
- [ ] 管理页面关键 DOM id 存在，中英文 i18n 键一一对应且全部被使用。
