# 配置项参考

作者：影子（Yingzi）　版本：v1.6　日期：2026-12-11

适用版本：django-layuix 3.1.176+

## 1. 配置来源与优先级

框架有三类配置来源：

| 来源 | 生效范围 | 是否需重启 | 说明 |
|---|---|---|---|
| `settings.LAYUI_CONFIG` | 展示类（系统名/Logo/快捷链接等 18 项） | 否 | 可被后台「系统配置」覆盖 |
| 后台「系统配置」（`sys_config` 表） | 同上 18 项 | 否 | 后台显式改过的值优先级最高 |
| `settings.LAYUIX_*` / `LAYUI_*` | 行为/安全/部署类 | **是** | 代码启动时读取，不进数据库 |
| 环境变量 | 密钥类 | **是** | 凭据加密密钥，不落盘 |

### 1.1 展示类配置优先级（3.1.15 改为标记字段）

1. 早期实现是"DB 无条件覆盖 settings"，导致 `init_menu` 写入的库默认值覆盖开发者在 settings.py 的显式配置。3.1.12 曾用"值比较"修正，但无法识别"后台改回默认值"和"库默认值变更"。
2. 现基于 `sys_config.is_default` 布尔标记（`True`=库默认值，`False`=后台改过）：

1. 后台**显式改过**的值（`is_default=False`）→ DB 优先
2. 仍是库默认值（`is_default=True`）且 settings 显式配置 → **settings 优先**
3. 都没有 → 库默认值

示例：`init_menu` 写入 `system_name=Django Layuix Admin`（`is_default=True`），settings 配 `MyCompany Admin` → 生效 `MyCompany Admin`；后台改成 `Admin Edited Name` 后 → 生效 `Admin Edited Name`（即使改回与库默认值相同仍以 DB 为准）；`init_menu --force` 重置后 `is_default=True`，settings 再次生效。

## 2. 系统配置表（18 项，后台可改）

默认值定义在 `django_layuix/rbac/defaults.py:get_default_configs()`，其中 `allow_registration` 为唯一的 boolean 类型项（`as_bool()` 兼容 `1/true/True/yes/on/是/启用` 等历史写法），由 `init_menu` 写入 `sys_config`，后台「系统管理 → 系统配置」可改，改后实时生效。

`rbac_scope_fields` 注册表读取或 JSON 解析失败时，`apply_scope_filter()` 返回空结果集而不是放行；插件注册表读取失败时只保留核心菜单与权限，插件能力临时不可用。两者均通过服务端日志记录原因。

## 3. settings.py 行为配置（需重启）

