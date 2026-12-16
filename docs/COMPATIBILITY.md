# 版本兼容性说明

作者：影子（Yingzi）　版本：v1.36　更新日期：2026-12-11

## 1. 结论

自 2.4.90 起移除 Python 3.8 支持：Django 4.2+ 与发行版依赖已不再覆盖 3.8，CI 也不再验证该版本。当前构建依赖为 `setuptools>=77.0`，支持本地无隔离离线构建。

核心包支持 **Python 3.9–3.14** 与 **Django 4.2–6.1**，但 Django 版本受 Python 版本约束，不能任意组合。

- 声明最低：Python 3.9、Django 4.2。
- CI 实际验证：Python 3.9–3.14。
  - 3.9：仅安装核心依赖并选择 Django 4.2 LTS，避免新版可选依赖不支持旧 Python。
  - 3.10–3.13：安装全部可选依赖。
  - 3.14：仅安装核心依赖并选择 Django 6.0/6.1，避免可选依赖尚未适配。
- Django 6.1 官方支持 Python 3.12/3.13/3.14，尚未支持 Python 3.15；Django 6.2 LTS 计划于 2027 年 4 月发布，届时会重新评估 Python 3.15。
- Python 3.9 的 `ops` / `ai` 可选依赖仍需按目标环境实际版本确认；Python 3.14 现已在 CI 中按 `all` 依赖验证。

CI 中 `core` 与 `all` 的依赖范围不同：

| 范围 | 安装内容 | 使用版本 |
|---|---|---|
| `core` | 核心依赖：`Django` / `psutil` / `Pillow` / `openpyxl` | 3.9 |
| `all` | 核心依赖 + `ops` / `ai` extras：`paramiko` / `arq` / `channels` / `daphne` / `openai` | 3.10 / 3.11 / 3.12 / 3.13 / 3.14 |

旧版本 Python 3.9 使用 `core`，是为了避免新版可选依赖要求更高 Python 导致解析失败；这验证的是框架核心能力，不代表 3.9 一定能使用最新版 `ops` / `ai` 插件。Python 3.14 的可选依赖现已普遍支持，CI 按 `all` 覆盖。

### 数据库兼容性

- 示例默认 SQLite，便于零依赖启动；生产环境建议使用 MySQL 8.0.16+ 或 PostgreSQL 14+。
- MySQL：设置 `LAYUIX_DB_ENGINE=django.db.backends.mysql`，安装 `[mysql]` extra（`mysqlclient>=2.2`）；已在 MySQL 8.0.16、`utf8mb4_unicode_ci`、严格 `sql_mode` 下完成全量迁移与回归。
- PostgreSQL：设置 `LAYUIX_DB_ENGINE=django.db.backends.postgresql`，安装 `[postgresql]` extra（`psycopg[binary]>=3.1`）；已在 PostgreSQL 18.1 完成连接、系统检查、全量迁移与 630 项回归，CI 另新增 PostgreSQL 16 全量回归 job。
- 跨库大小写判定统一使用 `__iexact`；Dashboard 表数量统计按 `current_schema()` 自适应，不依赖 MySQL/PG 默认 schema 或排序规则。

## 2. 推荐组合矩阵

| Python | 推荐 Django | 说明 |
|---|---|---|
| 3.9 | 4.2 | Django 5.0+ 要求 Python >=3.10 |
| 3.10 | 4.2 / 5.0 / 5.1 / 5.2 | 全功能可用，CI 覆盖 |
| 3.11 | 4.2 / 5.0 / 5.1 / 5.2 | 全功能可用，CI 覆盖 |
| 3.12 | 4.2 / 5.0 / 5.1 / 5.2 / 6.0 / 6.1 | 全功能可用，CI 覆盖 |
| 3.13 | 5.1 / 5.2 / 6.0 / 6.1 | Django 5.1+ 支持，CI 覆盖 |
| 3.14 | 6.0 / 6.1 | 全功能可用，CI 按 `all` 覆盖 |

新项目建议直接使用 **Python 3.12/3.13 + Django 6.1**；需要长期维护且受旧环境约束时使用 **Python 3.9 + Django 4.2 LTS**；Python 3.14 建议使用 Django 6.0/6.1，可选依赖已纳入 CI 全量验证。

## 3. 关键兼容处理

| 场景 | 处理方式 |
|---|---|
| Django 4.2–5.x 语言切换 | 写 `request.session['_language']` |
| Django 6 语言切换 | LocaleMiddleware 只认 Cookie，代码同时写 `django_language` Cookie |
| Django 6 移除 `LANGUAGE_SESSION_KEY` | 不再 import 该常量 |
| Django 4.2–6.x 迁移记录器差异 | `MigrationRecorder.migration_qs` 与 `Migration.objects` 双入口 |

## 4. 可选依赖

