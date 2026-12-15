# 安装层级与职责边界

作者：影子（Yingzi）　版本：v1.2　日期：2026-12-11

## 1. 结论（TL;DR）

1. `django_layuix`（主题/Admin 皮肤）与 `django_layuix.rbac`（权限与业务底座）是两个独立 App；`django_layuix.ops`（运维）依赖 rbac 的 `pagination`/`permissions`/`serializers`；AI 分析代码（2.4.98+）已拆为独立 App `django_layuix.ai`，`AIModelConfig` 模型由 ops re-export 保持兼容。
2. **rbac 不应做成与 ops 平级的可选项**——ops 依赖 rbac，技术上不可能平级。更准确的模型是三级安装：主题-only / 核心 RBAC / 完整套件。当前代码已经支持这三级，README 功能对照表与 FAQ 已按该口径更新。
3. 不拆包、不改 App 结构、不新增 extras 之外的依赖分组；用本文档定义职责边界，并同步修正 README 功能对照表。

## 2. 三级安装模型

| 层级 | INSTALLED_APPS | pip 安装 | AUTH_USER_MODEL | 适用场景 |
|---|---|---|---|---|
| L1 主题-only | `django_layuix` | `pip install django-layuix` | 无需修改 | 只要替换 Admin 皮肤，与 django-simpleui 同级 |
| L2 核心 RBAC | `django_layuix` + `django_layuix.rbac` | `pip install django-layuix` | 必须设为 `django_layuix_rbac.UserProfile` | 需要用户/角色/菜单/权限、登录与 Token |
| L3 完整套件 | L2 + `django_layuix.ops` | `pip install django-layuix[all]` | 同 L2 | 在 L2 之上需要服务器管理、后台内终端、AI 日志分析 |

1. L1 实测：只装核心 App 并设 `LAYUI_CONFIG={'theme_only': True}` 时，`/admin/login/` 返回 200、Layui 主题正常渲染、使用 settings 配置、不查询任何 rbac 表。
2. L2 是 L3 的前置：`ops/views.py` 从 rbac 导入 `paginate_list`、`has_permission`、`api_permission_required`、`field_whitelisted`；单独启用 ops 而不启用 rbac 会 ImportError。

## 3. 各层职责清单

### L1 主题-only（`django_layuix` 核心）

**包含**：Admin 站点替换（`LayuiAdminSite`）、Layui 资源、浅色/深色/高对比度三套主题、模板标签（`layui_config`、`layui_version` 等）、通用认证桥接（`integrations.auth`）、DRF/Ninja 可选适配器、**Dashboard 系统监控**（`/admin/api/core/system-info/`，CPU/内存/磁盘/网络）。

Dashboard 在主题-only 下自动降级：通过父窗口 `LAYUI_CONFIG.theme_only` 判断，使用核心轻量 API，隐藏依赖 RBAC 表的用户/角色/菜单/日志统计卡片；不启用 SSE 轮询（改用 5 秒定时拉取）。

**不包含**：用户/角色/菜单管理、权限判定、登录 Token、操作日志、系统配置存储、消息推送、OAuth2、多租户、组织人事、地区数据、运维能力。Dashboard 的 RBAC 统计卡片（用户/角色/菜单/日志数）也需 L2 才可用。

**配置**：`theme_only=True` 时 admin 上下文与模板标签只读 `LAYUI_CONFIG`，不查询 `SystemConfig` 表；无需 `migrate init_menu`、无需切换 `AUTH_USER_MODEL`。

### L2 核心 RBAC（`django_layuix.rbac`）

**包含**（按能力域）：

| 能力域 | 代表模型/API | 说明 |
|---|---|---|
| 身份与认证 | `UserProfile`、`AuthToken`、`/login/`、`/token/*` | 用户模型、Bearer Token、刷新令牌 |
| 权限体系 | `Role`、`Menu`、`AbacPolicy`、`ScopeNode`、`SoDConstraint` | RBAC1~4、ABAC、数据范围、职责分离 |
| 系统配置 | `SystemConfig`、`/config/*` | 18 项默认配置、后台可编辑 |
| 操作日志 | `OperationLog`、`/log/*` | 自动中间件记录 |
| 插件 | `PluginRegistry`、`PluginConfig`、`/plugins/*` | 注册、热加载、依赖声明 |
| 多租户 | `Tenant`、`TenantMembership`、`/tenants/*` | 租户上下文与切换 |
| 组织人事 | `Department`、`Position`、`JobLevel`、`PositionChangeRequest` | 部门/岗位/职级/调岗审批 |
| 基础数据 | `Dictionary`、`Region`、`MemberLevel`、`BatchTask` | 字典、地区、会员等级、批量任务 |
| OAuth2/OIDC | `OAuth2Client`、`OAuth2Token`、`/oauth2/*`、`/oidc/*` | 授权码、设备码、JWKS、RS256 |
| 消息推送 | `MessageChannel`、`MessageTemplate`、`MessageSendLog` | 邮件/企微/钉钉/飞书/Webhook/API |