| 配置项 | 默认值 | 代码位置 | 文档 |
|---|---|---|---|
| `LAYUIX_ALLOW_LEGACY_TOKEN` | `True` | `django_layuix\rbac\token_auth.py` | ✅ |
| `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL` | `False` | `django_layuix\ai\views.py` | ✅ |
| `LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES` | `False` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_API_ALLOWED_ORIGINS` | `None` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_API_PREFIXES` | `['/admin/api/']` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_DISABLE_API_ORIGIN_GUARD` | `False` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_ENABLE_MULTI_TENANT` | `False` | `django_layuix\rbac\enterprise.py`；四套 settings 模板与 `example/.env.example` | ✅ |
| `LAYUIX_IFRAME_CROSS_ORIGIN` | `False` | `django_layuix\rbac\apps.py` | ✅ |
| `LAYUIX_RESPECT_EXPLICIT_LANGUAGE` | `False` | `django_layuix\rbac\apps.py` | ✅ |
| `LAYUIX_LOGIN_LOCK_SECONDS` | `300` | `django_layuix\rbac\views.py` | ✅ |
| `LAYUIX_LOGIN_MAX_ATTEMPTS` | `5` | `django_layuix\rbac\views.py` | ✅ |
| `LAYUIX_LOGIN_THROTTLE` | `True` | `django_layuix\rbac\views.py` | ✅ |
| `LAYUIX_MESSAGE_ALLOWED_HOSTS` | `None` | `django_layuix\rbac\message_push.py` | ✅ |
| `LAYUIX_OPS_AUDIT_OUTPUT_LIMIT` | `2000` | `django_layuix\ops\views.py` | ✅ |
| `LAYUIX_PUBLIC_API_PATHS` | `None` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_REQUIRE_TOKEN_FOR_WRITES` | `True` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_SCOPE_FIELDS` | `None` | `django_layuix\rbac\scopes.py` | ✅ |
| `LAYUIX_SCOPE_HIERARCHY` | `[]` | `django_layuix\rbac\scopes.py` | ✅ |
| `LAYUIX_SCOPE_TREE` | `{}` | `django_layuix\rbac\scopes.py` | ✅ |
| `LAYUIX_TOKEN_CACHE_PREFIX` | `'layuix:auth:'` | `django_layuix\rbac\token_auth.py` | ✅ |
| `LAYUIX_TRUST_X_FORWARDED_FOR` | `False` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUIX_TRUSTED_PROXY_IPS` | `()` | `django_layuix\rbac\middleware.py` | ✅ |
| `LAYUI_AI_API_KEY` | `''` | `django_layuix\ai\views.py` | ✅ |
| `LAYUI_AI_BASE_URL` | `''` | `django_layuix\ai\views.py` | ✅ |
| `LAYUI_AI_MODEL` | `'gpt-4o-mini'` | `django_layuix\ai\views.py` | ✅ |
| `LAYUI_ALLOW_QUERY_TOKEN` | `False` | `django_layuix\rbac\permissions.py` | ✅ |
| `LAYUI_ALLOW_REGISTRATION` | `False` | `django_layuix\rbac\views.py` | ✅ |
| `LAYUI_CDN` | `'/static/layui/lib/'` | `django_layuix\templatetags\layui_tags.py` | ✅ |
| `LAYUI_CONFIG` | `{}` | `django_layuix\admin.py` | ✅ |
| `LAYUI_JWT_ISSUER` | `'django-layuix'` | `django_layuix\rbac\enterprise.py` | ✅ |
| `LAYUI_OIDC_ID_TOKEN_EXPIRE_SECONDS` | `3600` | `django_layuix\rbac\enterprise.py` | ✅ |
| `LAYUI_OIDC_ISSUER` | `''` | `django_layuix\rbac\oidc.py` | ✅ |
| `LAYUI_OIDC_KEY_DIR` | `None` | `django_layuix\rbac\oidc.py` | ✅ |
| `LAYUI_PUBLIC_BASE_URL` | `''` | `django_layuix\rbac\oidc.py` | ✅ |
| `LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS` | `False` | `django_layuix\rbac\permission_registry.py` | ✅ |
| `LAYUI_RBAC_AUTHENTICATORS` | `[]` | `django_layuix\integrations\auth.py` | ✅ |
| `LAYUI_RBAC_MAX_ROLES_PER_USER` | `0` | `django_layuix\rbac\engine.py` | ✅ |
| `LAYUI_RBAC_SEED_VILLAGES` | `False` | `django_layuix\rbac\management\commands\init_menu.py` | ✅ |
| `LAYUI_VERSION` | `'2.13.9'` | `django_layuix\templatetags\layui_tags.py` | ✅ |

### 3.1 可调阈值（3.1.29 起提供，默认值与旧版本行为一致）

| 配置项 | 默认值 | 用途 | 代码位置 |
|---|---|---|---|
| `LAYUIX_DEFAULT_PAGE_SIZE` | `10` | 统一分页默认条数 | `django_layuix\rbac\pagination.py` |
| `LAYUIX_MAX_PAGE_SIZE` | `100` | 统一分页上限 | `django_layuix\rbac\pagination.py` |
| `LAYUIX_ROLE_PAGE_SIZE_DEFAULT` | `20` | 角色列表默认条数 | `django_layuix\rbac\views.py` |
| `LAYUIX_ROLE_PAGE_SIZE_MIN` | `10` | 角色列表最小条数 | `django_layuix\rbac\views.py` |
| `LAYUIX_ROLE_PAGE_SIZE_MAX` | `200` | 角色列表最大条数 | `django_layuix\rbac\views.py` |
| `LAYUIX_DATA_IMPORT_MAX_BYTES` | `5242880` | 数据导入文件字节上限 | `django_layuix\rbac\data_admin_views.py` |
| `LAYUIX_DATA_IMPORT_MAX_ROWS` | `10000` | 数据导入行数上限 | `django_layuix\rbac\data_admin_views.py` |
| `LAYUIX_DATA_BATCH_MAX_IDS` | `500` | 批量删除/改状态 ID 上限 | `django_layuix\rbac\data_admin_views.py` |
| `LAYUIX_OPS_BATCH_MAX_SERVERS` | `100` | 批量命令目标服务器上限 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_BATCH_MAX_WORKERS` | `10` | 批量 SSH 并发上限（硬上限 50） | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_SSH_TIMEOUT_SECONDS` | `30` | 命令执行默认超时 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_SSH_TIMEOUT_MAX_SECONDS` | `300` | 命令执行超时上限 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_SSH_CONNECT_TIMEOUT_SECONDS` | `10` | SSH 握手超时 | `django_layuix\ops\models.py` |
| `LAYUIX_OPS_STRICT_HOST_KEY_CHECKING` | `True` | 严格校验 SSH 主机密钥；设为 `False` 才允许首次自动信任 | `django_layuix\ops\models.py` |
| `LAYUIX_OPS_KNOWN_HOSTS_FILE` | `''` | 额外 known_hosts 文件路径，为空时仅加载系统默认文件 | `django_layuix\ops\models.py` |
| `LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS` | `10` | 监控探测超时 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_COMMAND_WHITELIST` | `True` | 启用命令白名单；关闭后退化为仅黑名单 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_ALLOWED_COMMANDS` | `()` | 额外允许的命令名，逗号字符串或序列；与内置只读命令集合并 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_IDEMPOTENCY_TTL` | `300` | 批量执行幂等结果缓存秒数（30–3600）；按 `request_id` / `X-Idempotency-Key` 复用结果，不再按 10 秒时间桶去重 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_LOG_ALLOWED_DIRS` | `'/var/log,/var/logs,/data/logs,/opt/logs'` | 远程日志查看允许访问的目录白名单，逗号分隔字符串或序列；白名单外的路径与 `../` 穿越被拒绝，3.1.59 起默认移除 `/home` | `django_layuix\ops\server_views.py` |
| `LAYUIX_OPS_SSH_OUTPUT_LIMIT` | `1048576` | SSH 命令输出总字节上限（钳制 1024–10485760），超出部分截断 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_TERMINAL_WS_BASE_URL` | `''` | 自定义 WebSocket 基址（如 `wss://ops.example.com`）；留空时按当前请求的 host 与协议（`ws`/`wss`）拼接 `ws_url`，ASGI 服务器与 HTTP 共用同一端口 | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS` | `60` | 一次性终端票据有效期（钳制 30–3600），3.1.54 起校验以缓存原子占位标记核销（仅一个并发握手成功），缺省回退 `LAYUIX_STREAM_TICKET_TTL_SECONDS` | `django_layuix\ops\views.py` |
| `LAYUIX_OPS_TERMINAL_MAX_SECONDS` | `3600` | 单个终端连接最长存活秒数（钳制 60–86400） | `django_layuix\ops\consumers.py` |
| `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS` | `()` | 显式放行的跨域 Origin，逗号分隔字符串或序列；同源按主机名放行，缺少 `Origin` 头直接拒绝 | `django_layuix\ops\terminal_tickets.py` |
| `LAYUIX_MESSAGE_MAX_CONNECTIONS` | `100` | 推送连接池上限（硬上限 1000） | `django_layuix\rbac\message_push.py` |
| `LAYUIX_MESSAGE_KEEPALIVE_CONNECTIONS` | `20` | 推送长连接保留数（硬上限 200） | `django_layuix\rbac\message_push.py` |
| `LAYUIX_MESSAGE_KEEPALIVE_EXPIRY_SECONDS` | `30` | 长连接保活秒数 | `django_layuix\rbac\message_push.py` |
| `LAYUIX_MESSAGE_MAX_REDIRECTS` | `5` | 推送 redirect 上限（硬上限 10） | `django_layuix\rbac\message_push.py` |
| `LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS` | `10` | 推送 HTTP 默认超时 | `django_layuix\rbac\message_push.py` |
| `LAYUIX_AI_LOG_MAX_CHARS` | `50000` | AI 日志分析截断长度 | `django_layuix\ai\views.py` |
| `LAYUIX_AI_ANALYSIS_TEMPERATURE` | `0.3` | 日志分析采样温度 | `django_layuix\ai\views.py` |
| `LAYUIX_AI_ANALYSIS_MAX_TOKENS` | `8000` | 日志分析全局默认输出 token；模型配置中的 `max_tokens` 优先 | `django_layuix\ai\views.py` |
| `LAYUIX_AI_LOG_ANALYSIS_PROMPT` | `''` | 日志分析系统提示词；留空使用内置提示词 | `django_layuix\ai\views.py` |
| `LAYUIX_OIDC_FALLBACK_BASE_URL` | `'http://localhost:8000'` | 无 request 时的 issuer 基址 | `django_layuix\rbac\oidc.py` |
| `LAYUIX_JWT_CLOCK_SKEW_SECONDS` | `60` | JWT `iat` 时钟偏差容忍 | `django_layuix\rbac\token_auth.py` |
| `LAYUIX_STREAM_TICKET_TTL_SECONDS` | `60` | SSE 短期票据有效期 | `django_layuix\rbac\token_auth.py` |
| `OAUTH2_AUTH_CODE_EXPIRE_SECONDS` | `600` | OAuth2 授权码有效期 | `django_layuix\rbac\enterprise.py` |

日志分析提示词的最终组成为：`LAYUIX_AI_LOG_ANALYSIS_PROMPT`（非空时覆盖内置提示词，留空则用内置提示词）+ 页面所选已启用 Skill 的 `prompt`（未选择则不追加）。输出 Token 上限优先级为：模型配置 `max_tokens` > `LAYUIX_AI_ANALYSIS_MAX_TOKENS` > 代码默认值 8000；保留全局配置是为了兼容尚未写入模型配置或仅用 settings 提供模型参数的部署，与模型字段不是冲突关系。

SSH 知名端口 `22`、Fernet 密文前缀、RSA `e=65537`/`2048` 位、HTTP 状态码等属于协议/安全常量，不提供 settings 覆盖，避免破坏互操作或降低安全性。前端表格 `limits` 仍为固定列表，不应超过 `LAYUIX_MAX_PAGE_SIZE`。

### 3.2 多租户、登录限流与 OIDC 基址

#### 多租户开关

- `LAYUIX_ENABLE_MULTI_TENANT=False`（默认）：单租户模式。`get_active_tenant_id()` 不采信会话/令牌里的 `tenant_id`，只回退用户有效默认租户或最早租户；`can_access_tenant()` 直接放行，批量任务按 `tenant_key=''` 过滤。
- `LAYUIX_ENABLE_MULTI_TENANT=True`：多租户模式。会话与令牌中的租户声明必须经 `can_access_tenant()` 复核；普通用户只能访问已加入且启用的租户，超级管理员可访问全部启用租户；越权返回 403。
- 启用方式：四套 settings 模板均已提供 `LAYUIX_ENABLE_MULTI_TENANT = os.environ.get('LAYUIX_ENABLE_MULTI_TENANT', '0') == '1'`；可设置环境变量 `LAYUIX_ENABLE_MULTI_TENANT=1`，或直接在 `settings.py` 设为 `True`，重启服务后生效。后台“租户管理”页面只展示状态，不提供运行时切换。
- 详见 `MULTI_TENANT_GUIDE.md`。开启后请勿再依赖全局 `tenant_key=''` 数据视图。

#### 登录失败限流

| 配置项 | 默认值 | 行为 |
|---|---|---|
| `LAYUIX_LOGIN_THROTTLE` | `True` | 是否启用登录失败计数；关闭后不读写缓存 |
| `LAYUIX_LOGIN_MAX_ATTEMPTS` | `5` | 同一 `IP + 用户名` 失败达到该值后返回 HTTP 429 |
| `LAYUIX_LOGIN_LOCK_SECONDS` | `300` | 失败计数缓存的 TTL，也是 429 提示中的等待秒数 |

1. 计数 key 为 `login-fail:<client_ip>:<lowercase_username>` 的 SHA-256 摘要，前缀 `layui:`；登录成功后删除计数。缓存后端异常时降级为“不限流”，避免登录接口整体 500。
2. 默认只用 `REMOTE_ADDR` 识别 IP，不采信客户端自报的 `X-Forwarded-For`。反向代理/NAT 场景需同时满足两个条件才会取 XFF 首段：`LAYUIX_TRUST_X_FORWARDED_FOR=True`，且 `REMOTE_ADDR` 命中 `LAYUIX_TRUSTED_PROXY_IPS` 白名单（逗号分隔字符串或序列，默认空）；XFF 首段还必须是合法 IP。仅在反向代理之后才开启，切勿对公网入口开放。

#### OIDC 公网基址

`LAYUI_PUBLIC_BASE_URL` 用于**无 request 上下文**（命令行、后台任务）生成 OIDC issuer。解析优先级：

1. `LAYUI_OIDC_ISSUER`：显式指定完整 issuer，最高优先级；
2. `request`：Web 请求按当前 Host 生成绝对 URL；
3. `LAYUI_PUBLIC_BASE_URL`：无 request 时使用该公网基址拼接 `DEFAULT_ISSUER`；
4. `LAYUIX_OIDC_FALLBACK_BASE_URL`：上一项为空时使用，默认 `http://localhost:8000`，仅供本地/测试。

