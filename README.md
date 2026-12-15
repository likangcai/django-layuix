# django-layuix

基于 Layui 的 Django Admin 主题，它使用现代化的 Layui 界面替换 Django 默认的后台管理界面，并结合ai功能实现日志分析。

## 功能特性

- 🌗 现代化 Layui 后台管理界面（深色/浅色/高对比度 + 任意颜色在线编辑器）
- 🌐 **完整国际化支持**（中文/英文），前端 JS + 后端 Django i18n 双层翻译，菜单多语言字段
- 🔐 RBAC3 权限管理（菜单管理、角色管理、用户管理、按钮级权限控制、角色继承、SSD/DSD 约束、前置角色与人数限制）
- 📥 菜单 JSON 导入（管理页预览 dry-run 后确认创建，受 `menu:edit` 权限控制）
- 🛡️ 写接口强制 Token（后台 API 写操作默认要求显式 Bearer Token，登录/注册除外）
- 📊 Dashboard 仪表盘（CPU/内存折线图、磁盘饼图、网络监控）
- 🖥️ 轻量运维自动化（SSH 凭据复用、批量命令执行、操作审计、ARQ 定时任务、监控平台跳转）
- 📝 操作日志（自动记录用户操作，支持自定义路径前缀，可记录前端 API）
- ⚙️ 系统配置（键值对配置，数据库动态管理，实时生效）
- 🧩 数据管理（字典、部门、岗位、地区、会员等级；统一树/表格布局、CSV/Excel 导入导出与批量操作）
- 🗺️ 地区数据（默认导入 44056 条省/市/县/街道；`--include-villages` 可补全至 657848 条村/社区，支持官方数据与街道、村庄独立更新脚本）
- 👥 用户多岗位（主岗 + 兼任岗位多选，任职有效期、主岗变更历史与结束任职）
- 🔐 权限总览（91 项实际页面/按钮权限，含 `server:terminal_shell` 完整终端权限；授权角色数、启停控制、业务按钮集中管理与目录唯一键）
- 🧾 角色授权（数据范围并入授权弹窗、行内状态切换、批量删除与系统角色保护）
- 🪟 长表单弹窗（自适应高度、吸底按钮、滚动提示，显示不全问题已收敛）
- 🚀 启动无查库告警（菜单、插件与默认配置改到迁移后初始化）
- 🖼️ 图片上传（Logo、Favicon 等配置项支持本地上传）
- 🌐 Favicon 自定义（支持 ICO/PNG/SVG 格式）
- 👤 个人中心（修改资料、更换头像、修改密码）
- 📝 用户注册 API（前端注册用户自动绑定默认角色）
- 🚪 AJAX 登出（确认弹窗 + 自动跳转）
- 🔗 前端页面入口（顶部“查看站点”按钮）
- 📱 响应式设计
- 🏢 多租户隔离（租户/成员模型、租户上下文、租户切换与消息渠道隔离；无首租户回退，消息接口无租户上下文返回 403，附租户管理页面）
- 🔑 OAuth2 + OIDC 服务端（完整授权流程 + 公开客户端强制 PKCE、discovery、JWKS、RS256 `id_token`、密钥轮换，并附 OAuth2/OIDC 管理界面）
- 🧩 插件完整热插拔（运行时安装/加载/重载/卸载 Python 模块、动态 URL 与菜单权限；模型/APP 变更分阶段生效）
- 🧪 ABAC 高级调试（策略模拟、命中日志、内置模板）
- 🔄 SPA 动态路由 API（按当前用户菜单生成 Vue Router 路由）
- 📊 批量任务进度反馈（任务创建/更新/查询 API + 前端进度条 + 批量任务管理页面）
- 🔧 极简配置，开箱即用

---

## 快速开始（推荐：分场景配置模板）

不熟悉本项目？直接复制对应场景的 settings 模板，改几处「必改」项即可运行：

| 场景 | 模板 | 安装 |
|---|---|---|
| 只要 Admin 皮肤 | `django_layuix/settings_templates/settings_theme.py` | `pip install django-layuix` |
| 核心权限体系 | `.../settings_rbac.py` | `pip install django-layuix` |
| 运维管理 | `.../settings_ops.py` | `pip install django-layuix[ops]` |
| AI 能力 | `.../settings_ai.py` | `pip install django-layuix[ai]` |
| 全部功能 | `.../settings_all.py` | `pip install django-layuix[all]` |

模板位于安装后的包内 `django_layuix/settings_templates/`，详细说明见该目录 `README.md`。下面的「标准配置」章节是手动配置参考。

## 快速开始

### 1. 安装

```bash
# 基础安装（包含权限管理 + 组织人事 + 数据管理 + Dashboard）
pip install django-layuix

# 安装所有功能（含运维管理 + AI 相关功能，如 AI 日志分析）
pip install django-layuix[all]

# 或按需安装
pip install django-layuix[ops]   # 运维管理相关（服务器管理、后台终端）
pip install django-layuix[ai]    # AI 日志分析或 AI 相关功能
```

> 说明：extras 控制可选依赖，不拆分 wheel。代码与页面始终随包发布；运维与 AI 功能在依赖可用时启用。`ops` / `all` 提供 `paramiko` / `arq` / `channels` / `daphne`，后台终端由 Channels/ASGI 服务器承载；OpenAI 可选依赖需要 Python ≥ 3.10，Python 3.9 可安装基础功能。

#### 主题-only 模式（仅替换 Admin 皮肤）

如果你只需要替换 Django Admin 的外观（与 django-simpleui 同级），不需要 RBAC、菜单管理、数据管理等能力，可以只启用核心 App，不启用 `django_layuix.rbac`：

```python
INSTALLED_APPS = [
    'django_layuix',   # 仅核心：Admin 皮肤、主题、模板标签
    # 不要加 'django_layuix.rbac'
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

LAYUI_CONFIG = {
    'system_name': 'My Admin',
    'theme_only': True,   # 显式声明：跳过数据库配置读取，只用 LAYUI_CONFIG
}
```

1. `theme_only=True` 时，`LayuiAdminSite.each_context()` 与 `layui_config` 模板标签不会查询 `SystemConfig` 表，因此无需执行 `init_menu`、无需 `AUTH_USER_MODEL` 切换；Django 自带的用户/权限体系照常工作。
2. 主题-only **包含 Dashboard**：核心注入轻量 `/admin/api/core/system-info/`（CPU/内存/磁盘/网络，仅依赖 psutil）；Dashboard 自动切换到该 API 并隐藏需 RBAC 的用户/角色统计卡片。
3. 主题-only 模式下不提供 RBAC 菜单、系统管理/主题编辑器、访问令牌、消息推送、组织人事等页面；仅支持内置主题切换（localStorage）与系统监控 Dashboard。若后续需要这些能力，再加入 `django_layuix.rbac` 并按"标准配置"设置 `AUTH_USER_MODEL`。

### iframe 嵌入配置（显式开关）

框架默认**不修改** Django 的 Cookie `SameSite` 配置——同站 iframe（同一域名）用默认的 `Lax` 即可正常工作。只有跨站嵌入时才需显式开启：

```python
LAYUIX_IFRAME_CROSS_ORIGIN = True   # 跨站 iframe 时才设 SameSite=None
```

无 `Origin`/`Referer` 的写请求（登录/注册等公共接口）默认返回 403，避免 CSRF 绕过。非浏览器客户端需要这类请求时显式开启：

```python
LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES = True
```


### 2. 标准配置（必需步骤）

> ⚠️ **完整功能说明**：启用完整 RBAC 功能需要以下两个组件（仅用主题时见上一节"主题-only 模式"）：
>
> | 组件 | 包名 | 功能 |
> |------|------|------|
> | **基础框架** | `django_layuix` | 模板替换、AdminSite、静态文件、国际化 |
> | **RBAC 引擎** | `django_layuix.rbac` | API 路由、用户模型、权限系统、菜单管理 |
>
> `django_layuix.rbac` **不是可选扩展**！前端页面必须通过 RBAC API 获取用户信息、菜单数据、系统配置等。缺少此组件会导致 404 错误和功能异常。

#### Step 1: 配置 settings.py

在 `INSTALLED_APPS` 中将 `django_layuix` 和 `django_layuix.rbac` 添加到 `django.contrib.admin` **之前**：

```python
# settings.py
INSTALLED_APPS = [
    'django_layuix',                    # 必须放在 django.contrib.admin 之前
    'django_layuix.rbac',               # ⭐ 必需！提供 API 路由和数据模型
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # ... 你的应用
]

# 使用自定义用户模型（推荐）
AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'
```

> **注意**：后台菜单页使用同源 iframe，官方模板保留 `django.middleware.clickjacking.XFrameOptionsMiddleware` 并设 `X_FRAME_OPTIONS = 'SAMEORIGIN'`，无需移除中间件。只有跨站嵌入才需 `LAYUIX_IFRAME_CROSS_ORIGIN = True`（配合 `SameSite=None`）并自行评估点击劫持风险。
>
> ⚠️ **关键提醒**：`AUTH_USER_MODEL` 必须在项目创建之初就设置好，中途切换会导致数据库迁移问题。

#### Step 2: 配置 urls.py

django-layuix 使用自定义的 `LayuiAdminSite`（即 `layui_admin_site`）替代 Django 默认的 `admin.site`。当 `'django_layuix'` 在 `INSTALLED_APPS` 中时，Django 启动时会自动将 `admin.site` 替换为 `layui_admin_site`。

```python
# urls.py

# ✅ 方式一：使用 admin.site（推荐，最简单）
from django.contrib import admin
from django.urls import path

urlpatterns = [
    path('admin/', admin.site.urls),  # 实际指向 layui_admin_site.urls
]

# ✅ 方式二：显式使用 layui_admin_site（更明确）
# from django_layuix.admin import layui_admin_site
# urlpatterns = [
#     path('admin/', layui_admin_site.urls),
# ]
```

> **⚠️ 重要提示**：如果遇到 `/admin/api/rbac/userinfo/` 404 错误，请检查：
> - [ ] `INSTALLED_APPS` 中包含 `'django_layuix'` 和 `'django_layuix.rbac'`
> - [ ] 已运行 `python manage.py migrate`
> - [ ] 已运行 `python manage.py init_menu`
> - [ ] 重启服务器并清除浏览器缓存 (Ctrl+F5)

> 💡 角色继承、SSD、数据范围与 ABAC 的说明见 [RBAC3 权限体系使用指南](docs/RBAC3_GUIDE.md)、[ABAC 表达式权限使用指南](docs/ABAC_GUIDE.md)，更多入口见 [文档索引](docs/DOCS_INDEX.md)。

#### Step 3: 初始化数据库

运行迁移命令创建数据表，然后初始化默认数据。示例默认 SQLite；MySQL 需设置 `LAYUIX_DB_ENGINE=django.db.backends.mysql` 并安装 `mysqlclient`（`[mysql]` extra），PostgreSQL 需设置 `LAYUIX_DB_ENGINE=django.db.backends.postgresql` 并安装 `psycopg[binary]`（`[postgresql]` extra），连接参数统一通过 `LAYUIX_DB_*` 环境变量配置，参见 example/.env.example。

`example/myproject/settings.py` 会自动轻量加载 `example/.env`（不引入新依赖，也不覆盖已存在的进程环境变量）；将 `example/.env.example` 复制为 `example/.env` 填写本地连接信息即可。非 SQLite 引擎必须提供 `LAYUIX_DB_NAME`，否则启动时抛出 `ImproperlyConfigured`；SQLite 库名固定为 `db.sqlite3`。

```bash
# 创建数据库表（用户、菜单、角色、权限、系统配置等）
python manage.py makemigrations
python manage.py migrate

# 初始化默认菜单、角色、权限、系统配置（仅首次运行）
python manage.py init_menu

# 需要同步创建测试数据的也可以执行以下命令
python manage.py init_data

# 演示应用（商品分类/商品/订单）需要单独初始化示例数据
python manage.py init_demo_data

# 一键初始化全部权限示例（继承/SSD/Scope/组织节点/ABAC/demo app）
python manage.py init_permission_demo
```

> 升级到 3.1.52 后请再次运行 `python manage.py init_menu`：它会幂等注册 `server:terminal_shell` 按钮权限；已有角色不会自动获得新权限，管理员需在「角色管理」中重新分配。

`init_menu` 命令会自动创建：

| 数据类型 | 创建内容 | 说明 |
|---------|---------|------|
| **默认菜单** | 权限管理、组织人事、系统管理、运维管理、数据管理 | 包含菜单/角色/用户、部门/岗位/职级/调岗审批、个人中心/操作日志/系统配置/消息推送/插件依赖、服务器/AI 能力、字典/地区/会员等级 |
| **按钮权限** | 34 个显式业务按钮 + 91 项真实权限目录项 | `init_menu` 显式创建 34 个业务按钮（含 `server:terminal_shell`）；`register_page_permissions` 仅注册实际鉴权码与页面权限码 |
| **管理员角色** | `管理员` | 绑定所有菜单和按钮权限 |
| **注册角色** | `注册用户` | 仅个人中心权限（前端注册用户默认绑定） |
| **系统配置** | 18 个配置项 | 系统信息、Logo、登录背景、首页卡片/链接、RBAC 策略、邮箱配置、开放注册开关等 |

