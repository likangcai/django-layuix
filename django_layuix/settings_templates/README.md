# django-layuix 分场景配置模板

作者：影子（Yingzi）　版本：v1.4　日期：2026-12-11

## 快速开始（单文件，复制即用）

每个场景模板都是**完整独立的 settings.py**——打开对应场景文件，复制**全部内容**替换你项目的 settings.py，修改几处「必改」项即可运行。**不需要复制多个文件。**

| 场景 | 模板文件 | 安装 |
|---|---|---|
| 主题-only | `settings_theme.py` | `pip install django-layuix` |
| 核心 RBAC | `settings_rbac.py` | `pip install django-layuix` |
| 运维 | `settings_ops.py` | `pip install django-layuix[ops]` |
| AI | `settings_ai.py` | `pip install django-layuix[ai]` |
| 全部 | `settings_all.py` | `pip install django-layuix[all]` |

## 使用步骤

```bash
# 1. 复制对应场景模板的全部内容，粘贴覆盖你项目的 settings.py
#    例如选全部功能：用 settings_all.py 的内容替换 myproject/settings.py

# 2. 设置环境变量 DJANGO_SECRET_KEY / DJANGO_ALLOWED_HOSTS，并修改 ROOT_URLCONF / WSGI_APPLICATION

# 3. 启动（rbac/ops/ai/all 场景需要 migrate + init_menu）
python manage.py migrate
python manage.py init_menu          # 仅 rbac/ops/ai/all 场景需要
python manage.py createsuperuser
python manage.py runserver
```

## 修改清单（最小）

每个模板的安全项：

- `DJANGO_SECRET_KEY` — 必填环境变量；未设置时模板直接抛出 `ImproperlyConfigured`，不再接受占位密钥
- `DJANGO_ALLOWED_HOSTS` — 逗号分隔的域名列表
- `DJANGO_DEBUG` — 默认 `0`；仅本地调试时设为 `1`
- `ROOT_URLCONF` / `WSGI_APPLICATION` — 官方默认 `djangoproject.urls` / `djangoproject.wsgi.application`，改成你的项目包名

## 各场景特有配置

### 通用开关（四套模板均提供）

- `LAYUIX_ENABLE_MULTI_TENANT`：默认读取环境变量 `LAYUIX_ENABLE_MULTI_TENANT`（`1` 开启、`0` 关闭）；也可在 `settings.py` 直接设为 `True`。修改后需重启服务，后台“租户管理”页面只展示状态、不提供运行时切换。

### 主题-only

- `LAYUI_CONFIG.theme_only = True`（关键）
- 不需要 `AUTH_USER_MODEL`、`migrate init_menu`
- 公共能力：仪表盘（系统监控）+ 内置浅色/深色/高对比度切换（仅前端 localStorage，不写数据库）
- 主题编辑器、系统配置等“系统管理”页面依赖 `django_layuix.rbac` 的菜单与 `theme:*` 权限，主题-only 模式下不可用
- `init_menu` 会按已安装 App 过滤 ops/AI 菜单与按钮；rbac/ai 模式不会注册未安装 ops 的 `/admin/api/ops/*` 路由，ops 模式不会注册未安装 ai 的 `/admin/api/ai/*` 路由

### 运维 / 全部

- 凭据加密：生成密钥并设 `LAYUIX_OPS_FERNET_KEY` 环境变量；ops/all 模板已提供同名 settings 项并自动读取环境变量
  ```bash
  python manage.py generate_ops_key
  ```
  轮换时把旧密钥加入 `LAYUIX_OPS_FERNET_OLD_KEYS`（settings 可用列表/元组，环境变量用逗号分隔），再执行 `python manage.py encrypt_ops_credentials --rotate`。密钥不落数据库。