**依赖**：必须 `AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'`；必须执行 `migrate` 与 `init_menu`。

**边界**：L2 是一个**内聚的权限与业务底座**——上述能力域共享 `UserProfile` 外键与权限判定，拆成多个可选 App 会导致 11 处 `AUTH_USER_MODEL` 外键与权限中间件无法工作。

### L3 完整套件（`django_layuix.ops`）

**包含**：

| 子能力 | 代码位置 | pip 依赖 | 说明 |
|---|---|---|---|
| 服务器管理 | `ops/models.py:Server`、`ops/urls.py:/servers/*` | `paramiko>=2.0` | SSH 连接、远程命令、日志查看 |
| 后台内完整 Shell 终端 | `ops/views.py` + `ops/consumers.py` + 前端页面 | `channels` / `daphne` / `paramiko`（`[ops]`） | 需 `server:terminal_shell` 权限，并以支持 WebSocket 的 ASGI 服务器启动（Daphne 为默认示例） |
| AI 日志分析 | `ai/models.py:AIModelConfig`、`/admin/api/ai/*` | `openai>=1.0`（Python≥3.10） | 独立 `django_layuix.ai` App；多服务商配置、日志分析，未装 openai 时 API 返回明确提示 |

**关键事实**：`ai` extra 只安装 `openai` 库；AI 代码（2.4.98+）是独立 App `django_layuix.ai`，需把 `django_layuix.ai` 加入 `INSTALLED_APPS` 才能使用，无需启用 `ops`；`ops` 的 `AIModelConfig` re-export 仅保留兼容。

**依赖**：L3 必须同时启用 L2（`ops` 从 rbac 导入权限与分页组件）。

## 4. extras 与 App 的关系（容易混淆）

| pip 命令 | 安装的 Python 库 | 需要启用的 App | 说明 |
|---|---|---|---|
| `pip install django-layuix` | 核心依赖（Django/httpx/cryptography/psutil/Pillow/openpyxl/tomli） | `django_layuix`（+可选 `rbac`） | 基础安装 |
| `pip install django-layuix[ops]` | 上述 + paramiko + arq + channels + daphne | 还需 `django_layuix.ops` | 仅装库不启用 App 不会生效；终端需支持 WebSocket 的 ASGI 服务器 |
| `pip install django-layuix[ai]` | 上述 + openai | 还需 `django_layuix.ai` | 只装库不启用 App 不会生效；AI 已拆为独立 App |
| `pip install django-layuix[all]` | 上述全部 | 按需启用 | 完整依赖 |

extras 只控制**依赖库**，App 是否启用由 `INSTALLED_APPS` 控制。二者是正交的两层，不应合并成单一开关。

## 5. 为什么不把 rbac 拆成更多可选 App

- `rbac/models.py` 有 11 处外键指向 `AUTH_USER_MODEL`；`permissions.py`/`engine.py` 统一用 `user.roles.has_perm` 判定；`OperationLogMiddleware` 全局注册。这些能力共享同一用户与权限底座，拆开会产生循环依赖。
- `ops` 对 `rbac` 是硬依赖（直接 import），`rbac` 对 `ops` 是软依赖（try/except import urls）。依赖方向是单向的：ops → rbac → core。
- 当前三级模型已经覆盖"只要皮肤"和"要完整 RBAC"两类主流需求；继续拆分 rbac 的收益低于维护成本。

## 6. AI 拆分状态

- 【已落地】AI 能力已于 2.4.98 拆为独立 `django_layuix.ai` App：`[ai]` extra 只装库，启用 App 即可使用 AI 日志分析，无需启用 `ops`；物理表 `ops_ai_model_config` 保持不变、零数据迁移。

## 7. 相关文档

- 主题-only 配置示例：`README.md` 快速开始
- 用户模型边界与数据迁移：`INTEGRATION_GUIDE.md` 第 10 节
- 当前集成边界：`INTEGRATION_GUIDE.md`（历史决策记录已删除，可从 Git 历史恢复）