> 统计口径：仅安装库并执行 `init_menu` 后，`Menu` 表 154 条；同时启用 `example/store` 与 `example/permission_demo` 时为 173 条。权限目录 93 条（2 个目录节点 + 91 个实际权限项）；显式业务按钮 34 个；系统配置 18 项。

#### Step 4: 创建管理员账号

```bash
python manage.py createsuperuser
# 输入用户名: admin
# 输入邮箱: admin@example.com
# 输入密码: admin123 (或其他强密码)
# 再次输入密码确认
```

#### Step 5: 启动并验证

> 首次启动或换新数据库时，必须先执行 `python manage.py migrate` 创建 `django_session` 等系统表，再执行 `python manage.py init_menu`。未迁移直接访问 `/admin/` 会因缺少会话表无法登录；当前版本中间件已降级为匿名请求，不再让 `/favicon.ico` 等静态资源也返回 500。

```bash
# 启动开发服务器（仅验证页面）
python manage.py runserver

# 后台终端：任选支持 WebSocket 的 ASGI 服务器，同端口提供 HTTP + WS
daphne -b 0.0.0.0 -p 8000 myproject.asgi:application
# 或：uvicorn myproject.asgi:application --host 0.0.0.0 --port 8000

# 定时任务：仅启用 ARQ 时需要，与 Web 进程并行常驻
python -m arq myproject.arq_worker.WorkerSettings
```

> 后台终端依赖 `ASGI_APPLICATION` 指向的 `ProtocolTypeRouter`，代码不绑定具体 ASGI 服务器。Daphne 是 ops extra 提供的默认示例；Uvicorn、Hypercorn、Granian、Gunicorn + UvicornWorker 也可承载终端 WebSocket。Django 原生 `runserver` 不提供 WebSocket；本地开发若想在 `runserver` 下使用终端，需在 `INSTALLED_APPS` 中把 `daphne` 放在靠前位置（至少早于 `django.contrib.staticfiles`），Daphne 会覆盖 `runserver` 为 ASGI 模式。示例工程默认 `DEBUG=0`，但 `example/myproject/urls.py` 会在本地直接托管源码静态文件，因此 `runserver` 下 CSS/JS 可正常加载。

**启动矩阵**（按实际启用的能力选择进程，旧 webssh 独立服务不再需要）：

| 能力 | 需要的命令 | 说明 |
|------|------|------|
| 常规页面、服务器管理、批量执行、日志查看 | `python manage.py runserver`（开发验证）或任意 ASGI/WSGI 服务器 | 不涉及 WebSocket |
| 后台交互终端（SSH） | Daphne / Uvicorn / Hypercorn / Granian / Gunicorn + UvicornWorker 启动 `myproject.asgi:application` | 任选支持 WebSocket 的 ASGI 服务器；同端口提供 HTTP + WS，终端 SSH 由 Channels Consumer + Paramiko 承载。Gunicorn 默认 WSGI worker 与 uWSGI WSGI 模式不支持 |
| 定时任务（ARQ） | 另起 `python -m arq myproject.arq_worker.WorkerSettings` | worker **只负责定时任务**，与 Web 进程并行常驻；项目内没有 `myproject/arq_worker.py` 时需先按 [文档](docs/OPS_AI_INTEGRATION.md) 第 9.4 节创建，否则定时任务不会执行 |
| 旧 webssh 独立服务 | **不需要** | 3.1.53 起已移除 `/webssh/` 代理路由、依赖与配置，不要再启动独立 WS 进程 |

> 同时启用终端与定时任务时：ASGI Web 进程与 arq worker 各起一个进程、互不替代。示例工程已提供 `example/myproject/arq_worker.py`；实际项目若没有该文件，按 [运维监控与 AI 集成指南](docs/OPS_AI_INTEGRATION.md) 第 9.4 节创建后再启动 worker，定时任务才会生效。

**服务器选型对比**

| 场景 | 推荐方式 | 后台终端 | 说明 |
|------|---------|---------|------|
| 纯同步项目 | Gunicorn（默认 WSGI worker）或 uWSGI + Nginx 反代 | 不支持 | WSGI 服务器不承载 WebSocket；普通页面、RBAC、服务器管理、批量执行和日志查看均可正常使用 |
| 需要 WebSocket / 异步 | Daphne、Uvicorn、Hypercorn、Granian 或 Gunicorn + UvicornWorker + Nginx 反代 | 支持 | 必须启动 `myproject.asgi:application`；Nginx 需转发 `Upgrade` / `Connection` 头 |
| 本地开发 | `python manage.py runserver`，并在 `INSTALLED_APPS` 前置 `daphne` | 支持 | Daphne 覆盖 Django 的 `runserver` 命令为 ASGI 模式，保留自动重载；不要用于生产 |

纯同步部署示例（无后台终端）：

```bash
gunicorn myproject.wsgi:application -b 0.0.0.0:8000
# 或
uwsgi --http :8000 --module myproject.wsgi:application
```

本地开发启用 ASGI `runserver`：

```python
INSTALLED_APPS = [
    'daphne',  # 放在靠前位置，至少早于 django.contrib.staticfiles
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ops',
    # ...
]
```

```bash
python manage.py runserver
```

**正式部署安全清单**：