- 命令与输出安全（3.1.50+）：默认 `LAYUIX_OPS_COMMAND_WHITELIST=True`，可用 `LAYUIX_OPS_ALLOWED_COMMANDS` 追加例外；日志查看仅允许 `LAYUIX_OPS_LOG_ALLOWED_DIRS` 列出的目录（3.1.59 起默认为 `/var/log,/var/logs,/data/logs,/opt/logs`，不再包含 `/home`），SSH 输出按 `LAYUIX_OPS_SSH_OUTPUT_LIMIT` 截断，批量幂等缓存由 `LAYUIX_OPS_IDEMPOTENCY_TTL` 控制。四套含运维配置块的模板均已写入包内默认值，按需覆盖并重启生效
- 客户端 IP 与代理信任（3.1.59+）：模板默认 `LAYUIX_TRUST_X_FORWARDED_FOR = False`、`LAYUIX_TRUSTED_PROXY_IPS = ()`，即只信 `REMOTE_ADDR`。只有部署在反向代理之后，才开启开关并把代理出口 IP 写入白名单，此时才取 `X-Forwarded-For` 首段（且须为合法 IP）；不要把公网入口加入白名单
- 代码结构（3.1.59+）：`ops/views.py` 已拆分为 `server_views` / `command_views` / `audit_views` / `credential_views` / `scheduled_views` / `monitor_views` / `common_views`，安全校验收敛到 `ops/security.py`，`views.py` 仅为兼容 re-export；模板使用者无需改动 URL 或导入路径。插件依赖重复提示已修复；`arq` 已在 `pyproject.toml` 的 `ops` / `all` extras 声明并写入 `uv.lock`
- 定时任务：需单独启动 ARQ worker，见 `../../docs/OPS_AI_INTEGRATION.md` 第 9.4 节
- 后台内终端（3.1.52+）：四套模板保留 4 项 `LAYUIX_OPS_TERMINAL_*` 配置（`WS_BASE_URL` / `TICKET_TTL_SECONDS` / `MAX_SECONDS` / `ALLOWED_ORIGINS`）；WebSocket 需 ASGI/Daphne，用 `daphne -b 0.0.0.0 -p 8000 myproject.asgi:application` 启动，`runserver` 不提供终端 WS；默认 `ws_url` 使用当前 host，缺少 `Origin` 会被拒绝，跨域时显式配置 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`
- 完整 Shell 权限：运行 `python manage.py init_menu` 注册 `server:terminal_shell`；`server:terminal` 仅允许白名单命令，完整终端需管理员为角色重新分配 `server:terminal_shell`
- 旧终端兼容入口：已移除，3.1.53 起不再保留兼容入口；完整终端由 Channels/Daphne 承载，需以 Daphne 启动并部署包内本地 xterm 资源

### AI / 全部

- `LAYUI_AI_API_KEY` 建议只从环境变量读，不要写进 settings 文件
- Base URL 安全（3.1.59+）：默认拒绝私网、回环、链路本地、保留地址与云元数据地址，保存与请求前都会校验；本机/容器测试需要 `http://127.0.0.1:8080/v1` 时，才设 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True`（仅测试用途，生产不要开启）

## 模板设计说明

**每个场景模板以 `django-admin startproject` 官方配置为基准，保留其结构**（INSTALLED_APPS / MIDDLEWARE / 末尾追加 layui 配置），每个配置项在单文件内只定义一次，无重复覆盖；其中 `SECRET_KEY` / `DEBUG` / `ALLOWED_HOSTS` 改为环境变量驱动，避免使用占位密钥或默认开启调试。**保留官方默认的 `XFrameOptionsMiddleware` 并设 `X_FRAME_OPTIONS = 'SAMEORIGIN'`**，后台菜单页的同源 iframe 可正常工作；如需跨站嵌入，用 `LAYUIX_IFRAME_CROSS_ORIGIN=True` 并自行评估点击劫持风险。

全部行为配置项没有写进模板：常用展示项（LAYUI_CONFIG）与 Token/安全项显式给出；高级项（iframe、代理信任、cron 等）以注释形式列出或指向 `../../docs/CONFIG_REFERENCE.md`。全部铺开会让模板臃肿，反而增加阅读负担。

## 注意事项

- 模板**不含演示数据 app**（store/permission_demo），与仓库根目录的 `example/myproject/settings.py` 不同——那个是开发用完整示例
- 模板不含任何真实密钥、数据库口令
- 生产环境必须通过 `DJANGO_SECRET_KEY` 提供密钥；模板已通过 `os.environ.get` 读取，凭据加密密钥仍走 `LAYUIX_OPS_FERNET_KEY`
- 完整配置项见 `../../docs/CONFIG_REFERENCE.md`；配置优先级见其第 1.1 节