| 依赖 | Python 3.9 | 说明 |
|---|---|---|
| `Django>=4.2` | Python 3.9 固定解析到 Django 4.2 LTS | Python 3.13 需 Django 5.1+ |
| `psutil>=5.9.0` | 支持 | 核心依赖，Dashboard 使用 |
| `Pillow>=9.0.0` | 支持，pip 自动解析到兼容版本 | 核心依赖，`UserProfile.avatar` 的 `ImageField` 需要 |
| `paramiko>=2.0` | 支持 | `ops` extra |
| `arq>=0.26` / `channels>=4.0` / `daphne>=4.0` | 需按实际版本确认 | `ops` extra，后台终端与定时任务使用 |
| `openai>=1.0` | 需按实际版本确认 | `ai` extra，建议 Python >=3.10 |

## 5. 前端依赖

| 资源 | 当前内置版本 | 说明 |
|---|---|---|
| Layui | 2.13.9 | 内置 `layui.js` / `layui.css` / 字体资源均来自官方 2.13.9 发行包 |
| ECharts | 项目内现有版本 | Dashboard 使用，未随 Layui 升级改动 |

### 2.13.9 兼容处理

- 新增 `form.filterDisabled` 配置，默认显式设置为 `false`，保持旧版本中 disabled 字段参与取值的行为。
- 如需排除 disabled 字段，可在 `LAYUI_CONFIG` 中设置 `form_filter_disabled: True`。
- 本项目未使用 2.13.9 修复的 `treeTable.addNodes()` 与 `tabs.add(mode)` 路径；表格、树、Tab、表单渲染已在冒烟中回归。
- 2.13.8 起 `layui.extend` 路径拼接、table 表头宽度、table 内嵌 form 动态渲染、`form.getValue` 同名字段数组处理均有修复；本项目相关页面需按最新资源回归。

### API 跨站来源防护

- 管理 API 同时支持会话与 Bearer Token，因此框架默认注入 `ApiOriginGuardMiddleware`。
- 会话 Cookie 的写请求如果带有跨站 `Origin` / `Referer`，会被拒绝；Bearer Token 请求不受影响。
- 跨域前端推荐使用 Bearer Token，不需要放宽 Session Cookie 的 `SameSite` 行为。
- 如需临时关闭，可设置 `LAYUIX_DISABLE_API_ORIGIN_GUARD = True`，但不建议在生产环境使用。
- 反向代理场景若外部域名与内部 `Host` 不同，请设置 `USE_X_FORWARDED_HOST = True` 或显式配置 `LAYUIX_API_ALLOWED_ORIGINS = ['admin.example.com']`。
- 修改 Admin 挂载路径时，同步设置 `LAYUIX_API_PREFIXES = ['/new-admin/api/']`，否则来源防护不会覆盖新路径。

Python 3.9 核心包已进入 CI 验证；如使用 `ops`/`ai`，请先在目标环境验证可选依赖可用性。
- 核心依赖已限制为 `Django>=4.2,<7`，避免未来主版本升级造成静默破坏。
- `ai` extra 中的 `openai` 已标注 `python_version >= '3.10'`，减少旧版本 pip 解析到不兼容依赖的概率；`ops` / `all` 的后台终端改为 Channels/ASGI 实现，旧独立终端跳转兼容项已移除，3.1.53 起不再保留兼容入口。

## 6. 升级建议

- 如果当前 Django < 4.2：必须先升级到 4.2 LTS；低于 4.2 的版本已不在支持范围内。
- 如果当前 Python < 3.10：不要直接安装 Django 5/6；先确认 pip 解析结果。
- 升级前执行：
  ```bash
  python manage.py check
  python manage.py makemigrations --check --dry-run django_layuix_rbac
  python manage.py test django_layuix.rbac
  ```

- 升级到包含终端兼容入口移除的版本后，运行 `python manage.py init_menu` 幂等注册 `server:terminal_shell`；已有角色不会自动获得新权限，管理员需在「角色管理」中重新分配。
- 后台终端必须以支持 WebSocket 的 ASGI 服务器启动（Daphne / Uvicorn / Hypercorn / Granian / Gunicorn + UvicornWorker）；Django 原生 `runserver` 不提供终端 WebSocket，在 `INSTALLED_APPS` 前置 `daphne` 后，`runserver` 会被 Daphne 覆盖为 ASGI 模式，仅用于本地开发。
- 终端页使用包内本地 xterm 资源（`/static/layui/lib/xterm/xterm.js`、`xterm.css`、`addon-fit.js`），无需公网 CDN；正式部署请执行 `collectstatic` 并由 Web 服务器托管 `STATIC_ROOT`。

## 7. 文档索引

- `pyproject.toml`：声明 `requires-python`、依赖与分类器。
- `README.md`：环境要求摘要。
- `RELEASE_GUIDE.md`：CI 发布矩阵。