该配置只影响无 request 的 issuer 生成；正常 Web 请求始终使用当前请求的绝对 URL，避免把 localhost 写入生产 id_token。

### 3.3 显式语言优先

`LAYUIX_RESPECT_EXPLICIT_LANGUAGE` 默认 `False`，保持历史行为：`LANGUAGE_CODE='en-us'` 会在 `RbacConfig.ready()` 中被改写为 `zh-hans`。设为 `True` 后，settings.py 中的 `LANGUAGE_CODE` 一律按原样生效；官方场景模板与示例工程默认开启该开关并显式写入 `zh-hans`。升级项目如需英文默认语言，应显式设置 `LANGUAGE_CODE='en'` 并开启本开关。

### 3.4 后台终端安全说明（3.1.52+）

- 权限模型：`server:terminal` 只覆盖连接测试、单机/批量白名单命令执行；完整交互 Shell 必须单独持有 `server:terminal_shell`。票据 API 与 WebSocket Consumer 都强制校验 `server:terminal_shell`，不能通过 `server:terminal` 提权。
- 升级注册：运行 `python manage.py init_menu` 幂等注册 `server:terminal_shell` 按钮权限；已有角色不会自动获得新权限，管理员需在角色授权中重新分配。
- 票据：默认 60 秒有效且一次性消费；3.1.54 起 Consumer 校验先以缓存 `add` 写入原子占位标记，成功者才删除原票据键，并发重放直接拒绝；票据中还携带签发票据时的生效角色快照。
- Origin：WebSocket 握手缺少 `Origin` 头直接拒绝（close 1008）；同源按主机名放行，跨域地址必须列入 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`（完整 scheme + host + port）。
- 审计：完整终端的审计命令字段记录 `<interactive shell> | input: ...`，输入 transcript 经脱敏后仅保留最近 4000 字符，不落完整票据。

### 3.5 AI Base URL 私网限制（3.1.59+）

`LAYUIX_AI_ALLOW_PRIVATE_BASE_URL` 默认 `False`。AI 模型配置的 Base URL 在保存与发起请求前都会校验：只允许 `http` / `https`，拒绝控制字符与引号，并拒绝解析到私网、回环、链路本地、保留、组播、未指定地址及云元数据的域名或 IP（含 IPv4-mapped / 6to4 形式）。正式部署应把 AI 服务指向公网可达地址。

只有本机或容器联调需要填 `http://127.0.0.1:8080/v1` 这类地址时，才显式设置 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True`；该开关仅放开 IP 段检查，协议与字符白名单仍然生效，且**仅用于测试用途**，生产环境不要开启。

