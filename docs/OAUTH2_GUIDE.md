# OAuth2 服务端接入指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.22.0+（原待确认能力落地）

## 结论（TL;DR）

【事实】1.20.0 的 Token 指南把 OAuth2 / OpenID Connect 服务端列为“明确不做”；1.22.0+ 原待确认能力落地，先提供 OAuth2 授权码模式的四个端点。
【事实】新增端点为 `/admin/api/rbac/oauth2/authorize/`、`/token/`、`/userinfo/`、`/revoke/`，均注册在既有 `/admin/api/rbac/` 前缀下。
【判断】OAuth2 access token 与项目自带 `AuthToken` 是两套凭证，不要混用；默认不能用 OAuth2 token 调用既有 RBAC API，除非通过通用认证桥接显式注册。
【本期不做】OpenID Connect `id_token`、OIDC discovery、JWKS 文档与签名能力、动态客户端注册、隐式授权（implicit）、设备码授权、租户级 OAuth2 客户端隔离。
【边界】本指南只声明上述四个端点；`/oauth/token`、`/.well-known/openid-configuration`、`/.well-known/jwks.json` 等路径未在 1.22.0+ 契约中，不要调用。

---

## 0. 端点一览（1.22.0+ 新增）

| 方法 | 完整路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/oauth2/authorize/` | 授权端点；需已登录，校验 `state` 与 PKCE 挑战 |
| POST | `/admin/api/rbac/oauth2/token/` | 用授权码换取 access token，仅支持 `authorization_code` |
| GET | `/admin/api/rbac/oauth2/userinfo/` | 用 OAuth2 Bearer token 读取当前授权用户信息 |
| POST | `/admin/api/rbac/oauth2/revoke/` | 撤销 access token（RFC 7009 风格） |

【事实】`token` 与 `userinfo` 返回 OAuth2 标准顶层字段（`access_token`、`token_type`、`expires_in`、`sub` 等），不套项目内部 `{code, msg, data}`；解析时不要复用 RBAC API 的响应包装函数。
【判断】`authorize` 使用前必须先完成 RBAC 登录（`/admin/api/rbac/login/` 或既有会话）；OAuth2 不重复实现账号密码校验。

## 1. 最小可运行流程（授权码 + PKCE S256）

### 1.1 前端生成挑战并跳转

```js
// src/oauth/authorize.js（浏览器需 HTTPS 或 localhost 才能使用 Web Crypto）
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
    scope: 'openid profile',
    state: state,
    code_challenge: challenge,
    code_challenge_method: 'S256'
  }).toString();
  location.assign(url.toString());
}
```

### 1.2 回调校验 state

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

【安全】`state` 必须比对后才能使用 `code`；授权码一次性且短期有效，`redirect_uri` 必须与客户端注册值精确匹配。

### 1.3 后端换取 token（公开客户端示例）

```bash
curl -X POST 'http://127.0.0.1:8000/admin/api/rbac/oauth2/token/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'grant_type=authorization_code' \
  --data-urlencode 'code=<AUTHORIZATION_CODE>' \
  --data-urlencode 'redirect_uri=http://127.0.0.1:8000/oauth/callback' \
  --data-urlencode 'client_id=demo-spa' \
  --data-urlencode 'code_verifier=<VERIFIER_FROM_SESSION_STORAGE>'
```

成功响应示例（字段以 1.22.0+ 实际返回为准，示例只依赖 `access_token`）：

```json
{
  "access_token": "<OAUTH_ACCESS_TOKEN>",
  "token_type": "Bearer",
  "expires_in": 3600,
  "scope": "openid profile"
}
```

【判断】机密客户端应在服务端保存 `client_secret` 并在本步骤附上；SPA 等公开客户端只使用 PKCE，不分发 `client_secret`。

### 1.4 读取用户信息

```bash
curl -H 'Authorization: Bearer <OAUTH_ACCESS_TOKEN>' \
  'http://127.0.0.1:8000/admin/api/rbac/oauth2/userinfo/'
```

示例响应（至少包含 `sub`；其它声明按实际版本返回读取）：

```json
{"sub": "7", "username": "demo"}
```

`userinfo` 只回答“这个 token 代表谁”。权限判定仍由业务侧调用 `django_layuix.rbac.permissions.has_permission()`，不要把 `scope` 当作权限码。

### 1.5 撤销 token

```bash
curl -X POST 'http://127.0.0.1:8000/admin/api/rbac/oauth2/revoke/' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'token=<OAUTH_ACCESS_TOKEN>' \
  --data-urlencode 'token_type_hint=access_token'
```

撤销成功按 OAuth2 惯例返回 200 空响应体；客户端应立即清除本地缓存并跳转登录页。

## 2. 与现有认证体系的关系

- 【事实】通用认证桥接 (`django_layuix.integrations.auth`) 的协议是 `func(request) -> user|None`，注册方式见 `INTEGRATION_GUIDE.md` 第 2 节。
- 【判断】只有显式注册 OAuth2 token 认证器后，OAuth2 token 才能访问 `/admin/api/rbac/userinfo/` 等既有 API；否则这些接口仍只接受 Session 与项目自带 Bearer Token。
- 【判断】不要在项目自带 Token 的 `Authorization: Bearer` 与 OAuth2 token 之间自动猜测类型；两类 token 的校验入口不同，误配会返回 401。
- 【安全】OAuth2 token 不要写入 localStorage；SPA 优先保存在内存，并在 `revoke` 或页面卸载时清理。

## 3. 错误约定

| 场景 | 表现 |
|---|---|
| `state` 不匹配 | 客户端拒绝处理回调，不调用 token 端点 |
| `code_challenge_method` 非 S256 | 授权端点返回 OAuth2 `invalid_request` |
| `redirect_uri` 不匹配 | 授权端点返回 OAuth2 `invalid_request` |
| 授权码重放或过期 | token 端点返回 OAuth2 `invalid_grant` |
| `userinfo` 缺少/无效 Bearer token | 返回 OAuth2 标准 401 错误 |

## 4. 验收清单

- [ ] 四个端点路径均以 `/admin/api/rbac/oauth2/` 开头，无额外未声明路径。
- [ ] 未登录访问 `authorize` 不会绕过 RBAC 登录流程。
- [ ] `state` 与 PKCE 校验失败时，token 端点无法用授权码换取 token。
- [ ] `userinfo` 只返回当前授权用户；用项目自带 Token 调用不会误识别为 OAuth2 会话。
- [ ] `revoke` 后立即再次调用 `userinfo` 失败。