- 静态文件：设 `LAYUIX_SERVE_STATIC=0`（示例工程会据此关闭 Django 对源码静态目录的直接托管），执行 `python manage.py collectstatic --noinput`，由 Nginx/Apache 等 Web 服务器托管 `STATIC_ROOT`。
- AI Base URL：默认禁止私网/本机/云元数据地址，生产环境保持 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=False`；该开关仅为本机联调测试用途。
- 反向代理：默认只信 `REMOTE_ADDR`，不采信客户端自报的 `X-Forwarded-For`。只有确实部署在反向代理之后，才设置 `LAYUIX_TRUST_X_FORWARDED_FOR=True`，并把代理出口 IP 写入 `LAYUIX_TRUSTED_PROXY_IPS`（逗号分隔或序列）；不要把公网入口加进白名单。
- iframe：保留 `XFrameOptionsMiddleware` 并设 `X_FRAME_OPTIONS='SAMEORIGIN'` 支持同源嵌入；跨站嵌入才开启 `LAYUIX_IFRAME_CROSS_ORIGIN=True`。

访问 http://127.0.0.1:8000/admin/ ，使用刚创建的管理员账号登录即可看到完整的 Layui 后台管理系统。

**验证清单**：
- [ ] 登录页面显示 Layui 风格界面
- [ ] 登录后左侧菜单正常显示（权限管理、系统管理等）
- [ ] 控制台无 `/admin/api/rbac/userinfo/` 404 错误
- [ ] Dashboard 仪表盘正常加载
- [ ] 用户信息（头像、昵称）正确显示

### 3. 高级配置

#### 4.1 settings.py 配置（默认值）

```python
# settings.py
LAYUI_CONFIG = {
    # 系统信息
    'system_name': 'Django Layuix Admin',
    'system_version': '3.1.172',        # 系统版本号（显示在侧边栏）
    'system_description': '',          # 系统描述（显示在登录页）

    # Logo
    'logo_url': '',                    # 自定义 Logo URL（设置后替换图标）
    'logo_icon': 'layui-icon-code-circle',  # Layui 图标类名

    # 登录页面背景（三选一，通过 login_bg_type 切换）
    #   type='gradient'  → 使用 login_bg_value（CSS渐变值）+ ✨ 粒子动画叠加
    #   type='color'     → 使用 login_bg_value（纯色值，如 #1a1a2e）+ 无粒子
    #   type='image'     → 使用 login_bg_image（图片URL）+ 无粒子
    #   其他/空值        → 默认深色渐变 + ✨ 粒子动画（不做处理）
    'login_bg_type': 'gradient',       # gradient / color / image（字符串，仅此3个值有效）
    'login_bg_value': 'linear-gradient(135deg, #2d3a4b 0%, #1a1a2e 100%)',
    'login_bg_image': '',              # 背景图片 URL（仅当 type=image 且有值时生效）

    # 前端项目
    'frontend_url': '',                # 前端项目 URL（顶部"查看站点"按钮）

    # 版权信息
    'copyright': '',

    # 首页自定义快速链接（与 init_menu 落库默认值一致）
    'home_quick_links': [
        {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
        {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
        {'name': 'GitHub', 'icon': 'layui-icon-github', 'url': 'https://github.com/likangcai/django-layuix'},
        {'name': 'Gitee', 'icon': 'layui-icon-gitee', 'url': 'https://gitee.com/yingzi_shadow/django-layuix'},
    ],

    # 首页统计卡片（与 init_menu 落库默认值一致）
    'home_stats_cards': [
        {'title': '系统用户', 'icon': 'layui-icon-user', 'color': '#1E9FFF', 'api_field': 'user_count'},
        {'title': '系统角色', 'icon': 'layui-icon-template-1', 'color': '#5FB878', 'api_field': 'role_count'},
        {'title': '菜单数量', 'icon': 'layui-icon-app', 'color': '#FFB800', 'api_field': 'menu_count'},
        {'title': '操作日志', 'icon': 'layui-icon-log', 'color': '#FF5722', 'api_field': 'log_count'},
    ],

    # Layui 2.13.9+：是否从表单提交取值中排除 disabled 字段
    # 默认 false，保持项目历史行为
    'form_filter_disabled': False,
}

# 可选：自定义 Layui CDN
LAYUI_CDN = 'https://cdn.jsdelivr.net/npm/layui@2.13.9/dist/'

# 可选：自定义 Layui 版本
LAYUI_VERSION = '2.13.9'

# RBAC 策略（可被 SystemConfig 中同名键覆盖）
LAYUI_RBAC_MAX_ROLES_PER_USER = 0          # 每用户最多角色数，0 不限
LAYUI_RBAC_PREREQ_STRATEGY = 'auto_grant'  # auto_grant / reject
LAYUI_RBAC_DSD_STRATEGY = 'greedy'         # greedy / explicit
```

#### 4.2 操作日志配置（可选）

操作日志中间件默认记录 `/admin/api/rbac/` 和 `/admin/api/ops/` 下的 POST/PUT/DELETE 请求。

如果需要记录前端 API（如 Django + Vue3 前后端分离项目中的 `/api/` 接口），可在 `settings.py` 中配置：

```python
# settings.py
OPERATION_LOG = {
    # 需要记录的路径前缀（默认已包含 rbac 和 ops）
    'PREFIXES': ['/admin/api/rbac/', '/admin/api/ops/', '/api/'],

    # 需要忽略的路径关键字（高频非业务接口）
    'IGNORE_KEYWORDS': ['login', 'logout', 'register', 'upload', 'system/info', 'system/config', 'stats'],

    # 需要排除的路径前缀（优先级高于 PREFIXES，如公开 API）
    'EXCLUDE_PREFIXES': ['/api/public/', '/api/health/'],
}
```

#### 4.3 系统配置（数据库动态管理）

安装 RBAC 后，可在后台「系统管理 → 系统配置」页面动态管理系统参数，**修改后实时生效，无需重启服务**。

**配置优先级：** 后台显式修改的数据库值 > `settings.LAYUI_CONFIG`（DB 仍为默认值时）> 库默认值。详见 [配置项参考](docs/CONFIG_REFERENCE.md) 第 1.1 节

**业务逻辑说明：**

1. **默认值**：`django_layuix/rbac/defaults.py` 中定义的初始值，由 `apps.py` 与 `init_menu` 共同引用
2. **settings.py 配置**：开发者在项目中自定义的默认值
3. **数据库配置**：后台显式改过的值（`is_default=False`）优先；未修改、仍为库默认值（`is_default=True`）时由 settings 决定

**工作流程：**
- 用户登录时，系统首先从 `settings.LAYUI_CONFIG` 读取默认配置
- 然后查询数据库 `sys_config` 表：后台显式改过的值覆盖 settings；若 DB 仍是库默认值而 settings 有显式配置，则保留 settings 的值
- 最终将合并后的配置传递给前端模板

**示例场景：**
```python
# settings.py 中配置
LAYUI_CONFIG = {
    'home_quick_links': [
        {'name': '个人中心', 'icon': 'layui-icon-user', 'url': '/static/layui/pages/profile.html'},
    ],
}

# 数据库中 sys_config 表配置（通过后台界面修改）
key: home_quick_links
value: '[{"name":"仪表盘","icon":"layui-icon-home","url":"/static/layui/pages/dashboard.html"}]'

# 最终生效的是数据库中的配置（仪表盘链接）
```

**支持的配置类型：** 字符串、整数、布尔、JSON、URL、图片、颜色、文本。

**重要提示：**
- 使用 `python manage.py init_menu --force` 会重置所有系统配置为代码中的默认值
- 如需保留自定义配置，请避免使用 `--force` 参数，或直接在后台界面修改

| 配置键 | 说明 | 默认值 |
|--------|------|--------|
| `system_name` | 系统名称（标题栏 + 侧边栏） | Django Layuix Admin |
| `system_version` | 版本号 | 包版本（当前 3.1.172） |
| `system_description` | 系统描述 | （空） |
| `logo_icon` | 侧边栏 Logo 图标类名 | layui-icon-code-circle |
| `logo_url` | 侧边栏 Logo 图片 URL | （空） |
| `favicon_url` | 浏览器标签页图标 URL | （空） |
| `copyright` | 版权信息 | （空） |
| `frontend_url` | "查看站点"按钮跳转地址 | （空） |
| `login_bg_type` | 登录背景类型 | gradient |
| `login_bg_value` | 登录背景渐变/颜色值 | 深色渐变 |
| `login_bg_image` | 登录背景图片 URL | （空） |
| `home_stats_cards` | 首页统计卡片（JSON） | 用户/角色/菜单/日志 4 项 |
| `home_quick_links` | 首页快捷链接（JSON） | Django/Layui/GitHub/Gitee 4 项 |
| `rbac_max_roles_per_user` | 每用户最多角色数 | 0（不限） |
| `rbac_prerequisite_strategy` | 前置角色策略 | auto_grant |
| `rbac_dsd_strategy` | DSD 激活策略 | greedy |
| `mail_config` | 邮箱推送配置（JSON） | 见下方示例 |
| `allow_registration` | 是否开放前端注册 | `false` |

**邮箱配置示例**（系统管理 → 系统配置 → `mail_config`，类型选 JSON）：

```json
{
  "host": "smtp.example.com",
  "port": 587,
  "username": "notify@example.com",
  "password": "请填写授权码或密码",
  "use_tls": true,
  "use_ssl": false,
  "default_from_email": "django-layuix <notify@example.com>"
}
```

其中 `default_from_email` 是消息推送邮箱渠道的默认发件人；渠道表单中的"发件人"为空时自动取该值。

独立的 settings 变量（不写入 `sys_config`）：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `LAYUI_CDN` | Layui 静态资源路径 | `/static/layui/lib/` |
| `LAYUI_VERSION` | Layui 版本 | 2.13.9 |
| `LAYUI_LANGUAGES` | 语言列表 | 简体中文 / English |
| `LAYUI_CONFIG.form_filter_disabled` | 表单取值是否排除 disabled 字段 | False |
| `LAYUI_RBAC_MAX_ROLES_PER_USER` | 每用户最多角色数（无 DB 配置时生效） | 0 |
| `LAYUI_RBAC_PREREQ_STRATEGY` | 前置角色策略（无 DB 配置时生效） | auto_grant |
| `LAYUI_RBAC_DSD_STRATEGY` | DSD 激活策略（无 DB 配置时生效） | greedy |
| `LAYUI_RBAC_AUTHENTICATORS` | 自定义认证器导入路径 | `[]` |
| `LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS` | 是否允许未注册权限码（不推荐） | False |
| `LAYUI_ALLOW_REGISTRATION` | 是否开放匿名注册接口 | False |
| `LAYUIX_DISABLE_API_ORIGIN_GUARD` | 禁用管理 API 跨站来源防护（不推荐） | False |
| `LAYUIX_API_ALLOWED_ORIGINS` | 管理 API 允许的来源主机白名单 | 未设置（使用 `ALLOWED_HOSTS`） |
| `LAYUIX_API_PREFIXES` | 应用来源防护的管理 API 路径前缀 | `['/admin/api/']` |
| `TOKEN_EXPIRE_SECONDS` | Token 有效期（秒） | 86400 |
| `LAYUI_JWT_ISSUER` | JWT `iss` 声明 | `django-layuix` |
| `LAYUIX_ALLOW_LEGACY_TOKEN` | 是否兼容升级前两段式 Token | True（库级兼容）；示例与配置模板显式设为 False |
| `LAYUIX_TOKEN_CACHE_PREFIX` | Token 状态缓存键前缀 | `layuix:auth:` |
| `LAYUI_ALLOW_QUERY_TOKEN` | 是否允许普通 API 通过 `?token=` 传 Token（不推荐） | False |
| `LAYUIX_SCOPE_HIERARCHY` | 数据作用域层级 | `[]` |
| `LAYUIX_SCOPE_TREE` | 数据作用域节点树 | `{}` |
| `OPERATION_LOG` | 操作日志前缀/忽略/排除规则 | 见 4.2 节 |
| `LAYUI_AI_*` | AI 日志分析配置 | 见 4.6 节 |
| `DJANGO_LAYUIX_THEMES` | 自定义主题定义 | 内置主题 |

ABAC 策略、组织节点、插件状态和前端 SDK 权限数据分别持久化在各自数据库表中，不属于 `sys_config` 项。

支持的配置类型：字符串、整数、布尔、JSON、URL、图片、颜色、文本。

#### 4.4 首页自定义快速链接

django-layuix 支持在首页仪表盘显示自定义快速链接，方便用户快速访问常用页面或外部网站。

**配置示例：**

```python
# settings.py
LAYUI_CONFIG = {
    # ... 其他配置 ...
    
    'home_quick_links': [
        # 内部页面（推荐）
        {'name': '个人中心', 'icon': 'layui-icon-user', 'url': '/static/layui/pages/profile.html'},
        {'name': '修改密码', 'icon': 'layui-icon-password', 'url': 'javascript:openChangePassword();'},
        {'name': '操作日志', 'icon': 'layui-icon-log', 'url': '/static/layui/pages/log.html'},
        {'name': '系统配置', 'icon': 'layui-icon-set', 'url': '/static/layui/pages/config.html'},
        
        # 外部链接
        {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
        {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
        {'name': 'GitHub', 'icon': 'layui-icon-github', 'url': 'https://github.com/likangcai/django-layuix'},
        {'name': 'Gitee', 'icon': 'layui-icon-gitee', 'url': 'https://gitee.com/yingzi_shadow/django-layuix'},
        
        # 自定义应用页面
        {'name': '商品管理', 'icon': 'layui-icon-cart-simple', 'url': '/store/product'},
        {'name': '订单管理', 'icon': 'layui-icon-form', 'url': '/store/order'},
        # {'name': '自定义页面', 'icon': 'layui-icon-app', 'url': '/custom-page/'},
    ],
}
```

**配置项说明：**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | ✅ | 链接显示名称 |
| `icon` | string | ✅ | Layui图标类名（如 `layui-icon-user`） |
| `url` | string | ✅ | 跳转地址（支持内部路径或外部URL） |

**支持的URL类型：**

1. **内部静态页面**：`/static/layui/pages/profile.html`
2. **内部路由**：`/store/product`（会自动在Tab中打开）
3. **JavaScript函数**：`javascript:openChangePassword();`
4. **外部链接**：`https://www.djangoproject.com/`（会在新窗口打开）

**常用Layui图标：**

- `layui-icon-user` - 用户
- `layui-icon-password` - 密码
- `layui-icon-log` - 日志
- `layui-icon-set` - 设置
- `layui-icon-website` - 网站
- `layui-icon-template` - 模板
- `layui-icon-github` - GitHub
- `layui-icon-cart-simple` - 购物车
- `layui-icon-form` - 表单
- `layui-icon-app` - 应用
- `layui-icon-component` - 组件
- `layui-icon-file` - 文件
- `layui-icon-chart` - 图表
- `layui-icon-chart-screen` - 数据大屏

**效果预览：**

配置后，首页仪表盘的“快捷入口”区域会显示您配置的链接卡片，点击即可快速跳转。

#### 4.5 国际化 (i18n) 支持

django-layuix 提供完整的中英文双语切换功能，包括前端界面和后端菜单。

**语言切换：**

1. 点击右上角头像进入 **个人中心**
2. 在 **基本信息** 标签页找到 **语言设置**
3. 选择 **简体中文** 或 **English**
4. 点击 **保存**，刷新页面后生效

**菜单多语言：**

在后台 **权限管理 → 菜单管理** 中可以为每个菜单配置多语言名称：
- **菜单名称（中文）**：必填，默认显示
- **英文名称**：选填，英文用户显示
- **简体中文**：选填，简体中文用户显示

系统会根据用户的语言偏好自动返回对应的菜单名称。如果某个语言的翻译缺失，会自动回退到中文名称。

**前端国际化开发：**

所有 HTML 页面中的文本都应使用 i18n 翻译函数：

```html
<!-- 方法一：data-i18n 属性 -->
<button data-i18n="common.save">保存</button>

<!-- 方法二：模板语法 -->
<script type="text/html" id="toolbarTpl">
    <button>{{ t('common.add') }}</button>
</script>

<!-- 方法三：JavaScript 调用 -->
<script>
var msg = t('common.success');
layer.msg(t('common.addSuccess'));
</script> 
```

详细的国际化开发指南请参考：[docs/I18N_GUIDE.md](docs/I18N_GUIDE.md)

### 5. 启用运维管理（可选）

如果需要服务器管理、SSH 终端与日志查看功能：

```bash
pip install django-layuix[ops]
```

如果还需要 AI 日志分析或 AI 相关功能：

```bash
pip install django-layuix[ai]
# 或一次安装全部可选能力
pip install django-layuix[all]
```

```python
# settings.py
INSTALLED_APPS = [
    'django_layuix',                    # 必须放在 django.contrib.admin 之前
    'django_layuix.rbac',               # RBAC 扩展（用户/角色/菜单管理）
    'django_layuix.ops',                # 运维管理扩展（服务器管理/AI分析）
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # ... 你的应用
]
```

> ops 模块的 API 路由会自动注册到 `/admin/api/ops/`，无需手动配置 urls.py。

安装后可在「菜单管理」中查看运维管理相关菜单项（服务器管理、操作日志）；AI 能力属于 AI 可选能力，模型配置、Skill 与 MCP 客户端在同一页面管理。

**功能说明：**
- **AI Skill**：支持官方 Agent Skills 的 `SKILL.md` 目录 ZIP、URL、本机目录导入；分类、版本、标签、创建人为独立字段。后台表单按字段与正文生成标准 `SKILL.md`，可编辑并上传 scripts/references/assets 等捆绑资源（含二进制），也可查看与管理包内文件，并手工新增/编辑/删除技能
- **MCP 服务**：分类、类型、工具列表与封面图标为独立字段，支持批量导入、导出与模板下载；请求头和环境变量不明文回传
- **服务器管理**：添加/编辑/删除服务器（SSH 连接信息）
- **连接测试**：一键测试 SSH 连接是否正常
- **日志查看**：远程查看服务器日志文件，支持自动刷新
- **命令执行**：单次命令执行（带危险命令拦截）

### 5.1 自定义应用菜单注册（无需修改库源码）

django-layuix 提供了手动注册菜单的 API，允许外部项目动态添加菜单，无需修改库源码。

> ⚠️ **推荐使用 `register_menus` 手动注册**，不要使用已废弃的 `auto_register_admin_apps`。
> 手动注册可以完全控制菜单结构、路径、图标和按钮权限，且避免孤儿菜单问题。

#### 方式一（推荐）：手动注册菜单 + API 路由

如果你的应用需要自定义前端页面（Layui 静态页面），需要完成**三步**：

**Step 1：创建 REST API 视图**

```python
# myapp/views_api.py
from django.views.decorators.csrf import csrf_exempt
from django_layuix.rbac.views import api_login_required, get_request_body, success_response, error_response
from .models import MyModel


@csrf_exempt
@api_login_required
def mymodel_list(request):
    """GET /admin/api/myapp/mymodel/ - 列表"""
    queryset = MyModel.objects.all().order_by('-id')
    total = queryset.count()
    # 分页...
    data = [{'id': m.id, 'name': m.name} for m in queryset]
    return success_response({'list': data, 'total': total})
```

**Step 2：注册 URL + 菜单（在 apps.py 中）**

```python
# myapp/urls.py
from django.urls import path
from . import views_api

urlpatterns = [
    path('mymodel/', views_api.mymodel_list, name='myapp_mymodel_list'),
    path('mymodel/create/', views_api.mymodel_create, name='myapp_mymodel_create'),
    path('mymodel/<int:pk>/', views_api.mymodel_detail, name='myapp_mymodel_detail'),
]
```

```python
# myapp/apps.py
from django.apps import AppConfig


class MyappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'myapp'
    verbose_name = '我的应用'

    def ready(self):
        try:
            from django_layuix.rbac.menu_registry import register_menus

            import myapp.admin  # noqa: F401

            # 注册菜单，path 指向 Layui 静态页面
            register_menus(
                menus_data=[
                    ('我的应用', 'layui-icon-app', '', 1, 10, None),
                    ('数据管理', 'layui-icon-table',
                     '/static/myapp/pages/mymodel.html', 2, 1, '我的应用'),
                ],
                buttons_data=[
                    ('新增数据', '数据管理', 'mymodel:add', 1),
                    ('编辑数据', '数据管理', 'mymodel:edit', 2),
                    ('删除数据', '数据管理', 'mymodel:delete', 3),
                ]
            )

            # ⚠️ 必须通过 site.get_urls 补丁注入到 admin site 内部
            self._register_api_urls()

        except Exception as e:
            print(f"Warning: Could not initialize myapp: {e}")

    def _register_api_urls(self):
        """注册 API 路由到 admin site 内部（不能写在项目级 urls.py）"""
        from django.contrib.admin import site
        from django.urls import path, include
        from . import urls as myapp_urls

        original_get_urls = site.get_urls

        def patched_get_urls():
            urls = original_get_urls()
            custom_urls = [
                path('api/myapp/', include((myapp_urls.urlpatterns, 'myapp'))),
            ]
            return custom_urls + urls

        site.get_urls = patched_get_urls
```

**Step 3：创建 Layui 前端页面**

前端页面放在 `myapp/static/myapp/pages/mymodel.html`，访问路径为 `/static/myapp/pages/mymodel.html`。

> **重要**：表格渲染必须使用 `url` 服务端分页模式，不要用 `data: list` + `page.count`，
> 否则分页总数显示不准确。

```javascript
// myapp/static/myapp/pages/mymodel.html 中的 table.render
tableIns = table.render({
    elem: '#mytable',
    url: '/admin/api/myapp/mymodel/',      // ✅ 服务端分页
    page: {limit: 10},
    parseData: function(res) {
        return {
            "code": res.code === 200 ? 0 : res.code,
            "count": res.data ? res.data.total : 0,
            "data": res.data ? res.data.list : []
        };
    },
    request: { pageName: 'page', limitName: 'page_size' },  // ✅ 参数映射
    cols: [[/* ... */]]
});
```

#### 方式二（可选）：JSON 声明菜单

菜单也可以用 JSON 文件声明，适合插件或外部 App 自包含配置：

- 加载器：`django_layuix/rbac/menu_declarative.py`
- 校验命令：`django_layuix/management/commands/menu_dry_run.py`
- 当前项目内置菜单文件：`example/menus.json`（从 `init_menu` 实际结果导出，已排除 `store` / `permission_demo` 演示数据）

JSON 声明无需额外依赖；不再支持 YAML 文件。

声明文件根节点支持 `menus`（别名 `menus_data` / `menu`）和 `buttons`（别名 `buttons_data` / `button`），另可带 `messages` / `i18n` / `translations` 文案段：

```json
{
  "menus": [
    {
      "name": "声明式示例",
      "icon": "layui-icon-app",
      "menu_type": 1,
      "sort": 10,
      "children": [
        {
          "name": "示例数据",
          "icon": "layui-icon-table",
          "path": "/static/myapp/pages/demo.html",
          "menu_type": 2,
          "sort": 1
        }
      ]
    }
  ],
  "buttons": [
    {"name": "新增示例数据", "parent": "示例数据", "permission": "myapp:add", "sort": 1}
  ],
  "messages": {
    "zh-hans": {"myapp.menu": "声明式示例"},
    "en": {"myapp.menu": "Declarative Demo"}
  }
}
```

菜单字段别名：`name/title/label`、`icon/layui_icon`、`path/url/route`、`sort/order/sort_order`、`children/submenus`、`parent/parent_name/parent_menu`；按钮字段别名：`name/title/label`、`parent/parent_menu/parent_name/menu`、`permission/code/perm`。加载器会校验名称重复、父子循环和 `menu_type` 取值。

**Step 1：先 dry-run 校验，不写数据库**

```bash
python manage.py menu_dry_run --file example/menus.json
python manage.py menu_dry_run --file example/menus.json --plugin-key myapp --json
```

**Step 2：在 `AppConfig.ready()` 中注册**

```python
from pathlib import Path
from django.apps import AppConfig
from django_layuix.rbac.menu_declarative import register_declarative_menus


class MyappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'myapp'

    def ready(self):
        register_declarative_menus(
            str(Path(__file__).resolve().parent / 'menus.json'),
            plugin_key='myapp',
            skip_existing=True,
        )
```

`load_declarative_menus(path)` 返回 `{'menus': [...], 'buttons': [...]}`。若手动传给底层 API，必须写成 `register_menus(menus_data=data['menus'], buttons_data=data['buttons'])`；不要写 `register_menus(**data)`。`register_declarative_menus` 会自动映射参数，并在存在 `messages` 时调用 `register_plugin_messages`。

**后台页面导入**：在“权限管理 → 菜单管理”工具栏点击“导入 JSON”（需 `menu:edit`），可上传 `.json` 文件或粘贴 JSON 文本。系统先调用 `POST /admin/api/rbac/menus/import/preview/` 做 dry-run 预览，确认后再调用 `POST /admin/api/rbac/menus/import/` 写库；导入只创建缺失项，不删除或覆盖已有菜单。仅支持 JSON，不支持 YAML。

#### 方式三：自动扫描（已废弃，不推荐）

> ⚠️ `auto_register_admin_apps` **已废弃**，不推荐使用。它创建的按钮权限在菜单重建后
> 会变为"孤儿菜单"（parent=None），且只能使用 Django admin 原生页面作为菜单路径，
> 无法利用 Layui 前端 CRUD 的优势。请使用方式一手动注册。

#### 参数说明

**menus_data 格式：** `(name, icon, path, menu_type, sort, parent_name)`

| 参数 | 说明 | 示例 |
|------|------|------|
| name | 菜单名称 | `'数据管理'` |
| icon | Layui图标类名 | `'layui-icon-table'` |
| path | 前端页面路径 | `'/static/myapp/pages/mymodel.html'` |
| menu_type | 1=目录, 2=菜单 | `2` |
| sort | 排序号 | `1` |
| parent_name | 父菜单名 | `'我的应用'` |

**buttons_data 格式：** `(btn_name, parent_menu_name, permission, sort)`

| 参数 | 说明 | 示例 |
|------|------|------|
| btn_name | 按钮名称 | `'新增数据'` |
| parent_menu_name | 所属菜单 | `'数据管理'` |
| permission | 权限标识 | `'mymodel:add'` |
| sort | 排序号 | `1` |

#### 常见问题

**❌ 菜单显示有了，但页面访问不到？**
检查 `path` 格式是否以 `/static/` 开头，且页面文件放在 `<app>/static/<app>/pages/` 目录下。

**❌ 按钮权限在菜单管理中显示为顶级菜单（孤儿菜单）？**
旧版 `auto_register_admin_apps` 创建的按钮在菜单重建后 parent 字段丢失。
解决方案：先删除孤儿按钮（`Menu.objects.filter(parent__isnull=True, menu_type=3).delete()`），
然后重启 Django 让 `register_menus` 重新创建。

**❌ API 路由返回登录页面？**
路由必须通过 `site.get_urls` 补丁注册到 admin site 内部，**不能**写在项目级 `urls.py` 中。

#### 完整示例代码

参考 `example/store/` 目录：

| 文件 | 说明 |
|------|------|
| `store/apps.py` | 菜单注册 + API 路由注册 |
| `store/views_api.py` | Category/Product/Order 三个模型的 CRUD API |
| `store/urls.py` | API 路由 |
| `store/admin.py` | Django admin 注册（精简） |
| `store/static/store/pages/*.html` | Layui 前端页面 |

详细文档请参考：[docs/MENU_EXTENSION_GUIDE.md](docs/MENU_EXTENSION_GUIDE.md)

### 6. 启用后台终端（3.1.52+）

服务器列表的「终端」按钮使用后台内完整交互 Shell：在后台打开新 Tab（`/static/layui/pages/server-terminal.html?id=<服务器ID>`），页面先申请 **60 秒有效且一次性消费**的票据，再连接 WebSocket 服务。3.1.54 起票据消费改为缓存原子标记（`add` 占位 + `delete`），并发握手只有一个请求能成功核销，避免同一票据被重放；主机、端口、用户名、密码与私钥都不进入 URL，凭据只在服务端解析。

权限分两级：

- `server:terminal`：连接测试、单机执行与批量执行等**白名单命令**能力；
- `server:terminal_shell`：完整交互式 Shell；票据 API 与 WebSocket Consumer 均强制校验该权限。

终端由 Django Channels Consumer + Paramiko 承载，通过 `ASGI_APPLICATION = 'myproject.asgi.application'` 暴露 WebSocket 路由。代码不绑定具体 ASGI 服务器，只要服务器支持 WebSocket 即可；Daphne 是 ops extra 提供的默认示例，同端口提供 HTTP 与 WebSocket，不需要另起独立 WS 进程：

```bash
# Daphne（ops extra 默认提供）
daphne -b 0.0.0.0 -p 8000 myproject.asgi:application

# Uvicorn（需自行安装 uvicorn[standard]）
uvicorn myproject.asgi:application --host 0.0.0.0 --port 8000

# Gunicorn + UvicornWorker（需自行安装 gunicorn 与 uvicorn）
gunicorn myproject.asgi:application -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000

# Hypercorn / Granian
hypercorn myproject.asgi:application --bind 0.0.0.0:8000
granian --interface asgi myproject.asgi:application --host 0.0.0.0 --port 8000
```

浏览器终端页使用包内本地 xterm 资源，不依赖公网 CDN；部署时需确保 `/static/layui/lib/xterm/xterm.js`、`xterm.css` 与 `addon-fit.js` 随静态文件一并发布。`LAYUIX_OPS_TERMINAL_WS_BASE_URL = ''` 时默认使用当前请求的 host 与协议（HTTP 用 `ws://`，HTTPS 用 `wss://`）生成 `ws_url`；WebSocket 握手缺少 `Origin` 头会被拒绝，同源按主机名放行，跨域部署还需显式配置 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`。详见 [运维监控与 AI 集成指南](docs/OPS_AI_INTEGRATION.md) 第 11 节。

### 6.1 旧终端兼容入口移除

旧独立终端跳转入口及配套系统配置**已移除，3.1.53 起不再保留兼容入口**。升级请注意：

1. 运行 `python manage.py init_menu` 幂等注册 `server:terminal_shell` 按钮权限；已有角色不会自动获得新权限，管理员需在「角色管理」中重新分配。
2. 后台终端 WebSocket 需以支持 WebSocket 的 ASGI 服务器启动（见上方命令）；Django 原生 `runserver` 不提供终端 WebSocket；本地开发需在 `INSTALLED_APPS` 前置 `daphne`，由 Daphne 覆盖为 ASGI `runserver`。
3. 发布包内本地 xterm 资源：`/static/layui/lib/xterm/xterm.js`、`xterm.css`、`addon-fit.js`，无需公网 CDN；正式部署请执行 `collectstatic` 并由 Web 服务器托管 `STATIC_ROOT`。

### 7. 启用 AI 日志分析（可选）

支持所有 **OpenAI 兼容协议**的服务（OpenAI、智谱AI、DeepSeek、通义千问、Moonshot 等）：

```bash
pip install django-layuix[ai]
```

**方式一：Web 界面配置（推荐）**

在后台菜单中打开「AI 模型配置」页面，选择预设或手动填写：

| 配置项 | 说明 |
|--------|------|
| API Key | 必填，各服务的 API 密钥 |
| API 地址 | OpenAI 可留空，其他服务需填写 Base URL |
| 模型名称 | 如 gpt-4o-mini、glm-4-flash 等 |

配置保存在数据库中，支持多配置管理和默认配置切换。

**💡 搜索提示：**
AI 模型配置页面支持**中英文厂商名称搜索**，可直接输入中文（如"智谱"、"通义"、"Kimi"）或英文（如"zhipu"、"qwen"、"moonshot"）进行过滤。

**方式二：settings.py 配置**

```python
LAYUI_AI_API_KEY = 'sk-xxx'           # API Key
LAYUI_AI_MODEL = 'gpt-4o-mini'        # 模型（默认 gpt-4o-mini）
LAYUI_AI_BASE_URL = ''                # API 地址（OpenAI 可留空）
```

> 两种方式可同时使用：Web 界面显式修改过的值优先级更高；若 DB 仍是默认值，则 settings.py 的显式配置生效。

> 🔒 **Base URL 安全**：默认拒绝私网、回环、链路本地、保留地址与云元数据地址（保存与请求前都会校验）。本机/容器测试需要 `http://127.0.0.1:8080/v1` 这类地址时，才设置 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True`（仅测试用途，生产不要开启）。

**常见服务配置示例：**

| 服务 | API 地址 | 模型 |
|------|---------|------|
| OpenAI | （留空） | gpt-4o-mini |
| 智谱AI | `https://open.bigmodel.cn/api/paas/v4` | glm-4-flash |
| DeepSeek | `https://api.deepseek.com/v1` | deepseek-chat |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | qwen-turbo |
| Moonshot | `https://api.moonshot.cn/v1` | moonshot-v1-8k |

在日志查看器中点击「AI 分析」按钮即可自动分析日志内容，输出包括：
- 日志概览（类型、时间范围、总体状态）
- 异常检测（错误、警告、异常模式）
- 根因分析
- 修复建议和命令

> 日志分析默认使用内置提示词；可在 `settings.py` 通过 `LAYUIX_AI_LOG_ANALYSIS_PROMPT` 覆盖，也可在页面“分析技能”中选择已启用 Skill，注入其提示词。输出 Token 上限优先取模型配置中的 `max_tokens`，未配置模型时回退 `LAYUIX_AI_ANALYSIS_MAX_TOKENS`。

---

## 运维自动化（可选 App `django_layuix.ops`）

启用方式：`INSTALLED_APPS` 加入 `django_layuix.ops`，安装 `pip install django-layuix[ops]`（含 `paramiko` / `arq` / `channels` / `daphne`）；完整终端还需以支持 WebSocket 的 ASGI 服务器启动，Daphne 只是默认示例。

| 能力 | 页面/API | 说明 |
|------|---------|------|
| SSH 凭据 | `/admin/api/ops/credentials/`、服务器表单 | 密码/私钥 Fernet 加密；`Server.credential_id` 可复用已启用凭据，API 与 Django admin 均可配置；掩码 `******` 表示不修改 |
| 批量执行 | `POST /admin/api/ops/batch-exec/` | 多主机并发（默认上限 10，可用 `LAYUIX_OPS_BATCH_MAX_WORKERS` 调整），body：`{"server_ids":[1,2],"command":"uptime","timeout":30}`；幂等不再按 10 秒时间桶去重 |
| 操作审计 | `/admin/api/ops/ssh-logs/`、详情页 | 记录操作人/主机/命令/退出码/耗时/批次；完整终端额外记录脱敏输入 transcript；列表截 200 字符显示，详情返回完整摘要 |
| 定时任务 | `/admin/api/ops/scheduled-commands/` | cron（5 段）+ 多主机；ARQ worker 每分钟动态轮询数据库，新建/修改任务无需重启 worker；3.1.54 起单个任务执行异常会记录日志并跳过，不影响同轮后续任务 |
| 监控平台 | `/admin/api/ops/monitor/list/` | 11 类预置模板、连通性探测、一键跳转 |

配置：

```python
# settings.py
LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000   # 审计输出摘要字符数，0 表示不截断
LAYUIX_ARQ_REDIS_URL = 'redis://127.0.0.1:6379/0'
LAYUIX_OPS_BATCH_MAX_SERVERS = 100     # 单次批量执行目标数
LAYUIX_OPS_BATCH_MAX_WORKERS = 10      # 批量执行并发数（硬上限 50）
LAYUIX_OPS_SSH_TIMEOUT_SECONDS = 30    # 命令执行默认超时
LAYUIX_OPS_SSH_CONNECT_TIMEOUT_SECONDS = 10
LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS = 10
LAYUIX_OPS_COMMAND_WHITELIST = True    # 命令白名单（关闭后退化为仅黑名单）
LAYUIX_OPS_ALLOWED_COMMANDS = ()       # 额外允许的命令名，逗号字符串或序列
LAYUIX_OPS_IDEMPOTENCY_TTL = 300       # 批量执行幂等结果缓存秒数（30-3600）
LAYUIX_OPS_LOG_ALLOWED_DIRS = '/var/log,/var/logs,/data/logs,/opt/logs'  # 日志查看目录白名单（默认不含 /home）
LAYUIX_OPS_SSH_OUTPUT_LIMIT = 1048576  # SSH 输出总字节上限（钳制 1024-10485760）
LAYUIX_OPS_TERMINAL_WS_BASE_URL = ''            # 留空时使用当前 host/协议生成 ws_url；可设为 wss://ops.example.com
LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS = 60     # 一次性终端票据有效期（秒，30-3600）
LAYUIX_OPS_TERMINAL_MAX_SECONDS = 3600          # 单个终端连接最长存活秒数
LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS = ()        # 额外放行的跨域 Origin；同源按主机名放行，缺 Origin 拒绝
```

生成加密密钥：

```bash
python manage.py generate_ops_key
export LAYUIX_OPS_FERNET_KEY='<生成的密钥>'
python manage.py encrypt_ops_credentials --dry-run
python manage.py encrypt_ops_credentials
```

> **为什么审计输出要截断**：SSH 命令输出可能极大（`cat` 大文件、`find /`、日志 tail），全量入库会撑爆审计表并拖慢列表查询；摘要也减少密码/令牌回显的泄露面。审计的目标是"谁在何时执行了什么命令、结果如何"，不是完整输出归档。默认 2000 字符，可通过 `LAYUIX_OPS_AUDIT_OUTPUT_LIMIT=0` 关闭截断（需自行评估存储与合规风险）。

ARQ worker 启动（仅定时任务需要，不提供 HTTP 或终端 WebSocket）：

```python
# myproject/arq_worker.py
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')

import django

django.setup()

from django_layuix.integrations.arq import build_worker_settings

WorkerSettings = build_worker_settings()
```

```bash
python -m arq myproject.arq_worker.WorkerSettings
```

> **若项目里还没有 `myproject/arq_worker.py`，必须按上面内容创建，定时任务才会生效**；只运行 ASGI Web 进程不会执行任何定时命令。worker 只负责 ARQ 定时任务，不替代 ASGI 服务器提供的 HTTP / WS / 后台终端 SSH，也不需要旧 webssh 服务。

详见 [运维监控与 AI 集成指南](docs/OPS_AI_INTEGRATION.md) 第 9 节。

> 依赖与结构：`arq` 已在 `pyproject.toml` 的 `ops` / `all` extras 中声明并写入 `uv.lock`，`pip install django-layuix[ops]` 会一并安装；`ops/views.py` 已按职责拆分为 `server_views` / `command_views` / `audit_views` / `credential_views` / `scheduled_views` / `monitor_views` / `common_views`，安全校验收敛到 `ops/security.py`，`views.py` 仅为兼容 re-export，既有导入路径不变。插件依赖校验的重复「缺少依赖」提示也已修复。

### 行为与安全配置（settings.py，需重启）

```python
# 登录失败限流（默认开启：5 次/300 秒）
LAYUIX_LOGIN_THROTTLE = True
LAYUIX_LOGIN_MAX_ATTEMPTS = 5
LAYUIX_LOGIN_LOCK_SECONDS = 300
LAYUIX_TRUST_X_FORWARDED_FOR = False   # 默认只信 REMOTE_ADDR，不采信 XFF
LAYUIX_TRUSTED_PROXY_IPS = ()          # 仅当上面开关为 True 且 REMOTE_ADDR 命中此白名单才取 XFF 首段

# iframe 与 CSRF
X_FRAME_OPTIONS = 'SAMEORIGIN'         # 保留 XFrameOptionsMiddleware，同源 iframe 可正常嵌入
LAYUIX_IFRAME_CROSS_ORIGIN = False     # 跨站 iframe 才开启（自动补 Secure）
LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES = False

# AI Base URL
LAYUIX_AI_ALLOW_PRIVATE_BASE_URL = False  # 默认禁止私网/本机地址；仅测试用途才开启

# 多租户 / OIDC
LAYUIX_ENABLE_MULTI_TENANT = False  # 四套 settings 模板默认读取同名环境变量（1 开启、0 关闭），修改后需重启
LAYUI_PUBLIC_BASE_URL = ''             # OIDC 对外访问地址

# 审计输出摘要长度（0 表示不截断）
LAYUIX_OPS_AUDIT_OUTPUT_LIMIT = 2000
```

完整配置项清单、默认值与文档覆盖状态见 [配置项参考](docs/CONFIG_REFERENCE.md)。展示类配置的优先级规则见该文档第 1.1 节。

## 工作原理

django-layuix 利用 Django 的模板覆盖机制。通过将包放在 `INSTALLED_APPS` 中 `django.contrib.admin` 之前，Django 的模板加载器会优先查找 `django_layuix/templates/admin/` 中的模板，从而有效替换默认的 Admin 模板。

### 自动注册机制

`django_layuix.rbac` 的 `AppConfig.ready()` 会自动完成以下操作，用户无需手动配置：

1. **INSTALLED_APPS**：自动注入 `django_layuix`
2. **LocaleMiddleware**：自动注入国际化中间件
3. **模板目录**：自动注册模板覆盖目录
4. **静态文件**：自动注册静态文件查找器
5. **模板标签**：自动注册 `layui_tags` 模板标签库
6. **API 路由**：自动注册 `/admin/api/rbac/` 路由
7. **Ops 路由**：自动注册 `/admin/api/ops/` 路由（如果 ops 模块已安装）

### 模板覆盖链

```
django_layuix/templates/admin/base.html      → 主布局（Layui）
django_layuix/templates/admin/base_site.html  → 站点布局
django_layuix/templates/admin/login.html      → 登录页面
django_layuix/templates/admin/index.html      → 仪表盘（Tab 布局 + iframe）
django_layuix/templates/admin/change_list.html → 模型列表页
django_layuix/templates/admin/change_form.html → 模型编辑页
```

---

## 模板标签

通过 `{% load layui_tags %}` 可以使用以下模板标签：

| 标签 | 说明 |
|------|------|
| `{% system_name %}` | 系统名称 |
| `{% system_version %}` | 系统版本 |
| `{% system_description %}` | 系统描述 |
| `{% logo_url %}` | Logo URL |
| `{% favicon_url %}` | Favicon URL |
| `{% logo_icon %}` | Logo 图标类名 |
| `{% layui_cdn %}` | Layui CDN 地址 |
| `{% layui_version %}` | Layui 版本号 |
| `{% frontend_url %}` | 前端项目 URL |
| `{% login_bg_type %}` | 登录背景类型（gradient/color/image，仅3个值有效） |
| `{% login_bg_value %}` | 登录背景值（渐变/颜色CSS值，type为gradient或color时使用） |
| `{% login_bg_image %}` | 登录背景图片URL（**仅当 type=image 且有值时生效**） |

> **登录页背景业务规则（5条）：**
> 1. `type='gradient'` → 深色渐变 + ✨ 粒子飘动（默认，最炫酷）
> 2. `type='color'` + value有值 → 纯颜色值 + 无粒子（简洁清爽）
> 3. `type='image'` + image有值 → 全屏图片 + 无粒子（自定义图片）
> 4. type 必须是字符串，且只能是 gradient / color / image 之一
> 5. 异常值/空值/条件不满足 → 默认深色渐变 + ✨ 粒子飘动
| `{% copyright_text %}` | 版权信息 |
| `{% layui_config key default %}` | 根据键获取配置值 |

---

## RBAC 模型

使用 RBAC 扩展（`django_layuix.rbac`）时，提供以下模型：

| 模型 | 表名 | 说明 |
|------|------|------|
| **Menu** | `sys_menu` | 树形结构菜单，支持目录/菜单/按钮三种类型，含图标、排序、可见性、权限标识 |
| **Role** | `sys_role` | 角色管理，支持菜单权限绑定，系统内置角色保护 |
| **UserProfile** | `sys_user` | 扩展用户模型，含昵称、手机号、头像、主题、自定义主题变量、语言偏好 |
| **OperationLog** | `sys_operation_log` | 自动记录用户操作日志 |
| **SystemConfig** | `sys_config` | 系统配置键值对，支持多种值类型 |

### Menu 模型字段详解

| 字段名 | 类型 | 必填 | 说明 | 示例 |
|--------|------|------|------|------|
| `name` | CharField(50) | ✅ | 菜单名称（中文） | `'菜单管理'` |
| `name_en` | CharField(50) | ❌ | 英文名称（国际化） | `'Menu Management'` |
| `name_zh_hans` | CharField(50) | ❌ | 简体中文名称 | `'菜单管理'` |
| `icon` | CharField(50) | ❌ | Layui 图标类名 | `'layui-icon-menu-fill'` |
| `path` | CharField(200) | ⚠️ | 路由地址（**核心字段**） | `'/permission/menu'` |
| `component` | CharField(200) | ❌ | SPA 组件标识（需前端白名单映射） | `'/pages/menu.vue'` |
| `menu_type` | IntegerField | ✅ | 类型：1=目录, 2=菜单, 3=按钮 | `2` |
| `permission` | CharField(100) | ⚠️ | 权限标识（**按钮必填**） | `'menu:add'` |
| `sort` | IntegerField | ❌ | 排序号 | `1` |
| `visible` | BooleanField | ❌ | 是否显示 | `True` |
| `status` | BooleanField | ❌ | 是否启用 | `True` |

> 📖 **详细文档**: [权限系统使用指南](docs/PERMISSION_SYSTEM_GUIDE.md)
> - 权限标识命名规范
> - 前端权限控制示例
> - 实战案例：创建新业务模块
> - 常见问题解答

---

## 从 django-layui 升级

分发名已统一为 `django-layuix`，包名仍为 `django_layuix`。旧版本数据库中的应用标签为 `django_layui_rbac` / `django_layui_ops`，升级到新版本前请执行：

```bash
python manage.py rename_app_labels
python manage.py migrate
python manage.py init_menu
python manage.py collectstatic --noinput
```

该命令会同步更新 `django_migrations.app` 与 `django_content_type.app_label`，不会修改业务数据表。

## 数据权限（1.4.2+，可选）

业务模型只需声明 `SCOPE_FIELD` 并继承 `ScopedModelMixin`，即可按用户角色的 `scope_node/scope_depth` 过滤数据：

```python
from django.db import models
from django_layuix.rbac.scopes import ScopedModelMixin


class Order(ScopedModelMixin, models.Model):
    SCOPE_FIELD = 'owner'
    owner = models.CharField(max_length=100)
    title = models.CharField(max_length=100)
```

```python
orders = Order.objects.for_user(request.user)
```

未配置 `scope_node` 或未声明 `SCOPE_FIELD` 时，`for_user()` 返回原始查询集，行为与旧版本一致。

可选层级配置：

```python
LAYUIX_SCOPE_HIERARCHY = ['global', 'region', 'team']
LAYUIX_SCOPE_TREE = {
    'east_region': ['east_team_a', 'east_team_b'],
}
```

详细说明见 [RBAC3 权限体系使用指南](docs/RBAC3_GUIDE.md) 与 [ABAC 表达式权限使用指南](docs/ABAC_GUIDE.md)。

## 管理命令

### 库内置命令

| 命令 | 用途 | 常用参数 | 是否写库 |
|------|------|----------|----------|
| `init_menu` | 初始化菜单、角色、系统配置、内置字典与地区种子 | `--force`、`--fix-icons` | 是 |
| `init_data` | 在 `init_menu` 基础上创建 `admin/admin123` 并绑定管理员角色 | `--force` | 是 |
| `init_permission_demo` | 初始化角色继承、SSD、Scope、组织节点与 ABAC 示例 | `--show-password` | 是 |
| `init_demo_data` | 初始化 store 演示分类/商品/订单数据 | 无 | 是 |
| `load_regions` | 加载中国省/市/县/街道/村社区地区数据 | `--file`、`--truncate`、`--dry-run`、`--skip-streets`、`--include-villages` | 是，`--dry-run` 除外 |
| `repair_region_parents` | 按行政编码回填地区父子关系 | `--dry-run`、`--batch-size` | 是，`--dry-run` 除外 |
| `cleanup_expired_tokens` | 清理过期 Token 与缓存状态 | `--dry-run`、`--batch-size` | 是，`--dry-run` 除外 |
| `init_message_templates` | 初始化消息推送默认模板（markdown/html/text 各一个） | `--force` | 是 |
| `import_auth_users` | 从宿主旧用户表导入用户（密码哈希原样迁移、角色映射） | `--source-table`、`--role`、`--role-map`、`--dry-run`、`--skip-existing` | 是 |
| `generate_ops_key` | 生成运维凭据加密密钥（`LAYUIX_OPS_FERNET_KEY`） | 无 | 否 |
| `encrypt_ops_credentials` | 把存量明文 Server/Credential/MonitorPlatform 敏感字段加密（幂等） | `--dry-run`、`--rotate` | 是 |
| `install_plugin` | 安装并热加载插件（纯 Python 即时生效，含模型需迁移重启） | `<key>`、`<module_path>`、`--package` | 是 |
| `rename_app_labels` | 旧库升级：修正迁移记录与 ContentType 的 app label | 无 | 是 |
| `sync_db_comments` | 生成或写入数据库表/字段中文注释 | `--app-label`、`--output`、`--apply`、`--no-columns`、`--exclude-auto-created` | 仅 `--apply` 时 |
| `menu_dry_run` | 校验 JSON 菜单声明并输出预览 | `--file`（必填）、`--plugin-key`、`--json` | 否 |

### 示例项目命令

| 命令 | 用途 | 常用参数 | 是否写库 |
|------|------|----------|----------|
| `init_permission_demo_data` | 初始化 `permission_demo` 的 3 条示例订单 | 无 | 是 |
| `fix_store_menu_urls` | 修复 store 演示菜单路径为 Layui 静态页面 | 无 | 是 |
| `init_demo_data` | 初始化 store 演示分类/商品/订单数据 | 无 | 是 |

> 示例项目命令仅在把 `example/permission_demo` 或 `example/store` 加入 `INSTALLED_APPS` 后可用。

### 数据库中文注释

Django 5.0+ 支持在 ORM 模型中原生声明数据库注释：

```python
class Menu(models.Model):
    name = models.CharField(max_length=50, verbose_name='菜单名称', db_comment='菜单名称')

    class Meta:
        db_table = 'sys_menu'
        db_table_comment = '菜单表'
```

随后执行：

```bash
python manage.py makemigrations
python manage.py migrate
```

`sync_db_comments` 会优先读取 `db_table_comment` / `db_comment`；历史模型未声明时回退到 `help_text` / `verbose_name` / `field.name`。默认只生成 SQL/文档，不写数据库。

生成 SQL/文档文件（不写库）：

```bash
# 仅处理 RBAC app，输出到当前目录 db_comments.sql
python manage.py sync_db_comments --app-label django_layuix_rbac --output db_comments.sql

# 导出全部 app
python manage.py sync_db_comments --output db_comments.sql
```

生成文件并同时写入数据库：

```bash
python manage.py sync_db_comments --app-label django_layuix_rbac --output db_comments.sql --apply
```

也可以不加 `--output`，直接把 SQL 打印到终端并用 `--apply` 执行：

```bash
python manage.py sync_db_comments --apply
```

输出路径按当前工作目录解析：在 `example/` 目录执行时，`db_comments.sql` 位于 `example/db_comments.sql`。

MySQL/MariaDB 会从 `information_schema` 读取现有列定义，仅追加 `COMMENT`，避免 `MODIFY COLUMN` 破坏默认值、字符集和自增属性。JSON 列不保留 `information_schema` 返回的带字符集引导符默认值（如 MySQL 8.0.16 的 `_utf8mb4\'{}\'`），默认值仍由 Django `JSONField(default=dict)` 在应用层提供。SQLite 不支持原生注释，请使用 `--output` 导出 Markdown 对照表。

默认包含 Django 自动创建的中间表（如 `sys_role_menus`、`sys_user_roles`），并为常见关联表提供中文注释。如需排除这些表，可追加 `--exclude-auto-created`。

### 各命令用法

#### init_menu

初始化默认菜单、角色、系统配置、内置字典与地区种子。幂等，可重复执行。

```bash
python manage.py init_menu
python manage.py init_menu --force          # 强制重置菜单与系统配置为代码默认值
python manage.py init_menu --fix-icons      # 仅修复历史无效图标后立即退出
```

> `--force` 会重置 `system_version`、`logo_icon`、`home_stats_cards` 等系统配置。保留后台自定义配置时不要使用。
>
> 3.1.52 升级：普通 `init_menu` 也会幂等补齐 `server:terminal_shell` 按钮权限；新权限不会自动授予既有角色，管理员需在角色授权中重新分配。

#### init_data

在 `init_menu` 基础上创建 `admin/admin123` 并绑定管理员角色。适合本地快速体验。

```bash
python manage.py init_data
python manage.py init_data --force
```

已有 `admin` 用户时不会重复创建；`--force` 会透传给 `init_menu`。

#### init_permission_demo

一键初始化角色继承、SSD、Scope、组织节点、ABAC 策略与示例用户，并链式调用演示数据初始化。

```bash
python manage.py init_permission_demo
python manage.py init_permission_demo --show-password
```

该命令幂等，但每次执行都会把示例用户密码重置为预设测试密码；生产环境不要使用。

#### init_demo_data

初始化 `example/store` 的演示数据：6 个分类、18 个商品、20 个订单及订单项。

```bash
python manage.py init_demo_data
```

需要 `example.store` 已加入 `INSTALLED_APPS`。

#### load_regions

加载内置中国地区数据。默认导入 **44056** 条（省 34 + 地 333 + 县 2847 + 街道/乡镇 40842）；追加 `--include-villages` 才会加载 613792 条村/社区，总数达到 **657848**。`init_menu` 默认使用 44056 条，避免新安装一次性导入 61 万行。

| 参数 | 说明 |
|------|------|
| `--file` | 指定自定义地区种子 JSON |
| `--truncate` | 先清空地区表再导入，属于破坏性操作 |
| `--dry-run` | 仅统计，不写库 |
| `--skip-streets` | 只导入省/市/县 3214 条 |
| `--include-villages` | 包含村/社区，总计 657848 条 |

村/社区种子的 `sort` 使用完整行政编码（最大 `659012505508`），`Region.sort` 已使用 `BigIntegerField`，可避免 MySQL `INT` 溢出。

```bash
python manage.py load_regions --dry-run
python manage.py load_regions --skip-streets
python manage.py load_regions --include-villages
python manage.py load_regions --truncate --include-villages
python manage.py load_regions --file /path/to/regions.json
```

- `--truncate`：先清空地区表再导入，破坏性操作。
- `--skip-streets`：只导入省/市/县。
- `--include-villages`：包含村/社区。
- `--dry-run`：只校验和统计，不写库。

#### repair_region_parents

按行政编码回填 `Region.parent` 关系，适合历史地区数据父级缺失时修复。

```bash
python manage.py repair_region_parents --dry-run
python manage.py repair_region_parents --batch-size 5000
```

#### cleanup_expired_tokens

清理过期 `AuthToken` 与缓存状态。

```bash
python manage.py cleanup_expired_tokens --dry-run
python manage.py cleanup_expired_tokens --batch-size 1000
```

可配合 cron 或 Celery Beat 定时执行；详细说明见 [Token 认证指南](docs/TOKEN_AUTH_GUIDE.md)。

#### init_message_templates

单独补建消息推送默认模板（markdown / html / text 各一个），幂等，已存在的 code 会跳过。完整配置见 [消息推送指南](docs/MESSAGE_PUSH_GUIDE.md)。

```bash
python manage.py init_message_templates          # 已存在则跳过
python manage.py init_message_templates --force  # 已存在也更新为代码默认内容
```

`init_menu` 建库时已包含这 3 个模板；仅在模板被误删或需要重置时使用本命令。`--force` 会覆盖用户对默认模板的自定义修改。

#### generate_ops_key / encrypt_ops_credentials

运维凭据加密工具。先生成密钥并设为环境变量 `LAYUIX_OPS_FERNET_KEY`，再加密存量明文：

```bash
python manage.py generate_ops_key
export LAYUIX_OPS_FERNET_KEY='<上一步输出的密钥>'
python manage.py encrypt_ops_credentials --dry-run
python manage.py encrypt_ops_credentials
```

未配置密钥时，加密操作明确报错而不静默降级为明文；存量明文在读取时兼容，保存时自动加密。

主密钥与历史密钥优先读 settings `LAYUIX_OPS_FERNET_KEY` / `LAYUIX_OPS_FERNET_OLD_KEYS`，未配置时回退同名环境变量；密钥不落数据库。轮换时把旧密钥加入 `LAYUIX_OPS_FERNET_OLD_KEYS`（settings 可用列表/元组，环境变量用逗号分隔），再执行 `python manage.py encrypt_ops_credentials --rotate`。

#### import_auth_users

从宿主旧用户表导入用户到 `sys_user`，密码哈希原样迁移，支持角色映射。详见 [认证与权限桥接指南](docs/INTEGRATION_GUIDE.md) 第 10.1 节。

```bash
python manage.py import_auth_users --source-table auth_user --dry-run
python manage.py import_auth_users --source-table auth_user --role admin
python manage.py import_auth_users --source-table users_user --role-map 'is_staff=editor'
```

#### install_plugin

命令行安装并热加载插件。纯 Python 插件安装后即时生效；含 Django 模型或 `INSTALLED_APPS` 变更的插件需要执行 `migrate` 并重启服务。详见 [插件指南](docs/PLUGIN_GUIDE.md)。

```bash
python manage.py install_plugin my_plugin my_plugin.apps
python manage.py install_plugin my_plugin my_plugin.apps --package 'my-plugin==1.2.0'
```

- `key`：插件唯一标识；`module_path`：Python 模块导入路径
- `--package`：可选，先用当前解释器 `pip` 安装指定包/版本约束
- 命令输出会提示代码加载、菜单注册数量，以及是否需要 migrate 与重启

#### rename_app_labels

旧版 `django_layui` 迁移到 `django-layuix` 后执行，用于修正 `django_migrations.app` 与 `django_content_type.app_label`。

```bash
python manage.py rename_app_labels
python manage.py migrate
python manage.py init_menu
```

该命令不修改业务数据表，重复执行安全。

#### menu_dry_run

加载并校验 JSON 菜单声明，输出菜单树预览，不写数据库。真正写库请使用 `register_declarative_menus` 或在 `AppConfig.ready()` 中调用它；声明格式与字段别名见“5.1 方式二：JSON 声明菜单”。

```bash
python manage.py menu_dry_run --file example/menus.json
python manage.py menu_dry_run --file example/menus.json --plugin-key myapp --json
```

- `--file`：必填，菜单声明文件路径。
- `--plugin-key`：插件标识，仅用于 dry-run 摘要展示，不执行注册。
- `--json`：输出机器可读 JSON。

#### 示例项目命令

```bash
python manage.py init_permission_demo_data   # 初始化 permission_demo 的 3 条示例订单
python manage.py fix_store_menu_urls         # 修复 store 演示菜单路径
```

### init_data 命令详解

`init_data` 命令用于快速初始化系统数据，适合新项目快速上手：

```bash
# 执行初始化
python manage.py init_data
```

**执行效果：**

```
开始初始化系统数据...
  创建超级管理员...
    超级管理员创建成功
  创建系统内置角色...
    超级管理员角色创建成功
    注册用户角色创建成功
  创建基础菜单树...
    菜单创建: 权限管理
    菜单创建: 菜单管理
    菜单创建: 角色管理
    菜单创建: 用户管理
    菜单创建: 个人中心
    菜单创建: 系统监控
    菜单创建: 操作日志
    菜单创建: 系统信息
    菜单创建: 系统配置
    菜单创建: 运维管理
    菜单创建: 服务器管理
  关联角色菜单权限...
    超级管理员角色已关联所有菜单
    注册用户角色已关联个人中心
    超级管理员已绑定超级管理员角色
系统数据初始化完成!
超级管理员账号: admin / admin123
```

**创建的默认数据：**

| 类型 | 内容 | 说明 |
|------|------|------|
| **超级管理员** | `admin / admin123` | 内置超级管理员账号 |
| **角色** | 超级管理员、注册用户 | 两个内置角色 |
| **权限管理菜单** | 菜单管理、角色管理、用户管理 | 完整权限管理模块 |
| **系统监控菜单** | 操作日志、系统信息、系统配置 | 系统管理模块 |
| **运维管理菜单** | 服务器管理（含按钮权限） | 运维管理模块 |

> **注意**：命令具有幂等性，已存在的数据不会重复创建。

---

## API 接口

RBAC 模块提供以下 REST API（自动注册到 `/admin/api/rbac/`）：

| 接口 | 方法 | 说明 |
|------|------|------|
| `/admin/api/rbac/register/` | POST | 用户注册（无需登录，自动绑定注册角色） |
| `/admin/api/rbac/upload/image/` | POST | 通用图片上传（需登录，支持 JPG/PNG/GIF/WebP/ICO/SVG） |
| `/admin/api/rbac/system/info/` | GET | 系统信息（CPU/内存/磁盘/网络） |
| `/admin/api/rbac/system/config/` | GET | 系统配置 |
| `/admin/api/rbac/menus/tree/` | GET | 菜单树 |
| `/admin/api/rbac/roles/` | GET/POST | 角色列表/创建 |
| `/admin/api/rbac/users/` | GET | 用户列表 |
| `/admin/api/rbac/logs/` | GET | 操作日志 |
| `/admin/api/rbac/configs/` | GET | 系统配置列表 |

---

## 国际化

django-layuix 支持中英文双语，分两层实现：

1. **后端（Django i18n）**：模板中使用 `{% trans %}` 标签，API 文案使用 `gettext_lazy`/响应层统一翻译；翻译文件位于 `django_layuix/locale/zh_Hans/` 与 `django_layuix/locale/en/`
2. **前端（JS i18n）**：子页面通过 `t('key')` 函数和 `data-i18n` 属性实现动态翻译，翻译字典位于 `static/layui/js/i18n.js`

`LocaleMiddleware` 会自动注入，用户无需手动配置。

---

## 主题系统

### 浅色/深色/高对比度三套主题

> **版本**: 3.1.50+ | **更新**: 2026-12-09

django-layuix 内置浅色、深色、高对比度三套主题切换功能：

- **一键切换**：Header 右侧月亮/太阳图标按钮
- **全局同步**：Header、Sidebar、Tab栏、内容区域全部统一切换
- **自动保存**：用户偏好保存到数据库，下次登录自动应用
- **iframe 同步**：通过 postMessage 通知所有子页面同步主题
- **完整覆盖**：使用 `!important` 确保覆盖 Layui 默认样式

#### 颜色规范

| 组件 | 深色模式 | 浅色模式 |
|------|----------|----------|
| Header 背景 | `#1d1e22` | `#ffffff` |
| Sidebar 背景 | `#1a1b1f` | `#ffffff` |
| Tab 栏背景 | `#1d1e22` | `#f6f7f9` |
| Body 背景 | `#14161a` | `#f0f2f5` |
| 主文字颜色 | `#e5eaf3` | `#1f2329` |

高对比度主题使用独立 CSS 变量与样式文件，配色和切换方式详见 [THEME_SYSTEM_GUIDE.md](docs/THEME_SYSTEM_GUIDE.md)。

详细文档见 [THEME_SYSTEM_GUIDE.md](docs/THEME_SYSTEM_GUIDE.md)

---

## 环境要求

- **Python**：3.9–3.14（CI 实际验证 3.9–3.14；3.9/3.14 仅验证核心依赖）
- **Django**：4.2–6.1，需按 Python 版本选择兼容组合
- 推荐组合：Python 3.12/3.13 + Django 5.2/6.0/6.1；旧环境建议 Python 3.9 + Django 4.2 LTS；Python 3.14 建议 Django 6.0/6.1
- 核心依赖：`Django>=4.2,<7`、`httpx>=0.27`、`cryptography>=42.0.0`、`psutil>=5.9.0`、`Pillow>=9.0.0`、`openpyxl>=3.1.0`（Python < 3.11 另需 `tomli>=2.0`）；完整清单见 `pyproject.toml`

完整矩阵与兼容处理见 [COMPATIBILITY.md](docs/COMPATIBILITY.md)。

---

## 可选依赖

| 安装方式 | 命令 | 包含功能 |
|---------|------|---------|
| 基础 | `pip install django-layuix` | 权限管理 + 组织人事 + 数据管理 + Dashboard |
| 运维 | `pip install django-layuix[ops]` | 服务器管理、后台终端（`paramiko`/`arq`/`channels`/`daphne`；需支持 WebSocket 的 ASGI 服务器） |
| AI | `pip install django-layuix[ai]` | AI 日志分析或 AI 相关功能 |
| MySQL | `pip install "django-layuix[mysql]"` | MySQL 驱动 `mysqlclient`；与 `[all]` 可组合使用 |
| PostgreSQL | `pip install "django-layuix[postgresql]"` | PostgreSQL 驱动 `psycopg[binary]`；与 `[all]` 可组合使用 |
| 全部 | `pip install django-layuix[all]` | 基础 + 运维管理 + AI 相关功能 |
| 开发 | `pip install "django-layuix[all,dev,test]"` | 全部功能 + build + twine + 测试依赖（避免 dev extra 自引用本地包） |

源码开发时请合并为一次可编辑安装，避免同一本地包被普通模式和可编辑模式各安装一次：

```bash
python -m pip install -e ".[all,dev,test]"
```

---

## 三、功能开启对照表

| 层级 | 功能 | INSTALLED_APPS | 额外依赖 | 必需性 |
|------|------|---------------|---------|--------|
| L1 | **Layui 主题 / Admin 皮肤** | `django_layuix`（+ `LAYUI_CONFIG.theme_only=True`） | 无 | ✅ 最低要求 |
| L2 | **RBAC 引擎**（用户/角色/菜单/权限/Token/多租户/OAuth2/消息推送等） | 再加 `django_layuix.rbac` + `AUTH_USER_MODEL` | 无 | 🔵 按需 |
| L3 | 服务器管理 + 日志查看 + 批量执行 + ARQ 定时任务 | 再加 `django_layuix.ops` | `paramiko`/`arq`（`[ops]`） | 🔵 可选 |
| L3 | 后台内完整 Shell 终端 | 同上 + `server:terminal_shell` 权限 | `channels`/`daphne`/`paramiko`（`[ops]`）+ 支持 WebSocket 的 ASGI 服务器 | 🔵 可选 |
| L3 | AI 日志分析 / Skill ZIP 导入 | 再加 `django_layuix.ai`（无需 ops） | `openai`、`PyYAML`（`[ai]`）+ 配置 AI Key | 🔵 可选 |

> **说明**：
> - ✅ **最低要求**：只需皮肤时，`django_layuix` 单个 App 即可，无需 `AUTH_USER_MODEL` 切换、无需 `init_menu`
> - 🔵 **按需启用**：RBAC 是 L2 能力底座；`ops` 依赖 rbac，二者不能平级；AI 已拆为独立 `django_layuix.ai` App，`[ai]` 安装 openai 与 PyYAML 库并需启用该 App
> - 三级安装模型与各层职责详见 [安装层级与职责边界](docs/INSTALLATION_TIERS.md)
> - 完整安装命令：`pip install django-layuix[all]`（包含所有可选依赖）

---

## 四、详细文档索引

更多详细使用指南和最佳实践，请参考 `docs/` 目录下的文档。当前有效文档与历史归档说明见 [文档索引](docs/DOCS_INDEX.md)。

### 核心功能
- [首页自定义快速链接配置](docs/HOME_QUICK_LINKS_GUIDE.md) - 仪表盘的快速入口配置
- [数据管理模块指南](docs/DATA_MANAGEMENT_GUIDE.md) - 字典、地区、会员等级等通用数据模块
- [数据字典指南](docs/DATA_DICTIONARY_GUIDE.md) - 数据字典字段口径与使用约定
- [消息推送管理指南](docs/MESSAGE_PUSH_GUIDE.md) - 企微/钉钉/飞书/邮箱/Webhook/API 渠道配置与发送记录
- [异步任务集成示例](docs/ASYNC_TASK_EXAMPLES.md) - Celery/django-Q 集成与批量任务进度反馈
- [SPA 动态路由生成示例](docs/SPA_ROUTE_GENERATION.md) - Vue Router 从菜单数据生成动态路由
- [官方插件模板仓库约定](docs/PLUGIN_TEMPLATE_REPOSITORY.md) - 插件目录结构、manifest 与 i18n 注册
- [菜单扩展指南](docs/MENU_EXTENSION_GUIDE.md) - 如何添加自定义应用菜单
- [权限系统使用指南](docs/PERMISSION_SYSTEM_GUIDE.md) - RBAC 权限管理、字段说明、实战示例
- [RBAC3 权限体系使用指南](docs/RBAC3_GUIDE.md) - 角色继承、SSD/DSD 约束、前置角色与后端强制鉴权
- [权限示例应用](example/permission_demo/README.md) - 可复制的业务模型、API、菜单与 Layui 页面示例
- [前端权限 SDK 使用指南](docs/FRONTEND_SDK_GUIDE.md) - Vue/React 适配器、统一权限端点与 ABAC 调用
- [ABAC 表达式权限使用指南](docs/ABAC_GUIDE.md) - 策略语法、行级/字段级过滤与调试示例
- [前端组件与设计 Token 规范](docs/FRONTEND_COMPONENT_GUIDE.md) - 按钮、查询区、列表分页与弹窗统一规范
- [纯跨域 Token 认证指南](docs/TOKEN_AUTH_GUIDE.md) - Bearer Token 接入与分离前端对接
- [认证与权限桥接指南](docs/INTEGRATION_GUIDE.md) - 通用认证桥接、DRF 适配器与前后端分离接入
- [插件化扩展契约](docs/PLUGIN_GUIDE.md) - 插件注册、菜单/API、热插拔与依赖治理
- [发布流程说明](docs/RELEASE_GUIDE.md) - Tag 触发测试、构建与 PyPI 自动发布
- [AJAX Admin 使用指南](docs/AJAX_ADMIN_GUIDE.md) - AJAX 增强功能
- [国际化 (i18n) 使用指南](docs/I18N_GUIDE.md) - 中英文双语切换与多语言开发

### 高级特性
- [多租户隔离指南](docs/MULTI_TENANT_GUIDE.md) - 租户模型、上下文与隔离边界
- [OAuth2 / OIDC 服务端指南](docs/OAUTH2_GUIDE.md) - 授权流程、PKCE、discovery/JWKS 与 id_token
- [django-Q 集成指南](docs/DJANGO_Q_INTEGRATION.md) - django-Q 任务与批量任务进度看板
- [Channels 权限指南](docs/CHANNELS_PERMISSION_GUIDE.md) - WebSocket 握手鉴权与权限复核
- [多主题系统使用指南](docs/THEME_SYSTEM_GUIDE.md) - 浅色/深色/高对比度三套主题切换与定制
- [前台菜单可见性控制指南](docs/FRONTEND_MENU_GUIDE.md) - frontend_visible 前后台菜单独立控制

### 版本信息
- [版本兼容性说明](docs/COMPATIBILITY.md) - Python/Django 支持矩阵与升级建议
- [**更新日志 (CHANGELOG)**](docs/CHANGELOG.md) - 版本历史和更新记录

---

## 🆘 常见问题与故障排查

本章节汇总了用户在使用 django-layuix 时遇到的**高频问题**及解决方案。如果您遇到的问题未在此列出，请通过 [GitHub Issues](https://github.com/likangcai/django-layuix/issues) 或 [Gitee Issues](https://gitee.com/yingzi_shadow/django-layuix/issues) 提交。

---

### 🔴 问题 1：API 返回 404 错误

#### 症状
控制台显示以下错误：
```
Not Found: /admin/api/rbac/userinfo/
GET /admin/api/rbac/userinfo/ HTTP/1.1" 404 4356
```

页面在 `/admin/login/` 和 `/admin/` 之间循环重定向。

#### 原因
API 路由未正确注册。django-layuix 的 API 路由通过 `AppConfig.ready()` 自动注册，如果配置不正确会导致路由缺失。

#### 解决方案（按优先级排序）

**Step 1: 检查 INSTALLED_APPS**
```python
# settings.py
INSTALLED_APPS = [
    'django_layuix',           # ✅ 必须第一个（基础框架）
    'django_layuix.rbac',      # ✅ 必需！RBAC 引擎（提供 API 路由）
    'django.contrib.admin',
    'django.contrib.auth',
    # ... 其他应用
]
```

> **⚠️ 关键点**：
> - `'django_layuix'` 必须在 `django.contrib.admin` **之前**
> - 仅启用 L1 主题-only 时**不需要** `'django_layuix.rbac'`；启用 L2+ RBAC 能力时它才是必需底座
> - 缺少 `'django_layuix.rbac'` 且启用了 L2+ 页面时，用户信息、菜单与系统配置 API 将不可用

**Step 2: 执行数据库迁移**
```bash
# 创建数据库表（包含菜单、角色、用户、系统配置等）
python manage.py makemigrations
python manage.py migrate

# 初始化默认数据（仅首次运行）
python manage.py init_menu
```

**Step 3: 验证路由已注册**
```bash
python manage.py shell

>>> from django.urls import reverse
>>> reverse('rbac_user_info')
'/admin/api/rbac/userinfo/'  # ✅ 成功：路由已注册

# 如果报错 NoReverseMatch，说明路由未注册，返回 Step 1 检查配置
```

**Step 4: 重启服务器并清除缓存**
```bash
# 重启 Django 开发服务器
# 按 Ctrl+C 停止当前服务器
python manage.py runserver

# 浏览器中强制刷新（清除缓存）
# Windows/Linux: Ctrl + F5
# Mac: Cmd + Shift + R
```

**Step 5: 检查 urls.py 配置**
```python
# urls.py - 确保使用正确的 AdminSite
from django.contrib import admin
from django.urls import path

urlpatterns = [
    path('admin/', admin.site.urls),  # ✅ 正确（会被自动替换为 layui_admin_site）
]

# 或者显式使用（更明确）
# from django_layuix.admin import layui_admin_site
# urlpatterns = [
#     path('admin/', layui_admin_site.urls),
# ]
```

#### 快速诊断命令
```bash
# 一键检查所有配置项
python manage.py shell << 'EOF'
from django.conf import settings
from django.urls import reverse

print("=" * 60)
print("django-layuix 配置诊断报告")
print("=" * 60)

# 1. 检查 INSTALLED_APPS
print("\n[1] INSTALLED_APPS 检查:")
apps_to_check = ['django_layuix', 'django_layuix.rbac']
for app in apps_to_check:
    status = "✅" if app in settings.INSTALLED_APPS else "❌"
    print(f"  {status} {app}")

# 2. 检查 API 路由
print("\n[2] API 路由检查:")
try:
    url = reverse('rbac_user_info')
    print(f"  ✅ /admin/api/rbac/userinfo/ -> {url}")
except Exception as e:
    print(f"  ❌ 路由未注册: {e}")

try:
    url = reverse('rbac_menu_tree')
    print(f"  ✅ /admin/api/rbac/menus/tree/ -> {url}")
except Exception as e:
    print(f"  ❌ 路由未注册: {e}")

# 3. 检查 AUTH_USER_MODEL
print("\n[3] 用户模型检查:")
user_model = getattr(settings, 'AUTH_USER_MODEL', 'auth.User')
print(f"  当前模型: {user_model}")
if user_model == 'django_layuix_rbac.UserProfile':
    print("  ✅ 使用自定义 UserProfile")
else:
    print("  ⚠️ 使用默认 User 模型（RBAC功能可能受限）")

print("\n" + "=" * 60)
print("诊断完成！如果所有项目都显示 ✅，请尝试重启服务器")
print("=" * 60)
EOF
```

---

### 🟡 问题 2：循环重定向 (/admin/login/ → /admin/)

#### 症状
浏览器不断在登录页和首页之间跳转，无法进入后台。

#### 原因
1. **Session/Cookie 配置问题** - Session 无效或 Cookie 被阻止
2. **CSRF Token 失效** - CSRF 配置与 iframe 不兼容
3. **未完成登录流程** - 直接访问需要认证的页面

#### 解决方案

**方案 A: 清除 Cookie 并重新登录**
1. 打开浏览器开发者工具 (F12)
2. 切换到 **Application** 标签 → **Cookies**
3. 删除当前域名下的所有 Cookie
4. 访问 `/admin/login/` 重新登录

**方案 B: 检查 iframe / CSRF 配置**
```python
# settings.py
# 同源 iframe：保留 XFrameOptionsMiddleware + SAMEORIGIN（官方模板默认）
MIDDLEWARE = [
    # ...
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
X_FRAME_OPTIONS = 'SAMEORIGIN'
# 同站 iframe 保持 Django 默认 SameSite=Lax 即可

# 跨站 iframe 嵌入场景才需显式开启（会自动设 SameSite=None + Secure）
LAYUIX_IFRAME_CROSS_ORIGIN = True
```

**方案 C: 使用隐私/无痕模式测试**
- 打开浏览器无痕窗口
- 访问 `http://127.0.0.1:8000/admin/login/`
- 登录后观察是否正常

---

### 🟠 问题 3：静态文件或样式未加载

#### 症状
- 页面显示但样式混乱（CSS 未加载）
- 图标显示为方块或乱码
- JavaScript 报错 404

#### 原因
静态文件路径配置错误或未收集。

#### 解决方案

**开发环境 (DEBUG=True)**
```bash
# Django 开发服务器会自动查找静态文件
# 确保设置正确：
# settings.py
STATIC_URL = '/static/'
STATICFILES_DIRS = []  # 可选：额外的静态文件目录

# 重启服务器即可
python manage.py runserver
```

**生产环境 (DEBUG=False)**
```bash
# 必须手动收集静态文件
python manage.py collectstatic --noinput

# 配置 Nginx/Apache 提供静态文件服务
# Nginx 示例:
# location /static/ {
#     alias /path/to/staticfiles/;
# }
```

**验证静态文件路径**
```bash
python manage.py shell

>>> from django.contrib.staticfiles.storage import staticfiles_storage
>>> staticfiles_storage.url('layui/css/admin.css')
'/static/layui/css/admin.css'  # ✅ 正确

# 检查文件是否存在
>>> import os
>>> from django.conf import settings
>>> os.path.exists(os.path.join(settings.STATIC_ROOT, 'layui/css/admin.css'))
True  # ✅ 文件存在
```

---

### 🟢 问题 4：菜单或权限数据缺失

#### 症状
- 登录后左侧菜单为空
- 显示"暂无菜单数据"
- 权限按钮不可见

#### 原因
未执行 `init_menu` 命令初始化默认数据。

#### 解决方案
```bash
# 初始化菜单、角色、权限、系统配置
python manage.py init_menu

# 输出示例:
# ✅ 创建目录: 权限管理
# ✅ 创建菜单: 菜单管理
# ✅ 创建菜单: 角色管理
# ✅ 创建菜单: 用户管理
# ✅ 创建角色: 管理员 (绑定所有权限)
# ✅ 创建角色: 注册用户 (仅个人中心权限)
# ✅ 创建系统配置: system_name, logo_icon, ...

# 默认管理员账号（仅 init_data 首次创建时生效）
# 用户名: admin
# 密码: admin123
```

> 如果已有数据库修改过 admin 密码，可用 `python manage.py changepassword admin` 重置；运行 `example/test_api.py` 时可通过 `DEMO_ADMIN_USERNAME` / `DEMO_ADMIN_PASSWORD` 环境变量指定凭据。

**如果 init_menu 命令不存在**:
```bash
# 检查是否正确安装了 django_layuix.rbac
python manage.py shell

>>> import django_layuix
>>> print(django_layuix.__version__)  # 如果报错，说明安装有问题

# 重新安装
pip install --force-reinstall django-layuix
```

---

### 🔵 问题 5：依赖包缺失错误

#### 常见错误信息

| 错误信息 | 缺失的依赖 | 安装命令 |
|---------|-----------|---------|
| `ModuleNotFoundError: No module named 'paramiko'` | paramiko (运维模块) | `pip install paramiko` |
| `ModuleNotFoundError: No module named 'openai'` | openai (AI模块) | `pip install openai` |
| `ModuleNotFoundError: No module named 'yaml'` | PyYAML (AI Skill ZIP 导入) | `pip install PyYAML` |
| `ModuleNotFoundError: No module named 'psutil'` | psutil (系统监控) | `pip install psutil` |
| `ModuleNotFoundError: No module named 'daphne'` | daphne (后台终端 WebSocket) | `pip install django-layuix[ops]` |

#### 一键安装所有依赖
```bash
# 方式一：安装全部可选依赖
pip install django-layuix[all]

# 方式二：仅安装需要的
pip install django-layuix[ops]   # 运维管理
pip install django-layuix[ai]    # AI日志分析
```

> **注意**: 核心依赖 (`Django`, `psutil`) 会随 `pip install django-layuix` 自动安装，无需单独安装。

---

### 🟣 问题 6：Chrome DevTools 请求 404（可忽略）

#### 症状
控制台显示：
```
Not Found: /.well-known/appspecific/com.chrome.devtools.json
GET /.well-known/appspecific/com.chrome.devtools.json HTTP/1.1" 404 2341
```

#### 说明
这是 **Chrome 浏览器的自动请求**，用于检测 DevTools 功能，与您的应用无关。

#### 处理方式
✅ **可以安全忽略** - 不会影响应用功能

如果希望消除此错误，可以：
```python
# urls.py - 添加一个空响应（可选）
from django.http import JsonResponse

def chrome_devtools(request):
    return JsonResponse({}, status=404)

urlpatterns = [
    # ...
    path('.well-known/appspecific/com.chrome.devtools.json', chrome_devtools),
]
```

---

### 📋 完整安装检查清单

首次安装 django-layuix 后，请按顺序执行：

```bash
# ===== Step 1: 安装包 =====
pip install django-layuix
# 或完整版: pip install django-layuix[all]

# ===== Step 2: 配置 settings.py =====
# 编辑 your_project/settings.py:
#   INSTALLED_APPS = ['django_layuix', 'django_layuix.rbac', 'django.contrib.admin', ...]
#   ⚠️ 注意: 'django_layuix.rbac' 是必需的，不是可选的！
#   AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile' (推荐，启用自定义用户模型)

# ===== Step 3: 配置 urls.py =====
# 编辑 your_project/urls.py:
#   from django.contrib import admin
#   urlpatterns = [path('admin/', admin.site.urls)]

# ===== Step 4: 数据库迁移 =====
python manage.py makemigrations
python manage.py migrate

# ===== Step 5: 初始化数据（首次） =====
python manage.py init_menu

# ===== Step 6: 创建管理员 =====
python manage.py createsuperuser
# 输入用户名: admin
# 输入密码: admin123 (或其他强密码)

# ===== Step 7: 启动服务 =====
python manage.py runserver

# ===== Step 8: 验证安装 =====
# 浏览器打开: http://127.0.0.1:8000/admin/
# 使用 admin/admin123 登录
# 检查: 左侧菜单正常显示、无控制台404错误
```

---

### 🆘 获取帮助

如果以上方法都无法解决您的问题：

1. **查看详细文档**: `docs/` 目录下的各专题指南
2. **搜索已知 Issues**: [GitHub Issues](https://github.com/likangcai/django-layuix/issues) / [Gitee Issues](https://gitee.com/yingzi_shadow/django-layuix/issues)
3. **提交新 Issue**: 请包含以下信息：
   - Django 版本 (`python -c "import django; print(django.VERSION)"`)
   - django-layuix 版本 (`pip show django-layuix`)
   - 完整的错误堆栈信息
   - `settings.py` 中相关的配置（隐藏敏感信息）
   - 操作系统和 Python 版本

---

## 许可证

MIT License