### 3.6 iframe 与 X-Frame-Options

后台菜单页使用同源 iframe。官方场景模板与示例工程保留 `django.middleware.clickjacking.XFrameOptionsMiddleware`，并设 `X_FRAME_OPTIONS = 'SAMEORIGIN'`，同源嵌入可正常工作，无需再移除中间件。跨站 iframe 才需要 `LAYUIX_IFRAME_CROSS_ORIGIN=True`（配合 `SameSite=None`），并自行评估点击劫持风险。

### 3.7 ops 视图模块拆分（3.1.59+）

`django_layuix/ops/views.py` 已按职责拆分为 `server_views.py`（服务器 CRUD / 日志 / 终端票据）、`command_views.py`（单机与批量执行）、`audit_views.py`（SSH 审计）、`credential_views.py`（凭据）、`scheduled_views.py`（定时任务）、`monitor_views.py`（监控平台）与 `common_views.py`（通用 helper）；命令安全校验收敛到 `ops/security.py`。`views.py` 现在只做 import / re-export，保持 `urls.py`、ARQ worker 与既有测试从 `ops.views` 导入的名称及 `mock.patch` 补丁点不变。上表中仍以 `ops/views.py` 标注的代码位置为公开兼容入口，实际实现位于上述拆分模块。

### 3.8 统一运维工作台入口（3.1.61+）

服务器管理与运维自动化已收敛为统一工作台，入口为 `/static/layui/pages/server.html`。旧地址 `/static/layui/pages/ops-automation.html` **仅为兼容跳转**，会把 `#batch` / `#audit` / `#scheduled` / `#credentials` 直接转到 `server.html` 对应 Tab，不再承载独立功能；内置「运维自动化」菜单已由 `django_layuix_rbac.0021_remove_ops_automation_menu` 清理。新部署与快捷链接请直接指向 `server.html`，不要再把旧地址配置为菜单或入口。启动进程矩阵见 `README.md` 与 `OPS_AI_INTEGRATION.md`：支持 WebSocket 的 ASGI 服务器提供 HTTP + WS + 后台终端 SSH（Daphne 为默认示例），arq worker 只负责定时任务，旧 webssh 服务不需要。

## 4. 环境变量（密钥类）

| 环境变量 | 用途 | 代码位置 |
|---|---|---|
| `DJANGO_SECRET_KEY` | Django 密钥；配置模板未设置时拒绝启动 | `django_layuix\settings_templates\settings_*.py` |
| `DJANGO_DEBUG` | `1` 开启调试，默认 `0` | `django_layuix\settings_templates\settings_*.py` |
| `DJANGO_ALLOWED_HOSTS` | 逗号分隔的允许域名 | `django_layuix\settings_templates\settings_*.py` |
| `LAYUIX_ALLOW_LEGACY_TOKEN` | 示例/模板默认 `0`，库级兼容默认仍为 `True` | `example\myproject\settings.py` |
| `LAYUIX_OPS_FERNET_KEY` | 凭据加密主密钥（加密） | `django_layuix\ops\crypto.py`；模板 `settings_ops.py` / `settings_all.py` |
| `LAYUIX_OPS_FERNET_OLD_KEYS` | 历史密钥（仅解密，用于轮换） | `django_layuix\ops\crypto.py`；模板 `settings_ops.py` / `settings_all.py` |

`example/.env.example` 已列出 `DJANGO_SECRET_KEY` / `DJANGO_DEBUG` / `DJANGO_ALLOWED_HOSTS` / `LAYUIX_ALLOW_LEGACY_TOKEN`；示例工程未设置 `DJANGO_SECRET_KEY` 时只生成进程内临时密钥，不能用于生产。

`LAYUIX_OPS_FERNET_KEY` 为主密钥（加密），`LAYUIX_OPS_FERNET_OLD_KEYS` 为历史密钥（仅解密）。两者优先读 settings 同名配置，未配置时回退环境变量；settings 中 `OLD_KEYS` 可用列表/元组，环境变量用逗号分隔。密钥不落数据库，数据库只保存 `gAAAAA` 开头的密文；详见 `OPS_AI_INTEGRATION.md`。

示例默认 SQLite；MySQL 需设置 `LAYUIX_DB_ENGINE=django.db.backends.mysql`，安装 `mysqlclient>=2.2`（`[mysql]` extra）；PostgreSQL 需设置 `LAYUIX_DB_ENGINE=django.db.backends.postgresql`，安装 `psycopg[binary]>=3.1`（`[postgresql]` extra）。连接参数统一通过 `LAYUIX_DB_*` 环境变量配置，参见 `example/.env.example`。

`example/myproject/settings.py` 会自动轻量加载 `example/.env`（不引入新依赖，也不覆盖已存在的进程环境变量）；`LAYUIX_DB_NAME` 仅非 SQLite 引擎使用，非 SQLite 必须提供该变量，否则启动时抛出 `ImproperlyConfigured`；SQLite 库名固定为 `db.sqlite3`。

## 5. 配置建议

- 展示类配置优先用后台「系统配置」，改后无需重启；需要版本化管理的（如系统名）可在 settings.py 配置，3.1.12 起不会被库默认值覆盖。
- 安全/部署类配置（登录限流、iframe、代理信任、FERNET 密钥）只在 settings.py/环境变量配置，避免后台动态改动造成安全策略不一致。
- 正式部署：设 `LAYUIX_SERVE_STATIC=0`、执行 `collectstatic` 并由 Web 服务器托管 `STATIC_ROOT`；AI Base URL 保持默认禁止私网；只有部署在反向代理之后才开启 `LAYUIX_TRUST_X_FORWARDED_FOR` 并填写 `LAYUIX_TRUSTED_PROXY_IPS`。
