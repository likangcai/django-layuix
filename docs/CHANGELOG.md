# 更新日志 (Changelog)

所有对 django-layuix 项目的更改都将记录在此文件中。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/) 的 `X.Y.Z` 规则：X 为不兼容变更，Y 为向后兼容功能新增，Z 为向后兼容修复。每次修改后必须升版。

历史条目保留当时的版本号与路径写法（含 `docs/` 前缀或已删除文档名）作为史实，不作为当前路径或能力的依据。

---

## [Unreleased]

### 3.1.50 高危/中危/低危闭环
- 🔴 **高危** — 远程日志查看增加目录白名单 `LAYUIX_OPS_LOG_ALLOWED_DIRS`，拦截白名单外路径与 `../` 穿越；SSH 命令输出按 `LAYUIX_OPS_SSH_OUTPUT_LIMIT` 限制 stdout/stderr 每路字节（1024–10485760，默认 1048576），避免超大输出拖垮内存、响应体与审计链路
- 🔴 **高危** — 命令白名单收紧，内置集合不再默认包含 `curl`/`wget`/`mysql` 等可发起网络访问或数据导出的命令，`docker`/`kubectl`/`systemctl` 仅放行只读子命令；需要额外命令时用 `LAYUIX_OPS_ALLOWED_COMMANDS` 显式追加，危险命令黑名单始终独立生效
- 🟠 **中危** — `ops.Server` 通过 `scope_node` 接入数据范围层并新增 `ops.0008` 递增迁移，服务器可见范围与角色节点一致，存量空值保持旧行为；`LAYUIX_OPS_COMMAND_WHITELIST`、`LAYUIX_OPS_ALLOWED_COMMANDS`、`LAYUIX_OPS_IDEMPOTENCY_TTL` 及两项新增配置补齐到 README、示例工程与 ops/all/rbac/ai 四套模板
- 🟡 同步 `CONFIG_REFERENCE.md` 适用版本与新增配置项、`OPS_AI_INTEGRATION.md` 日志白名单/输出截断/白名单收紧/数据范围节点说明

## [3.1.173] - 2026-12-16

作者：影子（Yingzi）

### 🎯 定时任务目标服务器交互
- 🟠 目标服务器从无提示的 checkbox chip 改为可搜索、可移除、可多选的服务器选择器，支持按名称/主机/用户名/描述过滤
- 🟠 选中项以可移除 chip 展示，候选项展示服务器主机地址；编辑时按 `server_ids` 恢复选择
- 🟠 弹窗关闭时清理全局事件与搜索定时器，避免多次打开产生重复监听
- 🟡 补充目标服务器选择器与英文文案契约测试；版本升至 3.1.173

## [3.1.172] - 2026-12-16

作者：影子（Yingzi）

### 📋 操作审计详情可读性
- 🟠 审计详情弹窗改为随视口自适应宽度（640–860px）与高度（460–720px），命令与输出摘要不再挤在窄弹窗中
- 🟠 命令与输出摘要统一为等宽字体、长文本自动换行，输出区保留独立滚动
- 🟡 补充审计详情可读性契约测试；版本升至 3.1.172

## [3.1.171] - 2026-12-16

作者：影子（Yingzi）

### 🧭 日志分析返回按钮
- 🟠 修复日志分析页返回按钮无效：关闭 Tab 时改用打开时的完整 URL（含 `server_id` 查询参数），避免 `closeTab` 找不到匹配项后提前返回
- 🟠 独立窗口场景仍回退到浏览器后退或服务器管理页
- 🟡 补充返回逻辑契约测试；版本升至 3.1.171

## [3.1.170] - 2026-12-16

作者：影子（Yingzi）

### 🎨 日志分析工具栏布局
- 🟠 修复英文态 `Analysis skill` 标签因固定 80px 宽度换行导致的工具栏错位
- 🟠 日志分析页标签改为自适应宽度、单行显示并保持控件基线对齐
- 🟡 补充布局契约测试；版本升至 3.1.170

## [3.1.169] - 2026-12-16

作者：影子（Yingzi）

### 🌐 国际化遗漏修复
- 🟠 补齐 103 条英文模式源码兜底映射，覆盖权限目录、分页、组织人事、系统配置、主题预览、字典、数据范围、AI 技能/MCP 市场与使用指南等截图遗漏项
- 🟠 分页与表格空数据改用 i18n 文案：英文模式显示 `Total {total}`、`No data` 等，不再依赖 layui 内置中文文本
- 🟠 权限目录表格的 `kind_label` / `source_label` 走 `I18N.trSource`，菜单导入文件选择改为自定义按钮与 `No file chosen` 文案
- 🟠 补齐主索引页 Profile / 修改密码弹窗的用户名、昵称、手机号、角色、按钮与角色值英文映射
- 🟡 新增国际化契约测试；版本升至 3.1.169

## [3.1.168] - 2026-12-16

作者：影子（Yingzi）

### 🧪 CI 覆盖补强
- 🟠 Python 3.14 从 `core` 调整为 `all`：当前 `ops` / `ai` 可选依赖均已支持 3.14，CI 覆盖全功能
- 🟠 消息推送模板测试 mock webhook 地址解析，避免 CI 无公网 DNS 时把钉钉示例地址误判为内网地址
- 🟡 无 OPS 密钥、无 channels/openai 的 Python 3.9 core 环境实测 630 项通过（跳过 20 项）；版本升至 3.1.168

## [3.1.167] - 2026-12-16

作者：影子（Yingzi）

### 🧪 CI 全矩阵修复
- 🔴 core 环境测试不再强制导入 `channels` / `openai`：可选功能测试按依赖可用性跳过，Python 3.9/3.14 core 场景通过
- 🔴 `test_server_log_error_uses_generic_message` 自带临时 OPS Fernet 密钥，不再依赖本地 `.env`，修复全环境共同失败点
- 🔴 修复 Django 4.2 下 `csrf_exempt` 把 async view 包成同步函数的问题：改用直接设置 `csrf_exempt` 属性保留 `system_info_stream` 协程语义
- 🔴 修复 `scheduled_command_delete` 中 `_` 被删除结果覆盖导致的 `UnboundLocalError`，范围外删除稳定返回 404
- 🟡 Python 3.9 core 环境实测 630 项通过（跳过 20 项）；版本升至 3.1.167

## [3.1.166] - 2026-12-16

作者：影子（Yingzi）

### 🚀 ASGI 部署说明修正
- 🟠 明确后台终端不绑定 Daphne：入口是标准 `ProtocolTypeRouter`，任何支持 WebSocket 的 ASGI 服务器均可承载
- 🟠 README/OPS/兼容性/安装分层/配置参考文档补充 Daphne、Uvicorn、Gunicorn + UvicornWorker、Hypercorn、Granian 启动方式与限制
- 🟠 明确 Gunicorn 默认 WSGI worker 与 uWSGI WSGI 模式不支持终端 WebSocket；`runserver` 仅在 `INSTALLED_APPS` 前置 `daphne` 后切换为 ASGI 模式，可用于本地开发
- 🟠 README 新增“服务器选型对比”：纯同步、WebSocket/异步、本地开发三类场景及 Gunicorn/uWSGI 无终端示例命令
- 🟠 PostgreSQL 18.1 实测：连接、系统检查、全量迁移通过，RBAC 全量测试 630 项全部 OK
- 🟡 新增 ASGI 入口与文档契约测试；版本升至 3.1.166

## [3.1.165] - 2026-12-16

作者：影子（Yingzi）

### 🗄️ MySQL/PostgreSQL 跨库保障
- 🔴 修复 AI-only 安装模式的迁移图依赖：AI 初始迁移不再依赖未启用的 ops App，物理表改由 AI 迁移创建，ops 历史迁移仅保留状态
- 🔴 统一用户名与 ops `code` 的大小写不敏感判定，避免 MySQL/PG 默认排序规则差异导致重复账号或重复编码
- 🟠 Dashboard PostgreSQL 表数量统计改用 `current_schema()`，支持非 `public` schema
- 🟠 新增 `[postgresql]` extra（`psycopg[binary]>=3.1`），CI 增加 PostgreSQL 16 全量回归 job
- 🟠 `COMPATIBILITY.md` 补充 MySQL/PostgreSQL 驱动、版本与跨库处理说明
- 🟡 新增跨库契约测试；MySQL 8.0.16 全量回归 627 项全部通过；版本升至 3.1.165

## [3.1.164] - 2026-12-15

作者：影子（Yingzi）

### 🛠️ ARQ 示例与 MySQL 验收收尾
- 🟠 新增 `example/myproject/arq_worker.py`，补齐 `DJANGO_SETTINGS_MODULE` 与 `django.setup()`，修复按 README 执行 `arq myproject.arq_worker.WorkerSettings` 报 `ModuleNotFoundError` 的问题
- 🟠 README/OPS 文档改为使用虚拟环境中的 `python -m arq myproject.arq_worker.WorkerSettings`，并同步 worker 配置示例
- 🟡 MySQL 8.0.16 全量回归 622 项全部通过；版本升至 3.1.164

## [3.1.163] - 2026-12-15

作者：影子（Yingzi）

### 🗄️ MySQL 验证支持
- 🟠 新增 `[mysql]` extra（`mysqlclient>=2.2`），MySQL 驱动改为按需安装，不进入默认/`all` 依赖
- 🟠 `example/.env.example`、`README.md`、`CONFIG_REFERENCE.md` 明确 `LAYUIX_DB_ENGINE=django.db.backends.mysql` 与驱动安装方式
- 🟡 在 MySQL 8.0.16、`utf8mb4/utf8mb4_unicode_ci`、严格 `sql_mode` 下完成连接、系统检查与全量迁移验证
- 🔴 修复 `import_auth_users` 用双引号引用表/列名导致的 MySQL 1064 语法错误，改用 `connection.ops.quote_name`
- 🔴 将创建临时源表的导入用户测试改为 `TransactionTestCase`，避免 MySQL DDL 隐式提交污染后续 90 个测试
- 🟠 补齐新增中文提示的英文译文并编译 `.mo`，修正过时的 CI 安装命令与 Skill 来源断言
- 🟠 修复 `verify_package.py` 防复发正则漏掉 extras 方括号的问题，补回归测试确保旧冲突命令会被拦截
- 🟡 新增打包契约测试断言 `[mysql]` extra；版本升至 3.1.163

## [3.1.162] - 2026-12-14

作者：影子（Yingzi）

### 📦 打包与 CI 修复
- 🔴 修复 pip 26.3 下 `-e .` 与 `.[test]` 同时安装同一本地包导致的 `ResolutionImpossible`；core 场景合并为 `pip install -e ".[test]" "<Django 约束>"`
- 🟠 移除 pyproject `dev` extra 对本地包名的自引用，改为按需组合 `[all,dev,test]`
- 🟠 `verify_package.py` 增加 CI 重复本地安装与 extras 自引用检查，README/scripts 补充源码开发安装命令
- 🟡 新增发布工作流与打包预检契约测试；版本升至 3.1.162

## [3.1.161] - 2026-12-14

作者：影子（Yingzi）

### 🔍 三技能联合审查修复
- 🟠 `skill_id` 非数字时返回 400，不再因 ORM 主键类型转换异常变成 500
- 🟠 旧客户端更新模型配置但未提交 `max_tokens` 时保留原值，避免静默重置为 8000
- 🟠 运行时再次钳制模型配置中的输出上限，异常值回退全局配置或代码默认 8000
- 🟠 AI 分析结果区增加 `aria-live` / `aria-busy`，窄屏下工具栏允许换行，避免溢出
- 🟠 补充 `0008` 迁移说明与 `migrate` 命令到运维文档和脚本说明
- 🟡 新增非法 Skill ID、旧客户端兼容、输出上限钳制与无障碍契约测试；版本升至 3.1.161

## [3.1.160] - 2026-12-14

作者：影子（Yingzi）

### 📚 AI 日志分析配置文档
- 🟠 修正 `README.md` 与 `OPS_AI_INTEGRATION.md` 中“提示词不可配置”的过时说明，补充提示词覆盖与 Skill 注入规则
- 🟠 `CONFIG_REFERENCE.md` 明确提示词组成与输出 Token 优先级：模型 `max_tokens` > 全局配置 > 代码默认
- 🟠 四套 settings 模板补充两个配置项的作用与优先级注释；保留全局 token 配置作为无模型配置时的兜底
- 🟡 新增文档与模板契约测试；同步版本号与静态缓存参数，版本升至 3.1.160

## [3.1.159] - 2026-12-14

作者：影子（Yingzi）

### 🤖 AI 模型输出上限
- 🟠 AI 模型配置新增“最大输出Token”字段（默认 8000，范围 1–128000），新增递增迁移 `0008`
- 🟠 配置列表/详情/表单展示该字段；日志分析优先使用所选模型的值，未配置时回退 `LAYUIX_AI_ANALYSIS_MAX_TOKENS`
- 🟡 新增保存、运行时覆盖与页面契约测试；同步版本号与静态缓存参数，版本升至 3.1.159

## [3.1.158] - 2026-12-14

作者：影子（Yingzi）

### 🤖 AI 日志分析提示词可控化
- 🟠 重写内置日志分析提示词：要求区分事实/推测、保留关键证据、按 P0/P1/P2 给出修复建议与复核命令
- 🟠 新增 `LAYUIX_AI_LOG_ANALYSIS_PROMPT` 配置项，留空使用内置提示词，四套模板已提供
- 🟠 日志分析页新增“分析技能”下拉，可选择已启用 Skill，将其 prompt 注入本次分析系统提示词
- 🟡 新增 Skill 注入与页面契约测试；同步版本号与静态缓存参数，版本升至 3.1.158

## [3.1.157] - 2026-12-14

作者：影子（Yingzi）

### 🎨 AI 日志分析展示
- 🟠 Markdown 渲染支持表格、标题、列表、行内代码与围栏代码块，代码块保持不换行并可横向滚动
- 🟠 后端返回输入/输出截断标志，前端明确提示“仅分析最后 N 个字符”或“AI 输出达到上限”
- 🟠 日志分析默认最大输出 token 从 4000 提升到 8000，减少结果被截断概率
- 🟡 新增渲染与截断契约测试；同步版本号与静态缓存参数，版本升至 3.1.157

## [3.1.156] - 2026-12-14

作者：影子（Yingzi）

### 🎨 行操作数量恢复
- 🟠 回退 `LayuiUI.rowActions()` 的 `icon` / `iconOnly` / `primaryCount` 扩展，恢复“更多之外只显示 2 个按钮”的全局规则
- 🟠 服务器列表的“测试连接”改为纯文案操作，放入“更多”菜单，移除图标按钮样式
- 🟡 更新行操作与服务器交互契约测试；同步版本号与静态缓存参数，版本升至 3.1.156

## [3.1.155] - 2026-12-14

作者：影子（Yingzi）

### 🎨 日志分析按钮文案
- 🟠 移除查询、AI 日志分析、返回按钮前的图标，统一为纯文案按钮，与全局工具栏规范一致
- 🟡 更新日志分析页按钮契约测试；同步版本号与静态缓存参数，版本升至 3.1.155

## [3.1.154] - 2026-12-14

作者：影子（Yingzi）

### 🐛 日志分析接口与布局
- 🟠 日志接口统一 500 返回为 `{"code":500,"msg":"请联系管理员！"}`，内部错误写服务端日志，不再回传 SSH/解密细节
- 🟠 修复本地测试服务器使用临时密钥加密导致日志读取失败的数据，并将存量凭据重加密到当前密钥
- 🟠 日志查看器与 AI 日志分析容器高度提高约一倍，便于查看长日志与分析结果
- 🟡 新增日志接口异常响应测试并更新高度契约；同步版本号与静态缓存参数，版本升至 3.1.154

## [3.1.153] - 2026-12-14

作者：影子（Yingzi）

### 🎨 运维工作台服务器交互
- 🟠 切换到批量执行 Tab 时重新拉取服务器列表，新增服务器立即可搜索，无需刷新整页
- 🟠 新增/编辑弹窗移除“测试连接”按钮，改到服务器列表操作列，仅显示图标并带 `title`/`aria-label`
- 🟠 `LayuiUI.rowActions()` 支持 `icon` / `iconOnly` 与 `primaryCount`，全局行操作样式补充图标按钮显示规则
- 🟠 清理示例 settings 中误提交的硬编码 Fernet 密钥，密钥与多租户开关统一改为环境变量读取
- 🟠 清理四套 settings 模板的 BOM，恢复模板可被 `ast.parse` 正常解析
- 🟡 更新工作台交互、示例配置与加密配置测试；同步版本号与静态缓存参数，版本升至 3.1.153

## [3.1.152] - 2026-12-14

作者：影子（Yingzi）

### 🎨 日志分析工具栏
- 🟠 查询条件与查询/AI 分析按钮强制同行显示，不再被全局 900px 换行规则拆成两行
- 🟠 条件区可压缩、按钮组固定宽度，保留窄屏可用性
- 🟡 更新日志分析页布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.152

## [3.1.151] - 2026-12-14

作者：影子（Yingzi）

### 🎨 日志分析页头布局
- 🟠 恢复全局 `.pc-page-head` 为“标题在左、操作在右”，修复日志分析页标题与返回按钮一起右移的问题
- 🟠 页头支持窄屏自动换行，保持全局卡片页一致节奏
- 🟡 新增页头布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.151

## [3.1.150] - 2026-12-14

作者：影子（Yingzi）

### 🐛 服务器编辑后测试连接
- 🟠 更新接口返回值补 `id`，前端“保存并测试连接”回调同时回退编辑态服务器 ID
- 🟠 修复编辑保存成功却提示“操作失败”、测试连接未执行的问题
- 🟡 新增接口返回值与前端回调契约测试；同步版本号与静态缓存参数，版本升至 3.1.150

## [3.1.149] - 2026-12-14

作者：影子（Yingzi）

### 🎨 OAuth2 开关字段间距
- 🟠 状态/公开客户端标签改为自然宽度，不再占满剩余空间把开关推到最右
- 🟠 标签与开关间距收紧为 `--space-2`，与租户管理页保持一致
- 🟡 更新 OAuth2 布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.149

## [3.1.148] - 2026-12-14

作者：影子（Yingzi）

### 🐛 API 异常统一响应
- 🟠 `OpsCryptoConfigMiddleware` 升级为 `ApiExceptionResponseMiddleware`：所有 `/admin/api/` 未处理异常统一返回 `{"code":500,"msg":"请联系管理员！"}`
- 🟠 Fernet 配置缺失仍保留更具体的“请联系管理员更新配置！”提示；非 API 路径不受影响
- 🟠 异常详情写入服务端日志，便于排查，同时不向前端暴露内部堆栈
- 🟡 新增通用异常响应契约测试；同步版本号与静态缓存参数，版本升至 3.1.148

## [3.1.147] - 2026-12-14

作者：影子（Yingzi）

### 🐛 运维加密配置错误提示
- 🟠 新增 `OpsCryptoConfigMiddleware`：运维 API 遇到 Fernet 配置缺失/格式错误时返回 JSON 提示“请联系管理员更新配置！”，不再返回空白 500 页面
- 🟢 非运维 API 与非加密配置异常继续原样抛出，避免掩盖真实错误
- 🟡 新增配置异常响应契约测试；同步版本号与静态缓存参数，版本升至 3.1.147

## [3.1.146] - 2026-12-14

作者：影子（Yingzi）

### 🎨 OAuth2 开关字段布局
- 🟠 新建/编辑客户端的“公开客户端”与“状态”字段改为标签在左、Layui 开关在右，与租户管理页一致
- 🟡 扩展 OAuth2 表单布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.146

## [3.1.145] - 2026-12-14

作者：影子（Yingzi）

### 🔧 多租户开关配置补齐
- 🟠 四套 settings 模板与 `example/.env.example` 显式提供 `LAYUIX_ENABLE_MULTI_TENANT`，默认读取同名环境变量（1 开启、0 关闭）
- 🟠 `CONFIG_REFERENCE.md`、`MULTI_TENANT_GUIDE.md`、`README.md`、模板 README 同步说明启用位置与重启要求
- 🟡 新增模板与环境变量契约测试；同步版本号与静态缓存参数，版本升至 3.1.145

## [3.1.144] - 2026-12-14

作者：影子（Yingzi）

### 🎨 租户概览卡片
- 🟠 新增“多租户功能”状态卡片，读取 `/tenants/current/` 的 `enabled`，与租户自身状态分开展示
- 🟠 卡片带全局 `field-help` 提示：在 `settings.py` 设置 `LAYUIX_ENABLE_MULTI_TENANT=True`，重启服务后生效
- 🟡 补充中英文文案与租户页契约测试；同步版本号与静态缓存参数，版本升至 3.1.144

## [3.1.143] - 2026-12-14

作者：影子（Yingzi）

### 🐛 当前租户状态卡片
- 🟠 状态卡片改为显示当前租户 `status`，与租户列表状态一致；不再显示多租户功能开关状态
- 🟠 无当前租户时显示“无租户”，标签改为“状态”
- 🟡 扩展租户页契约测试；同步版本号与静态缓存参数，版本升至 3.1.143

## [3.1.142] - 2026-12-14

作者：影子（Yingzi）

### 🎨 访问令牌搜索文案
- 🟠 搜索占位文案精简为“搜索关键字”（英文 `Search keyword`），避免窄输入框中显示不全
- 🟡 更新 i18n 与令牌搜索栏契约测试；同步版本号与静态缓存参数，版本升至 3.1.142

## [3.1.141] - 2026-12-14

作者：影子（Yingzi）

### 🎨 租户状态字段布局
- 🟠 新建/编辑租户的状态标签与开关改为同一行左侧对齐，不再上下堆叠
- 🟡 扩展租户页字段布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.141

## [3.1.140] - 2026-12-14

作者：影子（Yingzi）

### 🐛 访问令牌搜索栏重复修复
- 🟠 令牌页放弃自定义 `token-toolbar` 收缩链，改用全局 `search-bar > form.layui-form > .layui-form-item` 结构
- 🟠 关键词与状态作为标准 `layui-inline` 条件，搜索/重置按钮进入 `search-btns search-actions`，避免搜索按钮被压成边框
- 🟡 更新搜索栏结构契约测试；同步版本号与静态缓存参数，版本升至 3.1.140

## [3.1.139] - 2026-12-14

作者：影子（Yingzi）

### 🔐 运维凭据密钥配置
- 🟠 `LAYUIX_OPS_FERNET_KEY` / `LAYUIX_OPS_FERNET_OLD_KEYS` 改为优先读 settings、回退环境变量；OLD_KEYS 支持列表/元组或逗号分隔
- 🟠 `settings_ops.py` / `settings_all.py` 从注释改为显式配置项，值仍从环境变量读取，不把密钥硬编码进文件
- 🟠 更新 `CONFIG_REFERENCE.md`、`OPS_AI_INTEGRATION.md`、`README.md`、模板 README 与两个管理命令的轮换说明
- 🟡 新增 settings 优先级与模板显式配置契约测试；同步版本号与静态缓存参数，版本升至 3.1.139

## [3.1.138] - 2026-12-14

作者：影子（Yingzi）

### 🐛 目标服务器选择器提示遮挡
- 🟠 聚焦或展开下拉时隐藏“未选择服务器”空态提示，不再与搜索输入占位挤在同一行
- 🟠 保留未聚焦状态下的提示与下拉空结果文案，交互语义不变
- 🟡 扩展选择器布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.138

## [3.1.137] - 2026-12-14

作者：影子（Yingzi）

### 🐛 Layui 开关渲染
- 🟠 OAuth2 与租户表单补 `layui-form` 容器类，`form.render('checkbox')` 才能把 `lay-skin="switch"` 渲染成全局开关
- 🟠 修复状态字段显示为原生勾选框而非“启用/停用”开关的问题
- 🟡 扩展两个页面表单容器契约测试；同步版本号与静态缓存参数，版本升至 3.1.137

## [3.1.136] - 2026-12-14

作者：影子（Yingzi）

### 🎨 租户切换面板
- 🟠 “切换到”标签、信息提示、下拉选择与切换按钮调整为同一行展示，下拉自适应剩余宽度
- 🟠 提示信息改用全局 `field-help` 气泡组件，保留键盘可达与读屏描述
- 🟡 扩展租户页布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.136

## [3.1.135] - 2026-12-14

作者：影子（Yingzi）

### 🎨 访问令牌搜索栏
- 🟠 搜索区改为可压缩、按钮组固定不收缩，搜索/重置按钮保持最小宽度，不再被状态筛选挤掉
- 🟠 保留状态筛选 110px 与关键词 160px 的既有契约，符合全局“条件靠左、按钮靠右”规范
- 🟡 扩展令牌工具栏布局断言；同步版本号与静态缓存参数，版本升至 3.1.135

## [3.1.134] - 2026-12-14

作者：影子（Yingzi）

### 🎨 菜单树工具栏
- 🟠 菜单树搜索框与展开/折叠按钮改为单行不换行，搜索区可压缩、按钮组固定宽度
- 🟠 按钮收为 30×30 图标按钮，避免 280px 侧栏内被全局搜索区默认宽度挤到下一行
- 🟡 新增单行布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.134

## [3.1.133] - 2026-12-14

作者：影子（Yingzi）

### 🎨 服务器密码可见性
- 🟠 公共脚本新增 `LayuiUI.passwordToggles()`，服务器新增/编辑与凭据表单的密码框支持“显示/隐藏”切换
- 🟠 切换按钮带 `aria-pressed`、`aria-label` 与 title，中文/英文文案同步
- 🟡 新增密码可见性契约测试；同步版本号与静态缓存参数，版本升至 3.1.133

## [3.1.132] - 2026-12-14

作者：影子（Yingzi）

### 🐛 目标服务器选择器重叠
- 🟠 内嵌搜索输入补 `control-exempt`，不再被全局 `input[type=text]` 控件样式套上独立边框和高度
- 🟠 空态/无结果/搜索中提示改用 `I18N.trSource` 源文案映射，避免动态渲染时显示未翻译的 i18n 键
- 🟡 更新服务器选择器契约测试；同步版本号与静态缓存参数，版本升至 3.1.132

## [3.1.131] - 2026-12-14

作者：影子（Yingzi）

### 🎨 租户管理页全局统一
- 🟠 状态字段改用全局 Layui 开关，补 `lay-text`、`data-hint` 与回填/重置后的 `form.render` 重绘
- 🟠 表单改两列栅格、按钮右对齐、长字段跨列；间距、圆角、阴影统一设计 token；清理死 CSS 与重复 `sr-only`
- 🟠 列表按最大页大小加载并显示总数，表格最小高度使用 `var(--table-min-height)`，空态垂直居中；断点对齐 900/768
- 🟡 新增租户页全局样式契约测试；同步版本号与静态缓存参数，版本升至 3.1.131

## [3.1.130] - 2026-12-14

作者：影子（Yingzi）

### 🎨 OAuth2 开关与列表高度
- 🟠 公开客户端、启用状态改用全局 Layui `lay-skin="switch"`，带“是/否”“启用/停用”文字与 `syncSwitchHints` 提示同步；重置、编辑回填后自动重绘
- 🟠 令牌/设备码/客户端表格统一最小高度 `var(--table-min-height)`，空态垂直居中，不再只有一行高度
- 🟡 扩展 OAuth2 布局契约测试；同步版本号与静态缓存参数，版本升至 3.1.130

## [3.1.129] - 2026-12-14

作者：影子（Yingzi）

### 🐛 仪表盘 SSE 持续推送
- 🟠 `/system/info/stream/` 改为异步视图与异步生成器：采集放线程池、间隔用 `asyncio.sleep`，不再用阻塞 `time.sleep` 占住 Daphne 的同步线程执行器
- 🟠 修复仪表盘只有首点、后续数据不更新，同时避免 SSE 连接阻塞其他请求
- 🟡 新增异步 SSE 契约测试；同步版本号与静态缓存参数，版本升至 3.1.129

## [3.1.128] - 2026-12-14

作者：影子（Yingzi）

### 🎨 搜索栏全局契约补齐
- 🟠 运维工作台的服务器管理、操作审计、定时任务、SSH 凭据四个 Tab 按钮组补齐 `data-toolbar-actions search-actions`；批量执行表单保持专用结构不变
- 🟠 `permission.html` 补齐 `data-toolbar-actions`；`token.html`、`message.html` 补 `search-fields` / `search-actions` 结构，保留原有 ID、宽度与事件绑定
- 🟡 扩展搜索栏枚举与工作台按钮组契约测试；同步版本号与静态缓存参数，版本升至 3.1.128

## [3.1.127] - 2026-12-14

作者：影子（Yingzi）

### 🎨 模型配置搜索栏
- 🟠 模型配置 Tab 改用全局 `search-bar > form > layui-form-item` 结构，补充关键词标签与 `layui-inline` 包装
- 🟠 按钮组使用 `search-btns search-actions`，右对齐与窄屏换行规则与全站一致；保留原有搜索/新增/重置事件绑定
- 🟡 新增模型配置搜索栏结构契约测试；同步版本号与静态缓存参数，版本升至 3.1.127

## [3.1.126] - 2026-12-14

作者：影子（Yingzi）

### 🐛 批量执行目标服务器搜索
- 🟠 目标服务器选择器改为后端关键词搜索（200ms 防抖），不再只搜索本地已加载的前 100 条
- 🟠 选中项与搜索结果分离，搜索/翻页不会丢失已选服务器；未选择时显示“未选择服务器”，无结果时显示“未找到服务器”
- 🟠 新增搜索中文/英文文案键与契约测试；同步版本号与静态缓存参数，版本升至 3.1.126

## [3.1.125] - 2026-12-14

作者：影子（Yingzi）

### 🐛 页面下拉框高度
- 🟠 页面内 Layui 下拉层不再强制 `overflow:hidden`，改为最大高度 `min(320px, 45vh)` 自适应并支持纵向滚动
- 🟠 操作模块等选项较多时不再被截断，滚动条样式与全局控件一致
- 🟡 扩展下拉框样式契约测试；同步版本号与静态缓存参数，版本升至 3.1.125

## [3.1.124] - 2026-12-14

作者：影子（Yingzi）

### 📚 文档与脚本清理
- 🟠 删除已被当前实现取代、无活跃引用的 `docs/CONFIG_PRIORITY_DESIGN.md`，同步移除 `DOCS_INDEX.md` 的历史参考条目
- 🟠 统一各专项文档“适用版本”到 3.1.124；修正 AJAX Admin、前端 SDK、前端组件规范中的错误陈述与未决问句
- 🟠 清理异步任务 PoC 历史段、主题系统废弃段、i18n 旧更新日志，并将 `INTEGRATION_GUIDE.md` 的动态路由/django-Q 重复章节改为链接
- 🟠 README 补齐多租户、OAuth2、django-Q、Channels、数据管理等权威文档导航
- 🟡 更新 `scripts/verify_package.py`、`scripts/README.md` 版本示例；版本升至 3.1.124

## [3.1.123] - 2026-12-14

作者：影子（Yingzi）

### 🐛 仪表盘 SSE 降级
- 🟠 EventSource 无法携带 Bearer 头，改为先调用 `/system/info/stream-ticket/` 获取短期票据，再以 `stream_ticket` 连接 SSE，不再因 401 直接降级
- 🟠 移除 `sessionStorage` 永久失败标记，SSE 失败仅在当前页降级为轮询，下次进入仪表盘重新尝试
- 🟡 更新实时数据契约测试；同步版本号与静态缓存参数，版本升至 3.1.123

## [3.1.122] - 2026-12-14

作者：影子（Yingzi）

### 🎨 OAuth2 管理页统一
- 🟠 表单改为两列栅格、长资源字段跨列，按钮组右对齐；公共客户端与启用状态改用统一开关样式
- 🟠 间距、圆角、阴影统一使用设计 token，断点改为全局 900/768px；清理死 CSS 与重复的 sr-only 实现
- 🟠 修复设备码表格「操作」列错误显示「未知」；客户端/令牌/设备列表按最大页大小加载并显示总数
- 🟡 新增 OAuth2 布局与全量列表契约测试；同步版本号与静态缓存参数，版本升至 3.1.122

## [3.1.121] - 2026-12-14

作者：影子（Yingzi）

### 🎨 批量任务与仪表盘图表优化
- 🟠 新增 `/batch-tasks/summary/` 全量汇总接口，批量任务概览与图表不再只统计分页首页 10 条
- 🟠 公共脚本新增 `getChartPalette()`，从当前主题变量解析图表色板；批量任务与仪表盘统一使用，修复 canvas 不解析 `var(--x)` 与同一状态两套色
- 🟠 图表补加载态、无数据提示与 `ResizeObserver`，主题切换后同步重绘
- 🟠 清理批量任务遗留 CSS，图表高度与间距改用设计 token
- 🟡 新增汇总接口、色板与图表契约测试；同步版本号与静态缓存参数，版本升至 3.1.121

## [3.1.120] - 2026-12-14

作者：影子（Yingzi）

### 🎨 批量执行表单
- 🟠 目标服务器改为可搜索的多选下拉，自动带出已有服务器，支持按名称/IP 过滤与多选，保留 `.batch-srv` 选中契约
- 🟠 目标服务器、执行命令、超时(秒)与执行按钮改为同一行展示，窄屏自动换行；结果表格位置随之上移
- 🟡 更新批量执行表单契约测试；同步版本号与静态缓存参数，版本升至 3.1.120

## [3.1.119] - 2026-12-14

作者：影子（Yingzi）

### 🐛 操作日志模块显示
- 🟠 补齐 `theme`、`monitor`、`skills`、`mcp-servers` 等 API 路径段的中文模块映射，新写入日志不再保存原始英文模块名
- 🟠 日志列表接口增加 `module_display`，前端优先静态映射、其次使用接口显示名，历史英文数据也能正确显示中文
- 🟠 新增中英文 i18n 键并补充回归测试；同步版本号与静态缓存参数，版本升至 3.1.119

## [3.1.118] - 2026-12-14

作者：影子（Yingzi）

### 🎨 技能包资源展示重做
- 🟠 编辑技能弹窗不再直接展示完整 `bundle_files` JSON，改为结构化文件列表：路径、类型、大小一目了然
- 🟠 文本文件可展开查看/编辑并同步回清单；二进制文件显示大小并通过上传替换；原始 JSON 收进折叠区供高级排查
- 🟠 上传时自动识别常见文本格式按文本存储，避免无意义 base64 造成列表不可读
- 🟡 扩展前端契约与专项文档；同步版本号与静态缓存参数，版本升至 3.1.118

## [3.1.117] - 2026-12-14

作者：影子（Yingzi）

### 🎨 调岗审批搜索栏
- 🟠 调岗审批页改用全局 `search-fields` / `search-actions` 结构，按钮组右对齐；窄屏自动换到第二行右对齐
- 🟠 移除页面自定义的 `position-change-toolbar` / `pc-toolbar-actions` 样式，避免与全局搜索栏契约漂移
- 🟠 状态下拉框宽度收窄到 120px，与全局筛选控件尺度一致
- 🟡 将 `position-change.html` 纳入全局搜索栏契约测试；同步版本号与静态缓存参数，版本升至 3.1.117

## [3.1.116] - 2026-12-14

作者：影子（Yingzi）

### 📚 文档与脚本同步
- 🟠 `OPS_AI_INTEGRATION.md` 补齐手工表单生成标准 `SKILL.md`、捆绑资源编辑/上传、二进制 base64、`bundle` 接口与权限口径；纠正被批量升版误改的 3.1.100 功能引入版本
- 🟠 README 的 AI Skill 能力描述同步为标准包生成与资源上传
- 🟡 版本引用、打包校验脚本示例与静态缓存参数同步到 3.1.116

## [3.1.115] - 2026-12-14

作者：影子（Yingzi）

### 🐛 菜单默认收起兜底
- 🟠 SPA 首页菜单渲染后强制移除 `sub-menu.open` 并将目录设为 `collapsed`，服务端渲染侧栏在页面初始化时同步收起，避免旧模板或缓存保留展开态
- 🟡 扩展侧栏初始状态契约测试；同步版本号与静态缓存参数，版本升至 3.1.115

## [3.1.114] - 2026-12-14

作者：影子（Yingzi）

### 🔁 Skill 标准包表单
- 🟠 Skill 新建/编辑表单统一提供「技能包资源」编辑区，可修改 scripts/references/assets 等捆绑文件；不再要求跳转到详情管理
- 🟠 保存时按表单字段与正文自动生成标准 `SKILL.md`（frontmatter + Markdown 正文），补齐手工技能此前不符合 Agent Skills 标准包的问题；编辑时保留未提交的既有文件
- 🟠 新增 `/skills/<id>/bundle/` 读取接口用于编辑回显；捆绑文件保存复用路径安全、单文件 2MB/总量 20MB 限制，删除文件仍需 `ai_config:delete`
- 🟠 表单支持文件与目录上传，二进制资源以 base64 写入捆绑文件清单，并提供资源条目移除入口
- 🟠 用 layui `code` 模块实时渲染带行号的 `SKILL.md` 预览，表单字段即可视化 YAML 编辑器
- 🟠 `allowed-tools` 占位文案改为官方的空格分隔写法
- 🟡 新增标准模板生成、非法路径拒绝、删除权限回归测试；同步版本号与静态缓存参数，版本升至 3.1.114

## [3.1.113] - 2026-12-14

作者：影子（Yingzi）

### 🎨 后台侧栏与首页页签
- 🟠 左侧菜单目录改为默认收起，登录后不再全部展开；点击目录或按 Enter/空格仍可展开，服务端渲染侧栏保持同一初始状态
- 🟠 首页页签文案与左侧菜单统一为「仪表盘 / Dashboard」，中英文一并对齐；菜单数据与权限绑定不受影响
- 🟡 新增侧栏初始状态与页签文案契约测试；同步版本号与静态缓存参数，版本升至 3.1.113

## [3.1.112] - 2026-12-14

作者：影子（Yingzi）

### 🔁 详情与编辑信息对齐
- 🟠 Skill 编辑弹窗新增只读「技能包文件」区块，展示现有文件路径并提供「在详情中管理文件」入口；写入仍走带权限校验的文件专用 API
- 🟠 Skill 详情补充「配置 JSON」「排序」只读字段，与编辑表单可见信息对齐
- 🟠 MCP 编辑弹窗为请求头/环境变量补充「已配置/未配置」状态提示；MCP 详情改用原始分类/类型与统一工具数口径，保留凭据不明文回显契约
- 🟠 修正编辑已导入技能时 `source` 被强制改为 `manual` 的问题：仅新建设置 `manual`，历史空来源仍在编辑时归一
- 🟡 新增前端契约与后端来源回归测试；同步版本号与静态缓存参数，版本升至 3.1.112

## [3.1.111] - 2026-12-14

作者：影子（Yingzi）

### 🐛 开关提示文案溢出
- 🟠 Skill/MCP 表单的「启用」开关改用全站统一的 `data-hint` 传递提示，避免 layui 把长 `title` 当作开关可见文字导致超出边框
- 🟡 补齐提示文案英文映射；同步版本号与静态缓存参数，版本升至 3.1.111

## [3.1.110] - 2026-12-14

作者：影子（Yingzi）

### 🔁 详情弹窗回归全局样式
- 🟠 Skill/MCP 详情取消右侧抽屉效果，改回与编辑弹窗一致的居中弹窗；尺寸分别对齐编辑弹窗的 `680px` / `720px` 宽度
- 🟠 撤销公共弹窗为左右抽屉增加的垂直居中例外，全局弹窗定位逻辑恢复统一
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.110

## [3.1.109] - 2026-12-14

作者：影子（Yingzi）

### 🐛 MCP 卡片按钮文案
- 🟠 MCP 客户端卡片中打开详情抽屉的按钮由「更多」改为「详情」，与 Skill 卡片口径一致，悬浮提示同步改为「查看连接详情」
- 🟡 补齐该提示文案的英文映射；同步版本号与静态缓存参数，版本升至 3.1.109

## [3.1.108] - 2026-12-14

作者：影子（Yingzi）

### 🎨 MCP 使用指南交互
- 🟠 移除 MCP 服务市场底部常驻的「使用指南」面板，改为标题右侧 `!` 提示图标；鼠标悬浮或键盘聚焦时弹出指南
- 🟠 提示面板支持悬浮停留与窄屏宽度收口，保留原有四条指南文案；通过 `aria-describedby`/`role="tooltip"` 保持可访问性
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.108

## [3.1.107] - 2026-12-14

作者：影子（Yingzi）

### 🔁 恢复分类快捷标签
- 🟠 按使用反馈恢复 Skill 技能页「全部类型」与 MCP 客户端页「全部分类」标签，点击可快速清除分类筛选
- 🟠 同步移除无数据时的标签栏隐藏逻辑；卡片审计行与详情右侧抽屉保持不变
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.107

## [3.1.106] - 2026-12-14

作者：影子（Yingzi）

### 🎨 AI 能力卡片与详情抽屉
- 🟠 Skill 卡片将创建人、创建时间拆为独立审计行，时间统一显示为 `YYYY-MM-DD HH:mm`，完整原值保留在 `title`/`datetime`，操作按钮单独成行右对齐，不再截断
- 🟠 Skill/MCP 详情弹窗改为右侧抽屉：`offset: 'r'`、`anim: 'slideLeft'`、`maxHeight: '100vh'`、`shade: 0.1`；编辑弹窗仍保持居中
- 🟠 公共弹窗高度适配对左右抽屉跳过强制垂直居中，避免贴边抽屉被推离边缘；普通弹窗居中逻辑不变
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.106

## [3.1.105] - 2026-12-14

作者：影子（Yingzi）

### 🎨 AI 能力分类标签
- 🟠 Skill 技能页移除「全部类型」标签，MCP 客户端页移除「全部分类」标签；统计卡已展示分类数量，不再重复显示
- 🟠 无具体分类时隐藏整条标签栏，保留已有分类标签的筛选能力；「重置」仍可清除分类条件
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.105

## [3.1.104] - 2026-12-14

作者：影子（Yingzi）

### 🎨 监控平台按钮文案
- 🟠 平台卡片「打开平台」改为「打开」，工具栏「新增平台」改为「新增」、「初始化常用平台模板」改为「初始化平台模板」；弹窗标题与空状态提示同步调整
- 🟠 新增 `monitor.open` 多语言键，中英文分别显示「打开 / Open」，避免依赖宽泛的源码替换映射
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.104

## [3.1.103] - 2026-12-14

作者：影子（Yingzi）

### 🎨 AI 能力表单布局
- 🟠 新建技能弹窗的「排序」与「启用」合并为同一行，不再分两行展示
- 🟠 MCP 客户端弹窗的「超时(秒)」与「启用」合并为同一行；窄屏下自动恢复单列
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.103

## [3.1.102] - 2026-12-14

作者：影子（Yingzi）

### 🎨 工作台页面布局统一
- 🟠 运维工作台与 AI 能力页统一使用 `.app-workbench` 单卡片 Tab 外壳，移除 Layui `layui-tab-card` 自带边框与阴影，消除“卡片内再套卡片”
- 🟠 AI 能力页压缩统计卡与面板间距，减少首屏内容高度，降低筛选区被视口底部截断的概率
- 🟡 新增工作台外壳契约测试；版本号与静态缓存参数同步到 3.1.102

## [3.1.101] - 2026-12-14

作者：影子（Yingzi）

### 🐛 操作日志搜索区
- 🟠 操作日志四个筛选条件改为紧凑四列布局，按钮组保持右侧；窄屏自动转为两列并将按钮组放到第二行右对齐
- 🟡 同步版本号与静态缓存参数，版本升至 3.1.101

## [3.1.100] - 2026-12-13

作者：影子（Yingzi）

### 🎨 搜索工具栏换行规则
- 🟠 修正公共搜索工具栏被固定为两行的问题：空间足够时条件与按钮恢复同一行，空间不足时按钮组自动换到第二行右对齐
- 🟠 `.search-fields` 改为弹性条件组，`.search-actions`/`.data-toolbar-actions` 恢复 `margin-left:auto`，保留窄屏紧凑样式
- 🟡 同步公共样式注释、契约测试、版本号与静态缓存参数到 3.1.100

## [3.1.99] - 2026-12-13

作者：影子（Yingzi）

### 🛠 代码审查修复
- 🟠 修正公共搜索工具栏 CSS 注释，使其与“搜索条件第一行、全部按钮第二行右对齐”的最终交互规则一致
- 🟡 扩展 `RuntimeGovernanceTests` 固化注释契约，防止后续维护再次引入过时描述
- 🟡 同步版本号、静态缓存参数与打包校验脚本，版本升至 3.1.99

## [3.1.98] - 2026-12-13

作者：影子（Yingzi）

### 🎨 运维按钮文案
- 🟠 定时任务与 SSH 凭据的新增按钮统一显示“新增”，分别保留 `addSchedBtn`、`addCredBtn` 的既有事件绑定
- 🟡 新增 `RuntimeGovernanceTests` 固化按钮文案契约；静态资源缓存版本同步到 3.1.98

## [3.1.97] - 2026-12-13

作者：影子（Yingzi）

### 🎨 搜索工具栏两行规则
- 🟠 按最终规则固定搜索区两行结构：搜索框与全部状态/下拉筛选条件在第一行，全部按钮在第二行右对齐
- 🟠 所有列表页将 `<select>` 从按钮组移回条件组，`.search-actions` 仅保留按钮及数据页动作占位符；公共 CSS 固定两组各占整行
- 🟡 扩展 `RuntimeGovernanceTests` 禁止操作组内出现下拉条件；浏览器验证多页面两行结构与右侧对齐；静态资源缓存版本同步到 3.1.97

## [3.1.96] - 2026-12-13

作者：影子（Yingzi）

### 🎨 搜索工具栏公共组件
- 🟠 新增全站统一的 `.search-fields` + `.search-actions` 搜索工具栏契约：输入框靠左，下拉筛选与全部按钮靠右；宽度不足时操作组自然向中间收拢，超过单行后操作组整行右对齐
- 🟠 接入用户、角色、系统配置、权限、服务器、AI 能力、日志、字典、菜单、批量任务、日志分析及五类数据管理页，消除多套搜索区样式并存
- 🟡 扩展 `RuntimeGovernanceTests` 固化公共类名与页面接入契约；浏览器验证宽屏单行、窄屏两行；静态资源缓存版本同步到 3.1.96

## [3.1.93] - 2026-12-13

作者：影子（Yingzi）

### 🎨 数据页工具栏全局统一
- 🟠 将岗位管理验证过的响应式工具栏模式推广到职级管理、会员等级、部门管理和地区管理：搜索框左侧弹性占位，状态与全部操作按钮进入右侧可换行操作组
- 🟠 新增 `DataAdmin.toolbarActionButtons()` 公共生成器，统一生成导入、导出、启用、停用、删除按钮及权限属性；页面只保留一个 `data-toolbar-actions` 占位符
- 🟡 公共 `DataAdmin.bindTableToolbar()` 同时绑定搜索栏按钮与表格工具栏动作，五个页面移除重复表格工具栏模板；扩展 `RuntimeGovernanceTests` 固化全局契约，静态资源缓存版本同步到 3.1.93

## [3.1.90] - 2026-12-13

作者：影子（Yingzi）

### 🎨 弹窗高度自适应
- 🟠 修复角色管理“查看”弹窗在视口变小后仍保持打开时 `max-height` 的问题：公共 `LayuiUI.dialog` 现在监听 resize 并重新计算已打开弹窗高度
- 🟠 内容少时按内容高度收缩，内容多时仅在内容区滚动，底部取消/保存按钮始终可见；角色、用户、系统配置等所有标准弹窗一并受益
- 🟡 新增 `FrontendVisibilityTests` 固化 resize 重算契约；浏览器在 800px 与 520px 视口验证弹窗高度与按钮位置；静态资源缓存版本同步到 3.1.90

## [3.1.88] - 2026-12-13

作者：影子（Yingzi）

### 🐛 分页布局统一修复
- 🟠 修复系统配置页搜索/重置后“共 X 条”掉到“跳至/确定”之后的问题：根因是 `table.reload` 传入了局部 `page: {curr:1}`，覆盖全局 `layout`
- 🟠 系统配置、角色管理、运维审计/定时任务/凭据表格的重载统一改为 `LayuiUI.standardPage({...})`，保留 `count → prev → page → next → skip → limit` 顺序
- 🟡 新增 `RuntimeGovernanceTests` 固化表格重载不得使用裸 `page:{curr:1}` 的契约；浏览器验证搜索后分页首位仍为“共 X 条”；静态资源缓存版本同步到 3.1.88

## [3.1.87] - 2026-12-13

作者：影子（Yingzi）

### 🎨 岗位管理搜索工具栏
- 🟠 将岗位管理的状态筛选、搜索、新增、重置、导入、导出、启用、停用、删除统一收进可换行操作组，搜索框保持左侧弹性占位
- 🟠 按“放得下单行、放不下两行”的响应式规则调整：宽屏全部同行，窄屏操作组自动落到第二行并右对齐；显示顺序与全局按钮语义保持一致
- 🟡 公共 `DataAdmin.bindTableToolbar` 支持搜索栏按钮复用表格工具栏动作，新增 `RuntimeGovernanceTests` 固化顺序、颜色类与换行契约；静态资源缓存版本同步到 3.1.87

## [3.1.86] - 2026-12-13

作者：影子（Yingzi）

### 🐛 查看弹窗统一修复
- 🟠 修复角色管理“查看”弹窗中“取消”按钮无响应的问题：根因是只读弹窗只有一个按钮时页面未配置 `yes` 回调
- 🟠 在公共 `LayuiUI.dialog` 中统一处理单“取消”按钮场景，角色、用户、系统配置、服务器、日志等查看弹窗一并生效；不需要逐页补回调
- 🟡 新增 `FrontendVisibilityTests` 固化公共关闭契约，并在浏览器验证角色查看弹窗标题、取消按钮可见且点击后关闭；静态资源缓存版本同步到 3.1.86

## [3.1.85] - 2026-12-13

作者：影子（Yingzi）

### 🎨 数据工具栏按钮规范
- 🟠 全局统一导入、导出、启用、停用、删除按钮：移除文案前置图标，仅保留文字
- 🟠 文案由“批量启用/批量停用/批量删除”收敛为“启用/停用/删除”，中英文翻译同步更新；按语义将“批量停用”改为“停用”
- 🟡 新增 `FrontendVisibilityTests` 固化按钮纯文案与短标签契约，并在浏览器验证部门页和用户页按钮均无图标；静态资源缓存版本同步到 3.1.85

## [3.1.84] - 2026-12-13

作者：影子（Yingzi）

### 🎨 列表工具栏布局统一
- 🟠 修复角色管理、系统配置页“新增/批量删除”按钮与搜索框分成两行的问题：按钮原本放在 Layui 表格工具栏模板中，被渲染为表格上方独立一行
- 🟠 操作按钮统一收进 `.search-bar .search-btns`，与搜索/重置同处一行，并移除表格工具栏里重复的“刷新”入口；角色、系统配置不再保留 `#toolbarTpl`
- 🟡 扩展 `RuntimeGovernanceTests` 与 `MissingSearchAndLayoutTests` 固化按钮顺序、权限控制和无表格工具栏契约，静态资源缓存版本同步到 3.1.84

## [3.1.83] - 2026-12-12

作者：影子（Yingzi）

### 🎨 表格工具栏布局修复
- 🟠 修复部门管理、地区管理页表格工具栏按钮在仍有横向空间时换行的问题：根因是 Layui 默认给右侧工具保留 `120px`，而页面已设置 `defaultToolbar: []`
- 🟠 在公共表格渲染入口按实际 DOM 同步空工具栏标记，回收无用留白；普通 `table.render` 与 `treeTable.render` 均生效，不针对页面写局部补丁
- 🟡 新增 `FrontendVisibilityTests` 回归断言，并在 1100px 视口验证两页导入/导出/批量操作按钮均在同一行；静态资源缓存版本同步到 3.1.83

## [3.1.82] - 2026-12-12

作者：影子（Yingzi）

### 🐛 访问令牌页修复
- 🟠 修复状态筛选下拉框宽度：局部 `min-width:220px` 覆盖了全局状态控件规范，改为与全局一致的 `110px`
- 🟠 修复“最后使用”列始终为空：`_check_token_state` 成功校验访问令牌后写入 `last_used_at`，并以 60 秒为最小写入间隔避免热点写
- 🟡 新增 `TokenUsageAndFilterTests` 固化使用时间写入与搜索栏宽度契约，静态资源缓存版本同步到 3.1.82

## [3.1.81] - 2026-12-12

作者：影子（Yingzi）

### 🔍 搜索能力恢复
- 🟢 角色管理、系统配置恢复搜索栏，支持按名称/标识/描述与配置键/值/描述过滤，查询/重置与回车触发
- 🟢 `role_list`、`config_list` 增加 `keyword` 查询参数，分页与运行时权限过滤保持不变

### 🎨 样式回归修复
- 🟠 修复主题编辑器“实时预览”标题与按钮在窄卡片下换行且左对齐的问题，恢复标题左、操作右的同一行布局
- 🟠 修复运维管理页双层边框：根因是 layui `.layui-tab` 自带 `1px` 边框与阴影，不是页面容器多套一层；统一工作台内移除该组件边框与阴影
- 🟡 新增 `MissingSearchAndLayoutTests` 固化搜索入口与两处样式修复，静态资源缓存版本同步到 3.1.81

## [3.1.80] - 2026-12-12

作者：影子（Yingzi）

### 🐛 搜索栏标签顺序修复
- 🟠 修复全局搜索栏中输入框显示在标签前面的问题：`.layui-input-inline` 的 `float:left` 脱离文档流，导致视觉顺序与 DOM 顺序相反
- 🟡 搜索栏表单项改为 `inline-flex` 顺序布局并显式取消输入框浮动，确保“标签 → 输入框”稳定呈现
- 🟡 更新 `SearchToolbarLayoutTests` 固化标签顺序契约，静态资源缓存版本同步到 3.1.80

## [3.1.79] - 2026-12-12

作者：影子（Yingzi）

### 🐛 搜索栏换行修复
- 🟠 修复用户管理、部门、字典、岗位、职级、权限、地区等页面在容器留白统一后搜索按钮换行的问题
- 🟠 根因是全局 `.page-container .layui-form-label` 强制 `120px` 宽度且设为 `display:block`，导致关键词/状态项各占两行、按钮组被挤到下一行；不是页面 padding 本身
- 🟡 全局 `.search-bar` 标签与输入恢复 `inline-block`，标签使用自然宽度并取消浮动，按钮组固定同行右侧对齐；窄屏仍允许换行
- 🟡 更新 `SearchToolbarLayoutTests` 固化搜索栏布局契约，静态资源缓存版本同步到 3.1.79

## [3.1.78] - 2026-12-12

作者：影子（Yingzi）

### 🎨 AI 能力页样式统一
- 🟡 Skill / MCP 筛选区改为全局紧凑工具栏样式：移除大块灰底与上方标签，查询/重置保持右侧对齐，输入控件宽度统一
- 🟡 技能与 MCP 空状态改为横跨整行，不再只占卡片网格一列造成大片空白
- 🟡 为视觉隐藏的筛选标签补充 `aria-label`，保持键盘与读屏可用性；窄屏下控件恢复全宽
- 🟡 新增 `AiCapabilitiesStyleTests` 固化筛选栏与空状态样式契约，静态资源缓存版本同步到 3.1.78

## [3.1.77] - 2026-12-11

作者：影子（Yingzi）

### 📐 全局页面容器居中
- 🟠 修复 AI 能力等页面卡片几乎铺满 iframe、左右外留白过窄的问题：标准页面容器统一改为 `width: calc(100% - 64px)`、`max-width: 1440px`、`margin: 0 auto`
- 🟡 残留页面局部 `padding: 16px 18px` / `18px` 统一为全局 `20px 24px`，确保与 AI 能力页容器左右留白一致
- 🟡 窄屏下恢复全宽并保留 12px 内边距，避免小屏被过度压缩
- 🟡 更新 `PageContainerLayoutTests` 固化全局容器居中契约，静态资源缓存版本同步到 3.1.77

## [3.1.76] - 2026-12-11

作者：影子（Yingzi）

### 🎨 批量执行表单布局
- 🟡 批量执行表单调整为两行两列：第一行“目标服务器 / 超时(秒)”，第二行“执行命令 / 执行按钮”
- 🟡 移除执行按钮的单独宽度覆盖，按钮恢复全局 Layui 尺寸；窄屏下表单项统一单列展示
- 🟡 更新 `OpsBatchResultTableTests` 固化新布局契约，静态资源缓存版本同步到 3.1.76

## [3.1.75] - 2026-12-11

作者：影子（Yingzi）

### 🔍 代码审查修复
- 🟠 修复 MCP 分类 Tab 直接拼接用户填写分类导致的存储型 XSS，分类值用于属性与文本时统一转义
- 🟠 修复仅具备 `ai_config:add` 的用户通过导入接口覆盖已有 Skill/MCP 配置的权限绕过；覆盖已有记录一律要求 `ai_config:edit`
- 🟠 `test` extra 增加 `PyYAML>=6.0`，避免 core CI 矩阵运行 Skill ZIP 导入测试时报 `ModuleNotFoundError`
- 🟠 修复技能详情“新增/编辑文件”固定打开首个文件且空内容覆盖的问题：新增文件独立入口，逐文件提供编辑按钮并加载真实内容
- 🟡 MCP 批量导入对 `is_active` / `timeout` 做类型归一化与范围校验，非法值返回 400 而非 500
- 🟡 技能导入对 `config.tags` 非法回退值返回 400；文件查看器增加请求序号防竞态；详情弹层刷新前先关闭旧层
- 🟠 修复技能详情弹层传原生 DOM/jQuery 对象导致 layui 报 `r.parents is not a function` / `getBoundingClientRect is not a function` 而无法打开的问题，改为传 HTML 字符串并在 `success` 中重新绑定事件
- 🟡 迁移 0007 不再把 MCP `type` 错误回填为 transport；公共图标选择器与按钮接入 i18n
- 🟡 新增 `CodeReviewBackendTests` / `CodeReviewStaticTests` 固化以上回归，静态资源缓存版本同步到 3.1.75

## [3.1.74] - 2026-12-11

作者：影子（Yingzi）

### 🐛 全量回归修复
- 🟠 修复 MCP 列表序列化在测试替身/非字符串字段下抛出 `Mock is not JSON serializable` 的问题，分类/类型/封面/创建人统一安全转字符串
- 🟢 补齐 Skill ZIP、URL/目录导入与 MCP 批量导入相关 52 条英文翻译并重新生成 `django.mo`，消除 i18n 完整性失败
- 🟡 更新过时的静态契约断言：公共图标选择器、监控平台工具栏、终端权限迁移、分页特例与 README 中 PyYAML 依赖说明
- 🟡 静态资源缓存版本同步到 3.1.74

## [3.1.73] - 2026-12-11

作者：影子（Yingzi）

### 🧩 图标选择器共用
- 🟢 菜单管理改用公共 `LayuiUI.iconPicker`，删除本地重复图标清单与选择弹窗；监控平台与菜单管理共用同一套搜索式图标选择交互
- 🟢 图标选择器样式抽到全局 `admin.css`，使用 `ui-icon-*` 通用类名，避免页面局部样式分叉
- 🟡 新增 `IconPickerSharingTests`，固化两页复用公共选择器且菜单本地实现已移除

## [3.1.72] - 2026-12-11

作者：影子（Yingzi）

### 📦 发布打包预检
- 🟢 新增 `scripts/verify_package.py`：校验 pyproject/包版本/Tag 一致，构建 sdist+wheel，检查 METADATA、静态缓存参数与关键文件（页面、模板、迁移、种子数据、设置模板）
- 🟢 `pyproject.toml` 许可证元数据改为 SPDX `license = "MIT"` + `license-files`，移除已弃用的 license classifier，消除 setuptools 构建警告
- 🟡 `docs/RELEASE_GUIDE.md` 增加打 Tag 前本地预检步骤；`scripts/README.md` 补充打包预检说明；作者署名统一为影子（Yingzi）
- 🟡 静态资源缓存版本与发布文档版本同步到 3.1.72

## [3.1.71] - 2026-12-11

作者：影子（Yingzi）

### 📐 页面容器留白统一
- 🟠 修复运维工作台、AI 能力、监控平台三页在窄屏 iframe 中把 `.page-container` 覆盖为 `16px` 导致左右留白偏窄的问题，统一保持全局 `20px 24px`
- 🟡 新增 `PageContainerLayoutTests` 固化全局与页面容器留白契约，静态资源缓存版本同步到 3.1.71

## [3.1.70] - 2026-12-11

作者：影子（Yingzi）

### 🎨 监控平台页样式统一
- 🟢 工具栏按全局规范重排：搜索框、分类、查询/重置在左，新增平台与初始化模板在右；输入框与下拉宽度统一
- 🟢 卡片补齐设计规范：标题/标识/URL 单行省略并支持悬浮查看，描述两行截断，状态徽标固定右上角且不再换行；卡片悬浮提升并高亮边框
- 🟢 平台弹窗图标改为公共可搜索图标选择器，与菜单管理一致；排序与启用开关合并为同一行
- 🟡 公共 `common.js` 新增 `LayuiUI.iconPicker` 与完整 Layui 图标清单；新增 `MonitorStyleTests` 固化样式与交互契约

## [3.1.69] - 2026-12-11

作者：影子（Yingzi）

### 🧹 文案统一
- 🟡 模型配置查看弹窗的按钮文案由“关闭当前”改为“取消”，与新增/编辑弹窗保持一致
- 🟡 新增 `test_config_view_dialog_uses_cancel_button` 固化按钮文案，静态资源缓存版本同步到 3.1.69

## [3.1.68] - 2026-12-11

作者：影子（Yingzi）

### 🔍 运维工作台列表筛选补齐
- 🟢 操作审计、定时任务、SSH 凭据三个 Tab 补齐统一搜索栏：关键字、状态/结果/类型筛选、查询与重置，回车与下拉变更即时触发
- 🟢 后端列表接口扩展查询参数：审计支持 `keyword` / `success`，定时任务支持 `keyword` / `is_active`，凭据支持 `keyword` / `cred_type` / `is_active`
- 🟠 修复 SSH 凭据列表操作列右侧留白：隐藏 Tab 首次渲染宽度为 0 时不再永久沿用空缓存，切换 Tab 后主动重算；`table.reload` 生成新类名时也会重新采样

### 🧪 回归与版本
- 🟡 新增 `OpsListFilterTests` / `OpsListSearchUiTests`，覆盖三个接口筛选、搜索栏与表格拉伸契约
- 🟡 静态资源缓存版本统一到 3.1.68

## [3.1.67] - 2026-12-11

作者：影子（Yingzi）

### 🎨 批量执行布局优化
- 🟢 批量执行表单收敛为两行：第一行目标服务器，第二行执行命令、超时(秒)与执行按钮，减少纵向占用并对齐工作台其他 Tab
- 🟢 执行结果由纯文本面板改为统一 Layui 列表，展示批次、服务器、命令、成功状态、退出码与耗时；操作列提供“详情”按钮查看完整 stdout/stderr、截断提示与执行元数据
- 🟡 新增 `OpsBatchResultTableTests`，固化表单栅格、结果表格与详情入口契约；静态资源缓存版本同步到 3.1.67

## [3.1.66] - 2026-12-11

作者：影子（Yingzi）

### 🐛 首页监控实时刷新修复
- 🟠 修复父窗口已给出 `theme_only: false` 时实时刷新未启动的问题：原逻辑在 `window.__dashboardStartRealtime` 定义前尝试调用，导致 SSE/轮询均未启动，CPU、内存、网络图表只有首次采样点或空白
- 🟡 在实时处理函数定义完成后补启动调用，并增加 `realtimeStarted` 防重复保护，避免与 mode API 兜底回调重复建立连接
- 🟡 新增 `DashboardRealtimeTests` 固化启动时序与 SSE/轮询降级契约

## [3.1.65] - 2026-12-11

作者：影子（Yingzi）

### 🧩 Skill 市场化字段与导入补齐
- 🟢 `SkillDefinition` 新增独立 `category` / `version` / `tags` / `creator` 字段，卡片、详情、筛选与表单不再依赖 `config.category` 推断；`django_layuix_ai.0007_skill_mcp_market_fields` 递增迁移从旧 `config` / `metadata` 回填
- 🟢 新增 URL 与本机目录导入：`POST /admin/api/ai/skills/import/` 支持 `url` 字段，`POST /admin/api/ai/skills/import-directory/` 接收目录文件；URL 下载复用 AI Base URL 的 SSRF 校验并校验重定向
- 🟢 新增包内文件管理：`POST/DELETE /admin/api/ai/skills/<id>/file/manage/` 支持新增或删除文件，详情面板可查看、新增、删除 UTF-8 文本文件
- 🟡 列表关键字扩展到描述、分类与标签；创建人与真实创建时间在卡片和详情展示

### 🧩 MCP 服务市场补齐
- 🟢 `MCPServer` 新增独立 `category` / `type` / `tools` / `cover` 字段，卡片展示分类、类型、工具数与封面，详情展示完整工具列表
- 🟢 新增 `POST /admin/api/ai/mcp-servers/import/` 批量导入、`GET /admin/api/ai/mcp-servers/export/` 导出与 `GET /admin/api/ai/mcp-servers/template/` 模板下载；导出只回传凭据配置状态，不下发明文
- 🟡 MCP 筛选扩展为分类 Tab、传输方式、服务类型与状态（启用/停用/有工具/无工具）组合

### 🧪 回归与文档
- 🟡 新增 `SkillMcpMarketTests`，覆盖独立字段保存/筛选、URL 与目录导入、文件管理、MCP 导入导出模板、权限与前端入口契约
- 🟡 README、`docs/OPS_AI_INTEGRATION.md` 补充字段映射、导入导出接口与安全边界；版本与静态资源缓存参数统一到 3.1.65

## [3.1.64] - 2026-12-11

作者：影子（Yingzi）

### 🧩 Skill 官方标准兼容
- 🟢 Skill 兼容官方 Agent Skills 目录格式：`SKILL.md` frontmatter 支持必填 `name` / `description` 与可选 `license` / `compatibility` / `metadata` / `allowed-tools`，正文保存到技能提示词；`name` 校验小写字母、数字与连字符规则，拒绝重复 YAML 键
- 🟢 新增 ZIP 导入：顶层唯一目录须与 `name` 一致，包内文件以相对路径入库并提供 `GET /admin/api/ai/skills/<id>/file/?path=...` 查看；文本直存、二进制 base64 存储
- 🟠 导入增加上传 10MB、单文件 2MB、解压总量 20MB、文件数 200 限制，拒绝绝对路径、`..`、反斜杠与 Zip Slip；按 `code` / `name` 覆盖更新技能并标记 `source=zip`，手工新增/编辑标记 `manual`

### 🛠 修复与回归
- 🟠 修复 `ai_resource_delete` 用 `_` 接收删除结果覆盖 gettext 别名，导致删除接口返回时抛 `TypeError` 的问题，Skill 删除功能恢复正常
- 🟡 新增 `SkillPackageCompatibilityTests`，覆盖合法导入/文件查看、无效 frontmatter、目录名不一致、Zip Slip、覆盖更新、手工编辑、权限与前端入口契约

### 📚 文档与版本同步
- 🟡 README、`docs/OPS_AI_INTEGRATION.md` 补充官方 Skill 字段映射、ZIP 导入限制、接口清单与 PyYAML 依赖；`docs/CONFIG_REFERENCE.md`、`docs/DOCS_INDEX.md` 与静态资源缓存参数统一到 3.1.64

## [3.1.63] - 2026-12-11

作者：影子（Yingzi）

### 🛠 运维工作台修复
- 🟠 修复统一工作台合并后服务器管理“新增”按钮无响应的问题：恢复 `$('#addServerBtn').on('click', openServerForm(null))` 事件绑定
- 🟡 删除工具栏中与 Tab 重复的“批量执行 / 自动化/审计”快捷按钮，保留 Tab 作为唯一入口
- 🟡 增加 `OpsWorkbenchToolbarTests` 回归测试，防止按钮绑定和重复入口回退

## [3.1.62] - 2026-12-11

作者：影子（Yingzi）

### 🧹 提示词功能移除
- 🔴 提示词（PromptTemplate）功能彻底移除：AI 页面只保留模型配置、Skill 技能、MCP 客户端三个 Tab，提示词 Tab、表单、渲染接口与相关权限注册一并删除
- 🟠 新增 `django_layuix_ai.0005_delete_prompt_template`（依赖 `0004_fix_ordering`），以 state-only 方式移除 `PromptTemplate` 模型状态，物理表 `ai_prompt_template` 保留且不执行 DDL；Skill 自身的「技能提示词」字段与 AI 日志分析内置 `system_prompt` 实现细节不受影响

### 📚 文档与版本同步
- 🟡 README、`docs/OPS_AI_INTEGRATION.md`、`docs/DOCS_INDEX.md` 删除提示词功能说明，API 表只保留 Skill 与 MCP 资源；配置模板与示例工程注释同步移除提示词表述
- 🟡 包版本、uv.lock、文档当前版本说明与静态资源缓存参数统一到 3.1.62

## [3.1.61] - 2026-12-11

作者：影子（Yingzi）

### 🎨 AI 能力页三类资源 UI 定稿
- 🟡 提示词：补齐统计卡、关键字/类型筛选与列表展示，列表与新建表单沿用既有 `ai_config` 权限码和后端接口
- 🟡 Skill：按分类展示技能统计卡与技能卡片，补充技能详情和配置说明（提示词需为 JSON 对象，分类取 `config.category`）
- 🟡 MCP 服务：按传输方式/启用状态展示统计卡与筛选，服务以卡片呈现并附分类标签，新增使用指南与 JSON 配置导入入口
- 🟠 修复 Tab 的 `lay-id` 缺失导致 hash 初始化与切换失效：四个 Tab 补齐 `lay-id`，初始激活改为按 `location.hash` 对应的 `lay-id` 调用 `element.tabChange`，`#prompts` / `#skills` / `#mcp-servers` 深链可正常定位

### 📚 文档与版本同步
- 🟡 README、文档索引与配置参考的当前版本说明、静态资源缓存参数统一到 3.1.61

## [3.1.60] - 2026-12-11

作者：影子（Yingzi）

### 🧭 运维入口收敛为统一工作台
- 🟠 服务器管理与运维自动化合并为统一运维工作台：内置「服务器管理」菜单展示名更新为「运维管理 / Ops Workbench」，保留 `server:view` 权限码；旧「运维自动化」菜单由 `django_layuix_rbac.0021_remove_ops_automation_menu` 与 `init_menu` 幂等清理，仅按 name + path 精确匹配，管理员自定义的同名菜单不受影响，挂在旧菜单下的子菜单改挂到统一入口
- 🟡 旧 `/static/layui/pages/ops-automation.html` 仅保留为兼容跳转页，`#batch` / `#audit` / `#scheduled` / `#credentials` 直接落到 `/static/layui/pages/server.html` 对应 Tab；统一工作台入口为 `server.html`

### 🤖 AI 三类资源 UI 拆分
- 🟡 AI 能力页的提示词、Skill、MCP 客户端改为各自独立的列表与表单，保留 `#prompts` / `#skills` / `#mcp-servers` hash 定位、既有权限码与后端接口不变

### 🚀 启动链路澄清
- 🟡 Daphne 单进程同时提供 HTTP + WebSocket + 后台终端 SSH（Channels Consumer + Paramiko）：仅后台终端需要 `daphne -b 0.0.0.0 -p 8000 myproject.asgi:application`；`runserver` 不提供终端 WebSocket
- 🟡 arq worker **只负责定时任务**，需与 Daphne 并行常驻 `arq myproject.arq_worker.WorkerSettings`；若项目尚无 `myproject/arq_worker.py`，需按文档创建该文件，定时任务才会真正生效
- 🟡 旧独立 webssh 服务不再需要，独立 WS 相关依赖与路由此前已移除

### 🗃 数据迁移
- 🟠 新增 `django_layuix_rbac.0021_remove_ops_automation_menu`（依赖 `0020_repair_ops_menu_paths`）：幂等收敛旧运维自动化菜单并设置统一工作台展示名/权限码，反向为空操作

### 📚 文档与版本同步
- 🟡 README 与 `docs/OPS_AI_INTEGRATION.md` 补充启动矩阵；`docs/CONFIG_REFERENCE.md` 说明旧运维自动化入口仅为兼容跳转、统一入口为 `server.html`；静态资源缓存参数与当前版本说明统一到 3.1.60

## [3.1.59] - 2026-12-11

作者：影子（Yingzi）

### 🔒 安全配置与部署收紧
- 🔴 AI Base URL 默认拒绝私网、回环、链路本地、保留地址与云元数据地址；仅当 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True` 时放开 IP 段检查，供本机/容器测试使用，协议与字符白名单仍然生效
- 🔴 X-Forwarded-For 不再无条件采信：`LAYUIX_TRUST_X_FORWARDED_FOR` 默认 `False`，仅在开启且 `REMOTE_ADDR` 命中 `LAYUIX_TRUSTED_PROXY_IPS` 白名单时才取 XFF 首段；反向代理部署才需要开启
- 🟠 `LAYUIX_OPS_LOG_ALLOWED_DIRS` 默认值移除 `/home`，现为 `/var/log,/var/logs,/data/logs,/opt/logs`；示例工程与四套场景模板同步
- 🟡 iframe 策略调整：保留 `XFrameOptionsMiddleware` 并设 `X_FRAME_OPTIONS='SAMEORIGIN'`，后台同源 iframe 可正常工作，无需再移除中间件

### 🧹 代码结构与依赖
- 🟡 `ops/views.py` 按职责拆分为 `server_views` / `command_views` / `audit_views` / `credential_views` / `scheduled_views` / `monitor_views` / `common_views`，安全校验收敛到 `ops/security.py`；`views.py` 仅保留 import / re-export，既有导入路径与补丁点不变
- 🟡 修复插件依赖校验重复提示「缺少依赖」的问题；`arq` 已在 `pyproject.toml` 的 `ops` / `all` extras 声明并写入 `uv.lock`

### 📚 文档与版本同步
- 🟡 README、`CONFIG_REFERENCE.md`、`OPS_AI_INTEGRATION.md`、`settings_templates/README.md` 补充上述配置项、部署口径与代码结构说明；静态资源缓存参数与当前版本说明统一到 3.1.59

## [3.1.58] - 2026-12-11

作者：影子（Yingzi）

### 🛠 权限路径与部署开关
- 🟠 修复 `repair_permission_paths()` 会把同一权限码的多个合法页面强制改回首个路径的问题：`server:view` 与 `ai_config:view` 的合法页面路径集合现在会被保留，避免菜单自愈与权限目录规范化互相覆盖
- 🟡 示例工程 `LAYUIX_SERVE_STATIC` 恢复环境变量读取，正式部署可通过 `LAYUIX_SERVE_STATIC=0` 关闭 Django 托管源码静态文件，与 README 部署说明一致

## [3.1.57] - 2026-12-11

作者：影子（Yingzi）

### 🧩 菜单与 AI 能力修复
- 🟠 修复存量库中「服务器管理」菜单 path 被写成 `monitor.html` 导致打开监控平台、两个菜单同时高亮的问题；新增 `django_layuix_rbac.0020_repair_ops_menu_paths` 数据迁移与 `init_menu` 自愈逻辑，只修正已知错误路径，不覆盖自定义配置
- 🟠 修复 AI 能力页「提示词 / Skill 技能 / MCP 客户端」新增弹窗的 `Laytpl RenderError: 变量名 is not defined`：模板中的字面量 `{{变量名}}` 改为 HTML 实体，laytpl 不再将其当 JS 表达式执行
- 🟡 运维自动化页面按项目全局后台风格重构：统一卡片、表单栅格、Tab、工具栏与表格容器，保持原有接口、字段与交互不变

### 📚 文档澄清
- 🟡 明确 `/ai-code-review`、`/pm-master`、`/Frontend Design Optimizer` 是开发辅助 Skill，不是后台「AI 能力」页中的业务提示词、Skill 或 MCP 客户端配置

## [3.1.56] - 2026-12-11

作者：影子（Yingzi）

### 🧹 静态资源缓存一致性
- 🟠 `permission.html` 等 6 个页面统一将 `data-admin.js` 缓存参数从旧值 `?v=4` 升级到当前版本，避免浏览器缓存读取失败后出现 `DataAdmin is not defined`
- 🟡 示例工程静态资源开关改为读取 `settings.LAYUIX_SERVE_STATIC`，本地开发默认开启源码目录静态服务；全站静态资源缓存参数同步到 3.1.56

## [3.1.55] - 2026-12-11

作者：影子（Yingzi）

### 🩹 未迁移数据库启动保护
- 🟠 `RbacSessionMiddleware` 在读取会话激活角色时捕获 `OperationalError` / `ProgrammingError`；数据库尚未执行 `migrate` 时降级为匿名用户，避免 `/admin/` 与 `/favicon.ico` 等普通请求因缺少 `django_session` 表而全部返回 500
- 🟡 README 启动步骤补充：首次运行或新库必须先执行 `python manage.py migrate`，再执行 `python manage.py init_menu`；已有库升级也需先迁移再启动

## [3.1.54] - 2026-12-11

作者：影子（Yingzi）

### 🐞 交互与页面修复
- 🟠 插件配置弹窗改用 `apiGet(configUrl, true)` 读取后端原始 `data`（`{plugin_key, config, enabled}`），修正此前解包后取不到 `config` 导致已有配置显示为空的问题，打开弹窗可正确回填当前配置
- 🟠 服务器列表「日志分析」Tab URL 追加 `?server_id=<服务器ID>`，分析页按当前服务器加载，避免从多台服务器跳转时串页
- 🟡 公共「更多」行菜单补充键盘导航：`ArrowDown` / `ArrowUp` 在可见菜单项间循环移动焦点，`Home` / `End` 跳到首项/末项，`Escape` 仍关闭菜单并归还焦点

### 🔐 终端与调度加固
- 🟠 终端票据改为原子消费：`verify_terminal_ticket(consume=True)` 先用 `cache.add(<key>:consumed, '1', timeout=剩余有效期+1)` 原子占位，仅一个并发握手能成功核销并删除票据，冲突请求直接拒绝，防止同一票据并发重放；缓存异常时同样拒绝连接
- 🟠 ARQ 每分钟动态轮询对单任务失败隔离：`_run_scheduled_command_sync` 抛异常时记录含任务 ID 的错误日志并 `continue`，一个任务失败不再中断同轮后续任务

### 📚 文档与版本同步
- 🟡 静态资源缓存参数与当前版本说明同步到 3.1.54；`OPS_AI_INTEGRATION.md`、`CHANNELS_PERMISSION_GUIDE.md`、`CONFIG_REFERENCE.md`、`README.md` 补充票据原子消费与 ARQ 单任务失败隔离说明，`DOCS_INDEX.md` 当前版本更新
- 🟡 验证范围：`uv lock --check` 与 TOML / Python 语法检查通过；本轮未执行浏览器 E2E

## [3.1.53] - 2026-12-11

作者：影子（Yingzi）

### 🧹 移除旧终端兼容入口
- 🔴 删除 `/webssh/` 代理路由、`webssh_proxy()`、`webssh_url` 系统配置与 `LAYUI_CONFIG.webssh_url`，并清理模板标签、后台配置页特殊同步逻辑和示例/模板配置；不再维护独立 WebSSH 跳转分支
- 🟡 `ops` / `all` 依赖仅保留 `paramiko` / `arq` / `channels` / `daphne`，旧独立服务相关依赖与文档说明全部移除

### 📦 终端资源离线化
- 🟠 xterm.js、xterm.css、FitAddon 已下载并内置到 `django_layuix/static/layui/lib/xterm/`，终端页改为纯本地静态资源引用；断网或 CDN 不可用时不再影响后台终端
- 🟡 保留本地资源加载失败提示，包含对应 xterm 与 addon-fit 许可证文件

### 📚 升级说明与验证
- 🟡 文档补齐升级步骤：运行 `python manage.py init_menu` 注册 `server:terminal_shell`，管理员需在角色授权中重新分配；后台终端需通过 Daphne 启动 ASGI 服务
- 🟡 静态资源缓存参数与当前版本说明同步到 3.1.53；补充旧 WebSSH 入口已移除、xterm 本地资源部署方式说明

## [3.1.52] - 2026-12-11

作者：影子（Yingzi）

### 🔐 完整终端权限与握手加固
- 🔴 新增 `server:terminal_shell` 完整交互 Shell 权限：票据 API 与 WebSocket Consumer 均强制校验该权限；`server:terminal` 继续仅用于连接测试、单机/批量白名单命令执行，不再授予完整 Shell
- 🟠 终端票据改为一次性消费（默认有效期 60 秒），校验后立即删除缓存键；票据携带签发票据时的生效角色快照，避免 DSD 显式模式在 WS 连接时判定漂移
- 🟠 WebSocket 握手缺少 `Origin` 头时直接拒绝（close 1008）；跨域仍需显式配置 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`
- 🟡 交互式 Shell 审计在输出摘要之外记录脱敏后的输入 transcript（最近 4000 字符），不写入完整票据

### ⚙️ 调度、幂等与凭据复用
- 🟠 ARQ 改为每分钟动态轮询：每次触发时重新读取启用的 `ScheduledCommand` 并按五段 cron 判断；后台新建/修改任务无需重启 worker，`build_cron_jobs(rows)` 保留兼容参数
- 🟠 批量执行幂等键移除 10 秒时间桶：同一 `request_id` / `X-Idempotency-Key` 在结果 TTL 内复用首次结果，执行锁 TTL 覆盖最长任务时长，避免长任务期间重复执行
- 🟡 `Server.credential_id` 可通过 API 与 Django admin 配置已启用的复用凭据，减少内嵌密码/私钥

### 🧹 依赖、文档与前端修复
- 🟡 `ops` / `all` extras 删除 `webssh>=1.6.0`，保留 `paramiko` / `arq` / `channels` / `daphne`；README 旧 WebSSH 独立服务章节改为 legacy 兼容说明，依赖表不再包含独立 WS 服务栈
- 🟡 修复前端请求超时、Tab hash 缓存参数、日志页 `server_id` 切换、插件配置解包、终端 WSS 提示与 xterm 资源错误提示；静态资源缓存参数统一升到 3.1.52
- 🟡 `init_menu` 与 `example/menus.json` 注册 `server:terminal_shell` 按钮权限；旧库升级后管理员需重新分配该权限。同步 `CHANGELOG.md`、`CONFIG_REFERENCE.md`、`OPS_AI_INTEGRATION.md`、`DOCS_INDEX.md`、四套 settings 模板与示例文档

## [3.1.51] - 2026-12-11

### 🖥 后台内终端（WebSocket）
- 🟠 服务器列表「终端」改为在后台 Tab 打开独立终端页：先向 `/admin/api/ops/servers/<id>/terminal-ticket/` 申请短期票据（默认 60 秒），再连接 `/ws/ops/ssh/<server_id>/`；主机、端口、用户名与密码/私钥不再写入 URL，凭据只在服务端解析
- 🟡 终端链路改为 Django Channels Consumer + Paramiko，ASGI 服务器使用 Daphne，同端口提供 HTTP+WS；启动命令 `daphne -b 0.0.0.0 -p 8000 myproject.asgi:application`，示例工程提供 `asgi.py` / `routing.py` 与 `ASGI_APPLICATION` / `CHANNEL_LAYERS` 配置；同源请求按主机名放行，跨域场景需显式配置 `LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`；终端页通过 jsdelivr CDN 引入 xterm.js
- 🟡 终端配置收敛为 4 项（`LAYUIX_OPS_TERMINAL_WS_BASE_URL` / `TICKET_TTL_SECONDS` / `MAX_SECONDS` / `ALLOWED_ORIGINS`），默认 `ws_url` 使用当前 host 与同端口，同步 README、示例工程与 ops/all/rbac/ai 四套模板、`CONFIG_REFERENCE.md` 和 `OPS_AI_INTEGRATION.md`
- 🟡 `ops` / `all` extras 显式声明 `channels>=4.0` 与 `daphne>=4.0`；静态页缓存参数统一升到 3.1.51；新增 `OpsTerminalTests` 覆盖票据、权限、范围、Origin 校验、ASGI/路由配置与静态页断言

## [3.1.49] - 2026-12-10

### 🔒 运维低风险项闭环
- 🟡 批量执行新增幂等键：同一用户、目标、命令与 10 秒窗口复用结果，重复请求返回首次 `batch_id`，避免远程命令重复执行
- 🟡 Server、Credential、ScheduledCommand 增加 `version` 乐观锁字段与 `ops.0007` 递增迁移；版本过期返回 409，前端表单自动携带版本
- 🟡 命令执行默认启用白名单模式，拒绝管道、`;`、`&`、反引号、`$()` 等 Shell 语法；可通过 `LAYUIX_OPS_ALLOWED_COMMANDS` 追加允许命令
- 🟡 WebSSH 跳转不再把密码或私钥写入 URL，避免浏览器历史、Referer 与代理日志泄漏凭据
- 🟡 新增 3 项回归测试，同步 `CONFIG_REFERENCE.md` 与 `OPS_AI_INTEGRATION.md`

## [3.1.48] - 2026-12-10

### 🛠 运维管理专项审查
- 🔴 SSH 命令退出状态改为带截止时间的轮询，避免 `recv_exit_status()` 无超时挂死 Web worker 与 ARQ worker；日志查看连接改为 `finally` 关闭
- 🔴 SSH 默认启用严格主机密钥校验，支持 `LAYUIX_OPS_KNOWN_HOSTS_FILE`；仅显式关闭 `LAYUIX_OPS_STRICT_HOST_KEY_CHECKING` 时才允许首次自动信任
- 🟠 审计日志落库前脱敏密码、Bearer Token、`token`、`api_key` 与私钥块；危险命令黑名单覆盖 `-r -f`、`find -delete`、管道到 shell 等常见绕过写法
- 🟠 ARQ cron 支持五段语义，日/月字段在触发时过滤；定时任务目标服务器先校验再事务写入，避免半写入；监控/凭据/任务标识重复返回 400
- 🟠 服务器创建校验必填项，单接口操作拒绝停用服务器，监控令牌解密纳入错误处理；非法主键、布尔与枚举输入不再 500
- 🟡 运维页统一引入 `data-admin.css`，服务器管理按钮补权限标记，搜索框补 aria-label，删除确认使用全局国际化文案；插件页与日志分析页对齐卡片布局
- 🟡 新增 6 项运维专项回归测试，同步配置项与运维集成文档

## [3.1.47] - 2026-12-10

### 🧹 旧菜单残留清理
- 🟡 RBAC 启动与 `post_migrate` 都会清理不同路径写法的旧“AI 配置”菜单，并将子按钮迁移到“AI 能力”
- 🟡 菜单查询层直接过滤旧 AI 配置入口，即使旧库迁移状态异常也不会继续显示
- 🟡 新增 `0019_cleanup_legacy_ai_menu` 兜底数据迁移

## [3.1.46] - 2026-12-09

### 🧠 AI 页面整合
- 🟡 AI 配置合并为 AI 能力页面的第一个 Tab，页面统一为模型配置、提示词、Skill、MCP 四个 Tab，默认打开模型配置
- 🟡 支持 `#config` / `#prompts` / `#skills` / `#mcp-servers` hash 深链，旧 `/static/layui/pages/ai-config.html` 自动跳转到统一页面
- 🟡 菜单只保留“AI 能力”，新增递增迁移 `0018_remove_ai_config_menu` 与 `init_menu` 清理旧“AI 配置”菜单及其按钮；AI 配置权限码保持 `ai_config:*` 不变
- 🟡 修复统一弹窗固定高度导致的底部空白，表单弹窗改为按内容自适应；监控页与运维自动化页改用标准卡片布局并增加 `no-cache` 标记，避免浏览器继续使用旧页面
- 🟡 后端数据模型与 `/admin/api/ai/*` 接口不合并；同步 AI 插件入口、菜单映射、日志分析跳转与相关文档

## [3.1.45] - 2026-12-09

### 🎨 监控页工具栏统一
- 🟡 监控平台页改用 `layui-card + data-toolbar` 标准结构，与服务器管理等列表页保持一致
- 🟡 按钮口径统一为“搜索 / 新增 / 重置 / 初始化常用平台模板”，并分别采用默认、主色、次要与强调按钮类
- 🟡 新增 `monitor.add`、`monitor.initPresets`、`monitor.searchPlaceholder` 中英文词条，补齐国际化；新增布局回归测试

## [3.1.44] - 2026-12-09

### 🎛 运维弹窗体验统一
- 🟡 监控平台、AI 能力和运维自动化的表单弹窗统一改用 `LayuiUI.dialog` 与 `admin-dialog-form`，标题栏、表单间距、按钮和主题跟随全局样式
- 🟡 表单模板通过 `tplId/filter/data` 由统一组件渲染和回填，弹窗高度统一限制为 `80vh`，减少各自为政的 `layer.open`
- 🟡 文档明确服务器管理与监控平台是两个独立页面：前者维护 SSH 目标机，后者维护第三方平台入口和连通性探测

## [3.1.43] - 2026-12-09

### 📝 文档表达清理
- 🟡 将 README、`docs/`、配置模板说明与产品策略文档中的 `【事实】`、`【判断】`、`【边界】` 等 AI 式标签统一改写为自然段落或编号要点，共处理 323 处
- 🟡 保持技术事实、版本口径与链接不变，仅调整表达方式；主题-only、兼容矩阵、插件、多租户、OAuth2 等说明读起来更像人工维护文档

## [3.1.42] - 2026-12-09

### 🐛 示例工程静态资源加载修复
- 🔴 **修复 CSS/JS 返回 HTML 404** — 示例工程默认 `DEBUG=0` 时不再依赖 runserver 的静态托管；`example/myproject/urls.py` 显式从 STATICFILES_DIRS 提供 `/static/*`，正确返回 `text/css` / `application/javascript`
- 🟡 **登录页兜底** — `login.html` 增加 `t()` 与 `layui` 最小兜底，静态资源异常时不再抛出 `ReferenceError`，页面仍可显示中文占位文案
- 🟡 **部署边界** — 明确正式部署需设 `LAYUIX_SERVE_STATIC=0` 并执行 `collectstatic`；新增静态资源 MIME 与登录兜底回归测试

## [3.1.41] - 2026-12-09

### 📚 全量文档有效性审计
- 🟡 **能力口径校正** — README / INSTALLATION_TIERS / THEME_SYSTEM_GUIDE 明确主题-only 不含主题编辑器、AI 为独立 App、RBAC 仅 L2+ 必需；`[ops]` 依赖补入 `arq`
- 🟡 **版本与矩阵校正** — COMPATIBILITY 修正 Python 3.10/3.11 的 Django 上限并更新检查日期；RBAC3 迁移链更新至 0017，回滚示例改为 0016；OAUTH2 `is_public` 起始版本改回 3.1.27；配置项阈值起始版本改回 3.1.29
- 🟡 **命令与示例校正** — RELEASE_GUIDE 的 Python 版本读取命令兼容 Python 3.9；HOME_QUICK_LINKS 示例去掉硬编码旧版本；PLUGIN_GUIDE 示例最低版本同步当前基线
- 🟡 **历史与索引边界** — CONFIG_PRIORITY_DESIGN 标为历史设计记录；DATA_DICTIONARY、SPA_ROUTE 清理未决项；DOCS_INDEX 增加路径基准与历史 CHANGELOG 说明；修复多处相对路径前缀
- 🟡 **i18n 文档同步** — I18N_GUIDE 更新历史章节标签、验证清单日期、主题段落与源文案层说明；settings_templates README 修正 API 前缀为 `/admin/api/*`

## [3.1.40] - 2026-12-09

### 🧩 国际化与隐藏缺陷二次清零
- 🔴 **保存弹窗阻断修复** — 监控平台与 AI 能力页的 `layer.yes` 回调不再错误使用 `this.dataset`，改为闭包保存锁并在失败分支复位
- 🔴 **翻译层数据安全** — 源文案层使用 `WeakMap` 保存原文，支持中英往返；跳过 `TEXTAREA` 与 `data-i18n-ignore`，避免配置 JSON 与业务数据被改写
- 🔴 **注册接口 CSRF** — 移除 `csrf_exempt`，新增 `GET /admin/api/rbac/csrf/` 下发 CSRF 与语言 Cookie；前端从响应读取 Cookie 名，不再硬编码
- 🟠 **文案翻译收敛** — ops 响应函数统一走 rbac 翻译出口；enterprise_views 预格式化消息改为 gettext 模板；补齐 en/zh_Hans 双向 catalog 与动态消息译文
- 🟠 **覆盖与健壮性** — 短键策略修复表单标签、增量 Observer、语言切换广播同步到所有 iframe、动态按钮权限门控、保存锁补齐；新增语言白名单与 CSRF 回归测试
- 🟡 **配置与性能** — 新增 `LAYUIX_RESPECT_EXPLICIT_LANGUAGE`；ops/ai 列表改用 queryset 分页；提示按实际 `page_size` 生成；同步配置文档与变更日志

## [3.1.39] - 2026-12-09

### 🌐 页面级国际化清零与隐藏缺陷修复
- 🟢 **5 个页面国际化全覆盖** — `ai-capabilities` / `plugin-dependencies` / `register` / `monitor` / `ops-automation` 接入 `I18N.zhToEn` 源文案翻译层，覆盖静态文本、表单模板、动态卡片、弹窗与浏览器标题；自动跟随语言切换与 DOM 更新
- 🔴 **注册页安全加固** — 表单显式 POST 到注册 API，避免 JS 失效时密码进入 URL；后端补齐用户名长度与邮箱格式校验；错误分支改为中英文双语关键字匹配并跳转登录页
- 🔴 **插件页 XSS 防护** — 结果弹窗统一转义，插件 key 在标题/确认文案中转义；配置保存加 in-flight 锁；重载识别 `changed=false`，安装状态接口结构异常时回退列表接口
- 🟠 **运维页面功能修复** — AI 能力/监控/运维自动化删除改用统一 `deleteApi`；列表请求补齐分页上限；保存与模板初始化防重复提交；监控页保留 `health_path`；三张运维表格改用服务端分页解析
- 🟡 **健壮性** — 列表响应空值防御、JSON 变量类型校验、服务器选择错误态、超时输入范围、按钮行索引守卫与并发加载序号
- 🟡 **文档与测试** — `I18N_GUIDE` 补充源文案翻译层说明；新增 2 项页面国际化/注册校验回归测试；英文目录补齐新增 msgid 并重编译 `.mo`

## [3.1.38] - 2026-12-09

### 🧩 分场景模式一致性修复
- 🔴 **未安装 App 的 API 不再注册** — rbac/ai 模式不再注册 `/admin/api/ops/*`，避免访问未迁移的 `ops_*` 表返回 500
- 🟠 **菜单种子按模式过滤** — `init_menu` 按已安装 App 写入 ops/AI 菜单与按钮，消除“菜单可见但 API 404”的能力泄漏
- 🟡 **模板可编译** — 修复 `admin/t.html` 缺少 `{% load i18n %}`、`admin/change_list.html` 中非法的 `{{ t("...") }}` 写法，并补 4 条英文译文重编译 `.mo`
- 🟡 **配置模板一致性** — rbac/ops/ai/all 中间件顺序与实际运行一致；`LANGUAGE_CODE` 与运行时一致；`MAILERS` 改为 Django 标准 `EMAIL_BACKEND`；all 模板补 `LAYUI_AI_BASE_URL`，示例补 `LAYUI_ALLOW_REGISTRATION`
- 🟡 **文档与测试** — 模板 README 明确 XFrameOptions 取舍与 App 过滤行为；新增 3 项模式一致性回归测试

## [3.1.37] - 2026-12-09

### 📝 配置文档补齐
- 🟡 **CONFIG_REFERENCE 待补项清零** — 补齐 `LAYUIX_ENABLE_MULTI_TENANT`、登录限流三参数与 `LAYUI_PUBLIC_BASE_URL` 的状态与行为说明，表格不再保留“待补”
- 🟡 **跨文档同步** — `OAUTH2_GUIDE` 补充无 request 场景的 issuer 解析优先级与生产配置建议

## [3.1.36] - 2026-12-09

### 📝 文档校正
- 🟡 **主题-only 能力边界** — 修正“系统管理 → 主题编辑器属于公共能力”的错误说明；主题编辑器依赖 `django_layuix.rbac` 菜单与 `theme:*` API/权限，主题-only 仅提供 Dashboard 与内置主题切换

## [3.1.35] - 2026-12-09

### 🌐 国际化完整性修复
- 🔴 **API 响应统一翻译** — `success_response` / `error_response` 走响应层 gettext，未逐点包裹的中文文案也能在英文模式正确翻译；认证拦截器、核心 API、AJAX 动作与 Admin 表单校验补齐 gettext
- 🔴 **英文目录补齐** — 新增 102 条英文译文并重新编译 `django.mo`；所有 `_()` 包裹的中文 msgid 与响应中文文案均已有英文译文
- 🟠 **前端语言契约** — `I18N.setLang()` 校验语言码；父窗口消息白名单校验；账号语言偏好覆盖本地缓存；补齐 `token.revokeCurrentHint` 等缺失词条
- 🟠 **页面文案覆盖** — 字典/仪表盘/服务器/多个页面标题与提交提示接入 i18n；5 个未接入页面补入 i18n 资源与渲染调用
- 🟡 **文档与测试** — 修正 I18N_GUIDE 中失效示例键、过时行号/版本与无效 grep 命令；新增响应翻译、语言白名单与目录覆盖元测试

## [3.1.34] - 2026-12-09

### 🧩 插件第二轮深度审查
- 🔴 **待重启插件自动恢复** — `post_migrate` 扫描 `pending_restart` 记录，重新加载代码、注册菜单/URL 并转正状态；失败写入 `failed` 与原因，不再形成永久死锁
- 🔴 **安装回滚不再误删既有菜单** — 安装前快照菜单归属，失败时只删除本次新建菜单并恢复被认领菜单的原归属
- 🟠 **注册路径补齐环检测** — `register_plugin`（含 entry point / AppConfig 路径）与安装路径统一检测依赖环
- 🟠 **配置回写安全** — 脱敏占位符 `******` 不再覆盖真实凭据；未传 `enabled` 时保留原值，显式变更时同步插件启停状态
- 🟠 **权限码防冲突** — 插件按钮权限码不得与内置权限目录重复，避免通过插件菜单获得内置权限
- 🟡 **性能与清理** — `plugin_manifest` 改为单次查询分组；卸载插件一次删除含软删在内的自身菜单；安装待生效状态返回独立提示
- 🟡 **文档同步** — 更新分阶段安装恢复流程、响应语义、配置与权限约束；新增 7 项回归测试

## [3.1.33] - 2026-12-09

### 🧩 插件功能与数据库设计审查
- 🔴 **版本比较不再崩溃** — `_version_tuple` 统一为可比较数字元组并支持 rc/post/pre 阶段，修复 `1.0.0 >= 1.0rc1` 触发 `TypeError` 导致迁移失败
- 🔴 **plugin 依赖不再 fail-open** — `plugin:<key>` 依赖现校验注册表中存在、已启用且版本满足；启用插件时也校验依赖，避免产生非法启用状态
- 🟠 **启停/重载状态机修正** — 重载未启用插件不再意外启用；代码级重载后重新注册菜单与 URL；启用插件时补注册菜单
- 🟠 **菜单归属修复** — 孤儿插件菜单不再被当作核心菜单放行；卸载插件只删除自身后代；重新注册不覆盖管理员的停用状态
- 🟠 **配置生命周期** — 插件配置读取/保存统一脱敏，完整卸载时清理 `PluginConfig`，列表查询异常不再伪装成“暂无插件”
- 🟠 **数据库加固（递增迁移 0017）** — 修复软删菜单 `catalog_key` 清理被 SoftDeleteManager 吞掉的空操作，新增 `plugin_key` / 插件状态索引与状态值 CheckConstraint
- 🟡 **代码装载清理** — 同一 key 更换 `module_path` 时先清理旧 `sys.modules`，避免旧类残留
- 🟡 **文档同步** — 修正插件路由注入、entry point 发现时机、菜单入口、分阶段安装与 reload 语义、响应结构、manifest 引用与前端文案；新增 9 项回归测试

## [3.1.32] - 2026-12-09

### 🧪 全量测试清零
- 🔴 **示例工程补齐 AI App** — `example/myproject/settings.py` 的 `INSTALLED_APPS` 加入 `django_layuix.ai`；`django-layuix[all]` 只安装可选依赖，不代表 Django App 自动启用，AI 拆 App 后示例配置未同步是示例配置遗漏
- 🟠 **陈旧测试断言更新** — AI API 改用 `/admin/api/ai/*` 新路由；系统配置数量改为 19；配置优先级改为 settings 优先于库默认值；无 Origin 登录改为默认拒绝、显式开关放行；DB 约束测试用 `bulk_create` 绕过 `save()` 归一化
- 🟠 **Ninja/DRF 跳过消除** — 新增 `test` extra 并在 CI 安装 `djangorestframework` / `django-ninja`，补 Ninja 权限注册夹具，两个适配器测试不再跳过
- 🟡 **i18n 修正** — `ops/views.py` 的命令执行失败提示改为 `gettext_lazy`
- 🟡 **凭据夹具修正** — SSH 服务器详情测试显式注入临时 `LAYUIX_OPS_FERNET_KEY`

## [3.1.31] - 2026-12-09

### 🔧 Django 版本兼容性修复
- 🔴 **CheckConstraint 参数兼容** — `OperationLog.Meta` 与 `0010_db_constraints` 迁移按 Django 版本选择 `condition`（5.1+）或 `check`（4.2/5.0），修复 Python 3.9 + Django 4.2 启动时 `TypeError: unexpected keyword argument 'condition'`
- 🟡 **跨版本验证** — Django 4.2 与 Django 5.2 下 `manage.py check`、`makemigrations --check --dry-run` 均通过

## [3.1.30] - 2026-12-09

### 🔒 遗留审查建议收口
- 🔴 **插件状态读取失败 fail-closed** — `PluginRegistry` 查询异常时只保留核心菜单与权限，不再把停用插件重新暴露给用户
- 🔴 **数据范围注册表失败 fail-closed** — `rbac_scope_fields` 读取或 JSON 解析失败时返回空结果集，不再静默丢掉自定义绑定导致越权
- 🟠 **第三方错误正文不再回显** — 消息推送 HTTP 失败只保留状态码，未知异常仅回显类型并写服务端日志，响应体不进入 API 或 `MessageSendLog.error`
- 🟠 **配置模板不再内置占位密钥** — 5 份模板改为 `DJANGO_SECRET_KEY` 必填、`DEBUG` 默认关闭、`ALLOWED_HOSTS` 由环境变量提供；示例工程不再写死开发密钥，legacy token 默认关闭
- 🟡 **示例与文档同步** — `example/.env.example`、模板 README、`CONFIG_REFERENCE`、`TOKEN_AUTH_GUIDE`、`MESSAGE_PUSH_GUIDE` 与 README 同步更新；新增 5 项回归测试

## [3.1.29] - 2026-12-09

### ⚙️ 硬编码配置化与文档治理
- 🟠 **统一分页阈值可配置** — 新增 `LAYUIX_DEFAULT_PAGE_SIZE` / `LAYUIX_MAX_PAGE_SIZE` 及角色列表专用上下限，收敛散落在各视图的 10/20/100/200 硬编码
- 🟠 **导入与批量上限可配置** — 新增导入文件大小/行数、批量 ID 数、批量服务器数/并发数配置；并发数设硬上限 50，避免误配拖垮本机
- 🟠 **超时与截断可配置** — SSH 执行/握手/监控探测、消息推送连接池/重定向/超时、AI 日志截断与模型参数、JWT 时钟偏差、SSE 票据与 OAuth2 授权码有效期均可通过 settings 覆盖，默认值保持旧行为
- 🟡 **OIDC 兜底基址可配置** — 无 request 时可用 `LAYUIX_OIDC_FALLBACK_BASE_URL` 指定公网基址，不再强制 localhost
- 🟡 **示例与模板同步** — 示例工程及 5 份配置模板补齐新配置项，`docs/CONFIG_REFERENCE.md` 增加完整阈值表
- 🟡 **过时文档清理** — 修正 core/ops/AI API 路径前缀、系统配置 19 项、三套主题、插件热插拔版本起点、AI re-export 边界与插件模板最低版本；README 依赖清单与文档索引口径同步
- 🟡 **保留合理硬编码** — SSH 端口 22、Fernet 前缀、RSA 参数与 HTTP 状态码等协议/安全常量不开放配置；新增 5 项配置回归测试

## [3.1.28] - 2026-12-09

### 🔍 代码审查修复
- 🔴 **停用角色不再放宽数据范围** — `get_user_scope_nodes()` 与 ABAC `user_context()` 只采用启用且会话生效的角色，停用角色或 DSD 未激活角色不再放行行/字段数据
- 🔴 **停用用户令牌立即失效** — OAuth2 access/refresh 校验与自省/撤销统一拒绝 `is_active=False` 的用户
- 🔴 **公开客户端禁止 `client_credentials`** — token 端点与管理端创建/更新均拒绝公开客户端使用该 grant，避免无凭证换取令牌
- 🔴 **MCP 凭据不再明文回显** — `mcp-servers` 列表只返回 `headers_set` / `env_set`，不再下发 Authorization/API Key 等敏感配置
- 🟠 **ABAC 语义与短路修复** — `contains` 与 `'值' in 容器` 语义对齐；括号子表达式透传短路标记，避免被短路分支中的缺失字段误拒绝
- 🟠 **DSD 继承冲突不再兜底放行** — greedy 模式全部角色冲突时不再回退到可能继承互斥父角色的 `min(assigned)`
- 🟡 **admin 模板可渲染** — `theme_only` 的 `default:false` 改为 `default:False`，避免模板编译期 `TemplateSyntaxError`
- 🟡 **主题-only 配置补齐** — 移除与 iframe 冲突的 `XFrameOptionsMiddleware`，补 `LocaleMiddleware`
- 🟡 **核心系统信息可用** — `core_api._get_db_info()` 本地实现，主题-only 模式不再因未定义函数返回空数据库信息
- 🟡 **输入边界收敛** — 非对象 JSON 请求体按空字典处理；服务器端口/日志行数/批量服务器 ID 显式校验；AI 配置字符串字段与删除 ID 类型安全
- 🟡 **前端配置预览防注入** — Logo 地址预览改用 DOM 属性赋值，避免未转义值进入 `innerHTML`

## [3.1.27] - 2026-12-09

### 🧹 设计债修复
- 🔴 **BatchTask 批量写入派生 `tenant_key`** — `bulk_create()` 按 `tenant_id` 派生 `tenant_key`，`bulk_update()` 重算并写入派生值；`QuerySet.update()` 拒绝修改 `tenant` / `tenant_id` / `tenant_key` 租户三字段，避免绕过 `save()` 写入不一致的租户作用域键
- 🟠 **0015 批量归一化与 success 优先去重** — 新增 `0015_batch_task_tenant_key_normalize` 批量归一化历史 `tenant_key`，重复项按 `status=success` 优先、`update_time`/`id` 降序保留一条；该策略取代 `0013` 的旧保留口径
- 🟠 **OAuth2Client 显式 `is_public` 字段与 0016 回填** — 新增 `0016_oauth2_client_is_public` 显式标记公开客户端并回填旧空 `client_secret_hash`；管理 API 与前端支持创建/切换 `is_public`，公开客户端不配置 secret、机密客户端必须配置 secret；代码保留空 hash 兼容 fallback
- 🟡 **ABAC 日志 RLock 并发保护** — 命中日志读写统一由 `threading.RLock` 保护，`get_abac_hit_log()` 返回锁内一致快照；该锁为进程内锁，不跨 worker

## [3.1.26] - 2026-12-09

### 🔍 租户链路与复查修复
- 🔴 **授权租户在授权时固定** — 授权码与设备码在授权/确认时记录 `tenant_id`，兑换与轮询沿用该声明；OAuth2 refresh 沿用原令牌租户声明，多租户无租户上下文的授权码请求返回 `invalid_request`，租户不可访问时拒绝兑换
- 🟠 **RBAC 刷新租户不漂移** — `rotate_refresh_token()` 沿用原刷新令牌的 `tenant_id`；`tenant_id` 加入保留字段，`extra_data` 不能覆盖；资源所有者被禁用时 refresh 返回 `invalid_grant`
- 🟠 **`get_active_tenant_id()` 加固** — 单租户模式不采信会话/令牌租户，仅回退有效成员租户；多租户下仅接受当前用户可访问且已认证的租户声明，再回退有效成员租户
- 🟠 **单租户批量任务列表过滤** — `GET /batch-tasks/` 按 `tenant_key=''` 过滤，避免多租户任务混入单租户列表
- 🟡 **示例 `.env` 加载器与名称校验** — `example/myproject/settings.py` 轻量加载 `example/.env`（不覆盖已有进程环境变量）；非 SQLite 引擎必须提供 `LAYUIX_DB_NAME`，否则启动时报 `ImproperlyConfigured`
- 🟡 **ABAC 命中日志深拷贝** — `get_abac_hit_log()` 逐条深拷贝，调用方修改嵌套对象不会污染内部日志
- 🟡 **消息模板默认清除作用域修正** — 更新默认模板时按模板自身 `tenant_id` 清除旧默认标记，避免跨租户误清除

## [3.1.25] - 2026-12-09

### 🔧 本轮修复
- 🟠 **示例工程数据库配置改为环境变量驱动、移除明文数据库口令** — 数据库连接信息不再硬编码在示例 settings 中，口令只通过环境变量提供
- 🟡 **新增 `example/.env.example` 占位** — 给出 `LAYUIX_DB_*` 变量清单与占位值，避免提交真实凭据
- 🟡 **将 `DATABASES` 块改为环境变量驱动** — 示例连接参数改由 `LAYUIX_DB_*` 环境变量提供，不再保留旧连接参数
- 🟡 **`system_version` 改为读取 `django_layuix.__version__`** — 示例侧边栏版本随包版本自动同步，不再手写固定版本
- 🟠 **恢复 SQLite 默认以避免 CI/示例零依赖运行受阻** — 未设置数据库环境变量时直接使用 SQLite，示例无需额外服务即可运行

## [3.1.24] - 2026-12-09

### 🔐 六项安全修复（文档口径同步）
- 🔴 **租户回退删除与消息接口 403** — `get_active_tenant_id()` 不再回退全库首个租户；会话/令牌中的 `tenant_id` 先经 `can_access_tenant()` 校验，无成员或无权限返回 `None`；消息渠道/模板/发送/日志接口在多租户开启且无租户上下文时返回 403，不再退化全表；超级管理员仍需通过切换接口显式选择租户
- 🔴 **公开客户端强制 PKCE** — `client_secret_hash` 为空的公开客户端授权码流程必须带 `code_challenge`，否则 authorize 返回 `invalid_request`；兑换时无 challenge 返回 `invalid_grant`；机密客户端维持原状
- 🟠 **refresh 原子轮换** — 刷新令牌轮换改为数据库条件原子更新，避免并发重放导致同一 refresh token 被多次兑换
- 🟠 **BatchTask tenant_key 唯一键与递增迁移** — `POST /batch-tasks/update/` 按 `(tenant_key, task_key)` upsert：单租户 `tenant_key=''` 同 `task_key` 幂等，多租户 `t:<tenant_id>` 可共存；新增 `0013` 迁移回填去重
- 🟠 **SSRF 真实回归测试** — 新增真实调用 `_resolve_safe_ip`（经 `_validate_webhook_url`）的回归测试，覆盖私网、回环、链路本地（`169.254.169.254`）、IPv4-mapped IPv6（`::ffff:127.0.0.1`）、多播/未指定/保留地址的拒绝，不再只 mock 判定函数
- 🟡 **ABAC 日志有界** — `ABAC_HIT_LOG_MAXLEN=200` 有上限环形缓冲，避免内存命中日志无界增长；`/admin/api/rbac/abac/debug/` 仍只返回最近 20 条

## [3.1.23] - 2026-12-09

### 📄 文档一致性、依赖修正与版本同步
- 🟠 **依赖约束修正** — `openpyxl` 约束从错误的 `>=3.1.22` 恢复为 `>=3.1.0`，据此重建 `uv.lock`
- 🟠 **过时文档清理** — 删除 3 份历史评审/决策/差距分析文档，清理 README 与索引中的失效归档链接
- 🟡 **配置优先级口径** — 统一为“后台显式改过的值 > settings > 库默认值”，与 `is_default` 标记实现一致
- 🟡 **功能指南校正** — 修正服务端鉴权、OAuth2/PKCE、多租户、主题、批量任务、菜单归属等与代码不一致的陈述
- 🟡 **文档测试校正** — 移除对已删除 `docs/archive/` 文件的断言，改为校验当前 `DOCS_INDEX.md` 口径
- 🟡 **版本同步** — 包版本、README、CHANGELOG、`uv.lock` 与静态资源缓存参数统一到 `3.1.23`

## [3.1.22] - 2026-12-09

### 🔍 五维审查修复
- 🟠 **cron 非法值退化** — `parse_cron_field` 对非法段/反序区间改为抛 ValueError，避免退化为每分钟高频执行
- 🟠 **SSH 连接泄漏** — try/finally 确保异常路径关闭连接；两路 drain 用统一截止时间；recv_exit_status 加超时保护
- 🟡 **非字符串输入 500** — config_create 等入口的 `.strip()` 改为 `str(body.get(...) or '')`
- 🟡 **类型切换事务** — 模板类型切换的旧默认清除移入同一事务，避免回滚不一致
- 🟡 **文档校正** — README 的 SECRET_KEY/ROOT_URLCONF 说明与模板实际一致；crypto.py 命令名修正
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.22`

## [3.1.21] - 2026-12-09

### 📄 配置模板消除重复并对齐官方基准
- 🟠 **消除内部重复** — 5 个模板以官方 settings.py 为基准重新生成，LAYUI_CONFIG/INSTALLED_APPS/MIDDLEWARE/SECRET_KEY 每文件只定义一次，无覆盖式重复
- 🟡 **官方结构一致** — 逐字保留官方 DEBUG/ALLOWED_HOSTS/ROOT_URLCONF/LANGUAGE_CODE/TIME_ZONE/STATIC_URL/MAILERS/AUTH_PASSWORD_VALIDATORS，只在必要处最小改动
- 🟡 **密钥占位** — SECRET_KEY 改为明确占位符并提示用环境变量
- 🟡 **测试固化** — 断言单文件无重复赋值、官方基础项存在
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.21`

## [3.1.20] - 2026-12-09

### 🔍 近20次提交联合审查修复
- 🟠 **ARQ worker 启动失败** — dow 段非法 `*/0` 抛 ValueError 未被 try 捕获致 worker 崩溃；保存 API 复用实际解析器校验全段
- 🟠 **SSH 通道死锁** — stdout/stderr 改双线程并发 drain，避免大 stderr 输出时远端与客户端互等
- 🟠 **默认模板并发冲突** — `_clear_default_template` 与 create/update 包入同一事务，避免并发撞 default_key 唯一键
- 🟡 **迁移误判** — 排除 system_version 等随版本变化的默认键，避免升级后 settings 显式配置失效
- 🟡 **配置校验边界** — boolean 真值集合与 as_bool/前端对齐；JSON 空串允许清空；仅 value 变更时清 is_default 标记
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.20`

## [3.1.19] - 2026-12-09

### 📄 配置模板改为单文件自包含
- 🟠 **单文件复制** — 5 个场景模板（theme/rbac/ops/ai/all）各自完整，复制一个文件替换 settings.py 即可；删除 `settings_base.py` 及多文件复制步骤
- 🟡 **补全继承项** — ops/ai/all 模板补齐 `AUTH_USER_MODEL` 与完整 LAYUI_CONFIG（此前靠继承 rbac，扁平化后丢失导致 E304）
- 🟡 **模板自包含测试** — 断言无 `from settings_ import *` 依赖，非主题场景必须有 UserProfile
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.19`

## [3.1.18] - 2026-12-09

### ✅ Boolean 配置类型统一
- 🟡 **第 19 项默认配置** — 新增 `allow_registration`（boolean，默认 false），8 种配置类型现在全部有默认项；0012 迁移幂等写入已有库
- 🟡 **真值统一** — 新增 `defaults.as_bool()`，兼容 `1/true/True/yes/on/active/是/启用`；前端 `isConfigTruthy()` 同步；注册开关改读 SystemConfig 并经统一解析
- 🟡 **安全边界** — 注册仍默认关闭，后台可动态开启，settings 作兜底
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.18`

## [3.1.17] - 2026-12-08

### 📐 配置模板改为官方结构
- 🟠 **基于官方 startproject** — `settings_base.py` 保留官方完整结构（AUTH_PASSWORD_VALIDATORS / TEMPLATES / MAILERS / 官方注释），只在必要处插入 layui 配置，避免精简版误导
- 🟡 **完整 LAYUI_CONFIG** — rbac/ops/ai/all 模板参考演示项目补齐 8 项展示配置与 Token/安全配置段；all 继承 rbac 完整配置不再覆盖
- 🟡 **36 项取舍** — 常用展示项与 Token/安全项显式给出，高级项以注释或文档链接指向 CONFIG_REFERENCE
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.17`

## [3.1.16] - 2026-12-08

### 📝 配置模板注释补全
- 🟡 **包名提示** — settings 模板为 `ROOT_URLCONF` 与 `WSGI_APPLICATION` 增加「必改」注释，明确 `myproject` 需替换为实际项目包名，也支持 `DJANGO_URLCONF` 环境变量覆盖
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.16`

## [3.1.15] - 2026-12-08

### 🗄️ 配置优先级切换到标记字段方案
- 🟠 **is_default 标记** — `sys_config` 加 `is_default` 布尔字段（True=库默认值，False=后台改过），替代值比较方案
- 🟠 **存量迁移** — `0011_config_is_default`：AddField(default=True) + RunPython 探测并标记已改过的存量行
- 🟡 **保存路径** — 后台创建/更新配置标记 `is_default=False`；`init_menu --force` 重置为 True
- 🟡 **优先级逻辑** — `resolve_config_value` 改读布尔，彻底解决"改回默认值"与"库默认值变更"误判
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.15`

## [3.1.14] - 2026-12-08

### 🔧 8 种配置类型完整性修复
- 🟠 **url 类型前端缺失** — 配置类型下拉、typeTagMap、typeNameMap 补齐 `url`；此前 url 类型配置在列表显示 undefined 且无法选回
- 🟠 **后端类型校验** — 新增 `_validate_config_value()`：integer/boolean/json/url/image/color 格式校验；此前仅 json 有校验
- 🟡 **sort 容错** — `_safe_int()` 避免非数字 sort 导致 500
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.14`

## [3.1.13] - 2026-12-08

### 📦 分场景配置模板
- 🟡 **5 个场景模板** — 新增 `django_layuix/settings_templates/`：主题-only/RBAC/运维/AI/全部，复制到项目改几处必改项即可运行
- 🟡 **基础模板** — `settings_base.py` 提供共用基础（无密钥、无演示 app、环境变量读取）
- 🟡 **打包保证** — 模板目录作为 Python 包 + package-data 配置，确保随 wheel 分发
- 🟡 **文档接入** — README 快速开始以模板为推荐入口；模板目录 README 含完整使用步骤
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.13`

## [3.1.12] - 2026-12-08

### ⚙️ 配置优先级修正与文档补全
- 🟠 **优先级缺陷** — DB 默认值不再覆盖 settings 显式配置：新增 `resolve_config_value()`，后台改过的值仍 DB 优先，DB 仍为默认值时 settings 优先
- 🟡 **配置参考文档** — 新增 `docs/CONFIG_REFERENCE.md`：全部 36 个配置项、默认值、来源、文档覆盖状态
- 🟡 **README 补全** — 新增"行为与安全配置"章节；修正旧版"数据库 > settings"表述
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.12`

## [3.1.11] - 2026-12-08

### 🔐 四项遗留加固
- 🟠 **Fernet 密钥轮换** — 改用 MultiFernet：`LAYUIX_OPS_FERNET_KEY` 主密钥加密、`LAYUIX_OPS_FERNET_OLD_KEYS` 历史密钥只读；`encrypt_ops_credentials --rotate` 重新加密存量密文
- 🟠 **凭据迁移覆盖全字段** — 命令覆盖 Server/Credential/MonitorPlatform 的 password/private_key/auth_token
- 🟠 **默认键并发安全** — MessageTemplate/TenantMembership 的 default_key 维护改为事务内原子清除+设置，批量 update 绕过 save 递归
- 🟠 **AI 异常不吞** — `_save_ai_configs` 抛出 RuntimeError，三个调用点统一返回 500，不再伪装成功
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.11`

## [3.1.10] - 2026-12-08

### 🔍 五维审查第二轮修复
- 🔴 **凭据被掩码覆盖** — 编辑服务器提交 `password='******'` 会覆盖真实 SSH 密码/私钥；server_update 跳过掩码，前端编辑表单不再预填掩码
- 🔴 **SSH 大输出挂起** — 先 drain stdout/stderr 再取退出码，避免 paramiko `recv_exit_status()` 永久阻塞
- 🟠 **权限码不一致** — `server_exec` 从 `server:edit` 改为 `server:terminal`，防止编辑权限绕过终端授权
- 🟠 **缓存容错** — 登录限流 cache 操作加 try/except，Redis 故障时降级不限流而非 500
- 🟠 **cron 非法步长** — `*/0`/`*/abc` 明确报错并跳过任务，避免退化为每分钟高频执行
- 🟡 **整数校验** — monitor `sort` / scheduled `timeout` 做范围校验，非数字返回 400
- 🟡 **前端** — 删除操作补 AJAX error 回调，两页引入 i18n.js
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.10`

## [3.1.9] - 2026-12-08

### 🔍 五维审查修复
- 🔴 **AI 路由泄漏** — 未安装 `django_layuix.ai` App 时不再注册 `/api/ai/*`，避免查询不存在的表返回 500
- 🟠 **Cookie Secure 配套** — `LAYUIX_IFRAME_CROSS_ORIGIN=True` 时自动补 `*_COOKIE_SECURE=True`，避免浏览器丢弃 SameSite=None Cookie
- 🟠 **限流 DoS** — 反代场景可配 `LAYUIX_TRUST_X_FORWARDED_FOR=True` 取真实 IP，避免 NAT 下跨用户 429
- 🟡 **Dashboard 时序** — stats/SSE 初始化移入 mode 探测回调，直接打开主题-only 页不再请求不存在的 API
- 🟡 **监控搜索** — monitor 列表后端补 keyword 过滤，前端搜索框真正生效
- 🟡 **文档修正** — README 修正"AI 在 ops 内部"与旧 iframe 配置说明
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.9`

## [3.1.8] - 2026-12-08

### 🔓 iframe 场景解耦
- 🟠 **Cookie SameSite 解耦** — 不再无条件强制 `SameSite=None`；默认保持 Django 的 Lax（同站 iframe 正常工作），跨站嵌入需显式 `LAYUIX_IFRAME_CROSS_ORIGIN=True`
- 🟠 **无来源写请求默认拒绝** — 无 Origin/Referer 的公共写（login/register）默认 403；非浏览器客户端需显式 `LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES=True`
- 🟡 **测试与文档** — 覆盖默认/显式开关两种行为；README 修正"必需组件"矛盾表述
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.8`

## [3.1.7] - 2026-12-08

### 🔐 认证安全加固
- 🟠 **开放重定向** — `api_login` 用 `url_has_allowed_host_and_scheme` 校验 `next`，外部域名回退 `/admin/`；登录页前端同步只接受站内相对路径
- 🟠 **登录爆破防护** — 按 IP+用户名计数（Django cache），默认 5 次/5 分钟锁定，可配置 `LAYUIX_LOGIN_THROTTLE/MAX_ATTEMPTS/LOCK_SECONDS`
- 🟡 **JWT iat 校验** — 令牌签发时间必须存在且不能来自未来（容忍 60 秒时钟偏差）
- 🟡 **死代码清理** — 删除 middleware 中未调用的 `_get_request_params`
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.7`

## [3.1.6] - 2026-12-08

### 🔍 代码审查修复（致命/严重）
- 🔴 **AI 模块 ImportError** — 删除 `ai/views.py` 尾部误留的重复监控平台代码（引用不存在的 `MonitorPlatform`），该 bug 会导致全部 AI API 静默消失
- 🔴 **SSH 连接失效** — `get_ssh_client()` 的 `password` 未定义、密钥分支绕过 `resolve_credentials()`；统一用解密后的凭据
- 🔴 **ARQ 定时任务失败** — async 协程里同步 ORM 触发 `SynchronousOnlyOperation`；用 `sync_to_async` 包裹同步执行体
- 🟡 **凭据被清空** — 编辑凭据/监控平台时空值不再覆盖已加密字段
- 🟡 **Dashboard 时序** — core/mode 异步兜底 + 动态 systemInfoUrl，避免直接打开页面误判模式
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.6`

## [3.1.4] - 2026-12-08

### 📊 主题-only 模式支持 Dashboard
- 🟡 **核心轻量 API** — 新增 `django_layuix/core_api.py`：`/admin/api/core/mode/`（安装模式探测）与 `/admin/api/core/system-info/`（CPU/内存/磁盘/网络，仅依赖 psutil，不访问 rbac 表）
- 🟡 **Dashboard 自动降级** — 主题-only 下用核心 API 替代 rbac API、隐藏需 RBAC 的用户/角色/菜单/日志统计卡片、关闭 SSE 改用 5 秒轮询
- 🟡 **配置透出** — admin index 模板 `window.LAYUI_CONFIG` 新增 `theme_only` 供子页面同步读取
- 🟡 **文档与测试** — README/INSTALLATION_TIERS 说明主题-only 包含 Dashboard；新增核心 API 测试
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.4`

## [3.1.3] - 2026-12-08

### 🐛 Cron 星期映射修正为标准语义
- 🔴 **星期映射错误** — 3.1.2 的 `7→0` 把标准 cron 周日错映成 arq 周一；现按标准 cron `0/7=周日、1~6=周一~周六`，用 `(d+6)%7` 转为 arq `datetime.weekday()`（0=周一…6=周日）
- 🟡 **列表/区间同时转换** — `0,6`、`1-5` 等表达式的每个星期值都按标准语义转换
- 🟡 **文档与测试** — 集成指南写明标准 cron 语义；新增映射测试覆盖 0/1/6/7/列表
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.3`

## [3.1.2] - 2026-12-08

### 🐛 Cron 解析修复与过时文档清理
- 🔴 **Cron 解析缺陷** — 原实现只认纯数字/`*`，前端默认 `*/5 * * * *` 实际不生效（退化为每分钟）；现支持 `*/n`、区间 `1-5`、列表 `1,3,5` 及组合，含星期 7→0 映射
- 🟡 **文档说明** — 明确"Web 只保存配置、定时任务需独立 ARQ worker 常驻执行"的架构边界
- 🟡 **过时文档删除** — 删除 `docs/archive/` 下 16 个历史评审/路线图/升级说明（可从 Git 恢复），清理 DOCS_INDEX 全部引用
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.2`

## [3.1.1] - 2026-12-08

### 📖 文档补全与审计输出可配置
- 🟡 **README 补全** — 新增运维自动化章节（凭据/批量执行/审计/ARQ/监控平台），含 API、worker 启动、密钥生成与截断说明
- 🟡 **审计输出可配置** — 新增 `LAYUIX_OPS_AUDIT_OUTPUT_LIMIT`（默认 2000，0 不截断）；详情 API 返回完整摘要，列表仍截 200 字符
- 🟡 **过时文档清理** — 1.11.x 历史路线图移入 `docs/archive/`；修正 DOCS_INDEX 版本号与引用
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.1`

## [3.1.0] - 2026-12-08

### 🚀 运维自动化 P1/P2 + DB 规范统一
- 🟡 **P1a 独立凭据管理** — 新增 `ops.Credential`（Fernet 加密），`Server.credential` 可复用；SSH 优先用凭据，回退内嵌字段
- 🟡 **P1b SSH 操作审计** — 新增 `SshOperationLog`（操作人/主机/命令/退出码/输出摘要/耗时/批次），单机与批量执行均落审计
- 🟡 **P1c 批量执行** — `/api/ops/batch-exec/` 多主机并发（上限 10），结果汇总 + batch_id 聚合
- 🟡 **P2 ARQ 定时任务** — `ScheduledCommand` 模型 + `integrations/arq.py` worker 配置；`[ops]` 新增 arq 依赖；cron 支持分/时/周数字与 `*`
- 🟡 **DB 规范统一** — ops/ai 共 10 个时间字段从 created_at/updated_at 改为 create_time/update_time（RenameField 保留数据）
- 🟡 **前端** — 新增 `ops-automation.html` 四标签配置台，server 页加入口
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.1.0`

## [3.0.0] - 2026-12-08

### ⚠️ 破坏性变更：移除 AI 旧接口兼容 + 全面缺陷修复
- 🔴 **移除兼容层** — 删除 ops 的 9 个视图 re-export 与 6 条旧 AI 路由；`AIModelConfig` 模型 re-export 仍保留兼容；`ai_analyze_log` 迁入 ai app；前端统一 `/admin/api/ai/*`。用户已确认使用者少、此时调整成本最低
- 🔴 **AI 配置删除 bug** — `ai_config_delete` 原先只从列表移除、DB 记录残留；改为 ORM 真删除并自动补默认项
- 🟡 **权限绕过** — `ai_resource_save` 新建时改查 `ai_config:add`，不再用 edit 权限绕过
- 🟡 **凭据局部更新** — `Server.save(update_fields=['name'])` 不再用空值覆盖密码/私钥
- 🟡 **监控探测 SSRF** — 复用消息推送的公网 IP 校验+IP pinning，禁止重定向；内网需显式白名单
- 🟡 **前端 XSS** — monitor 页面 URL 增加 http/https scheme 白名单，阻断 `javascript:` 跳转
- 🟡 **auth_token 加密** — MonitorPlatform 访问令牌改为字段级加密，健康检查用解密值
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `3.0.0`

## [2.4.99] - 2026-12-08

### 🔐 运维凭据加密（P0 安全修复）
- 🔴 **明文凭据加密** — Server 密码/私钥改为 Fernet 字段级加密；密钥来自环境变量 `LAYUIX_OPS_FERNET_KEY`，缺失时明确报错不静默降级
- 🟡 **存量兼容** — 历史明文读取时原样返回、保存时自动加密；`encrypt_ops_credentials` 命令可批量迁移
- 🟡 **API 脱敏** — server_detail 不再回显密码/私钥，仅返回是否已设置的标记；错误信息不再泄露私钥长度
- 🟡 **运维工具** — 新增 `generate_ops_key`、`encrypt_ops_credentials` 命令与文档
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.99`

## [2.4.98] - 2026-12-08

### 🚀 运维监控与 AI 能力扩展
- 🔴 **AI 独立 App** — 新增 `django_layuix.ai`：`AIModelConfig` 迁出但 db_table 保持 `ops_ai_model_config`，state-only 迁移实现**零数据迁移**；ops 全量 re-export 向后兼容；可只装 `[ai]` 不装 ops
- 🟡 **AI 能力配置** — 新增 `PromptTemplate`（`{{变量}}` 渲染 + 预览 API）、`SkillDefinition`、`MCPServer`（STDIO/HTTP）模型与 CRUD API；新增 `ai-capabilities.html` 配置台
- 🟡 **运维监控平台** — 新增 `MonitorPlatform` 模型、11 类常用平台预置模板（Prometheus/Grafana/夜莺/SkyWalking/Zipkin/Jenkins/Zabbix 等）、连通性探测与一键跳转；`monitor.html` 卡片网格布局
- 🟡 **菜单权限** — 新增"监控平台""AI 能力"菜单与新页面权限映射
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.98`

## [2.4.97] - 2026-12-08

### 🗄️ 数据库约束完整化
- 🔴 **catalog_key 软删冲突** — `Menu.save()/soft_delete()` 在软删时置 NULL 释放键，允许重建同名权限目录；迁移清洗存量软删行
- 🔴 **默认模板/默认租户唯一** — 新增 `default_key` NULL 哨兵唯一字段（MySQL 不支持条件唯一约束），`save()` 维护；迁移 0010 去重存量重复默认项
- 🟡 **theme choices 补全** — 加入高对比度，保留中文库值兼容 normalize 层与 API
- 🟡 **status 约束** — `OperationLog.status` 加 CHECK 限定 0/1，保留 IntegerField 兼容 API 返回值
- 🟡 **升级验证** — 实测从 0009 升级时 2 条重复默认模板正确去重为 1 条
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.97`

## [2.4.96] - 2026-12-08

### 🗄️ 数据库设计评估与索引优化
- 🟡 **LayuixUser 评估** — 新增 `DATABASE_DESIGN_REVIEW.md`：结论为不做（只解决 makemigrations 污染，却引入 JWT 失效、1:1 回填、JOIN 成本）
- 🟡 **schema 核查** — 34 张表统一 `sys_` 前缀与时间字段风格，所有外键均有索引，无超宽表
- 🟡 **索引优化** — 递增迁移 `0009`：TenantMembership `(user,status,is_default)`、AuthToken `(user,-issued_at)` 组合索引，无数据迁移
- 🟡 **高成本建议** — 软删+唯一键冲突、条件唯一约束、中文字段值等 4 项列入报告，需数据迁移故本期不改
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.96`

## [2.4.95] - 2026-12-08

### 📐 安装层级与职责边界定义
- 🟡 **三级安装模型** — 新增 `INSTALLATION_TIERS.md`，明确 L1 主题-only / L2 核心 RBAC / L3 完整套件（ops+ai）的依赖方向与职责清单
- 🟡 **README 对照表修正** — 功能开启表改为三级模型，消除"rbac 必需"与已支持的 theme_only 模式的矛盾
- 🟡 **实测验证** — 仅装核心 App 且 `theme_only=True` 时 `/admin/login/` 返回 200、Layui 主题正常渲染、不查询 rbac 表
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.95`

## [2.4.94] - 2026-12-08

### 🧭 集成决策落地（D-01~D-04）
- 🟡 **D-01 主题-only 模式** — `LAYUI_CONFIG` 新增 `theme_only` 开关，开启时 admin 上下文与模板标签跳过 `SystemConfig` 查询；README 增加一等安装模式配置示例
- 🟡 **D-02 用户迁移工具** — 新增 `import_auth_users` 命令：密码哈希原样迁移、`--role`/`--role-map` 角色映射、SQL 注入防护；集成指南补 SQL 模板
- 🟡 **D-03 中间表评估** — `LayuixUser` 重构评估结论为延后（11 处 AUTH_USER_MODEL 外键、成本远大于收益），记录于 `INTEGRATION_DECISIONS.md`
- 🟡 **D-04 模型决策** — 确认不给 UserProfile 加 `related_name`，用文档边界替代
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.94`

## [2.4.93] - 2026-12-08

### 🐛 集成兼容性修复（外部审查）
- 🔴 **迁移 replaces 残留** — 删除 `0001_initial.py` 的 `replaces`（30 个从未随包发布的旧迁移），避免已有库被 loader 剔除 0001 导致 `InconsistentMigrationHistory`；加回归测试
- 🟡 **OperationLog 反向名冲突** — `user` FK 加 `related_name='+'`，避免与宿主同名模型默认 `operationlog_set` 冲突；新增递增迁移 `0008`
- 🟡 **用户模型边界文档** — `INTEGRATION_GUIDE.md` 新增第 10 节说明与宿主 `AbstractUser` 子类二选一，不共存
- 🟡 **决策清单** — 新增 `INTEGRATION_DECISIONS.md`：主题-only 安装、用户同步命令、`LayuixUser` 中间表、`UserProfile related_name` 4 项待确认架构决策
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.93`

## [2.4.92] - 2026-12-04

### 🐛 CI 全量测试修复（Python 3.9）
- 🔴 **tomllib 兼容** — Python 3.9 无内置 `tomllib`，两处测试改为 `try import tomllib / except import tomli as tomllib`；核心依赖新增 `tomli>=2.0; python_version < '3.11'`
- 🟡 **配置数量断言** — `test_system_config_defaults_are_complete` 期望值从 17 同步为 18（`mail_config` 早已加入）
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.92`

## [2.4.91] - 2026-12-04

### 🐛 CI 测试断言同步
- 🟡 **修复 CI 测试失败** — 同步 2.4.86 菜单排序调整后遗留的 4 处旧 sort 断言（访问令牌/租户管理/OIDC/OAuth2），CI 全量测试不再报错
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.91`

## [2.4.90] - 2026-12-04

### ⚠️ 破坏性变更：移除 Python 3.8 支持
- 🔴 **最低版本提升** — `requires-python` 改为 `>=3.9`，移除 3.8 分类器与 CI 3.8 job；原因是构建依赖 `setuptools>=82.0` 不支持 Python 3.8，CI `pip install -e .` 在 3.8 上无法解析
- 🟡 **依赖约束** — 恢复 `setuptools>=82.0` 单一约束（无需按 Python 版本分裂环境标记）
- 🟡 **文档同步** — README 环境要求与 `COMPATIBILITY.md` 支持矩阵改为 Python 3.9–3.14
- 🟡 **测试同步** — CI 矩阵测试改为断言 3.9–3.14 且不含 3.8
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.90`

## [2.4.89] - 2026-12-04

### 🐛 发布打包修复
- 🔴 **TOML BOM 修复** — 移除 `pyproject.toml` 的 UTF-8 BOM，修复 CI `pip install -e .` 报 `TOMLDecodeError: Invalid statement (at line 1, column 1)`
- 🟡 **防复发测试** — 新增测试断言 pyproject.toml 无 BOM、可被 tomllib 解析且版本与包内一致
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.89`

## [2.4.88] - 2026-12-04

### 📖 管理命令文档补全
- 🟡 **遗漏命令** — README 命令表与用法段补上 `init_message_templates`（消息模板初始化）和 `install_plugin`（插件安装热加载）两个此前完全未说明的命令
- 🟡 **防漏测试** — 新增测试自动扫描命令源码目录，确保每个内置命令都在 README 命令表中有说明
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.88`

## [2.4.87] - 2026-12-04

### 🔑 令牌过期状态修复
- 🔴 **过期显示** — 访问令牌列表按 `expires_at` 计算 `display_status`/`status_label`/`is_expired`，过期未撤销的令牌显示"已过期"（橙色），不再误报"有效"
- 🟡 **状态筛选** — 新增"已过期"筛选项（status=2）；"有效"筛选排除过期令牌
- 🟡 **操作对齐** — 撤销按钮仅对真正有效（未过期未撤销）的令牌显示
- 🟡 **i18n 同步** — 新增 `token.expired` 中英文键
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.87`

## [2.4.86] - 2026-12-04

### 🧭 菜单排序调整
- 🟡 **ABAC 菜单相邻** — "ABAC 调试"排序从 12 调整为 7，紧跟"ABAC 策略"(6)；访问令牌、租户管理、OIDC、OAuth2、数据范围依次顺延
- 🟡 **多源同步** — init_menu.py 排序表、声明式菜单、幂等补齐逻辑与 example/menus.json 四处同步，旧库执行 init_menu 即可幂等更新
- 🟡 **回归约束** — 新增测试确保两个 ABAC 菜单相邻且权限管理组 sort 无重复
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.86`

## [2.4.85] - 2026-12-04

### 📚 文档一致性与测试稳定性修复
- 🟡 **版本号污染修复** — 修正 CHANGELOG 中 2.4.75~2.4.83 共 30 处"静态资源版本"被误写成 2.4.84 的历史事实错误
- 🟡 **文档示例补全** — MESSAGE_PUSH_GUIDE 新增 `body_json` 端到端配置示例（请求头/JSON 正文/变量/实际请求体）；RELEASE_GUIDE 示例改用动态读取版本号，避免每次升版污染
- 🟡 **冗余文档清理** — 删除 3 份无引用且未跟踪的 11-23 历史规划文档，保留有引用的路线图与需求池文档
- 🟡 **测试稳定性** — 消息渠道集成测试加 HTTP mock，不再依赖外网可用性
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.85`

## [2.4.84] - 2026-12-03

### 🎨 批量任务列表改卡片网格
- 🟡 **展示形式** — 任务列表从 `<table>` 表格改为响应式卡片网格（`auto-fill minmax(280px)`），每张卡片展示任务名/key、状态、进度条、完成数、消息、更新时间、编辑按钮
- 🟡 **交互保留** — `data-edit-task` 编辑入口、`batch:edit` 权限标记、状态色与进度条、空/加载态全部保留；无障碍 `role=list/listitem`
- 🟡 **i18n 同步** — 更新列表提示文案，移除不再使用的表格列头键；中英文键集合严格一致
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.84`

## [2.4.83] - 2026-12-03

### 🔍 三技能联合审查修复
- 🔴 **body_json 变量转义** — 先解析 JSON 再递归渲染值，变量含引号/反斜杠不再破坏 JSON 结构或篡改正文
- 🔴 **自定义鉴权头剥离** — 跨域重定向按关键词（token/secret/key 等）剥离凭证，与脱敏规则一致
- 🟡 **Header 值保真** — 仅编码非 ASCII 字符，保留 `/ ? & = +` 等合法 ASCII 符号语义
- 🟡 **Host 头含端口** — 非标准端口时 Host 带端口号，避免虚拟主机路由错误
- 🟡 **发送结果提示** — 测试失败返回非 200；批量部分失败用警告图标并展示实际 msg
- 🟡 **多目标模板一致** — 每个渠道完整使用自身绑定模板的标题/正文/格式/变量默认值
- 🟡 **前端校验对齐** — 保存时校验请求头名称为 ASCII
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.83`

## [2.4.82] - 2026-12-03

### 🎨 渠道表单布局微调
- 🟡 **排序与同行** — 渠道配置中"启用"开关移到"排序"同一行，两列并排展示，减少纵向占用
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.82`

## [2.4.81] - 2026-12-03

### 🧩 请求头与 JSON 正文分离
- 🔴 **左右两列布局** — Webhook/对外 API 渠道配置把"请求头"和"JSON 正文"拆为并排两个输入框，显式输入，杜绝混淆
- 🔴 **自定义 JSON 正文** — 新增 `body_json` 配置项，填写后完全替代标准消息体作为 HTTP 请求体，支持 `{{变量}}` 渲染，中文正文 UTF-8 正常传输
- 🟡 **保存前校验** — headers 与 body_json 均校验为合法 JSON 对象，给出明确错误提示
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.81`

## [2.4.80] - 2026-12-03

### 🛠️ 消息推送七彩审查修复
- 🔴 **中文 Header 值可用** — 非 ASCII 请求头值自动按 RFC 3986 URL 编码（如 `测试验证test123` → `%E6%B5%8B...test123`），不再报错；结果中提示已编码的键名，接收方可 URL decode 还原
- 🟡 **编码唯一性** — 渠道/模板默认 code 改用 uuid 后缀，避免同秒创建冲突
- 🟡 **配置错误可排查** — `get_mail_config` 异常不再静默吞掉，记录 warning 日志
- 🟡 **日志顺序** — 发送记录列表按 id 倒序，最新记录排前
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.80`

## [2.4.79] - 2026-12-03

### 🔍 AI 代码审查修复
- 🔴 **重定向凭证恢复漏洞** — A→B→A 重定向链中，凭证跨域剥离后跳回原域名会恢复；改为永久剥离，与 httpx 标准行为一致
- 🟡 **死代码清理** — 移除未使用的 `send_mail` 导入、`CHANNEL_LABELS` 常量、`_resolve_template` 的 `allow_none` 参数
- 🟡 **测试渠道格式** — 测试消息改用渠道绑定模板的格式，与真实发送一致
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.79`

## [2.4.78] - 2026-12-03

### 🔐 消息推送复审修复
- 🔴 **重定向凭证泄露** — 跨域重定向时剥离 Authorization/Cookie/X-Api-Key 等鉴权头，避免泄露给第三方
- 🔴 **HTTPS 降级拦截** — 禁止 HTTPS 重定向到 HTTP，防止明文传输鉴权信息
- 🟡 **每跳独立 headers** — 重定向各跳用独立副本，避免修改已发出请求的引用
- 🟡 **测试渠道格式** — `message_channel_test` 使用渠道绑定模板的格式，测试与真实发送效果一致
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.78`

## [2.4.77] - 2026-12-03

### 🧹 发送弹窗事件泄漏修复
- 🟡 **消除重复绑定** — `sendTypeSelect`/`sendTemplateSelect` 的 `form.on` 从弹窗 success 回调提到模块级，全局只绑定一次，通过 `sendDialogHandlers` 转发给当前弹窗函数
- 🟡 **关闭时清理** — layer 的 `end` 回调释放函数引用，避免持有已销毁 DOM 的闭包造成内存泄漏
- 🟡 **回归约束** — 新增测试确保两个 form.on 各只出现一次
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.77`

## [2.4.76] - 2026-12-03

### 🔍 消息推送深度审查修复
- 🔴 **修复报错误导** — 请求头值为中文时明确提示「key1 的值含中文」，不再误报「key1 含非 ASCII」；键中文时单独提示名称问题
- 🔴 **SSRF 重定向绕过** — 关闭自动重定向，手动逐跳校验最多 5 跳，杜绝 302 跳转到内网
- 🔴 **钉钉加签双重编码** — 签名只编码一次，修复所有加签钉钉渠道验签失败
- 🔴 **凭据丢失** — 编辑渠道时脱敏字符串 headers 内的 `******` 自动恢复真实值
- 🔴 **跨租户删除** — `message_channel_delete` 补租户过滤
- 🟡 **默认模板语义** — 租户默认优先于全局默认；改模板类型时正确维护互斥；不越租户清除全局模板
- 🟡 **发送语义** — 全渠道失败返回非 200；邮件收件人覆盖真正生效；自动带出模板不再被当显式选择覆盖所有渠道
- 🟡 **安全加固** — Markdown 链接文本转义防 XSS；占位符改随机 token；headers 敏感键覆盖 X-Api-Key 变体；端口非法值与用户 ID 无效给出明确错误
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.76`

## [2.4.75] - 2026-12-03

### 🔐 HTTP 安全与预览模式清理
- 🔴 **DNS 重绑定防护** — `_resolve_safe_ip()` 一次性解析并校验公网 IP，连接时锁定该 IP（HTTP Host / HTTPS SNI 保留原域名），杜绝校验后重新解析到内网的绕过风险
- 🟡 **连接池复用** — `_http_post` 改用模块级共享 `httpx.Client`，复用 TCP/TLS 连接，降低多次推送握手开销
- 🟡 **移除 dry_run** — 消息推送全链路删除预览模式（前端入口已在 2.4.60 移除），后端不再保留无 UI 入口的后门分支
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.75`

## [2.4.74] - 2026-12-03

### 🔍 消息推送代码审查修复
- 🔴 **P0 租户隔离** — `message_channel_test` 补 `tenant_id` 过滤，杜绝跨租户触发他人渠道发消息
- 🔴 **P0 编码错误** — 请求头含中文时明确提示"HTTP 协议不允许非 ASCII 字符"，不再抛 `UnicodeEncodeError`
- 🔴 **P1 飞书 @人** — `_send_feishu` 补传 `at` 参数，@人功能真正生效
- 🟡 **P1 布尔兼容** — `_normalize_at` 增加 `'True'` 大小写兼容
- 🟡 **审查评分** — 五维审查 82/100，P0/P1 全部修复，真实 webhook 端到端验证通过
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.74`

## [2.4.73] - 2026-12-03

### 🐛 请求头 JSON 字符串解析修复
- 🔴 **修复发送报错** — Webhook/对外 API 的 `headers` 存储为 JSON 字符串，原 `dict(headers)` 会报 `dictionary update sequence element #0 has length 1; 2 is required`
- 🟡 **统一解析** — 新增 `_parse_headers()` 兼容 JSON 字符串/dict/空值，无效格式给出明确错误提示
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.73`

## [2.4.72] - 2026-12-03

### 🌐 HTTP 客户端统一为 httpx
- 🔴 **切换客户端** — `_http_post` 从 `urllib.request` 切换为 `httpx`，内置连接池、重定向跟随、gzip 解压与超时控制，一次解决 CDN 拦截与边界兼容问题
- 🔴 **错误体保留** — HTTP 非 2xx 转为 `MessagePushError` 时保留响应体前 300 字符，便于排查目标端返回的具体错误
- 🟡 **依赖声明** — `pyproject.toml` 核心依赖新增 `httpx>=0.27,<1`
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.72`

## [2.4.71] - 2026-12-03

### 🔗 Webhook 发送兼容性修复
- 🔴 **修复 CDN 拦截** — `_http_post` 使用明确的 User-Agent（`django-layuix-message-push/1.0`），避免默认 `Python-urllib` UA 被 Cloudflare 等判为机器人返回 403/1010
- 🟡 **增加 Accept 头** — 补充 `Accept: application/json, text/plain, */*`，用户仍可通过请求头 JSON 覆盖
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.71`

## [2.4.70] - 2026-12-03

### 🔍 请求头 JSON 明文展示
- 🟡 **移除过度脱敏** — `headers` 不再整体打码，普通请求头（如 X-App-Id）明文展示便于排查配置问题
- 🔴 **内部敏感键仍脱敏** — 请求头 JSON 内的 Authorization/Cookie/Token/Secret 值继续打码，避免凭证泄露
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.70`

## [2.4.69] - 2026-12-03

### 🐛 布尔配置值显示不一致修复
- 🔴 **统一真值判断** — 系统配置页新增 `isConfigTruthy()`，列表/查看弹窗/编辑回显统一兼容 `'1'`/`'true'`/`true`
- 🟡 **查看弹窗** — 布尔配置显示"是/否"而非原始值 `1`
- 🟡 **统一写入格式** — `menu_grouping_v2_applied` 标记写入改为 `'true'`，与表单保存格式一致；历史 `'1'` 仍兼容
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.69`

## [2.4.68] - 2026-12-03

### 📡 对外 API 渠道配置说明完善
- 🟡 **字段提示** — API 地址/Bearer Token/请求头 JSON 三个字段增加 placeholder 与说明文案，明确 Token 是目标接口鉴权令牌（非本系统令牌）、API 地址是接收消息的外部接口
- 🟡 **请求体示例** — 请求头提示中给出固定请求体 JSON 结构（subject/content/source/timestamp）
- 🔴 **保存前校验** — API 地址必须为完整 http(s) URL、请求头必须为合法 JSON 对象，避免发送时才失败
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.68`

## [2.4.67] - 2026-12-03

### 🔒 菜单排序保护完善
- 🔴 **保护范围扩展** — `init_menu` 用快照机制在所有 `_ensure_*` 与分组迁移后恢复用户自定义 sort/parent，不再只保护单个迁移函数；`--force` 仍可全量重置
- 🔴 **禁止删除标记** — `menu_grouping_v2_applied` 加入 `PROTECTED_INTERNAL_CONFIG_KEYS`，系统配置页无法删除
- 🟡 **文案修正** — 标记描述改为"技术标记：菜单最终分组结构已迁移，普通初始化保留自定义排序（此配置不可删除）"
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.67`

## [2.4.66] - 2026-12-03

### 🐛 邮箱收件人编辑器修复
- 🔴 **修复类型切换** — `.is-hidden` CSS 改为全局生效，选择平台用户/自定义邮箱时正确切换对应输入框，不再两者同时显示
- 🔴 **修复新增按钮** — 切换渠道类型到邮箱时重新初始化编辑器（加载用户列表、绑定按钮事件）；`form.on` 改为模块级单次绑定，避免重复累积
- 🔴 **修复保存格式** — `collectConfig` 对收件人字段做 JSON 解析，确保对象数组正确提交而非字符串
- 🟡 **加载反馈** — 用户列表加载失败时下拉显示错误信息（通常为缺少 user:view 权限），不再静默无数据
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.66`

## [2.4.65] - 2026-12-03

### 📧 邮箱收件人交互照搬参考项目
- 🔴 **收件人编辑器** — 改为「可关闭标签 + 收件人类型（平台用户/自定义邮箱）+ 用户下拉/邮箱输入 + 添加按钮」三段式，区分用户/邮箱标签
- 🔴 **对象数组存储** — `recipients` 改为 `[{type:'user',id},{type:'email',email}]`，兼容历史逗号字符串与"用户名 (邮箱)"格式
- 🔴 **发送侧解析** — `resolve_email_recipients()` 实时查库取用户邮箱、去重，用户改邮箱后无需改渠道配置
- 🟡 **交互细节** — 用户下拉支持本地过滤、邮箱正则校验、重复收件人拦截、回车添加、一键删除标签
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.65`

## [2.4.64] - 2026-12-03

### 🐛 邮箱收件人搜索修复
- 🟡 **提示文案** — 渠道配置收件人提示改为"可搜索用户带出邮箱，或直接填写外部邮箱（多个用逗号分隔）"
- 🔴 **搜索失败提示** — 用户列表查询失败时显示明确错误信息（通常是缺少 user:view 权限），不再静默显示"未找到用户"
- 🟡 **回车搜索** — 搜索框支持回车触发查询
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.64`

## [2.4.63] - 2026-12-03

### 🐛 渠道绑定模板回显修复
- 🔴 **修复模板未带出** — 打开发送弹窗时若模板列表未加载先等待加载；推送目标无匹配时默认选中第一个，确保带出绑定模板
- 🟡 **兜底匹配** — 模板 ID 找不到时按模板名称兜底匹配，提升回显成功率
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.63`

## [2.4.62] - 2026-12-03

### 🐛 弹窗高度自适应
- 🟡 **修复溢出屏幕** — 发送消息弹窗高度改为 `min(640, 视口高度-60)` 动态计算，内容区同步减去标题与按钮栏高度，小屏幕不再溢出
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.62`

## [2.4.61] - 2026-12-03

### 🐛 发送消息弹窗渲染修复
- 🔴 **修复下拉为空** — `form.render` 第二参数误传 layero 对象，改为正确的 filter 字符串 `messageSendForm`，渠道类型/使用模板/是否@所有人下拉正常渲染
- 🟡 **@所有人开关** — 改回 layui switch 滑动开关，弹窗高度加大确保完整显示
- 🟡 **提示文案** — @提醒改为单列布局，手机号提示精简避免显示不全
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.61`

## [2.4.60] - 2026-12-03

### 🧹 测试发送简化
- 🟡 **移除仅预览** — 渠道测试确认弹窗去掉"仅预览"按钮，仅保留"真实发送/取消"，测试消息始终真实投递
- 🟡 **清理文案** — 移除不再使用的 `message.dryRun` / `message.testPreview` 中英文键
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.60`

## [2.4.59] - 2026-12-03

### 📧 邮箱渠道配置完善
- 🔴 **系统邮箱配置** — 新增 `mail_config` JSON 系统配置（host/port/username/password/use_tls/use_ssl/default_from_email），含示例默认值
- 🔴 **发件人默认取值** — 邮箱渠道发件人只读展示，默认取系统配置 `default_from_email`，兼容渠道自定义值与 settings 回退
- 🔴 **收件人选择** — 渠道表单收件人支持从用户管理搜索多选带出邮箱，也可手填外部邮箱，chips 展示
- 🟡 **文案优化** — "收件人（逗号分隔）"改为"收件人"，消除 label 换行
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.59`

## [2.4.58] - 2026-12-03

### 🎨 消息推送样式微调
- 🟡 **渠道列表** — 渠道名称与类型改为分两行显示，不再挤在同一行
- 🟡 **推送目标框** — 背景改为卡片色并居中内容，边框视觉与输入框一致
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.58`

## [2.4.57] - 2026-12-03

### 🧹 消息模板表单精简
- 🔴 **去掉重复字段** — 移除"模板变量"手动输入，变量名由正文 `{{变量}}` 自动识别（后端已支持），保留"变量默认值"存放兜底值
- 🟡 **布局优化** — "设为默认/排序/启用"三个字段改为同一行三列，减少纵向占用
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.57`

## [2.4.56] - 2026-12-03

### 🐛 发送消息弹窗回显与交互修复
- 🔴 **修复模板回显** — 修正 `applyTargetTemplate` 中 `$(this)` 作用域错误，推送目标选中的渠道绑定模板可正确带出标题与正文
- 🔴 **修复 @提醒缺失** — 用 `is-hidden` class 替代 `hidden` 属性，避免 layui 渲染冲突导致 @提醒与"是否@所有人"字段消失
- 🔴 **修复保存按钮** — 保存回调改用 layero 作用域选择器，增加内容非空校验，修复按钮无响应
- 🟡 **回显稳定性** — 渠道类型/推送目标/模板三者联动回显统一走 `fillTemplate`，模板变量区同步刷新
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.56`

## [2.4.55] - 2026-12-03

### 📤 发送消息弹窗重构
- 🔴 **字段重排** — 按渠道类型 → 推送目标（渠道实例多选）→ 使用模板 → 消息标题 → 消息内容 → @提醒 → 是否@所有人的顺序组织
- 🔴 **推送目标多选** — 按渠道类型列出可用渠道实例，支持多选；后端 `message_send` 支持 `channel_ids` 批量发送，逐个记录日志
- 🔴 **模板带出** — 选中推送目标后默认带出首个目标渠道绑定的模板，仍可手动修改
- 🟡 **修复溢出** — "是否@所有人"改为下拉是/否，不再超出弹窗边框；移除预览开关
- 🟡 **按钮调整** — 弹窗按钮改为保存/取消，字段标签与内容对齐
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.55`

## [2.4.54] - 2026-12-03

### 📢 消息推送对齐参考项目
- 🔴 **模板与渠道绑定** — 渠道可绑定模板，发送时优先用显式选择、其次渠道绑定、再取默认模板；发送时仍可改模板
- 🔴 **默认模板** — 模板新增 `is_default`，`get_default_template()` 按类型/租户查找，同类型互斥；新增 `init_message_templates` 初始化命令
- 🔴 **变量默认值** — 模板新增 `default_values`，发送时显式变量优先、未填项用默认值兜底
- 🔴 **邮件 HTML 卡片** — markdown/text 模板发邮件时包装成带标题的 HTML 卡片（纯文本兜底），移植并修正参考项目实现
- 🔴 **飞书 @ 提醒** — 卡片 `lark_md` 用官方 `<at id=...>` 标签，支持 open_id 与 @所有人
- 🟡 **文案与布局** — "HTML 富文本"改为"HTML（邮件）"；发送消息按钮移到左侧面板，对齐参考项目交互习惯
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.54`

## [2.4.53] - 2026-12-03

### 🎨 发送消息弹窗布局修复
- 🔴 **修复字段错位与遮挡** — 弹窗改为固定高度 + 内容区独立滚动，底部按钮不再遮挡 `@所有人` 开关
- 🟡 **@ 提醒两列布局** — 用户 ID 与手机号输入并排，提示文字与开关对齐；统一字段左缩进
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.53`

## [2.4.52] - 2026-12-03

### 🐛 消息推送修复与 @提醒
- 🔴 **修复签名 URL** — 钉钉加签 URL 的 `timestamp`/`sign` 参数前不再带空格，解决 `URL can't contain control characters` 导致发送失败
- 🔴 **@ 提醒** — 钉钉 markdown/text 支持 `atMobiles`/`atUserIds`/`isAtAll` 并在正文追加 `@手机号/@userId`；企微 markdown 用 `<@userid>`、text 用 `mentioned_list/mobile_list`，界面按渠道显示输入项
- 🟡 **移除超时字段** — 渠道表单取消"超时(秒)"输入（易误导且邮件渠道无效），后端固定 10 秒并兼容已有配置
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.52`

## [2.4.51] - 2026-12-03

### 🎨 消息模板富格式
- 🔴 **渠道格式适配** — 钉钉/企微用 `markdown`，飞书用 `interactive` 卡片（`lark_md`），邮件支持 HTML 正文（纯文本兜底），参考成熟项目 payload 结构统一实现
- 🔴 **模板格式类型** — 模板新增 `markdown/html/text` 格式与 `{{变量}}` 占位符渲染，发送时填入变量取值；新增 `0006` 递增迁移
- 🟡 **格式转换** — HTML 正文自动转纯文本用于 IM 渠道，Markdown 转带样式 HTML 用于邮件，飞书卡片剥离 `#` 标题符号
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.51`

## [2.4.50] - 2026-12-03

### 📢 消息推送完善
- 🔴 **测试真实发送** — 渠道"测试"接口默认发出真实请求，弹窗明确区分"真实发送/仅预览"；新增 `dry_run` 参数控制，测试日志按真实结果记录
- 🔴 **消息模板** — 新增 `MessageTemplate` 模型与递增迁移，支持模板增删改查、发送时套用标题与正文，中英文文案齐全
- 🔴 **推送目标与收件人** — 发送弹窗支持从用户管理搜索用户自动带出邮箱（多选）、手填外部邮箱，并记录推送目标（群/指定人）
- 🔴 **发送记录字段修正** — "渠道"列改为渠道名称，"类型"列显示本地化标签，新增推送目标/收件人/使用模板列，字段与表头一一对应
- 🟡 **租户隔离** — 模板按当前租户过滤，发送记录关联模板信息
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.50`

## [2.4.49] - 2026-12-03

### 📋 批量任务列表
- 🔴 **取消分组图表** — 任务列表按等待中/进行中/成功/失败分组并各自渲染 ECharts 进度条与环形卡片的实现已移除，恢复为统一表格，任务进度按状态色展示
- 🟡 **概览看板保留** — 顶部状态分布、进度排行双图表与指标卡保持不变，仅调整任务明细区域的呈现方式
- 🟡 **文案对齐** — 中英文词典补回表格列头与表格说明文案，页面使用与测试校验保持一致
- 🟡 **构建约束升级** — 打包构建依赖 `setuptools` 提升到 `>=82.0`，并同步 CI 兼容性测试断言
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.49`

## [2.4.48] - 2026-12-03

### 🔐 多租户与权限调试
- 🔴 **批量任务强隔离** — `BatchTask` 增加租户字段与递增迁移，列表按当前租户过滤，更新时按租户维度写入
- 🔴 **ABAC 策略调试** — 新增可视化调试页面并使用独立 `abac:debug` 权限，支持表达式、上下文和默认决策模拟
- 🟡 **按钮权限生成前端化** — 菜单管理增加按钮权限入口，支持选择动作并调用自动生成接口
- 🟡 **静态资源版本** — 页面缓存参数与包版本同步升级到 `2.4.48`

## [2.4.47] - 2026-12-02

### 📊 看板与消息推送
- 🔴 **状态分组图表** — 批量任务列表按等待中/进行中/成功/失败拆分为四组，每组含 ECharts 进度条与任务卡片
- 🔴 **消息推送双栏** — 消息推送页改为左侧渠道卡片、右侧配置详情，保留全部原有接口与测试发送
- 🟡 **图表安全** — ECharts tooltip 使用函数格式化并转义任务名，防止存储型 XSS

### 🐛 代码审查修复
- 🔴 **地区上级保存** — 远程搜索动态生成的选项同步到原生 `<option>`，避免选中后 `parent_id` 丢失
- 🔴 **任职日期保留** — 用户更新未传 `position_start_date` 时不再清空已保存日期
- 🟡 **批量任务校验** — 后端校验状态、数量、百分比与 HTML 标签，非法请求返回 400
- 🟡 **地区排除下推** — `exclude_id` / `exclude_prefix` 改由服务端过滤，避免只搜前 50 条
- 🟡 **菜单迁移幂等** — 菜单分组迁移只执行一次，可 `--force` 重放；修正角色父分组与个人中心权限码
- 🟡 **安全忽略** — `.gitignore` 增加 `.env`、`example/media/`、`*.pem`、`*.key`

## [2.4.46] - 2026-12-02

### 📦 安装形态
- 🟡 **基础安装** — 文档与包描述统一为权限管理、组织人事、数据管理、Dashboard
- 🟡 **可选安装** — `ops` 提供服务器管理与 SSH 终端依赖，`ai` 提供 AI 日志分析依赖
- 🟡 **完整安装** — `all` 明确等价于基础 + 运维 + AI 全部可选能力
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.46`

## [2.4.45] - 2026-12-02

### 🧭 菜单信息架构
- 🔴 **权限管理** — 纳入访问令牌、租户管理、OIDC、OAuth2，统一身份与访问边界
- 🟡 **系统管理** — 保留系统配置、个人中心、主题编辑器、消息推送、插件管理
- 🟡 **运维管理** — 纳入服务器管理、AI 配置、操作日志
- 🟡 **数据管理** — 纳入字典、地区、会员等级、批量任务
- 🟡 **版本化迁移** — 新增幂等菜单分组迁移，保持权限码和页面路径不变

## [2.4.44] - 2026-12-02

### 📊 批量任务列表
- 🔴 **图表卡片** — 任务明细从表格改为图表化卡片，统一使用状态色与环形进度
- 🟡 **信息层级** — 卡片内展示任务名、任务标识、完成数、更新时间、说明和编辑入口
- 🟡 **响应式布局** — 任务卡片按视口宽度自动排列，保持与看板图表一致
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.44`

## [2.4.43] - 2026-12-02

### 🧩 地区上级检索
- 🔴 **远程查询** — 新增/编辑地区弹窗的“上级”改为按输入关键字调用地区接口查询
- 🟡 **范围过滤** — 自动排除当前地区自身及其下级编码前缀，避免形成循环层级
- 🟡 **兼容交互** — 保留输入过滤、滚动、点选与“顶级”选项
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.43`

## [2.4.42] - 2026-12-02

### 🧩 下拉过滤交互
- 🔴 **输入式过滤** — 弹窗下拉框改为在选择框内直接输入过滤，下拉列表只保留选项
- 🟡 **移除独立搜索框** — 不再向选项列表注入额外输入框，交互更接近可过滤选择器
- 🟡 **保留选择能力** — 鼠标点选、回车选择、滚动查找与空结果提示继续可用
- 🟡 **失焦回滚** — 输入关键字但未选择时，点击外部恢复当前选中项，避免显示伪值
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.42`

## [2.4.41] - 2026-12-02

### 🧩 下拉过滤交互
- 🔴 **输入式过滤** — 弹窗下拉框改为在选择框内直接输入过滤，下拉列表只保留选项
- 🟡 **移除独立搜索框** — 不再向选项列表注入额外输入框，交互更接近可过滤选择器
- 🟡 **保留选择能力** — 鼠标点选、回车选择、滚动查找与空结果提示继续可用
- 🟡 **失焦回滚** — 输入关键字但未选择时，失焦后恢复当前选中项，避免显示伪值
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.41`

## [2.4.40] - 2026-12-02

### 🧩 下拉过滤交互
- 🔴 **输入式过滤** — 弹窗下拉框改为在选择框内直接输入过滤，下拉列表只保留选项
- 🟡 **移除独立搜索框** — 不再向选项列表注入额外输入框，交互更接近可过滤选择器
- 🟡 **保留选择能力** — 鼠标点选、回车选择、滚动查找与空结果提示继续可用
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.40`

## [2.4.39] - 2026-12-02

### 📊 批量任务看板
- 🔴 **图表升级** — 状态分布与进度排行改用首页同款本地 ECharts 图表
- 🔴 **布局重构** — 指标卡 + 双图表 + 全宽任务明细，移除挤压表格的右侧表单
- 🔴 **弹窗操作** — 新增/编辑任务统一由按钮打开弹窗，保留原写入接口与权限
- 🟡 **i18n 清理** — 同步移除旧确认文案，新增“新增任务”中英文案
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.39`

## [2.4.38] - 2026-12-02

### 🧩 调岗管理文案
- 🟡 **状态筛选** — 调岗管理搜索区审批状态默认项改为统一的“全部状态”
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.38`

## [2.4.37] - 2026-12-02

### 🧩 弹窗下拉滚动
- 🔴 **可滚动** — 弹窗下拉列表显式开启纵向滚动，修复 Layui 默认 `overflow-y: hidden` 导致无法上下查找
- 🟡 **滚动隔离** — 下拉滚动到底部不会带动弹窗或页面滚动
- 🟡 **滚动条样式** — 下拉滚动条使用统一主题色与圆角
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.37`

## [2.4.36] - 2026-12-02

### 🧩 岗位职级下拉
- 🔴 **选项渲染** — 岗位新增/编辑弹窗的职级选项改为非转义输出，修复接口有数据但下拉显示暂无数据
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.36`

## [2.4.35] - 2026-12-02

### 🧩 弹窗下拉搜索
- 🔴 **全局增强** — 弹窗内所有 Layui 原生下拉框统一支持输入关键字过滤
- 🟡 **空结果提示** — 搜索无匹配项时显示“暂无数据”
- 🟡 **保留交互** — 鼠标点选、键盘上下键与回车选择仍走 Layui 原生行为
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.35`

## [2.4.34] - 2026-12-02

### 📊 批量任务可视化
- 🟡 **任务概览** — 新增任务总数、进行中、成功率、平均进度四项指标卡
- 🟡 **状态分布** — 使用纯 CSS 环形图展示各状态任务占比与数量
- 🟡 **进度排行** — 展示进度最高的任务，保留原明细表与编辑表单
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.34`

## [2.4.33] - 2026-12-02

### 🧩 弹窗下拉高度
- 🔴 **自适应高度** — 弹窗下拉框按内容区上下可用空间实时计算最大高度，不再使用固定像素值
- 🟡 **空间优先** — 自动选择可用空间更大的方向展开，选项数量增加时滚动展示更多内容
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.33`

## [2.4.32] - 2026-12-02

### 🧩 弹窗下拉高度
- 🔴 **自适应高度** — 弹窗下拉框按内容区上下可用空间实时计算最大高度，不再使用固定像素值
- 🟡 **超出滚动** — 选项数量增加时自动出现滚动条，仍保持展开方向不遮挡标题与按钮区
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.32`

## [2.4.31] - 2026-12-02

### 🧩 租户管理
- 🔴 **创建可见** — 新建租户自动给创建人建立有效成员关系，保存后立即出现在租户列表
- 🔴 **超级管理员** — 超级管理员可查看并切换全部启用租户，不再受成员关系限制
- 🟡 **重复编码** — 租户编码重复捕获唯一约束异常，返回业务错误
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.31`

## [2.4.30] - 2026-12-02

### 🧩 继承角色样式
- 🟡 **对齐优化** — 继承角色复选框与文案改为 flex 垂直居中对齐
- 🟡 **间距收紧** — 复选框与文案间距统一为 `6px`，移除 Layui 默认右侧外边距
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.30`

## [2.4.29] - 2026-12-02

### 🧩 用户创建重复校验
- 🔴 **重复用户名** — 创建用户时按不区分大小写校验用户名，避免大小写变体触发数据库唯一约束
- 🔴 **并发保护** — 用户保存与岗位/角色写入包进事务，捕获唯一约束异常返回业务错误而非 500
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.29`

## [2.4.28] - 2026-12-02

### 🧩 部门列表字段
- 🟡 **上级部门** — 部门管理右侧列表新增“上级”列，展示对应父级部门名称
- 🟡 **空值展示** — 顶级部门的上级显示 `-`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.28`

## [2.4.27] - 2026-12-02

### 🧩 部门负责人选择器
- 🔴 **用户检索** — 部门负责人改为从用户管理数据检索，支持输入姓名/用户名实时过滤
- 🔴 **滚动列表** — 下拉结果固定最大高度并支持上下滚动，选中后写入负责人
- 🔴 **联系方式回填** — 选中用户后自动回填联系电话和邮箱，无数据时留空允许手工填写
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.27`

## [2.4.26] - 2026-12-02

### 🧩 弹窗下拉方向
- 🔴 **方向自适应** — 弹窗内下拉列表根据内容区可用空间自动选择向上或向下展开
- 🟡 **靠顶字段** — 修复新增部门“类型”等靠前字段向上展开时首项被标题遮挡的问题
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.26`

## [2.4.25] - 2026-12-02

### 🧩 任职生效日期持久化
- 🔴 **独立字段** — 新增 `UserProfile.position_start_date` 与递增迁移，日期不再依赖当前有效岗位任职记录
- 🔴 **空岗位场景** — 清空岗位后保存任职生效日期仍可在列表和编辑弹窗中回显
- 🟡 **兼容回退** — 旧数据继续从当前有效岗位任职记录读取，确保平滑升级
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.25`

## [2.4.24] - 2026-12-02

### 🧩 用户任职生效日期
- 🔴 **列表字段** — 用户列表新增“任职生效日期”列，数据取自当前有效的岗位任职记录
- 🔴 **编辑回显** — 编辑用户弹窗回显 `position_start_date`，保存后再次编辑不再为空
- 🟡 **字段白名单** — `rbac.User` 响应白名单补充 `position_start_date`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.24`

## [2.4.23] - 2026-12-02

### 🧩 弹窗下拉框裁切
- 🔴 **下拉展示** — 表单内容仅轻微超出时不再强制滚动，避免配置类型等 Layui 下拉框被内容区裁切
- 🟡 **统一策略** — `LayuiUI.dialog` 统一判断溢出量，轻微溢出放开显示，明显超出才保留内部滚动
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.23`

## [2.4.22] - 2026-12-02

### 🧩 表单弹窗按钮区统一
- 🔴 **底部空白** — 表单内置操作区贴合弹窗底部，消除保存/取消按钮下方留白
- 🟡 **背景统一** — `layui-dialog-actions`、`menu-form-actions`、`role-form-actions` 与原生 layer 按钮区统一为浅灰背景
- 🟡 **深色模式** — 内置操作区深色背景同步为统一 token
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.22`

## [2.4.21] - 2026-12-02

### 🧩 新增页面弹窗高度
- 🔴 **插件配置** — 配置弹窗改为自适应高度，文本框填满内容区，修复按钮下方空白
- 🟡 **统一收口** — 隐藏 Layui 弹窗缩放手柄，避免按钮区下方额外留白
- 🟡 **消息管理** — 渠道表单与发送弹窗改用 `auto + maxHeight`，避免固定百分比高度造成空白
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.21`

## [2.4.20] - 2026-12-02

### 🎨 弹窗与按钮圆角统一
- 🟡 **弹窗圆角** — LayuiUI 弹窗与原生确认弹窗的根容器、标题、内容、按钮区统一使用按钮同款圆角
- 🟡 **按钮圆角** — 弹窗按钮、分页按钮、轻提示统一使用全局圆角 token，消除默认尖角
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.20`

## [2.4.19] - 2026-12-02

### 🧩 确认弹窗间距
- 🔴 **图标重叠** — 修复统一弹窗样式覆盖 Layui 默认左内边距导致图标压住确认文案的问题
- 🟡 **最小宽度** — 确认弹窗增加 `360px` 最小宽度，短文案也不会被挤成窄条
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.19`

## [2.4.18] - 2026-12-02

### 🧩 字典管理高度
- 🟡 **面板高度** — 字典布局改为与地区管理一致的 `calc(100vh - 32px)`，消除面板下方空白
- 🟡 **表格高度** — 左右表格按新的面板尺寸重新匹配 `full-167` / `full-181` 自适应高度
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.18`

## [2.4.17] - 2026-12-02

### 🧩 列表高度自适应
- 🔴 **菜单管理** — 右侧菜单表改用 Layui `full-200` 自适应高度，修复初次渲染固定 240px 导致下方留白的问题
- 🔴 **字典管理** — 左右两个表格改用 Layui `full-255` / `full-270` 自适应高度，删除不可靠的手动测量与 resize 重载
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.17`

## [2.4.16] - 2026-12-02

### 🧩 OIDC 管理页
- 🟡 **按钮归位** — “轮换密钥”按钮移入“当前密钥”卡片头部右上角，与操作对象更贴近
- 🟡 **页头清理** — 移除已经空置的页面顶部容器与相关样式
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.16`

## [2.4.15] - 2026-12-02

### 🧹 主题编辑器文案
- 🟡 **顶部清理** — 移除主题编辑器顶部“自定义后台配色，保存后对当前账号生效”文案
- 🟡 **重复清理** — 同步移除实时预览区中的同一句文案及相关 i18n 键，保留三步说明与作用域说明
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.15`

## [2.4.14] - 2026-12-02

### 🧩 角色授权弹窗
- 🟡 **高度恢复** — 授权弹窗不再过度收缩，较矮视口下仍保持接近标准弹窗的可用高度
- 🟡 **权限树** — 提高权限树可视高度，减少频繁滚动
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.14`

## [2.4.13] - 2026-12-02

### 🧩 插件启停闭环
- 🔴 **新增接口** — 增加 `POST /plugins/<key>/enable/` 与 `POST /plugins/<key>/disable/`，统一要求 `plugin:edit`
- 🟡 **依赖保护** — 停用前检查已启用的依赖方插件，阻止造成依赖悬空并返回依赖方列表
- 🟡 **页面操作** — 插件卡片新增“启用/停用”按钮，使用统一确认、结果反馈、防重复与刷新
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.13`

## [2.4.12] - 2026-12-02

### 🎨 主题编辑器与弹窗收口
- 🟡 **导出弹窗** — CSS 导出改用统一弹窗皮肤，文本框按视口高度撑满，移除按钮下方大片空白
- 🟡 **操作归位** — 保存主题、恢复默认、导出 CSS 三个按钮移入实时预览卡片头部
- 🟡 **弹窗收敛** — 消息渠道与消息发送弹窗补齐统一后台皮肤，系统不再保留无皮肤的原生表单弹窗
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.12`

## [2.4.11] - 2026-12-02

### 🧹 页面清理与插件工具链修复
- 🟡 **冗余页头** — OAuth2、OIDC、租户管理、批量任务页面移除顶部说明与可见状态，仅保留必要操作区
- 🔴 **OIDC 状态** — 修复 OIDC 设置与密钥轮换使用 `code !== 0` 判断导致成功响应被误判为失败的问题
- 🔴 **插件依赖** — 插件清单与列表接口统一使用 `plugin:view` 权限，避免有页面权限但看不到前端明细
- 🟡 **插件交互** — 配置改用统一弹窗，确认/提示改用 `layer.confirm/alert/msg`，移除原生 `alert/confirm/prompt`
- 🟡 **权限与防重复** — 写操作按 `plugin:edit` 门控，请求期间禁用按钮，统一处理 401/403 与依赖方错误
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.11`

## [2.4.10] - 2026-12-02

### 🧩 二次确认弹窗
- 🟡 **统一视觉** — `layer.confirm` / `layer.alert` 弹窗改用后台统一深色标题栏、圆角阴影与按钮区样式
- 🟡 **全局生效** — OIDC 密钥轮换、删除确认等所有原生确认弹窗无需逐页修改即可与系统对齐
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.10`

## [2.4.9] - 2026-12-02

### 🎨 权限治理页面优化
- 🟡 **ABAC 策略** — 3 张统计卡恢复单行展示，资源提示改为“可选资源 N 项”并移入策略配置面板右上角
- 🟡 **约束管理** — 4 张统计卡恢复单行展示，移除无实际信息量的“策略实时生效”提示
- 🟡 **数据范围** — “N 个节点”提示移入节点树面板右上角，树操作按钮与标题形成清晰的面板头部
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.9`

## [2.4.8] - 2026-12-02

### 🧩 弹窗视口适配
- 🔴 **角色授权** — 授权弹窗高度改为按视口收敛，修复超出屏幕、标题被裁切与按钮区留白
- 🟡 **权限树** — 树容器高度改为 `clamp()` 自适应，选中数量栏吸底，长列表滚动时保持可见
- 🟡 **统一弹窗** — 动态内容渲染后重新测量并定位弹窗，避免其他弹窗出现同类越界
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.8`

## [2.4.7] - 2026-12-02

### 🧹 弹窗间距修正
- 🟡 **菜单导入** — 状态、错误与预览区移至操作按钮上方，按钮下方不再被空元素撑出大片留白
- 🟡 **空状态** — 空的状态与错误提示不再占位，弹窗高度与其他标准表单弹窗保持一致

### 🎨 主题编辑器易用性
- 🟡 **说明文案** — 增加“调整颜色 → 保存主题 → 当前账号全局生效”三步说明、作用域说明与明暗模式边界说明
- 🟡 **卡片标题** — 左侧改为“颜色配置”，右侧保留“实时预览”，避免两栏标题重复
- 🟡 **即时生效** — 保存主题或恢复默认后同步到父页面，配色立即应用到整个后台，无需刷新
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.7`

## [2.4.5] - 2026-12-02

### 📥 菜单导入模板
- 🟡 **示例模板** — JSON 导入弹窗新增“下载示例模板”，前端生成最小可导入 JSON 结构
- 🟡 **文档提示** — 模板包含菜单、嵌套子菜单、按钮权限和可选 i18n 文案，用户可直接修改后上传
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.5`

## [2.4.4] - 2026-12-02

### 🔴 默认首页修复
- 🔴 **登录首页** — 修复 `applyCustomThemeVars()` 在没有全局 `$` 时抛错，导致登录后默认仪表盘未打开、菜单未选中
- 🟡 **原生 DOM** — iframe 主题广播改用 `document.querySelectorAll`，不依赖 layui 私有的 `$` 作用域
- 🟡 **缓存口径** — 后台外壳静态资源版本改用包版本，升版时自动失效浏览器缓存
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.4`

## [2.4.3] - 2026-12-02

### 🎨 页面布局收尾
- 🟡 **空容器** — 清理策略页删除 `<h1>` 后遗留的空标题容器，状态胶囊与返回按钮保持右对齐
- 🟡 **间距规范** — batch/tenant 页头补充 24px 底部间距，副标题取消原 `h1` 上边距，主题编辑器页头间距统一
- 🟡 **死样式** — 移除已无对应元素的 `h1` CSS 规则
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.3`

## [2.4.2] - 2026-12-02

### 🧹 页面与文档整理
- 🟡 **页面标题** — 移除静态功能页中重复的 `<h1>` 主标题，保留工具栏、卡片标题与状态区
- 🟡 **README** — 补充 `sync_db_comments --output` / `--apply` 用法、MySQL 8.0.16 JSON 列说明与菜单页 JSON 导入入口
- 🟡 **命令文档** — `menu_dry_run` 示例统一使用 `example/menus.json`，命令表明确仅支持 JSON
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.2`

## [2.4.1] - 2026-12-02

### 🛠️ MySQL 注释兼容
- 🔴 **JSON 字段注释** — MySQL 8.0.16 下 `sys_user.custom_theme` 不再生成带字符集引导符的非法 `DEFAULT`，`sync_db_comments --apply` 可正常执行
- 🟡 **兼容策略** — JSON 列注释变更时不再保留 DB 默认值，默认值仍由 Django `JSONField(default=dict)` 在应用层提供
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.1`

## [2.4.0] - 2026-12-02

### 🧭 菜单 JSON 导入
- 🟡 **管理页导入** — “菜单管理”新增“导入 JSON”，支持文件上传或粘贴 JSON 文本
- 🟡 **预览确认** — 先调用 `menus/import/preview/` 展示 dry-run 结果，确认后再调用 `menus/import/` 写库
- 🟡 **权限边界** — 两个接口均强制 `menu:edit`；导入仅创建缺失菜单/按钮，不覆盖已有项
- 🟡 **注释加固** — PG/Oracle apply 增加事务与表/字段存在性检查，SQLite Markdown 处理换行
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.4.0`

## [2.3.2] - 2026-12-02

### 🛠️ 数据库注释修复
- 🔴 **MySQL 默认值** — 修复 `sync_db_comments --apply` 对 JSON 字段默认值 `'{}'` 重复加引号导致的 `1064` 语法错误
- 🟡 **兼容范围** — 已带引号的 MySQL 默认值字面量直接保留，未带引号的字符串仍按原逻辑安全转义
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.3.2`

## [2.3.1] - 2026-12-02

### 📚 声明式菜单文档补齐
- 🟡 **内置菜单文件** — 新增 `example/menus.json`，从 `init_menu` 真实结果导出并排除 `store` / `permission_demo` 演示数据
- 🟡 **README** — 补充 JSON 声明格式、字段别名、dry-run 与 `register_declarative_menus` 用法
- 🟡 **专项指南** — `MENU_EXTENSION_GUIDE.md` 增加 JSON 声明式菜单完整章节
- 🟡 **依赖收敛** — 移除 YAML 支持与 PyYAML 说明，仅保留 JSON 声明文件
- 🟡 **文档修正** — 修正 `menu_declarative.py` 中错误的 `register_menus(**data)` 示例
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.3.1`

## [2.3.0] - 2026-12-02

### 🧩 前端可达性补齐
- 🟡 **租户管理** — 新增“系统管理 → 租户管理”，支持租户列表、创建/编辑、切换与编码复制
- 🟡 **批量任务** — 新增“系统管理 → 批量任务”，支持任务列表、状态筛选、进度展示与创建/更新
- 🟡 **映射清理** — 移除 `common.js` 中不存在的静态 `login.html` 映射，保留公开页白名单
- 🟡 **文档校准** — `DOCS_INDEX.md` 将多租户从“明确不做”修正为“已实现”，补录批量任务管理页
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.3.0`

## [2.2.0] - 2026-12-02

### 🧭 管理闭环与数据库注释
- 🟡 **OAuth2 管理** — 新增“系统管理 → OAuth2 管理”，支持客户端创建/更新、令牌撤销与设备码查看
- 🟡 **前端补齐** — OIDC 与 OAuth2 管理页覆盖后端能力，提供状态反馈、二次确认、脱敏展示与无障碍交互
- 🟡 **数据库注释** — 新增表/字段补充 `help_text`，`sync_db_comments` 优先使用字段注释生成表/字段说明
- 🟡 **递增迁移** — 恢复 `0001_initial` 基线，新增 `0002_sync_recent_features` 补齐旧库缺失字段与新表
- 🟡 **初始化修复** — `init_menu --force` 自动合并同名重复菜单并保留角色权限关联，避免 `MultipleObjectsReturned`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.2.0`

## [2.1.0] - 2026-12-02

### 🆔 OpenID Connect
- 🟡 **Discovery** — 新增公开 `/.well-known/openid-configuration`，issuer 为按请求派生的绝对 URL，可用 `LAYUI_OIDC_ISSUER` 覆盖
- 🟡 **JWKS** — 新增公开 `/jwks.json`，仅发布公钥字段；RSA 私钥落盘且不通过 API 暴露
- 🟡 **id_token** — `openid` scope 签发 RS256 `id_token`，包含 `kid/nonce/at_hash/c_hash/auth_time` 等标准 claims
- 🟡 **密钥轮换** — 支持运行时轮换 RSA 2048 密钥，旧公钥保留在 JWKS 以验证历史令牌
- 🟡 **管理界面** — 新增“系统管理 → OIDC 管理”，展示服务地址、当前密钥与密钥列表，支持二次确认轮换
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.1.0`

## [2.0.0] - 2026-12-01

### 🔐 完整 OAuth2 服务端
- 🔴 **破坏性变更** — OAuth2 协议端点改为 RFC 标准顶层响应与 `error/error_description`，不再使用 `{code,msg,data}`
- 🟡 **完整流程** — 授权码+PKCE（plain/S256）、隐式、客户端凭证、密码凭证、刷新令牌、令牌自省、令牌撤销与 RFC 8628 设备码
- 🟡 **标准合规** — GET 授权端点 302 回调、scope/grant_types 强制、客户端 Basic 认证、`no-store` 响应头、refresh 验签轮换
- 🟡 **能力边界** — 仍不提供 OIDC discovery、JWKS 文档、`id_token` 与非对称签名能力

### 🧩 插件完整热插拔
- 🟡 **模块级** — 运行时安装/加载/重载/卸载 Python 模块代码，类缓存与 `sys.modules` 回滚保护
- 🟡 **动态路由** — 插件 URL 注册表动态拼装并自动刷新 URL 缓存，菜单与权限即时生效
- 🟡 **依赖治理** — 插件依赖环检测、安装失败回滚、卸载依赖检查
- 🟡 **分阶段安装** — 带 Django 模型或 `INSTALLED_APPS` 变更的插件提示迁移/重启后生效
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `2.0.0`

## [1.22.1] - 2026-12-01

### 📝 能力边界说明
- 🟡 **OAuth2** — 明确当前为可运行最小服务端，不含 OIDC discovery、JWKS 文档与签名能力
- 🟡 **插件系统** — 明确热插拔仅为注册表级启停/卸载，不等同于 Python 模块代码热替换
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.22.1`

## [1.22.0] - 2026-12-01

### 🎨 任意颜色主题编辑器
- 🟡 **在线编辑器** — 新增“系统管理 → 主题编辑器”，支持 13 个核心 CSS 变量实时预览
- 🟡 **用户偏好** — `UserProfile.custom_theme` 保存当前账号自定义配色，支持保存与恢复默认
- 🟡 **全局同步** — 父窗口与 iframe 同步自定义变量，切换深浅模式时自定义配色保持生效
- 🟡 **导出能力** — 支持导出可覆盖 `admin.css` 的 CSS 变量片段
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.22.0`

## [1.21.4] - 2026-12-01

### 🏷️ 菜单图标修正
- 🟡 **职级管理** — 无效图标 `layui-icon-rank` 替换为图标选择器中存在的 `layui-icon-senior`
- 🟡 **旧库修复** — `init_menu --fix-icons` 增加 `rank → senior` 映射
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.21.4`

## [1.21.3] - 2026-12-01

### 🌳 treeTable 配置修复
- 🟡 **默认配置** — 菜单管理/地区管理的 tree 配置补齐 `async`、`callback` 与完整 `customName`
- 🟡 **渲染异常** — 修复 `expandAll` 读取 `undefined.enable` 导致的树表刷新报错
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.21.3`

## [1.21.2] - 2026-12-01

### 🏷️ 权限标签补齐
- 🟡 **前缀映射** — 补齐 `position_change`、`job_level`、`plugin`、`tenant`、`token`、`batch` 中文前缀
- 🟡 **精确标签** — 新建调岗申请、插件配置、访问令牌、租户管理等高频权限使用可读名称
- 🟡 **旧库清理** — `init_menu` 自动删除内置权限目录中的历史幽灵权限，不触碰业务自定义权限
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.21.2`

## [1.21.1] - 2026-12-01

### 🎛️ 角色授权弹窗修复
- 🟡 **树节点类名** — 修正 Layui tree 子节点类名，展开/折叠与父子联动恢复正常
- 🟡 **弹窗尺寸** — 授权弹窗加宽加高，权限树可视区域从 360px 调整为 440px
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.21.1`

## [1.21.0] - 2026-12-01

### 🏢 企业版能力补齐
- 🟡 **多租户** — 新增租户/成员模型、租户上下文、切换 API，消息渠道与发送记录按租户隔离
- 🟡 **OAuth2/OIDC** — 新增授权码+PKCE、客户端凭证、刷新令牌、userinfo 与 revoke 全流程
- 🟡 **插件工具链** — 插件级配置 API、运行时重载/卸载入口与依赖检查页操作按钮
- 🟡 **高级能力** — ABAC 调试 API、SPA 动态路由 API、批量任务进度 API
- 🟡 **集成文档** — 新增 Django+Vue3、django-Q、Channels、OAuth2、多租户专项指南
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.21.0`

## [1.20.0] - 2026-12-01

### 🧹 权限与 i18n 优化
- 🟡 **权限目录** — 从“前缀 × 动作”笛卡尔积改为仅注册实际鉴权码与页面权限码，数量由 421 收敛为 90
- 🟡 **消息页面** — 渠道类型、按钮、字段、提示与日志表头全部接入 i18n 字典
- 🟡 **文档口径** — README 同步更新为 86 项权限、149/168 条菜单统计口径
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.20.0`

## [1.19.0] - 2026-12-01

### 🛡️ 安全与一致性修复
- 🟡 **刷新令牌** — 轮换改为条件原子更新，避免并发重放；内置后台保存 refresh token 并在 401 时自动刷新重试
- 🟡 **退出登录** — 退出请求携带当前 Token，后端与前端同步清除访问/刷新令牌并撤销服务端状态
- 🟡 **消息推送** — URL 脱敏且禁止指向内网/保留地址；掩码值回写时保留原凭证；渠道类型与排序参数强校验
- 🟡 **数据库设计** — 索引加入 deleted_at 前导列，`refresh_jti` 唯一且可空，`user_agent` 扩至 512，地区/部门父级删除改为 SET_NULL
- 🟡 **数据库注释** — MySQL 默认值按类型安全拼接，导出 SQL 复用 information_schema，空注释不再覆盖已有值
- 🟡 **迁移兼容** — 单一初始迁移增加 `replaces` 声明，旧库迁移记录可被识别；全新库验证通过
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.19.0`

> 说明：1.18.2 起 RBAC 迁移已重建为单一 `0001_initial`；历史条目中的迁移编号仅作演进记录。1.18.3 起 `sync_db_comments --apply` 支持 MySQL/MariaDB 安全写入。

## [1.18.9] - 2026-12-01

### 📚 文档口径校准
- 🟡 **README** — 修正归档文档链接、Django 支持范围与 `init_menu` 菜单数量口径
- 🟡 **Token 文档** — 刷新 Token 的起始版本从 1.18.8 更正为 1.18.0
- 🟡 **候选能力** — 原 1.12.0 候选池文档统一标注为 1.17.0+ 已落地能力
- 🟡 **待确认项** — ABAC、菜单 dry-run、插件依赖、i18n 注册、批量进度等已实现项不再写为待确认
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.9`

## [1.18.8] - 2026-12-01

### 🗺️ 地区种子字段修复
- 🟡 **字段扩容** — `Region.sort` 从 `IntegerField` 调整为 `BigIntegerField`，避免村/社区行政编码溢出 MySQL `INT`
- 🟡 **迁移重建** — 按开发库口径重建单一 `0001_initial`，新库直接创建 `BIGINT` 字段
- 🟡 **完整导入验证** — 全新库执行 `load_regions --include-villages` 成功导入 657848 条，最大排序值 659012505508
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.8`

## [1.18.7] - 2026-12-01

### 📊 权限数量口径更新
- 🟡 **README 修正** — 权限总览数量从过时的 322 更新为当前 421 项
- 🟡 **命令说明** — 明确 `init_menu` 显式创建 33 个业务按钮，权限目录注册 421 项页面/按钮权限
- 🟡 **统计口径** — 补充全新空库初始化后的菜单/权限/配置数量说明
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.7`

## [1.18.6] - 2026-12-01

### 🗺️ 地区数据数量说明
- 🟡 **README 澄清** — 明确 `load_regions` 默认导入 44056 条，完整 657848 条需 `--include-villages`
- 🟡 **命令示例** — 补充 `--skip-streets`、`--truncate`、`--dry-run` 的差异说明
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.6`

## [1.18.5] - 2026-12-01

### 🗃️ 中间表中文注释
- 🟡 **默认包含** — `sync_db_comments` 默认包含 Django 自动创建的 M2M 中间表
- 🟡 **中文映射** — 为 `sys_role_menus`、`sys_user_roles` 等常见中间表及外键列补充中文注释
- 🟡 **显式排除** — 新增 `--exclude-auto-created`，`--include-auto-created` 保留为兼容参数
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.5`

## [1.18.4] - 2026-12-01

### 📚 管理命令文档补齐
- 🟡 **命令清单** — README 完整列出库内置与示例项目共 12 个 management command
- 🟡 **参数说明** — 补充 `init_menu`、`load_regions`、`cleanup_expired_tokens`、`menu_dry_run` 等命令的用法和注意事项
- 🟡 **示例命令** — 补充 `init_permission_demo_data`、`fix_store_menu_urls` 的适用场景
- 🟡 **文档索引** — README 增加消息推送、异步任务、SPA 路由与插件模板仓库文档入口
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.4`

## [1.18.3] - 2026-12-01

### 🗃️ 数据库注释写入
- 🟡 **MySQL 支持** — `sync_db_comments --apply` 可在 MySQL/MariaDB 写入表与字段注释
- 🟡 **列定义保护** — MySQL 从 `information_schema` 读取现有列定义，仅追加 COMMENT，不丢失类型、默认值、字符集或自增属性
- 🟡 **提示完善** — 未传 `--apply` 时明确提示“仅生成 SQL/文档，未写入数据库”
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.3`

## [1.18.2] - 2026-12-01

### 🧱 迁移历史重置
- 🟡 **全量重建** — 删除 `django_layuix_rbac` 全部 `0001–0030` 历史迁移，从当前模型重新生成单一 `0001_initial`
- 🟡 **数据初始化** — 历史 RunPython 数据回填逻辑由 `init_menu` / `init_data` 等命令承担
- 🟡 **适用范围** — 仅适用于全新开发环境；已有数据库需备份后重建，不可直接混用旧迁移记录
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.2`

## [1.18.1] - 2026-12-01

### 🧬 迁移重建
- 🟡 **0030 重建** — 删除并重新生成 `0030`，从当前模型状态一次性产出索引、软删除、消息推送与刷新 Token 变更
- 🟡 **历史迁移还原** — `0025` 恢复原始实现，不再传入历史模型参数
- 🟡 **管理器兼容** — 通过 `base_manager_name=all_objects` 让默认查询绕过软删除过滤；历史迁移期改走原始 SQL，不读取尚未存在的列
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.18.1`

## [1.18.0] - 2026-12-01

### 🚀 索引软删除、消息推送与刷新 Token
- 🟡 **查询索引** — Menu/OperationLog 增加高频过滤字段复合索引
- 🟡 **软删除** — Menu/OperationLog/消息渠道/发送记录新增 `deleted_at`，默认查询自动排除软删记录
- 🟡 **消息推送** — 新增企微/钉钉/飞书/邮箱/Webhook/API 渠道、配置卡片页、测试/发送 API 与发送记录
- 🟡 **刷新 Token** — 登录签发 access/refresh 令牌对，新增轮换接口与过期清理兼容逻辑
- 🟡 **访问令牌页** — 增加搜索与状态筛选，修复服务端分页未生效的问题
- 🟡 **文档更新** — 新增消息推送指南，更新 Token 认证指南与文档索引

## [1.17.2] - 2026-12-01

### 🗃️ ORM 原生数据库注释
- 🟡 **原生优先** — `sync_db_comments` 优先读取 `Meta.db_table_comment` 与 `Field.db_comment`
- 🟡 **历史兼容** — 未声明原生注释的模型继续回退到 `verbose_name` / `help_text`
- 🟡 **文档补充** — README 增加 Django 5.0+ 原生注释声明与迁移示例
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.17.2`

## [1.17.1] - 2026-12-01

### 🔧 菜单可见性修复
- 🟡 **访问令牌** — 从“个人中心”迁移到“系统管理”，解决 menu_type=2 不渲染子菜单导致页面不可见的问题
- 🟡 **插件依赖** — 修复老库菜单路径被写成 `config.html` 的问题，统一指向 `/ops/plugin-dependencies`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.17.1`

## [1.17.0] - 2026-12-01

### 🧩 1.12.0 候选能力落地
- 🟡 **菜单与 i18n** — 新增插件 i18n 字典注册接口、菜单 dry-run 命令与 YAML/JSON 声明菜单加载
- 🟡 **ABAC 增强** — 新增表达式到 ORM Q 对象下推、策略模拟回放、命中日志与策略模板
- 🟡 **前端能力** — 新增批量进度条、SPA 动态路由示例、异步任务示例与插件依赖检查页
- 🟡 **插件生态** — 新增官方插件模板仓库约定与插件注册页菜单入口
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.17.0`

## [1.16.0] - 2026-12-01

### 🧩 数据库注释与需求池判定
- 🟡 **新增命令** — `sync_db_comments` 生成或写入数据库表/字段中文注释，支持 PostgreSQL、MySQL/MariaDB、Oracle、SQLite
- 🟡 **安全默认** — 默认只导出 SQL/Markdown；PostgreSQL/Oracle 支持 `--apply`，MySQL 需人工审核，SQLite 输出对照表
- 🟡 **需求判定** — 新增 31 项需求池判定与版本策略文档，明确已落地、明确不做、独立立项和本期补齐项
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.16.0`

## [1.15.4] - 2026-12-01

### 🧾 审查收尾
- 🟡 **审批人提示** — 审批人列正文保留登录账号，悬停提示改为展示 `approver_display` 显示名
- 🟡 **字段消费** — `approver_display` 从预留字段变为实际使用字段，并补充昵称场景接口断言
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.15.4`

## [1.15.3] - 2026-12-01

### 🔍 审查修复与稳定性
- 🟡 **模板转义** — 审批人与附件模板显式转义账号、文件名，并对附件链接做协议白名单
- 🟡 **菜单迁移** — 组织人事分组改用幂等查询，避免重名菜单触发 `MultipleObjectsReturned`
- 🟡 **升级顺序** — 组织人事迁移先于 1.11 菜单补齐执行，并补齐父级更新字段
- 🟡 **配置保护** — 非强制升级不再覆盖已有菜单路径与权限码，仅补空值
- 🟡 **静态缓存** — 为未带版本号的 `i18n.js` 引用补齐版本参数，统一同步到 `1.15.3`

## [1.15.2] - 2026-12-01

### 👥 调岗角色字段澄清
- 🟡 **三角色明确** — 申请记录列表拆分为申请人、创建人、审批人三个语义清晰的列
- 🟡 **创建人字段** — 接口新增 `creator_name`，保留 `applicant_name` 兼容旧调用
- 🟡 **文案修正** — 新增中英文“创建人 / Creator”文案，移除重复的“申请人”列标题
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.15.2`

## [1.15.1] - 2026-12-01

### 🎨 页头与按钮一致性
- 🟡 **页头精简** — 移除各页面英文眉题与副标题，只保留中文标题和必要状态信息
- 🟡 **按钮语义色** — 搜索、新增、重置、批量删除统一为弱主色/实心主色/中性/警示色四种语义背景
- 🟡 **全局令牌** — 通过 `data-ui-action` 与主题变量实现一致样式，兼容明暗主题与禁用态
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.15.1`

## [1.15.0] - 2026-12-01

### 👤 调岗审批人可见性
- 🟡 **审批人字段** — 调岗审批列表在审批状态后新增审批人列，直接显示实际审批登录账号
- 🟡 **接口补齐** — 列表接口明确返回 `approver_username` 与 `approver_display`，兼容原 `approver_name`
- 🟡 **状态呈现** — 待审批记录显示占位符，已处理记录以用户图标和账号直观呈现
- 🟡 **操作文案** — 新建申请按钮改为“新增”，并在其前面补充“搜索”按钮
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.15.0`

## [1.14.2] - 2026-12-01

### 🎨 调岗审批页顶部重设计
- 🟡 **通用筛选** — 恢复状态下拉框，移除状态快捷标签，与其它列表页保持一致
- 🟡 **页头精简** — 去掉主标题，改用卡片式流程进度条承载说明信息
- 🟡 **响应式卡片** — 流程卡片在窄屏纵向排列，保留步骤箭头与语义标签
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.14.2`

## [1.14.1] - 2026-12-01

### 🧹 调岗审批页细节修正
- 🟡 **弹窗按钮** — 移除表单内重复保存/取消按钮，仅保留公共弹窗底部操作
- 🟡 **页头精简** — 去掉英文眉题、副标题和流程说明，只保留页面标题
- 🟡 **筛选收敛** — 隐藏状态下拉，只保留状态快捷标签
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.14.1`

## [1.14.0] - 2026-12-01

### 🧭 菜单架构与审批页体验
- 🟡 **组织人事分组** — 新增组织人事一级目录，部门、岗位、职级、调岗审批统一迁入
- 🟡 **权限目录收敛** — 权限管理只保留账号、角色、菜单、权限策略与数据范围
- 🟡 **审批页优化** — 调岗审批新增状态快捷筛选、记录概览、两列表单和更清晰的信息层级
- 🟡 **升级兼容** — 普通 `init_menu` 幂等迁移旧库菜单归属，权限码与角色授权不变
- 🟡 **规划交付** — 新增菜单信息架构规划文档，明确待确认边界与验收标准
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.14.0`

## [1.13.0] - 2026-12-01

### 🌳 菜单 treeTable 重构
- 🟡 **官方组件** — 菜单列表改用 Layui 2.13.9 内置 treeTable，与地区管理保持一致的组件风格
- 🟡 **层级数据** — 接口保持嵌套树，前端转换为 `parent_id` 简单数据并保留命中节点的祖先链
- 🟡 **展示保持** — 固定名称列、状态/可见性徽章、操作按钮、时间列宽与动态高度计算保持不变
- 🟡 **回归更新** — 更新菜单页面静态断言，覆盖 treeTable 配置与祖先链数据
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.13.0`

## [1.11.15] - 2026-12-01

### 🧹 侧边栏清理与命名对齐
- 🟡 **空目录隐藏** — 侧边栏不再显示“权限目录/按钮权限目录”等只有按钮子节点的可展开空目录
- 🟡 **菜单过滤** — 侧边栏查询排除权限目录内部节点，保留“权限总览”入口
- 🟡 **命名对齐** — 权限总览页面标题与左侧菜单统一为“权限总览 / Permission Overview”
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.15`

## [1.11.14] - 2026-12-01

### 🌳 菜单层级展示
- 🟡 **上级菜单列** — 菜单列表新增“上级菜单”字段，父子关系不依赖缩进单独判断
- 🟡 **固定名称列** — 菜单名称列固定在左侧，横向滚动查看时间/权限时仍保留层级缩进
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.14`

## [1.11.13] - 2026-12-01

### 🧭 功能注册与文档治理
- 🟡 **菜单补注册** — 修复普通 `init_menu` 不补齐调岗审批、职级管理、访问令牌菜单及权限的问题
- 🟡 **文档归档** — 历史评审与过期快速上手文档移入 `docs/archive/`，不再作为当前能力依据
- 🟡 **状态纠偏** — 重写 `DOCS_INDEX.md`，按 1.11.0 路线图逐项说明落地状态与未实现边界
- 🟡 **临时文件** — 清理 Playwright 日志、临时仓库、登录快照与测试生成的头像文件
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.13`

## [1.11.12] - 2026-11-30

### 🧩 控件高度与表格滚动
- 🟡 **高度对齐** — 任职记录弹窗的 XLSX 下拉框与导出按钮统一为 `36px` 高度
- 🟡 **菜单滚动** — 调整菜单表格高度，恢复横向滚动条并避免纵向内容被裁切
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.12`

## [1.11.11] - 2026-11-30

### 🕒 时间字段校正
- 🟡 **重复列修复** — 角色、系统配置、操作日志列表移除重复创建时间列
- 🟡 **字段补齐** — 服务器与 AI 配置接口补充创建时间/更新时间，列表同步展示
- 🟡 **菜单时间** — 修复菜单树扁平化时丢失时间字段导致列表时间列为空的问题
- 🟡 **显示宽度** — 全部时间列宽度统一调整为 `180px`，完整显示日期时间
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.11`

## [1.11.10] - 2026-11-30

### 🗂️ 列表字段展示
- 🟡 **编码列** — 左侧字典列表新增独立“字典编码”列，不再只显示在名称下方
- 🟡 **时间列** — 对接口已返回创建/更新时间的列表统一展示时间列，用户列表展示登录时间
- 🟡 **状态切换兼容** — 字典状态切换提交完整字段，兼容旧版后端部分更新行为
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.10`

## [1.11.9] - 2026-11-30

### 🗂️ 字典状态列
- 🟡 **状态列** — 左侧字典列表新增独立状态列，禁用字典不再只在名称旁显示灰标
- 🟡 **横向滚动** — 左侧表格列宽超出面板时支持左右滚动查看完整信息
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.9`

## [1.11.8] - 2026-11-30

### 🗂️ 字典工具栏布局
- 🟡 **状态筛选** — 字典列表状态下拉框缩窄，并同步约束 Layui 渲染后的包裹层宽度
- 🟡 **按钮排布** — 左侧工具栏禁止换行，搜索、新增、重置保持同一行
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.8`

## [1.11.7] - 2026-11-30

### 🧰 搜索工具栏统一
- 🟡 **刷新按钮** — 同时拥有重置按钮的页面移除刷新按钮，保留重置功能
- 🟡 **新增位置** — 搜索类页面将新增按钮统一下移至搜索与重置之间
- 🟡 **按钮顺序** — 搜索框/条件、搜索、新增、重置；特殊页面其他按钮保持原位
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.7`

## [1.11.6] - 2026-11-30

### 🔍 搜索统一为后端过滤
- 🟡 **部门管理** — 搜索只走服务端表格接口，移除冗余请求与死代码
- 🟡 **调岗审批** — 新增关键词搜索、重置按钮与回车搜索，列表接口支持服务端分页
- 🟡 **菜单/角色/约束** — 菜单树、权限树与权限勾选搜索改由后端过滤，前端只展示返回结果
- 🟡 **菜单树搜索** — 刷新后保留已输入关键词
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.6`

## [1.11.5] - 2026-11-30

### 🌳 地区范围过滤修复
- 🟡 **父子关系优先** — 地区列表“包含下级”改为按 `parent_id` 递归取节点及后代，不再依赖行政编码前缀
- 🟡 **数据兼容** — 行政编码与父子关系不一致时，左侧树与右侧列表口径保持一致
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.5`

## [1.11.4] - 2026-11-30

### 🗂️ 字典列表交互修复
- 🟡 **重置修复** — 字典与字典项重置按钮同步刷新 Layui 下拉，状态筛选可被真正清空
- 🟡 **状态切换** — 字典列表操作列增加启用/禁用按钮，按当前状态显示相反操作
- 🟡 **部分更新** — 字典详情接口支持只提交 `status` 字段，便于行内状态切换
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.4`

## [1.11.3] - 2026-11-30

### 🔎 AI 配置搜索修复
- 🟡 **厂商中文搜索** — AI 配置列表支持按“自定义”等中文厂商展示文案搜索，正确命中 `custom` 配置
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.3`

## [1.11.2] - 2026-11-30

### 🔍 服务器查询条件
- 🔴 **查询条件** — 服务器管理页新增名称/主机地址/用户名/描述关键词、认证方式与状态筛选
- 🟡 **列表口径** — 服务器列表默认展示全部状态，停用服务器可被检索和管理
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.2`

## [1.11.1] - 2026-11-30

### 🎛️ 按钮与表格对齐优化
- 🟡 **新增按钮统一** — 13 处新增按钮移除前置图标，按钮文案统一为“新增”
- 🟡 **操作列居中** — 行操作单元格改为 flex 垂直居中，修复按钮贴顶
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.1`

## [1.11.0] - 2026-11-30

### 🧭 地区范围交互优化
- 🔴 **版本基线** — 按 X.Y.Z 规则将本次向后兼容功能新增发布为 `1.11.0`
- 🔴 **范围面包屑** — 右侧标题展示“全部数据 / 省 / 市 / 区县”完整路径，翻页保持并支持点击回退
- 🔴 **左树选中态** — 点击节点后高亮并自动展开到该节点，重置时恢复全部数据
- 🟡 **条件下级名称列** — 列表按范围模式显示上级名称，直接下级模式下自动隐藏以减少冗余
- 🟡 **范围切换** — 增加“包含下级 / 仅直接下级”过滤，后端 `node_id` 支持 `only_direct`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.11.0`

## [1.10.78] - 2026-11-30

### 🌳 地区管理树形表格
- 🔴 **treeTable** — 地区管理右侧表格改用 Layui 官方树形表格，直观展示上下级关系
- 🟡 **祖先节点补齐** — 地区列表接口在当前分页数据中返回祖先节点，供树表还原层级路径
- 🟡 **默认展开** — 树表默认展开，节点缩进与层级图标清晰呈现
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.78`

## [1.10.77] - 2026-11-30

### 🔒 S-04 兼容性保护
- 🟡 **Django 上限** — 核心依赖限制为 `Django>=4.2,<7`
- 🟡 **extras Python 标记** — `webssh` 与 `openai` 标注 `python_version >= '3.10'`
- 🟡 **计划调整** — 取消网格/小区级地区扩展，维持当前 5 级行政区划；路线图与 P3 边界同步更新
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.77`

## [1.10.76] - 2026-11-30

### 📤 S-02 任职历史批量导出
- 🟡 **导出接口** — 新增 `/api/rbac/position-assignments/export/`，支持 CSV / XLSX
- 🟡 **筛选条件** — 支持按用户、开始日期范围筛选
- 🟡 **前端入口** — 任职记录弹窗增加格式选择与导出按钮
- 🟡 **i18n** — 补充日期格式错误英文文案
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.76`

## [1.10.75] - 2026-11-30

### 🏢 S-01 职级管理独立实体
- 🟡 **职级实体** — 新增 `JobLevel` 模型、菜单、CRUD API、导入导出与独立页面
- 🟡 **岗位关联** — `Position` 新增 `job_level` 外键，岗位表单与列表展示职级
- 🟡 **权限注册** — 注册 `job_level:view/add/edit/delete`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.75`

## [1.10.74] - 2026-11-30

### 🔄 M-05 调岗审批流与附件
- 🟡 **申请模型** — 新增 `PositionChangeRequest` 与 `PositionChangeAttachment`
- 🟡 **审批流程** — 支持创建、列表、附件上传、审批通过/拒绝；通过时写入任职历史并更新主岗
- 🟡 **权限与菜单** — 注册 `position_change:view/add/approve`，新增「调岗审批」页面
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.74`

## [1.10.73] - 2026-11-30

### 🧹 M-04 过期 Token 定时清理
- 🟡 **management command** — 新增 `cleanup_expired_tokens`，支持 `--dry-run` 与 `--batch-size`
- 🟡 **cron 示例** — Token 指南提供每日定时清理命令
- 🟡 **Celery Beat 示例** — 新增 `django_layuix.integrations.celery`，随最小发布包提供任务与调度配置
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.73`

## [1.10.72] - 2026-11-30

### 🔐 M-03 设备维度 Token 管理页
- 🟡 **设备字段** — `AuthToken` 新增 `device`，签发时从 `X-Device-ID` 或 User-Agent 推断设备
- 🟡 **Token API** — 新增当前账户令牌列表与指定令牌撤销接口
- 🟡 **管理页面** — 新增「访问令牌」页面，展示设备、IP、User-Agent、签发/过期/最后使用时间并支持撤销
- 🟡 **权限与菜单** — 注册 `token:view` / `token:delete`，默认绑定注册用户与普通用户角色
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.72`

## [1.10.71] - 2026-11-30

### 🌐 M-02 API 中文文案英文化
- 🔴 **gettext_lazy** — RBAC、ops、权限目录、字典、数据管理 API 的中文响应文案统一使用 `gettext_lazy`
- 🟡 **英文翻译目录** — 新增 `locale/en` 翻译目录，覆盖 184 条唯一 API 文案
- 🟡 **响应验证** — 英文语言环境下错误响应返回英文，中文环境保持不变
- 🟡 **文档同步** — i18n 指南补充后端 API 文案说明
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.71`

## [1.10.70] - 2026-11-30

### 🎨 M-01 高对比度独立主题
- 🟡 **新增主题** — 注册独立 `high-contrast` 主题，主题按钮按浅色 → 深色 → 高对比度轮换
- 🟡 **对比度 token** — 增加白字黑底、黄色强调、白色边框、3px 黄色焦点环
- 🟡 **iframe 同步** — 父页面与子页面统一支持三套主题模式
- 🟡 **文档同步** — 主题指南与 i18n 文案更新为三套主题
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.70`

## [1.10.69] - 2026-11-30

### 📝 M-00 文档口径纠偏
- 🟡 **分页口径** — 权威文档统一为默认 10、`limits=[10,20,30,50,100]`
- 🟡 **列表高度口径** — 权威文档统一为 `LayuiUI.listHeight()` / `full-170`
- 🟡 **历史文档边界** — 1.9.0 评审与项目审查报告增加历史文档标识及现状更正
- 🟡 **数据管理口径** — 数据字典指南关闭“部门/岗位/地区是否纳入统一数据管理”待确认
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.69`

## [1.10.68] - 2026-11-30

### 📋 规划收口
- 🟡 **1.11.0 路线图 v1.1.0** — 回填 6 项已确认决策，明确高对比度独立主题、`gettext_lazy` 全量包裹、Token 双调度示例、职级独立实体、审批流进入 1.11.0、国家统计局区划代码数据源
- 🟡 **TestHub 信息清理** — 从 `README.md`、`DOCS_INDEX.md`、`INTEGRATION_GUIDE.md` 和路线图中移除 TestHub 专属集成、迁移、权限码清单和示例；删除 `docs/TESTHUB_INTEGRATION.md`
- 🟡 **P3 边界调整** — 删除 N-16（TestHub 自动迁移），按当前实现重新表述 N-08/N-09/N-13/N-14
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.68`

## [1.10.67] - 2026-11-30

### 📋 规划交付
- 🟡 **1.11.0 路线图** — 新增 `deliverables/product-strategy/路线图-1.11.0规划-2026-11-30.md`
- 🟡 **范围定义** — 明确 1.11.0 的 Must / Should / Could / Won't：P0 文档纠偏 + P1 平台能力闭环，P2 统一进入 1.12.0
- 🟡 **决策清单** — 列出高对比度主题、API i18n、Token 调度、职级模型等 6 个待确认决策
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.67`

## [1.10.66] - 2026-11-30

### 🧪 CI 修复
- 🔴 **Python 3.8/3.9 安装失败** — `actions/setup-python@v5` 在 Ubuntu 26.04 无 3.8/3.9 构建，改为使用官方 `python:3.8` / `python:3.9` 容器运行测试
- 🟡 **统一运行方式** — 所有 CI Python 版本改用 Python 官方镜像容器，避免 runner 系统版本差异
- 🟡 **依赖范围说明** — 在兼容性文档中补充 `core` 与 `all` 的具体依赖范围
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.66`

## [1.10.65] - 2026-11-30

### 🧪 CI 兼容性
- 🟡 **Python 3.14** — 根据 Django 6.0/6.1 官方支持矩阵，CI 新增 Python 3.14 核心依赖验证
- 🔴 **Python 3.15 暂不加入** — Django 6.1 尚未支持 Python 3.15，待 Django 6.2 LTS 发布后重新评估
- 🟡 **元数据同步** — `pyproject.toml` 增加 Python 3.14 与 Django 6.1 分类器
- 🟡 **文档同步** — 兼容性说明、README 与发布指南更新为 Python 3.8–3.14
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.65`

## [1.10.64] - 2026-11-29

### 🧪 CI 兼容性
- 🟡 **Python 3.8/3.9** — CI 矩阵新增 3.8/3.9，仅安装核心依赖并固定 Django 4.2 LTS
- 🟡 **构建兼容性** — `setuptools` 构建要求从 `>=80.0` 降至 `>=68.0`，避免 Python 3.8 无法解析构建依赖
- 🟡 **文档同步** — 兼容性说明和发布指南更新为 Python 3.8–3.13 均进入 CI
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.64`

## [1.10.63] - 2026-11-29

### 🐛 修复
- 🔴 **CI 回归失败** — 修复 `server:view_log` 被 `server` 前缀优先匹配成 `server.html` 的问题，精确权限码现在优先映射到 `log-analysis.html`
- 🟡 **运行时验证** — 单测与完整 RBAC 回归测试均通过
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.63`

## [1.10.62] - 2026-11-29

### 🐛 修复
- 🔴 **翻页后列宽错位** — 动态列宽不再缓存旧 DOM 节点，每次表格重载后重新查询并应用表头与行单元格宽度
- 🟡 **全局生效** — 所有使用 `LayuiUI.table()` 的分页列表均受益，避免同类翻页错位
- 🟡 **运行时验证** — 地区管理、权限总览翻页后表头与行单元格宽度一致
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.62`

## [1.10.61] - 2026-11-29

### 🐛 修复
- 🔴 **字典列表缩放溢出** — 两个表格改为按实际容器高度渲染，不再使用视口相对高度
- 🟡 **窗口自适应** — 缩放或改变窗口尺寸时自动重载两个表格高度，分页组件始终在面板内
- 🟡 **运行时验证** — 1600px、960px、800px 三种尺寸下表格均不超出容器
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.61`

## [1.10.60] - 2026-11-29

### 🎨 列表布局
- 🔴 **列宽分摊优化** — 表格多余宽度不再全部给首个字段，改为在名称、编码、层级等多个文本列之间按权重分摊并设置上限
- 🔴 **列表高度优化** — 标准列表高度从 `full-190` 调整为 `full-170`，减少分页组件下方空白区域
- 🟡 **运行时验证** — 1600px 下地区表格铺满容器，三列宽度更均衡；列表底部距离视口底部保留 20px 内边距
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.60`

## [1.10.59] - 2026-11-29

### 🎨 列宽自适应
- 🟡 **多列分摊** — 标准表格自动铺宽改为按多个文本列分摊，避免首列过宽、其他列过紧
- 🟡 **层级列参与** — 层级等短文本列也参与分摊，保证表格铺满容器

## [1.10.58] - 2026-11-29

### 🎨 列宽优化
- 🟡 **表格铺满容器** — 标准表格渲染后自动调整数据列宽度，修复宽屏下右侧空白

## [1.10.57] - 2026-11-29

### 🧹 清理
- 🔴 **删除地区扩展字段** — 移除民政部种子数据中不存在且有值的 `area_code`、`zip_code`、`pinyin` 三个字段
- 🟡 **全链路同步** — 模型、API 输出、创建/更新接口、关键字搜索、导入导出、列表列、编辑弹窗与多语言文案均已清理
- 🟡 **数据库迁移** — 新增 `0026_remove_region_extra_fields`，已应用到本地数据库
- 🟡 **回归保护** — 新增测试校验字段、页面和文案不再残留
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.57`

## [1.10.56] - 2026-11-29

### 🎨 表单对齐
- 🟡 **操作日志搜索区** — 搜索、重置按钮统一为 36px 高度，与输入框/下拉框一致
- 🟡 **垂直对齐** — 移除按钮容器多余底部内边距，按钮与同一行时间输入框顶部对齐
- 🟡 **运行时验证** — 输入框与按钮高度均为 36px，顶部仅差 1px
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.56`

## [1.10.55] - 2026-11-29

### 🐛 修复
- 🔴 **菜单树编辑回填** — 树节点只有 `title` 等展示字段，编辑表单改用完整菜单行数据回填
- 🟡 **运行时验证** — 点击树节点「编辑用户」后，名称、英文名、权限码、类型、上级菜单均正确显示
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.55`

## [1.10.54] - 2026-11-29

### 🎨 按钮统一
- 🟡 **搜索/重置/刷新按钮** — 全局移除这三类按钮的图标，只保留文案
- 🟡 **纯图标按钮补齐文案** — 部门、字典、地区、岗位、权限、会员等级、菜单树中的纯图标搜索/重置按钮改为文字按钮
- 🟡 **功能保持不变** — 只调整按钮显示内容，事件、权限、请求参数均未改动
- 🟡 **回归保护** — 新增测试校验所有相关按钮不再带图标
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.54`

## [1.10.53] - 2026-11-29

### 🎨 菜单树优化
- 🔴 **官方 API 对齐** — 使用 Layui tree 官方 `id`、`onlyIconControl`、`text.none`、`tree.reload()` 能力优化菜单树
- 🔴 **交互分离** — 点击节点文字只打开编辑弹窗，不再误触发展开/收起；展开/收起仅由左侧图标或工具栏按钮控制
- 🟡 **选中反馈** — 点击节点增加选中态高亮，悬停态更清晰
- 🟡 **无障碍属性** — 展开/收起时同步 `aria-expanded`
- 🟡 **运行时验证** — 点击节点文字不再改变展开状态，并正确打开弹窗
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.53`

## [1.10.52] - 2026-11-29

### 🐛 修复
- 🟡 **地区层级文案** — 地区管理副标题补全“村/社区”层级
- 🔴 **菜单树图标** — 全部折叠/展开时同步切换 `+/-` 图标与 `layui-tree-spread` 状态；搜索展开父节点时也同步图标
- 🔴 **分页组件顺序** — 条件查询重载时保留统一分页配置，修复“共 X 条”跑到分页末尾的问题
- 🟡 **运行时验证** — 折叠后图标为加号、子级隐藏；地区筛选后分页顺序恢复正常
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.52`

## [1.10.51] - 2026-11-29

### 🐛 修复
- 🔴 **权限总览页面路径** — 按钮权限按所属页面回填路径，页面权限路径缺失也会自动补齐，列表中不再大量显示 `-`
- 🟡 **类型判定解耦** — 页面/按钮分类改为按权限码判定，不再依赖 `path` 是否为空
- 🟡 **数据迁移** — 新增 `0025_repair_permission_paths`，并接入权限注册与 `post_migrate` 自修复
- 🟡 **历史数据兼容** — 回填时绕过 `Menu.save()` 的 `catalog_key` 唯一约束，避免历史重复键导致迁移失败
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.51`

## [1.10.50] - 2026-11-29

### 🐛 修复
- 🔴 **地区父子关系** — 新增 `repair_region_parents` 命令与 `0024_repair_region_parents` 数据迁移，按行政编码统一回填 65 万条地区数据的 `parent_id`
- 🟡 **直辖市兼容** — 区/县缺少城市编码时自动挂到省级节点
- 🟡 **种子导入修复** — `load_regions` 在缺少 `parent_code` 时按编码推导上级，避免再次产生孤儿节点
- 🟡 **数据结果** — 本地数据修复 466 条，根节点从 500 降为 34，31 个省级节点恢复下级关系
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.50`

## [1.10.49] - 2026-11-29

### 🐛 修复
- 🔴 **列表右侧空白** — 标准表格渲染后自动将主要数据列拉伸到容器宽度，修复部门、字典、地区等页面宽屏下右侧留白
- 🟡 **操作列保持紧凑** — 只拉伸数据列，不拉伸操作列，避免按钮前出现多余空白
- 🟡 **窗口自适应** — 浏览器窗口尺寸变化时重新计算列宽
- 🟡 **运行时验证** — 实测三个页面表格宽度与容器一致，操作列宽度保持不变
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.49`

## [1.10.48] - 2026-11-29

### 🎨 布局优化
- 🟡 **资源字段绑定区域** — `#bindingList` 固定为 360px 高度，超出内容在区域内上下滚动，避免整页无效拉长
- 🟡 **回归保护** — 新增测试校验绑定列表的高度与滚动规则
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.48`

## [1.10.47] - 2026-11-29

### 🐛 修复
- 🔴 **新增下级默认类型** — 按父级类型推导子菜单类型：目录下默认菜单、菜单下默认按钮、按钮下默认按钮
- 🟡 **运行时验证** — 点击「用户管理」新增时，上级正确为「用户管理」且类型默认「按钮」
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.47`

## [1.10.46] - 2026-11-29

### 🐛 修复
- 🔴 **新增下级上级回填** — 运行时确认根因是新增子菜单时错误排除了当前菜单 ID，导致该选项不存在；改为仅编辑时排除自身
- 🟡 **运行时验证** — 浏览器实测上级菜单正确显示为当前菜单，下拉值为当前菜单 ID
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.46`

## [1.10.45] - 2026-11-29

### 🧹 清理
- 🔴 **删除测试人员字段** — 移除无业务作用的 `is_tester`，包括用户表单、列表、详情、API 输出、创建/更新赋值与 Django Admin 配置
- 🟡 **数据库迁移** — 新增 `0023_remove_is_tester`，已应用到本地数据库
- 🟡 **文案清理** — 移除 `user.tester` 中英文项与 i18n 文档示例
- 🟡 **回归保护** — 新增测试校验模型、前端、序列化器和 i18n 中不再残留该字段
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.45`

## [1.10.44] - 2026-11-29

### 🐛 修复
- 🔴 **新增下级上级回填** — 修正上一版把 DOM 节点传给 `form.val()` 导致赋值无效的问题；改为给当前弹窗分配唯一 `lay-filter` 后赋值
- 🟡 **回归保护** — 增加测试校验唯一 filter 与弹窗内表单赋值流程
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.44`

## [1.10.43] - 2026-11-29

### 🐛 修复
- 🔴 **新增下级上级回填** — 表单赋值改为限定在当前弹窗内，避免历史弹窗同 filter 干扰；新增子菜单时显式设置上级下拉值
- 🟡 **类型比较** — 上级菜单排除逻辑改为字符串比较，兼容数字/字符串 ID
- 🟡 **回归保护** — 增加测试校验弹窗内表单赋值与上级下拉显式回填
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.43`

## [1.10.42] - 2026-11-28

### 🐛 修复
- 🔴 **权限菜单名称残留** — 迁移未执行时仍会显示 `abac:view` 等权限码；新增 `repair_permission_menu_names()` 并在 `post_migrate` 与权限注册流程中自动修复
- 🟡 **本地数据库修复** — 已执行 `0022_permission_menu_labels` 迁移，当前数据库中残留权限码名称已清零
- 🟡 **回归保护** — 新增测试校验历史权限码名称可被自动修复
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.42`

## [1.10.41] - 2026-11-28

### 🐛 修复
- 🔴 **全局开关文案** — 清除仍被 Layui 当作开关文字的 `title`，统一恢复为“启用 / 禁用”
- 🔴 **日志分析开关** — 移除自动刷新开关及其定时查询逻辑
- 🔴 **日志关键字检索** — 日志查看器新增关键字输入、上一个/下一个定位和“当前 / 总数”计数，命中内容高亮
- 🟡 **AI 空状态文案** — 改为“请先查询日志，再点击「AI 日志分析」”，避免误导
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.41`

## [1.10.40] - 2026-11-28

### 🐛 修复
- 🔴 **菜单新增下级** — 操作列“新增”按钮正确进入新增下级流程，弹窗标题改为“新增子菜单”
- 🔴 **上级菜单回填** — 新增下级时自动选中当前菜单作为上级菜单，并排除当前菜单作为可选上级
- 🟡 **回归保护** — 新增测试校验新增下级分支与上级菜单回填逻辑
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.40`

## [1.10.39] - 2026-11-28

### 🐛 修复
- 🔴 **部门/地区操作按钮** — “添加下级”改为短文案“新增”，完整文案保留在 `title`，避免按钮文字被裁切
- 🔴 **开关提示渲染** — 不再把 `title` 写在开关 input 上（Layui 会当成开关文字），改用 `data-hint` 并同步到渲染后的开关
- 🔴 **日志自动刷新提示** — 恢复专用悬浮提示“启用后每 5 秒自动刷新一次日志”
- 🟡 **回归保护** — 新增测试校验开关提示方式与部门/地区短文案
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.39`

## [1.10.38] - 2026-11-28

### 🐛 修复
- 🔴 **权限目录名称** — 新增权限码到可读名称的中英文映射，修复 `ai_config:view` 等权限码直接显示为菜单名称的问题
- 🔴 **已有权限菜单迁移** — 新增数据迁移，将历史权限码名称改为“AI 配置-查看”等可读名称
- 🔴 **日志手动查询** — 日志分析页不再进入即自动查询，改为用户点击“查询”后才请求日志接口
- 🔴 **日志双栏高度** — 收敛日志查看器与 AI 日志分析容器高度，避免异常增高
- 🟡 **开关悬浮提示** — 恢复并统一“启用/禁用”开关的 `title` 提示，AI 默认开关恢复完整说明
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.38`

## [1.10.37] - 2026-11-28

### 🎨 操作列宽度
- 🔴 **按内容收紧宽度** — 用户、菜单、服务器、AI 配置、部门、地区等操作列改为按实际按钮数量设置的紧凑宽度
- 🟡 **按钮组居中贴合** — 操作按钮组改为随内容宽度居中显示，消除“编辑”按钮前方多余空白
- 🟡 **回归保护** — 新增各页面操作列宽度与按钮组布局测试
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.37`

## [1.10.36] - 2026-11-28

### 🐛 修复
- 🔴 **日志查询渲染** — 兼容 `content/output/log/result` 多种返回字段与字符串/数组数据，查询成功后日志查看器正常显示内容
- 🔴 **日志分析布局** — 固定为左右双栏结构，左侧日志查看器、右侧 AI 日志分析，断点从 900px 调整到 720px
- 🟡 **回归保护** — 新增测试校验左右布局与日志返回字段兼容逻辑
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.36`

## [1.10.35] - 2026-11-28

### ✅ 审计加固
- 🟡 **行操作完整性审计** — 对照统一收口前版本逐页核对事件与权限码，确认所有按钮功能均已保留
- 🟡 **回归保护** — 新增测试固化各页面操作事件清单，防止后续调整遗漏功能
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.35`

## [1.10.34] - 2026-11-28

### 🧹 文案清理
- 🟡 **字典管理** — 移除“业务页面可通过 /dictionaries/options/<code>/ 读取启用项”提示文案及对应 i18n 键
- 🟡 **回归保护** — 新增测试确保该提示文案不再出现
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.34`

## [1.10.33] - 2026-11-28

### 🐛 修复
- 🔴 **admin 行多余按钮** — 移除 admin 账号操作列中“更多”之后额外显示的禁用删除按钮
- 🟡 **回归保护** — 新增测试确保用户管理操作模板不再输出独立禁用按钮
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.33`

## [1.10.32] - 2026-11-28

### 🐛 修复
- 🔴 **日志详情页面权限** — `log-analysis.html` 未注册页面权限，导致 `common.js` 自动页面权限校验判定为无权限
- 🟡 **权限映射** — 前端与后端页面权限映射统一注册 `server:view_log`
- 🟡 **回归保护** — 新增测试确保日志详情页面权限映射已注册
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.32`

## [1.10.31] - 2026-11-28

### 🐛 修复
- 🔴 **复制角色描述** — 修复描述显示“复制自 {0} 示例销售”的问题，改为正确替换占位符并显示“复制自角色「示例销售」”
- 🟡 **回归保护** — 新增测试确保描述文案使用参数化翻译而不是字符串拼接
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.31`

## [1.10.30] - 2026-11-28

### 🐛 修复
- 🔴 **操作列省略号** — 行操作列宽度从 220px 调整为 240px，并减少单元格左右内边距，避免“更多”后出现文本溢出省略号
- 🟡 **回归保护** — 新增测试校验相关页面操作列宽度和单元格防溢出规则
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.30`

## [1.10.29] - 2026-11-28

### 🎨 分页组件
- 🔴 **样式对齐官方 table 示例** — 页码、输入框、确定按钮、条数下拉框统一采用 Layui 官方 26px 视觉高度
- 🔴 **恢复指定内容顺序** — 分页恢复为 `共 N 条 | < | 页码 | > | 到第 N 页 | 确定 | 条数`
- 🟡 **原因修复** — 去掉此前自定的 30px/22px 尺寸，改为只覆盖被全局控件规范影响的输入框与下拉框
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.29`

## [1.10.28] - 2026-11-28

### 🎨 行操作统一
- 🔴 **全站行操作按钮** — 取消所有列表操作列图标，只显示简短文案，完整语义保留在 `title`
- 🟡 **短文案** — 菜单“新增子菜单”继续使用“新增”，全站长文案操作统一使用 `shortLabel`/`title` 约定
- 🟡 **覆盖页面** — 字典、岗位、会员等级、权限目录等操作列迁移到统一 `LayuiUI.rowActions()`
- 🟡 **回归保护** — 新增测试校验所有列表操作模板不含图标，避免同类溢出再次出现
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.28`

## [1.10.27] - 2026-11-28

### 🎨 分页组件对齐官方
- 🔴 **分页布局** — 全站分页统一采用官方布局 `count / prev / page / next / limit / refresh / skip`
- 🔴 **翻页按钮** — 使用官方文字“上一页 / 下一页”，并补齐多语言文案
- 🔴 **控件尺寸** — 页码输入框、确定按钮、条数下拉框恢复 Layui 2.13.9 官方尺寸
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.27`

## [1.10.26] - 2026-11-28

### 🐛 修复
- 🔴 **图标选择弹窗** — 弹窗改为固定高度，图标网格内部滚动，底部图标不再超出边框
- 🟡 **弹窗通用规则** — `LayuiUI.dialog()` 配置 `maxHeight` 后始终启用内容内部滚动，避免异步渲染内容撑出弹窗
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.26`

## [1.10.25] - 2026-11-28

### 🎨 交互防溢出
- 🔴 **菜单操作列** — “新增子菜单”改为短文案“新增”+图标，完整文案通过 `title` 展示，避免固定列宽下被裁切
- 🟡 **行操作组件** — `LayuiUI.rowActions()` 支持 `shortLabel`/`title`，并统一增加不换行与最大宽度约束
- 🟡 **回归保护** — 新增测试校验菜单操作列使用短文案且组件支持完整标题
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.25`

## [1.10.24] - 2026-11-28

### 🐛 修复
- 🔴 **操作列完整性** — 统一使用 `LayuiUI.hasPerm()`，超级管理员自动拥有全部按钮权限，操作列可完整显示两个常用按钮 + 更多菜单
- 🔴 **状态开关** — 清除 Layui 官方文字容器的默认 21px 左边距，避免“禁用”溢出边框
- 🔴 **分页组件** — 输入框与下拉框恢复官方尺寸，排除全局表单控件规范覆盖
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.24`

## [1.10.23] - 2026-11-28

### 🐛 修复
- 🔴 **操作列 HTML** — 将 `{{= }}` 改为 `{{- }}` 原始输出语法，操作按钮与更多菜单不再显示为转义后的 HTML 文本
- 🔴 **表格转义策略** — 恢复公共表格默认 `escape:true`，避免普通字段内容被当作原始 HTML 渲染
- 🔴 **状态开关** — 用户列表状态开关改用简短的“启用/禁用”，避免“已启用/已禁用”被裁切
- 🔴 **分页布局** — 移除 `.layui-table-page` 的 flex 覆盖与自定义尺寸规则，完全恢复 Layui 官方分页实现
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.23`

## [1.10.22] - 2026-11-28

### 🐛 修复
- 🔴 **登录页输入框** — 用户名字段与密码字段显式标记 `data-control-exempt`，避免全局控件规范覆盖 Layui 官方 `input-wrap` 前缀内边距
- 🟡 **回归保护** — 新增测试校验登录页两个输入框使用豁免标记
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.22`

## [1.10.21] - 2026-11-27

### 🐛 修复
- 🔴 **操作列 HTML** — 公共表格默认不再转义模板输出，`LayuiUI.rowActions()` 正常渲染为按钮与更多菜单
- 🔴 **分页布局** — 移除自定义 laypage flex 覆盖，恢复 Layui 官方分页布局，左右切换按钮不再越界
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.21`

## [1.10.20] - 2026-11-27

### 🎨 列表高度统一
- 🔴 **统一高度标准** — 全站列表页改用 `LayuiUI.listHeight()`，基准为 `full-190`，消除会员等级过低、权限总览偏高等不一致问题
- 🟡 **双栏数据页** — `.data-layout` 改为按视口高度计算，部门/地区页面底部留白与页面内边距一致
- 🟡 **回归保护** — 新增静态测试，禁止列表页继续硬编码 `height: 'full-*'`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.20`

## [1.10.19] - 2026-11-27

### ⚡ 性能修复
- 🔴 **地区树接口** — 先将查询范围限制在省/市/区县三层，再做可见性过滤，避免对 6 万+ 地区执行全表过滤与超大 `pk__in` 查询
- 🟡 **左侧地区树** — 接口正常返回，地区管理左侧树恢复显示
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.19`

## [1.10.18] - 2026-11-27

### 🐛 修复
- 🟡 **WebSSH 可达性** — 打开终端前检测服务是否可达，不可达时显示明确配置提示，避免跳转到浏览器错误页
- 🟡 **AI 默认开关** — “设为默认”开关只保留“是/否”文案，并避免文字竖排
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.18`

## [1.10.17] - 2026-11-27

### 🎨 交互与布局
- 🔴 **查看日志入口** — 服务器管理“查看日志”直接打开日志详情双栏页面，不再经过弹窗
- 🟡 **分页组件** — 排除全局控件规范对 laypage 的影响，恢复官方尺寸
- 🟡 **开关组件** — 恢复 Layui 官方开关尺寸与文字布局，避免“启用/禁用”换行
- 🟡 **配额与激活布局** — 左右卡片改为固定高度，内容超出时内部滚动，不再无限拉伸
- 🟡 **行操作统一** — 列表操作列统一为最多两个常用按钮 + “更多”菜单，其余操作收起
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.17`

## [1.10.16] - 2026-11-27

### 🐛 修复
- 🔴 **WebSSH 重定向死循环** — `/webssh/` 明确作为代理入口，不再作为目标地址；配置为该值时自动回退到 settings 中的真实地址
- 🟡 **配置默认值** — 系统配置 `webssh_url` 默认值改为 `http://localhost:8897/`，新安装不再触发自重定向
- 🟡 **错误提示** — 当代理入口同时是唯一目标地址时返回明确配置提示，避免浏览器显示 `ERR_TOO_MANY_REDIRECTS`
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.16`

## [1.10.15] - 2026-11-27

### 🎨 布局优化
- 🟡 **前置角色** — 列表与新增表单左右等高，列表数据过多时独立纵向滚动
- 🟡 **配额与激活** — 改为左右结构，角色配额与当前会话激活角色等高展示
- 🔴 **日志分析独立页** — 新增日志分析双栏页面，左侧日志、右侧 AI 分析，支持返回上一页面；服务器弹窗不再内嵌分析结果
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.15`

## [1.10.14] - 2026-11-27

### 🐛 修复
- 🟡 **部门管理布局** — 数据管理左右面板最小高度提升至 520px，表格最小高度提升至 360px，分页条完整显示
- 🟡 **操作列显示** — 部门列表操作列加宽到 230px，新增子级、编辑、删除按钮完整展示且不换行
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.14`

## [1.10.13] - 2026-11-27

### 🐛 修复
- 🟡 **仪表盘卡片间距** — 去掉统计卡片自身 `margin-bottom`，避免与网格容器的 `gap` 和 `margin-bottom` 叠加导致行距翻倍
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.13`

## [1.10.12] - 2026-11-27

### 🎨 控件标准
- 🔴 **全局控件规范** — 统一按钮、输入框、下拉框、文本域、单选框、多选框、勾选框与开关的尺寸、圆角、字号、焦点态和禁用态
- 🟡 **例外机制** — 保留 `.control-exempt` 与 `data-control-exempt` 标注，特殊控件可显式退出全局规范
- 🟡 **文档与回归** — 前端组件指南补充控件标准表，新增静态测试防止标准 token 丢失
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.12`

## [1.10.11] - 2026-11-27

### ⚡ 服务端分页
- 🔴 **全量服务端分页** — 部门、岗位、会员等级、系统配置、AI 配置改为真正的服务端分页接口，统一返回 `list/total/page/page_size`
- 🔴 **统一请求契约** — 所有分页接口统一使用 `page/page_size`，前端通过 `LayuiUI.serverTable()` 解析，避免数据量大时返工
- 🟡 **部门树兼容** — 部门树使用 `all=1` 获取完整树数据，表格仍走服务端分页
- 🟡 **回归保护** — 新增接口级测试，校验所有列表接口的分页响应结构

## [1.10.10] - 2026-11-27

### 🧩 分页统一
- 🔴 **统一分页组件** — 全站分页参数收敛到 `LayuiUI.standardPage()`，页面不再各自维护 `limit/limits/layout`
- 🔴 **统一分页标准** — 默认 10 条/页，可选 10/20/30/50/100 条/页；所有普通列表页均启用分页
- 🟡 **补齐分页** — 会员等级、AI 配置等列表页启用统一分页；菜单树等结构型页面保留 `page:false` 例外
- 🟡 **回归保护** — 新增静态测试，禁止页面再次硬编码分页选项，并校验默认分页标准

## [1.10.9] - 2026-11-27

### 🐛 修复
- 🟡 **SSE 降级** — SSE 连接失败后只记录一次降级状态并切换到轮询，避免每次刷新都输出警告
- 🔴 **日志查看弹窗** — 弹窗高度限制在视口内，日志区与 AI 分析结果区独立滚动，解决日志溢出边框和 AI 分析看不到的问题
- 🟡 **日志默认行数** — 查看日志默认行数由 100 调整为 200

## [1.10.8] - 2026-11-27

### 🐛 修复
- 🔴 **个人头像上传** — 修复头像上传未携带 Bearer Token 导致写接口返回 401、误报“登录过期”并跳转登录页的问题
- 🟡 **回归保护** — 新增静态断言，确保头像上传请求继续携带 Authorization 头

## [1.10.7] - 2026-11-27

### 🐛 修复
- 🟡 **前置角色布局** — 改为左侧前置角色列表、右侧新增前置关系，并适配窄屏
- 🟡 **岗位操作列** — 加宽操作列，避免编辑/删除按钮被遮挡
- 🟡 **数据范围等高** — 节点树与节点配置卡片等高，节点树支持上下左右滚动
- 🟡 **部门与岗位列表** — 启用分页、设置表格最小高度；部门树在低高度窗口支持纵向滚动
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.7`

## [1.10.6] - 2026-11-27

### 🐛 修复
- 🟡 **权限目录表格高度** — 将表格高度扣减从 `full-360` 调整为 `full-230`，并设置 `320px` 最小高度，避免低高度窗口只显示两行
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.6`

## [1.10.5] - 2026-11-27

### 🐛 修复
- 🟡 **组织节点布局** — 节点树与节点配置恢复左右并排结构，并将该页响应式断点降至 900px，适配后台 iframe 宽度
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.5`

## [1.10.4] - 2026-11-27

### 🐛 修复
- 🟡 **表达式示例对齐** — 去掉历史遗留的 120px 左缩进，表达式示例与策略配置表单字段左对齐
- 🟡 **静态资源缓存** — 页面静态资源版本参数同步到 `1.10.4`，确保新样式立即生效

## [1.10.3] - 2026-11-27

### 🐛 修复
- 🔴 **互斥权限溢出** — 彻底约束权限项 flex 宽度，名称与权限码强制在卡片内省略，不再与相邻项重叠
- 🔴 **静态资源缓存** — 所有内置页面静态资源版本参数升级到当前包版本，避免浏览器继续使用旧 CSS/i18n.js 导致样式未更新或键名直显
- 🟡 **权限摘要换行** — 已选权限码摘要支持长文本换行，避免长列表横向溢出

## [1.10.2] - 2026-11-27

### 🐛 修复
- 🟡 **ABAC 帮助提示** — 恢复策略配置页资源、动作、字段、效果、优先级、表达式字段名称后的 `?` 悬浮提示
- 🟡 **可访问性** — 帮助提示补充键盘聚焦与屏幕阅读器描述，移除重复的底部说明文字

## [1.10.1] - 2026-11-27

### 🐛 修复
- 🟡 **互斥权限显示** — 修复约束管理互斥权限勾选区横向溢出，长权限码自动省略并支持悬浮查看完整信息
- 🟡 **权限码可读性** — 权限项改为“菜单/按钮名称 + 权限码”两行展示，新增搜索与已选权限码摘要，避免用户误判配置内容
- 🟡 **配置校验** — 提交互斥组时前端先校验至少选择两个角色或权限，与后端规则保持一致

## [1.10.0] - 2026-11-27

### 🛡️ 权限治理完整链路
- 🔴 **ABAC 通用化** — 新增统一运行时策略层，行级 ABAC 与字段策略覆盖内置用户/角色/日志/配置列表、部门/岗位/地区/会员等级 CRUD、导入导出与批量操作
- 🔴 **数据范围通用化** — 支持 `settings.LAYUIX_SCOPE_FIELDS` 与系统配置 `rbac_scope_fields` 声明资源字段；角色 `scope_node`/`scope_depth` 现在可驱动内置列表接口
- 🔴 **统一约束视图** — 约束管理整合 SSD/DSD 互斥、权限级互斥、前置角色、角色配额与会话激活；新增全局策略更新与分配预演接口
- 🟡 **资源与字段发现** — 新增 `/admin/api/rbac/abac-resources/` 与 `/admin/api/rbac/scope-bindings/`，管理页可据此选择资源并配置字段绑定
- 🟡 **管理页重构** — 约束管理改为分页工作台，ABAC 与数据范围页统一视觉语言、增加列表与配置分区、可访问性与响应式支持

## [1.9.0] - 2026-11-27

### ⚙️ 兼容基线
- 🔴 **最低 Django 版本提升** — 支持基线调整为 Django 4.2–6.0；`pyproject.toml`、`uv.lock`、`README.md` 与兼容性文档同步更新

### ⚡ 后台性能与查询
- 🟡 **权限注册目录缓存** — 缓存权限码注册状态，菜单保存/删除时自动失效，`/admin/` 首屏查询数由 9000 降至 1120
- 🟡 **部门初始加载去重** — 无筛选条件时复用全量部门数据渲染表格，页面打开只请求一次部门接口
- 🟡 **操作日志模块选项** — 新增 `/admin/api/rbac/logs/modules/`，下拉框按已有日志自动补全模块值，兼容 `departments` 等原始路径模块名

### 🔐 Token 恢复与过期
- 🟡 **无本地 Token 恢复** — 旧版本升级后本地没有 Token 时，后台 API 写请求自动用同源会话换取 Token 并重试
- 🟡 **Token 过期跳登录** — 本地已有 Token 但被拒绝时，先清除 Django Session 再跳转登录页，避免登录页自动跳回后台
- 🟡 **会话恢复接口** — 新增 `POST /admin/api/rbac/token/issue/`，仅同源且仍登录时可用

### 👤 用户头像
- 🟡 **管理端上传** — 用户新增/编辑弹窗增加头像上传入口，支持 JPG/PNG/GIF/WebP，限制 2MB
- 🟡 **专用接口** — 新增 `POST /admin/api/rbac/users/<id>/avatar/`，使用 `user:edit` 权限
- 🟡 **组织选项刷新** — 每次打开用户表单重新拉取部门与岗位，新增岗位可立即选择

### 🎨 交互统一
- 🟡 **部门搜索接口化** — 部门管理“全部数据”的关键词与状态筛选改为调用后端接口，后端同时支持手机号和邮箱检索
- 🟡 **菜单表格搜索** — 菜单管理右侧新增名称、权限码、路由与组件路径搜索，输入即时过滤并支持重置
- 🟡 **弹窗按钮文案** — 表单弹窗统一为“保存 / 取消”，取消按钮由公共层关闭当前弹窗；“确认”仅保留给确认类对话框
- 🟡 **下拉框样式** — 数据管理页原生下拉框与搜索输入框统一为 34px 高度和 110px 宽度
- 🟡 **操作列留白** — 地区、字段、部门、岗位、会员等级列表操作列固定右侧并收窄，消除横向缩放时的右侧空白

### 🧾 文档收敛
- 📝 新增 `docs/DOCS_INDEX.md`，明确当前权威文档与历史评审文档边界
- 🟡 为历史版本评审与旧审查报告添加“历史文档”提示，避免过时“待确认”项被误读为当前缺口
- 🟡 README 详细文档索引链接到统一索引

### 🪟 响应式修复
- 🟡 公共弹窗宽度按视口自动钳制，`900px` 弹窗在 `768px` 视口实际宽度为 `744px`，不再横向溢出

### 🔐 安全加固
- 🔴 **写接口强制 Token** — 后台 API 的 `POST/PUT/PATCH/DELETE` 默认要求显式 `Authorization: Bearer` 或 `X-Token`，登录/注册除外
- 🔴 **前端 Token 链路** — 登录页直接持久化 Token，图片上传与数据导入补齐 Authorization 头
- 🟡 **角色复制提权** — 禁止复制系统角色，菜单按调用者可见范围过滤，父角色继承仅完整权限者保留
- 🟡 **会话写请求** — 无 Token 的会话写请求统一返回 401，不再仅依赖 Origin 校验

### 🧩 交互修复
- 🟡 **实例级表单绑定** — 菜单、角色、配置、服务器弹窗的联动与提交改为当前层实例绑定，不再持有旧 `layero`
- 🟡 **分页改造** — 角色列表与权限目录接口支持 `page/page_size` 服务端分页，前端表格改为服务端分页
- 🟡 **权限来源** — `Menu.permission_source` 独立标记内置/业务权限，删除接口不再依赖 `plugin_key` 推断
- 🟡 **Django 翻译** — 更新 `locale/zh_Hans` 的模板 msgid 并重新编译 `.mo`
- 🟡 **国内访问** — README 与快捷链接文档同时提供 GitHub 与 Gitee 地址

## [1.8.0] - 2026-11-27

### 🎯 版本摘要
- 🔴 **权限体系收口** — 按钮权限迁移到权限目录，角色数据范围并入授权弹窗，角色支持行内状态切换与批量删除
- 🔴 **交互稳定性** — 统一长表单弹窗自适应高度、吸底按钮与滚动提示，修复固定高度导致的显示不全
- 🟡 **代码审查治理** — 修复用户信息竞态、授权保存覆盖、权限码冲突、角色删除事务与状态解析等问题
- 📝 **回归覆盖** — 全量测试 143 项，新增权限目录、角色状态、批量删除与作用域校验用例

### 🔍 交互与代码审查修复
- 🟡 **统一吸底按钮** — 公共弹窗自动识别表单按钮行并吸底，覆盖用户、配置、服务器与示例项目表单
- 🟡 **动态内容弹窗** — 修改密码、图标选择、角色权限查看、服务器日志、订单详情弹窗改为自适应高度
- 🟡 **用户信息竞态** — `ensureCurrentUser` 增加请求缓存，失败时不再把空用户写回全局
- 🟡 **授权保存** — 角色授权弹窗仅提交 `menu_ids` 与数据范围字段，避免覆盖并发修改的基础信息
- 🟡 **状态刷新** — 角色状态切换成功后刷新列表，保持表格缓存与后端一致
- 🟡 **数据范围校验** — 后端拒绝不存在或已停用的 `scope_node`
- 🟡 **角色批量删除** — 请求 ID 去重、校验与删除统一到事务，返回请求数与级联对象数
- 🟡 **权限码冲突** — 权限目录创建业务按钮时拒绝命中内置权限码，并支持 `replace` 参数
- 🟡 **布尔值解析** — 状态接口统一解析 `true/false/1/0/on/off`，拒绝模糊值

### 🐛 长表单弹窗
- 🟡 **角色表单** — 角色新增/编辑弹窗确认与重置按钮改为吸底显示，权限树内容可滚动，长表单不再被裁切
- 🟡 **自适应高度** — 菜单表单弹窗从固定 `580px` 改为按内容自适应并受 `80vh` 限制，避免长表单被裁切
- 🟡 **重新居中** — 公共弹窗在限高后按实际高度重新居中，避免内容变矮后顶部溢出
- 🟡 **吸底按钮** — 表单确认/重置按钮固定在内容区底部，滚动时长表单仍可直接提交
- 🟡 **滚动提示** — 长表单内容区使用可见的细滚动条，明确提示还有更多内容

### 🔐 权限体系收口
- 🔴 **按钮权限迁移** — 按钮权限从菜单表单穿梭迁移到权限目录页，支持按上级菜单和动作创建、删除业务按钮权限
- 🔴 **角色数据范围** — 数据范围选择并入角色授权弹窗，角色表单不再保留文本型高级面板
- 🔴 **角色批量操作** — 角色列表新增行内状态开关、复选框与批量删除，系统内置角色受保护
- 🟡 **侧栏结构** — 权限管理分组按参考项目调整为“用户 / 角色 / 菜单 / 部门 / 岗位”，高级权限菜单顺延
- 🟡 **路径映射** — 补齐部门、岗位、地区、会员等级页面的 SPA 与服务端路由映射
- 🟡 **回归覆盖** — 新增按钮权限创建/删除、角色状态切换与批量删除测试

### 🐛 表格复选框列
- 🟡 **省略号修复** — 复选框列默认左右 15px 内边距导致 44px 列宽溢出并渲染 `…`，改为公共样式收敛内边距并关闭文本省略
- 🟡 **缓存刷新** — 同步刷新页面静态资源版本参数，确保新样式立即生效

### 👥 用户岗位表单
- 🟡 **空状态提示** — 岗位表为空时，新增/编辑用户弹窗的“兼任岗位”改为虚线框提示，明确引导先在岗位管理创建岗位

### 🛠️ 静态页面与弹窗
- 🔴 **长表单滚动** — 统一弹窗按内容高度自动启用纵向滚动，新增用户等长表单不再被视口裁切
- 🟡 **favicon 404** — 独立功能页补齐 favicon 引用，权限总览、部门、岗位、地区、会员等级页面控制台不再报 404
- 🟡 **配置页 favicon** — 补齐配置页遗漏的 favicon 链接，消除控制台 404
- 🟡 **下拉裁切** — 弹窗内容区允许下拉菜单溢出，系统配置类型等长列表完整显示
- 🟡 **权限时序** — 表格初始化前等待当前用户信息就绪，避免“新增配置”等按钮按空权限渲染
- 🟡 **表单事件绑定** — 修复 `bindFormOnce` 取不到全局 `form` 导致菜单类型等单选联动失效的问题
- 🟡 **按钮权限清单** — 菜单表单的按钮权限改为双列清单，动作可见可选，不再渲染成两个单行下拉框
- 🟡 **类型判断** — 菜单类型为“按钮”时隐藏按钮权限区块，目录与菜单类型显示

### 🔐 权限与菜单交互对标
- 🔴 **入口修复** — 权限总览菜单路径补入 SPA 与服务端映射，解决打开 404
- 🟡 **菜单树交互** — 对标参考项目新增菜单名/权限码搜索、全部展开、全部折叠
- 📝 **对标报告** — 新增 `docs/PERMISSION_MENU_INTERACTION_REVIEW.md`，明确参考项目交互事实、当前差距与后续路线

### 🐛 角色列表操作列
- 🟡 **更多下拉** — 角色列表把权限、复制角色权限、删除等次级操作收敛到“更多”菜单，避免固定列按钮溢出
- 🟡 **固定列事件修正** — 更多按钮使用事件委托绑定可见节点，避免 Layui 固定列复制导致菜单无法打开

### 🧹 工程规范
- 📝 所有项目 Python 文件统一添加作者、日期、文件名文件头
- 📝 核心 Python 模块与维护脚本中的英文注释改为中文，保留必要的英文技术术语和配置示例
- 📝 剩余 238 处英文 docstring 改为中文，包括迁移脚本、一次性升级脚本和各 API 说明

## [1.7.0] - 2026-11-26

### 🏘️ 村社区、Excel 与任职历史
- 🔴 **村/社区数据** — 新增 613792 条村/社区压缩种子，地区总量 657848 条，支持第 5 级筛选与加载
- 🔴 **Excel 导入导出** — 恢复 XLSX 导出与导入，CSV 继续保留；新增格式选择弹窗
- 🔴 **岗位任职历史** — 新增 `PositionAssignment`，记录生效/结束日期、主岗变更、操作人和变更原因
- 🔴 **任职查询/结束** — 用户行新增“任职记录”，支持查看历史和结束当前任职；结束主岗自动选择下一有效岗位
- 🟡 **大数据导入优化** — 地区种子按层级分批写入，657848 行导入内存从约 2GB 降到约 600MB
- 🟡 **启动告警修复** — 菜单、插件、默认配置改到 `post_migrate`，`runserver` 不再出现 ready 阶段查库警告
- 🟡 **打包配置** — wheel 包含 `data/*.json` 与 `data/*.gz`；sdist 同时包含 `scripts` 维护脚本；新增 scripts 使用说明
- 📝 **测试覆盖更新** — 回归测试 139 项（138 通过、1 跳过），新增村社区种子与 Excel 导入导出用例
- ✅ **版本升级至 1.7.0** — 同步包版本、锁文件、示例配置、界面版本与静态缓存参数

## [1.6.0] - 2026-11-26

### 🗺️ 街道数据、多岗位与权限目录
- 🔴 **街道/乡镇数据** — 新增 40842 条街道级补充种子，地区总量 44056 条；地区页改为服务端分页与独立树接口
- 🔴 **用户多岗位** — `UserProfile` 增加兼任岗位 M2M，支持主岗 + 多岗位创建、更新、列表展示与表单回显
- 🔴 **权限目录页面** — 新增权限总览页，展示 322 项页面/按钮权限、授权角色数和启停状态，核心权限保护
- 🔴 **目录唯一键** — `Menu.catalog_key` 为内置权限目录提供跨数据库唯一约束，保留业务节点同码兼容
- 🟡 **街道更新脚本** — 新增 `scripts/update_streets_from_npm.py`，独立刷新街道种子，不覆盖官方省市县数据
- 🟡 **大列表性能** — 地区列表分页响应约 0.14 秒，树接口约 0.09 秒，街道数据不再全量下发
- 🟡 **工具栏审计** — 所有表格型管理页已具备参考式表格工具栏；权限页补齐统计卡与筛选栏
- 📝 **测试覆盖更新** — 回归测试 137 项（136 通过、1 跳过），新增街道种子、地区分页树、多岗位、权限目录与唯一键用例
- ✅ **版本升级至 1.6.0** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.5.0] - 2026-11-26

### 🗺️ 地区数据与批量能力
- 🔴 **官方省市县数据** — 内置 3214 条省、地、县数据，来源为民政部国家地名信息库公开接口
- 🔴 **官方数据更新脚本** — 新增 `scripts/update_regions_from_mca.py`，支持抓取、校验、写入种子并可 `--apply`
- 🔴 **地区种子加载命令** — 新增 `load_regions`，支持 dry-run、truncate 和批量导入
- 🔴 **用户组织归属** — 用户档案增加部门、岗位外键，用户列表/表单/接口同步
- 🟡 **通用导入导出** — 部门、岗位、地区、会员等级支持 CSV 导入导出
- 🟡 **批量操作** — 四个数据模块支持批量启用、批量停用、批量删除
- 🟡 **页面工具栏** — 数据管理页面统一表格工具栏、勾选列和导入弹窗
- 📝 **测试覆盖更新** — 回归测试 134 项（133 通过、1 跳过），新增用户组织、导入导出、批量操作与地区种子用例
- ✅ **版本升级至 1.5.0** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.9] - 2026-11-26

### 🗂️ 数据管理模块扩展
- 🔴 **部门管理** — 新增部门模型、层级树、负责人/联系方式、下级保护与环路校验
- 🔴 **岗位管理** — 新增岗位模型、编码唯一校验、启用状态与标准 CRUD
- 🔴 **地区管理** — 新增省/市/县区/街道层级、行政编码、区号、邮编、拼音与环路校验
- 🔴 **会员等级** — 新增等级模型、积分门槛、折扣比例、图标与状态管理
- 🟡 **数据管理公共层** — 新增 `data-admin.css` 与 `data-admin.js`，统一树/表格布局、状态徽章、删除确认和权限判断
- 🟡 **页面权限闭环** — 四个新页面加入前后端页面权限映射，新增 `dept:*`、`position:*`、`region:*`、`member_level:*` 权限码
- 🟡 **菜单迁移** — `init_menu` 幂等补齐部门、岗位、地区、会员等级菜单并授权管理员
- 📝 **测试覆盖更新** — 回归测试 131 项（130 通过、1 跳过），新增部门层级/环路、岗位、地区、会员折扣与页面权限映射用例
- ✅ **版本升级至 1.4.9** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.8] - 2026-11-26

### 🧩 统一弹窗与数据字典
- 🟡 **统一弹窗外壳** — `LayuiUI.dialog()` 默认启用 `layui-layer-admin`，统一标题、圆角、按钮区、表单间距与 `maxHeight` 滚动
- 🟡 **数据字典** — 新增 `Dictionary` / `DictionaryItem` 模型、CRUD API、启用项读取接口、内置常用字典与系统字典删除保护
- 🟡 **数据管理页面** — 新增字典管理页，左侧字典、右侧字典项，支持搜索、分页、状态、默认项与统一弹窗编辑
- 🟡 **权限注册同步** — 注册 `dict:view/add/edit/delete`、字典页面路径、数据管理菜单与角色菜单映射
- 🟡 **国际化** — 字典文案与占位符/Title 属性翻译支持
- 📝 **对比结论** — 明确参考项目统一感来自公共弹窗/表单/表格抽象，而非 Layui 版本或单纯配色
- 📝 **测试覆盖更新** — 回归测试 128 项（127 通过、1 跳过），新增数据字典 CRUD、启用项、系统保护与页面权限映射用例
- ✅ **版本升级至 1.4.8** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.7] - 2026-11-26

### 🚀 前端能力与权限序列化增强
- 🟡 **Angular standalone** — 新增 `standalone.ts`、函数式路由守卫、失败重试与核心 SDK TypeScript 声明
- 🔴 **字段白名单序列化** — 核心与示例业务 API 自动按 `API_FIELD_REGISTRY` 过滤；显式字段只能收窄，ABAC 字段策略可进一步隐藏
- 🔴 **按钮权限全量预注册** — 内置页面与按钮动作码全量落库到“权限目录 / 按钮权限目录”，未注册权限继续默认拒绝
- 🟡 **角色授权树精确回显** — 渲染完成后按精确 `menu_ids` 回显；父节点半选不再级联污染保存结果
- 🟡 **虚拟表格列配置** — 支持列顺序、可见列、列宽持久化；本地值白名单校验，禁止隐藏全部列
- 🟡 **参考式用户管理** — 查询/新增/批量删除同区布局，表格增加勾选列、头像、行内状态开关与彩色操作按钮
- 🟡 **用户批量删除** — 新增批量删除接口；当前用户、超级管理员与内置管理员自动跳过
- 🟡 **通用后台壳层** — 浅色主题采用白色顶栏与深色导航侧栏，选中项使用蓝色高亮
- 🔒 **权限目录权威化** — 目录节点使用保留 `plugin_key`；业务生成节点停用时权限立即拒绝，插件不能占用或卸载系统目录
- 🐛 **审查修复** — 修复角色树未定义变量、虚拟表格 `setData()` 竞态死锁、ABAC 字段表达式缺行上下文、列表双重序列化与 N+1 策略查询
- 🐛 **XSS 加固** — `escapeHtml()` 转义属性引号；标准表格默认转义；菜单图标展示/预览全部转义
- 🐛 **审查修复** — 角色创建/更新事务化并捕获编码冲突；权限树回显超时阻断保存；虚拟表格空页停止续载；未知资源字段序列化默认拒绝；状态开关按目标态更新
- 📝 **测试覆盖更新** — 回归测试 126 项（125 通过、1 跳过），新增字段白名单、权限目录、Angular standalone、列配置、批量删除、角色事务与参考式列表交互用例
- 📝 **生命周期记录** — 新增 1.4.7 评审报告，覆盖需求、审查、验证与回滚方案
- ✅ **版本升级至 1.4.7** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.6] - 2026-11-26

### 🔐 权限注册闭环与前端能力升级
- 🔴 **先注册后使用** — 新增统一权限目录、页面路径映射与数据库注册校验；未注册权限、未登记页面、未提供字段白名单默认拒绝
- 🔴 **权限码注册落库** — `init_menu` 自动注册内置页面权限；角色授权只接受已注册、启用、可见且插件未停用的菜单
- 🔴 **按方法最小权限** — 约束、组织节点、ABAC 接口改为 `view/add/edit/delete` 显式映射，HEAD 归一化为 GET
- 🟡 **虚拟表格混合分页** — 支持 `pageMode:'server'` 滚动续载、加载/错误重试、HTTP 401 统一处理与并发响应丢弃
- 🟡 **列宽持久化** — `tableKey` 开启拖拽列宽，本地存储读取使用白名单校验
- 🟡 **菜单按钮权限自动生成** — 新增幂等生成器与穿梭式菜单表单，支持全展开/折叠式选择、替换模式、插件按钮保护和已有角色授权保留
- 🟡 **SvelteKit SSR 预取** — SDK 支持 `fetch` 注入与 bootstrap 快照，新增 `prefetchServerPermissions()` 转发 Cookie/Bearer/X-Token
- 🟡 **权限状态失效** — SDK `configure()/setToken()/invalidate()` 清空快照，避免退出登录后继续使用旧权限
- 🟡 **权限目录最小暴露** — 普通用户仅获取自身可见页面权限；菜单管理用户才获取按钮动作与完整目录
- 📝 **测试覆盖更新** — 回归测试 113 项（112 通过、1 跳过），新增权限注册、按钮生成、混合分页与 SSR 预取用例
- 📝 **决策确认** — 不发布独立 npm 包
- 📝 **生命周期记录** — 新增 1.4.6 评审报告，覆盖需求、风险、审查、验证与回滚方案
- ✅ **版本升级至 1.4.6** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.5] - 2026-11-26

### 🔐 核心与参考交互升级
- 🔴 **认证通道优先级修复** — API 显式 Token 优先于 Session，避免同一请求携带两种身份时主体混淆
- 🔴 **Token 撤销安全修复** — 撤销前验签并绑定当前用户，旧 Token 撤销状态落库，防止伪造 jti 吊销他人 Token
- 🔴 **SSE Token 泄漏修复** — 新增短时 `stream_ticket`，前端不再把 JWT 拼入 URL
- 🔴 **插件状态一致性** — 停用插件的菜单和权限码从所有可见性查询中排除
- 🟡 **第三方适配修复** — DRF 未声明权限默认拒绝；Ninja 使用传入 Bearer 验签；AI 配置按新增/编辑分流权限
- 🟡 **参考风格落地** — 默认浅色主题、蓝色渐变顶栏、统一圆角与消息提示样式，修复主题闪烁
- 🟡 **参考式角色授权** — 新增独立角色授权弹窗，支持权限树、搜索、全展开/折叠、选中计数和幂等保存
- 🟡 **前端稳定性** — HTTP 401 统一跳登录、虚拟表格携带 Token 并支持字符串模板、弹窗取消显式关闭
- 🟡 **SDK 一致性** — 各框架适配层补齐数据范围/ABAC 查询；Angular 配置变化后重新加载；空权限码默认拒绝
- 📝 **测试覆盖更新** — 回归测试 106 项（105 通过、1 跳过），新增认证优先级、Token 撤销越权、SSE ticket、插件菜单可见性和参考式授权弹窗用例
- 📝 **生命周期记录** — 新增 1.4.5 评审报告，覆盖 1.2.2 基线、需求、风险、验证与回滚方案
- ✅ **版本升级至 1.4.5** — 同步包版本、锁文件、示例配置、界面版本、静态缓存参数与文档

## [1.4.4] - 2026-11-25

### 🔐 核心基础能力升级
- 🔴 **统一弹窗入口** — 所有历史 `layer.open()` 迁移到 `LayuiUI.dialog()`，保留原按钮语义并修正取消按钮关闭行为
- 🔴 **来源防护强制化** — 会话写请求必须携带 `Origin/Referer`；Bearer、X-Token、POST body Token 与公开认证端点按白名单兼容
- 🔴 **标准 JWT** — Token 升级为 HS256 `header.payload.signature` 标准格式，签入 `sub/iat/exp/jti/iss` 并兼容跨语言客户端
- 🔴 **Token 状态化** — 新增 `sys_auth_token` 表与 Django cache 状态层，支持单 Token 撤销、用户级批量撤销与过期清理
- 🟡 **组织节点操作补齐** — 页面提供新增根节点、新增子节点、删除入口；删除保护角色引用并提升子节点，禁用节点可重新启用
- 🟡 **前端细节收尾** — 移除页面内联宽高改用工具类，问号提示增加 `aria-describedby`，查询按钮统一 md 高度
- 🐛 **样式链接修复** — 修复缓存参数写坏导致 `admin.css` 未加载的问题，菜单管理页面布局恢复正常
- 📝 **i18n 覆盖增强** — 覆盖 JS 与示例商城页面，断言 zh/en 键集合完全一致
- 📝 **测试覆盖更新** — 回归测试 100 项（99 通过、1 跳过），新增 JWT 状态化、来源防护、X-Token、组织节点操作与无障碍回归
- ✅ **版本升级至 1.4.4** — 同步包版本、锁文件、示例配置、界面版本与文档

## [1.4.3] - 2026-11-25

### 🔒 核心基础能力复核修复
- 🔴 **ops API 授权补齐** — 服务器、SSH、AI 配置与日志分析接口统一接入 RBAC 权限码，普通登录用户不再可远程执行命令
- 🔴 **Bearer Token 认证统一** — ops 模块改用 `resolve_api_user()`，Token 客户端与 Session 客户端使用同一认证链
- 🟡 **Token 验签修复** — `extra_data` 不再覆盖保留字段，验签基于完整 payload 并使用 `hmac.compare_digest`
- 🟡 **DSD 会话隔离** — 移除用户级全局激活角色缓存，激活角色只保留在当前会话
- 🟡 **插件状态一致性加固** — 插件元数据读取失败时 fail-closed，持久化成功后才更新内存与触发 hook，卸载异常独立处理
- 🟡 **菜单权限码落地** — `server:view` / `ai_config:view` / `abac:view` / `scope:view` / `constraint:view` 在对应 API 生效
- 🟡 **插件菜单升级** — 插件自有菜单在 `skip_existing=True` 时仍可同步 path / permission
- 🔐 **AI Key 脱敏** — 日志与调试信息不再输出 API Key 片段
- ✅ **版本升级至 1.4.3** — 同步包版本、锁文件、示例配置、界面版本与文档
- 📝 **测试覆盖更新** — 回归测试 90 项（89 通过、1 跳过），新增 Token DSD、菜单环、上传安全、ABAC 上下文与插件归属边界用例
- 🔒 **Token DSD 一致性** — 激活角色签入 Token，切换 DSD 角色时刷新 Token，普通 API 不再接受 query token
- 🔒 **菜单层级防护** — 创建/更新菜单时校验父子关系，菜单树构建跳过环，插件注销清理限制遍历深度
- 🔒 **上传安全** — 图片按真实字节校验并移除 SVG 支持，文件名加入随机 token
- 🔒 **插件归属保护** — 插件不得接管其他插件或手工创建的同名菜单；注册写入增加事务与并发重试
- 🐛 **ABAC 行级上下文** — 行级过滤使用过滤后的资源上下文，避免表达式访问敏感字段
- 🎨 **UI 与交互收尾** — 查询按钮统一右对齐，示例商城接入 i18n 与提交防重复，后台 AJAX 列表增加加载/错误重试状态，修复未定义 CSS 变量与窄屏溢出

## [1.4.2] - 2026-11-24

### 🧩 后续增强项补齐
- ✅ **ABAC 表达式权限** — 新增 `AbacPolicy`、安全表达式引擎、行级/字段级过滤与策略 CRUD/调试 API
- ✅ **组织节点管理** — 新增 `ScopeNode` 模型、树形 CRUD API、数据库层级展开与独立管理页面
- ✅ **前端权限 SDK** — 新增框架无关客户端、Vue 3 插件/指令/守卫与 React Provider/Hook/Can 组件
- ✅ **统一前端权限端点** — 新增 `/admin/api/rbac/frontend/permissions/`，一次返回菜单、权限码、角色、插件、Scope 与 ABAC 元数据
- ✅ **版本升级至 1.4.2** — 同步包版本、锁文件、文档与界面显示版本
- ✅ **Layui 2.13.9 兼容适配** — 内置资源升级至官方 2.13.9，显式适配 `form.filterDisabled` 并保留历史表单取值行为
- 📝 **ABAC 使用示例补齐** — 新增 `docs/ABAC_GUIDE.md`，覆盖表达式语法、策略创建、行级/字段级过滤与调试示例
- 📝 **新增功能快速上手** — 新增 `docs/NEW_FEATURES_QUICKSTART.md`，为继承、SSD、Scope、组织节点、ABAC 与 SDK 提供最小可运行示例
- ✅ **一键权限示例初始化** — 新增 `init_permission_demo`，幂等创建继承、SSD、Scope、组织节点、ABAC 与示例用户/订单
- ✅ **可复制权限 demo app** — 新增 `example/permission_demo/`，包含业务模型、API、菜单、Layui 页面与独立复制说明
- 🐛 **ABAC 示例链路修复** — 行级过滤传入对象上下文，字段白名单尊重超级管理员豁免
- 🐛 **新增页面国际化补齐** — 约束管理、ABAC、组织节点、角色增强字段与 SSD 提示支持中英文切换
- 🐛 **最终审计修复** — 增加管理 API 跨站来源防护、修复 ABAC 行级策略误判字段/运行时错误放行、保留显式英文语言、修复 Vue 指令加载时序、示例命令补齐管理员与失败退出
- 📝 **i18n 字典完整化** — zh/en 字典键一一对应并去重，前台示例页与语言按钮完成中英文翻译
- 📝 **文档状态刷新** — 统一版本号 1.4.2、测试数量 76 项（75 通过、1 跳过）、TestHub/RBAC4 已交付状态，修正文档内相对链接
- 🔒 **核心接口授权补齐** — 管理列表/详情/统计/系统信息/插件接口按菜单权限校验，用户与配置写操作使用专用权限码并保护内置配置
- 🔒 **注册安全修复** — 匿名注册默认关闭并保留 admin/root/superuser 用户名，移除按用户名的 full access 判定
- 🐛 **插件生命周期一致性修复** — 区分用户停用与校验失败，持久化成功后才触发 hook，卸载时清理插件菜单
- ✅ **Svelte / Angular SDK** — 新增 Svelte store/action/Can 组件与 Angular service/directive
- ⚡ **虚拟滚动表格** — 新增 `LayuiUI.virtualTable()`，大数据列表只渲染可视区域
- 🎨 **前端组件规范** — 新增按钮/查询区/表单 token、通用 `LayuiUI.table/dialog` 与统一前端规范文档
- 📊 **示例订单分页** — `permission_demo` 订单 API 与页面接入标准服务端分页
- 🐛 **Switch 文案翻译修复** — `renderI18n()` 增加 `lay-text` 属性，修复组织节点、菜单、角色等页面开关显示原始占位符
- 🐛 **组织节点树修复** — 递归转换所有层级节点，修复第三级及以下显示“未命名”
- 🎨 **ABAC 策略列表优化** — 策略改为结构化卡片，字段说明改为问号悬浮提示，保存/重置按钮右下方对齐
- 🐛 **表单提示与按钮布局修复** — 移除按钮上方多余分割线，问号提示去除浏览器原生 title 导致的重复气泡
- 🐛 **组织节点表单修复** — 上级节点下拉框正确回显当前节点父级，保存/重置按钮右对齐
- 🐛 **个人中心语言同步修复** — 保存语言时始终应用并广播，父页面接收 iframe 语言变更，避免显示仍为 English
- 🐛 **代码审查修复** — ABAC 布尔短路与敏感字段过滤、前端策略元数据收敛、API 前缀可配置、示例命令密码保护、SDK 响应式修复与 i18n 覆盖测试

## [1.4.1] - 2026-11-24

### 🔐 权限系统契约与数据范围补齐
- ✅ **RBAC1 兼容层** — 新增 `Role.parent` 单父兼容字段、`parent_id/children_ids` 与角色有效权限来源端点
- ✅ **RBAC2 SoD 兼容层** — 新增 `SoDConstraint` 代理模型、`check_sod_conflict()` 与 `/sod-constraints/` CRUD/预校验端点
- ✅ **数据权限 Scope 层** — 新增 `Role.scope_node/scope_depth`、`ScopedManager/ScopedModelMixin` 与可选层级配置
- ✅ **UI 配套** — 角色树形缩进、权限来源查看、角色选择实时 SSD 提示、SoD 模板入口与数据作用域高级面板
- ✅ **版本升级至 1.4.1** — 同步包版本、锁文件、文档与界面显示版本

- 🐛 **i18n 占位符渲染修复** — 支持嵌套 `t()` 参数、字符串拼接、`||` 默认值与 `lay-reqtext` 等属性，消除“请输入t('profile.oldPassword')”
- 🐛 **弹窗关闭链路修复** — 统一 X/底部取消/内联取消按钮的关闭行为，修复系统配置等弹窗取消无效
- 🐛 **演示应用可见性修复** — 补充 store 静态目录、修正菜单修复命令路径，并支持 `init_demo_data` 初始化示例数据
- 🐛 **弹窗表单事件修复** — layui `form` 没有 `off()`，改用一次性绑定助手，修复系统配置/服务器/角色/菜单弹窗报错
- 🐛 **演示菜单国际化修复** — 补齐演示应用菜单的中英文名称，语言切换时菜单与后台保持一致
- 🐛 **系统配置默认值统一** — `apps.py` 与 `init_menu` 共用 17 项默认配置，补齐文档并统一 WebSSH、RBAC 策略与 Layui 默认值
- 🐛 **Admin 配置污染修复** — `each_context()` 不再把数据库配置写回 `settings.LAYUI_CONFIG`，避免跨请求状态泄漏
- 🐛 **冒烟脚本凭据修正** — `example/test_api.py` 支持环境变量指定管理员账号密码，不再硬编码 `admin/admin`
- 🐛 **系统版本号同步** — `init_menu` 自动把旧库中的 `system_version` 同步到包版本，避免页面仍显示 1.0.0
- ✅ **侧边菜单滚动优化** — 菜单过多时支持纵向滚动，核心静态资源增加版本参数避免缓存
- ✅ **菜单展开图标重设计** — 参考简洁 chevron 样式：图标固定在标题右侧，展开向上/收起向下，补充悬停、焦点、键盘与主题适配

## [1.4.0] - 2026-11-23

### ✅ 名称统一与 RBAC4 扩展 (2026-11-23)

- ✅ **统一分发名为 `django-layuix`** — 文档、仓库/ Issue 链接、默认快捷链接、代码注释、Locale 头部全部更正
- ✅ **应用标签更正** — `django_layui_rbac/ops` → `django_layuix_rbac/ops`，提供 `rename_app_labels` 命令升级旧库
- ✅ **Token 认证接入 API** — `api_login_required` 支持 Bearer Token，满足纯跨域前端调用
- ✅ **RBAC4 扩展** — 前置/DSD 策略可配、权限级互斥、插件注册契约与 ops 标准插件
- ✅ **Tag 自动发布** — 推送 `v*` Tag 后自动测试、构建并发布到 PyPI，详见 `docs/RELEASE_GUIDE.md`
- ✅ **第三方插件体系** — `PluginConfig` 基类、entry_points 自动发现、版本/依赖校验、启停钩子、Admin 开关、前端插件清单接口
- ✅ **决策确认** — RBAC4 称谓、TestHub 用户模型迁移、Redis 共享缓存、Gitee 仓库链接均已按用户确认更新
- ✅ **通用认证/权限桥接** — 新增认证器注册表、统一 `has_permission()` 入口与可选 DRF/SimpleJWT 适配器，核心不引入 DRF
- ✅ **版本兼容性说明** — 明确 Python 3.8–3.13 / Django 3.2–6.0 支持矩阵、CI 覆盖范围与升级建议
- ✅ **国际化验证与修复** — 补齐前端缺失翻译键，个人中心增加语言切换，修正繁体中文文档残留并新增 i18n 回归测试
- ✅ **Django Ninja 可选适配器** — 提供 `LayuiNinjaAuth` 与 `ninja_permission_required`，核心不引入 Ninja 依赖
- 🐛 **插件启停与状态修复** — Admin 切换触发钩子、停用状态跨重启保持、清单不再返回陈旧启用项、entry_point 插件自动注册菜单
- ✅ **版本升级至 1.4.0** — 统一 `pyproject.toml`、包内 `__version__`、锁文件与文档适用版本
- 🐛 **补登 Pillow 核心依赖** — 修复新虚拟环境执行 `makemigrations` 时 `ImageField` 检查失败的问题

### 🔧 示例 App 全面重构 (2026-06-09)

#### store 示例应用改用 Layui 前端 CRUD

- ✅ **废弃 Django admin 原生页面** — store 的增删改查改为 `Layui 表格 + layer.open 弹窗 + REST API` 模式
- ✅ **新增 REST API 视图** — Category/Product/Order 三个模型的完整 CRUD 接口（`store/views_api.py`）
- ✅ **新增 Layui 前端页面** — `category.html` / `product.html` / `order.html`，使用 Layui table 渲染列表
- ✅ **新增/编辑弹窗仅含「返回」「保存」按钮** — 其他原生按钮全部移除
- ✅ **菜单路径改为指向静态页面** — `/static/store/pages/*.html`

#### 🐛 Bug 修复

- ✅ **修复 API 路由被 `catch_all_view` 拦截** — 改为通过 `site.get_urls` 补丁注入 admin site 内部
- ✅ **修复分页总数显示错误** — `data: list + page.count` 模式下 Layui 忽略 `count`，改为 `url` 服务端分页模式
- ✅ **修复按钮权限变为孤儿菜单** — 6 个旧按钮 `parent=None`，已删除并由 `register_menus` 正确重建
- ✅ **修复全部 API 返回 UTC 时间而非本地时间** — `USE_TZ=True` 时 Django 以 UTC 存储时间，但代码直接用 `.strftime()` 未做时区转换
  - `example/store/views_api.py`：新增 `fmt_time()` 辅助函数，替换所有 `strftime()` 调用
  - `django_layuix/rbac/views.py`：菜单/角色/用户/日志/配置共 7 处修复
  - `django_layuix/ops/views.py`：服务器列表 1 处修复

#### 📚 文档更新

- ✅ **`docs/MENU_EXTENSION_GUIDE.md`** 完全重写 — 包含新建 app 的完整三步模板、常见问题排查
- ✅ **错误排查章节** — 分页问题、孤儿菜单、路由拦截、弹窗按钮等问题的根因与修复方案
- ✅ **README.md 优化** — 修复"25种主题"为"深色/浅色双模式"；添加缺失的 `FRONTEND_MENU_GUIDE.md` 索引；删除与"快速开始"重复的"配置项目"章节（去重 64 行）
- ✅ **删除旧的 `修复记录.txt`** — 内容已合并到 CHANGELOG.md

### 🎨 重大重构 (2026-05-07)

#### 主题系统全面升级：28主题 → 深色/浅色双模式
- ✅ **移除冗余的28种预设主题** - 简化为深色/浅色双模式设计
  - 删除 `themes.py` 中的旧主题定义和生成逻辑
  - 清理 `models.py` 中 theme 字段的 choices（仅保留深色/浅色）
  - 移除前端的多主题选择器和相关代码
  - **性能提升**: 减少80%的CSS文件和JavaScript代码

#### 新增向后兼容层
- ✅ **主题规范化函数** (`normalize_theme`, `get_display_theme`)
  - 自动将新格式 `'dark'`/`'light'` 转换为数据库值 `'默认深色'`/`'默认浅色'`
  - 支持旧版数据自动降级处理
  - API 接口同时接受新旧两种格式

#### 文档全面更新
- ✅ **THEME_SYSTEM_GUIDE.md** - 从"28主题使用指南"重写为"深色/浅色双模式系统指南"
  - 更新技术架构说明（CSS变量驱动）
  - 添加完整的升级迁移指南
  - 提供详细的API接口文档
  - 包含颜色规范、最佳实践、测试清单

---

### 🐛 Bug 修复 & 功能优化 (2026-05-07)

#### 菜单图标显示修复
- ✅ **目录菜单图标不显示** - 修复左侧菜单栏目录（一级/二级菜单）无图标问题
  - 根因：`renderDirectory()` 函数未渲染 `icon` 字段
  - 修复：添加 `<i class="layui-icon menu-dir-icon">` 图标元素
  - 新增 CSS 样式 `.menu-dir-icon`（15px，次要文字颜色）

#### 系统配置功能完善
- ✅ **system_description 未展示** - 修复管理后台底部不显示系统描述
  - 改用 JS 动态加载配置到 footer（避免 iframe 布局裁剪）
  - 同时支持 system_description / system_version / copyright 动态显示

- ✅ **登录页 logo_icon 配置无效** - 修复登录页图标无法通过数据库配置修改
  - 新增公开 API `/admin/api/rbac/system/public-config/`（无需登录）
  - 登录页 JS 动态获取并应用：system_name / logo_icon / logo_url / favicon / version / copyright / login_bg_*

- ✅ **login_bg_image 上传后登录页未生效**
  - 根因1：模板内联 `background: transparent !important` 覆盖 JS 设置的背景
  - 根因2：之前逻辑不严谨，只需 image 有值就显示（忽略 type）
  - 修复：
    1. 移除 CSS `!important` 强制透明
    2. **严格按5条业务规则实现**：
       - type=gradient → 渐变背景 + ✨ 粒子飘动（始终保留粒子）
       - type=color + value有值 → 纯色背景 + 无粒子
       - type=image + image有值 → 全屏图片 + 无粒子
       - type必须是字符串且仅gradient/color/image有效
       - 异常值/条件不满足 → 默认渐变+粒子（不做处理）

- ✅ **系统配置初始化缺失** - 修复 `python manage.py init_menu` 不创建完整配置项
  - 补全 3 个登录页背景配置：`login_bg_type` / `login_bg_value` / `login_bg_image`
  - `AppConfig.ready()` 自动检测并补全缺失配置项（幂等操作）

#### 图片预览功能修复
- ✅ **编辑模式图片预览无法点击**
  - 根因：`setCurrentValue()` 使用 `.text()` 设置纯文本，非可点击链接
  - 修复：改用 `.html()` 添加 `.preview-link` 可点击样式

#### UI 样式优化
- ✅ **登录页版权信息颜色过淡** - 从 60% → 95% 透明度 + 增强阴影
- ✅ **菜单收起/展开图标优化** - 尺寸缩小至 20px + 移至右侧

#### 国际化修复
- ✅ **登录按钮"登录中"显示原始键名** - 修复 `login.loading` 翻译缺失
  - 根因1：中文翻译键拼写错误 `login.logging` ≠ `login.loading`
  - 根因2：英文完全缺少该翻译键
  - 修复：统一为 `login.loading`，中文 `'登录中...'` / 英文 `'Logging in...'`

#### 数据模型清理
- ✅ **删除 name_zh_hant（繁体中文）字段**
  - Menu 模型移除该字段
  - `get_name_by_lang()` 移除繁体映射
  - `init_menu.py` 创建菜单时不再传入该字段
  - `0001_initial.py` 迁移文件同步更新（从源头删除）
  - 删除冗余的 `0002_remove_menu_name_zh_hant.py`

#### UserProfile theme 字段精简
- ✅ choices 从 27 个旧主题精简为 2 个（默认深色/默认浅色）
- ✅ `0001_initial.py` 同步更新

---

### 📝 本次修改文件清单（源代码 django_layuix/）

| 文件路径 | 修改内容 |
|----------|----------|
| `rbac/models.py` | 删除 name_zh_hant 字段 + get_name_by_lang() 精简 |
| `rbac/views.py` | 新增 public_config 公开 API（含 login_bg_*） |
| `rbac/urls.py` | 注册 /system/public-config/ 路由 |
| `rbac/apps.py` | 新增 _ensure_default_configs() 自动初始化 12 个配置项 |
| `rbac/migrations/0001_initial.py` | 移除 name_zh_hant + theme choices 精简为 2 个 |
| `rbac/migrations/0002_*.py` | 已删除（合并到 0001） |
| `rbac/management/commands/init_menu.py` | 补全 12 个配置项 + 移除 name_zh_hant |
| `templates/admin/index.html` | 目录菜单图标渲染 + footer 动态加载 |
| `templates/admin/login.html` | 版权颜色优化 + 5条业务规则背景逻辑 + 移除!important |
| `static/layui/css/admin.css` | menu-dir-icon 样式 + admin-footer 样式 |
| `static/layui/pages/config.html` | 编辑模式图片预览可点击 |
| `static/layui/js/i18n.js` | 修复 login.loading 翻译键缺失+拼写错误 |

---

#### 核心功能修复
- ✅ **左侧菜单收缩展开功能** - 修复点击按钮无反应问题
  - 使用 IIFE + 双重事件绑定（jQuery + 内联 onclick）
  - 添加详细调试日志便于排查
  - 设置 `z-index:9999` 确保按钮可点击

- ✅ **菜单目录收缩展开** - 修复点击目录标题无响应
  - **根本原因**: CSS 中 `.sub-menu` 默认 `display:block` 导致移除 `.open` 类后仍显示
  - **修复**: 改为 `display:none`，仅当有 `.open` 类时才显示
  - 增强事件委托绑定（命名空间 `.menuGroup`）
  - 添加 `e.preventDefault()` 和 `e.stopPropagation()`

- ✅ **搜索功能修复** - 修复关键词搜索不生效
  - 使用事件委托重新绑定搜索/重置/回车事件
  - 添加错误处理和回调函数

#### 国际化修复
- ✅ **语言切换国际化翻译** - 修复英文模式下仍显示中文
  - 为 Header 下拉菜单添加 `data-i18n` 属性：
    - `header.personalCenter` / `header.changePassword` / `header.logout`
  - 修复 `updateLangUI` 函数的 JavaScript 错误
    - 添加 `try-catch` 异常捕获
    - 检查 `t()` 函数是否存在
    - 验证返回值类型为字符串

- ✅ **操作日志页面模块下拉框国际化**
  - 新增翻译键：`log.module.languageSwitch`
  - 中文："语言切换" → English: "Language Switch"
  - 使用动态 JS 翻译替代 Django 模板语法（避免 `{{ t() }}` 无法执行）

#### 主题系统重大修复
- ✅ **深色主题全局同步切换** - 修复 Header/Sidebar/Tabs 不同步
  - **问题**: 切换深色主题时，只有内容区域变暗，Header 和 Sidebar 保持浅色
  - **原因**: CSS 变量优先级低于 Layui 默认样式，无法覆盖
  - **解决方案**: 使用硬编码颜色值 + `!important` 强制覆盖

- ✅ **浅色主题切换残留 Bug** - 修复从深色切回浅色时样式不恢复
  - **原因**: 深色规则使用 `!important`，但浅色规则没有对应覆盖
  - **解决方案**: 添加完整的 `[data-theme-mode="light"]` 规则集，全部带 `!important`

- ✅ **表格边框样式优化**
  - 改为"田字框"样式（横竖边框都有）
  - 外边框 + 单元格右边框 + 底边框
  - 颜色使用 `var(--border-color)` 适配双主题

##### 深色主题完整覆盖清单
| 组件 | 背景色 | 边框 | 文字 |
|------|--------|------|------|
| Header | `#1d1e22` | `#2e3035` | `#e5eaf3` |
| Sidebar | `#1a1b1f` | `#2e3035` | `#a6adb6` |
| Tab栏 | `#1d1e22` | `#2e3035` | `#a6adb6` |
| Body | `#14161a` | - | - |
| Dropdown | `#26272b` | `#363840` | `#e5eaf3` |

##### 浅色主题完整覆盖清单
| 组件 | 背景色 | 边框 | 文字 |
|------|--------|------|------|
| Header | `#ffffff` | `#dee0e3` | `#1f2329` |
| Sidebar | `#ffffff` | `#dee0e3` | `#646a73` |
| Tab栏 | `#f6f7f9` | `#dee0e3` | `#646a73` |
| Body | `#f0f2f5` | - | - |
| Dropdown | `#ffffff` | `#dee0e3` | `#1f2329` |

### 📝 修改文件清单

| 文件路径 | 修改内容 |
|----------|----------|
| `templates/admin/index.html` | Sidebar Toggle、Menu Group、Lang UI、Theme 同步 |
| `static/layui/css/admin.css` | 深色/浅色主题全局样式、表格田字框、过渡动画 |
| `static/layui/js/i18n.js` | 新增 `log.module.languageSwitch` 翻译键 |
| `static/layui/pages/log.html` | 操作模块下拉框动态国际化 |
| `static/layui/pages/user.html` | 搜索事件绑定、loadTable 错误处理 |

#### 登录页面修复
- ✅ **登录页面内容居中** - 修复 Logo、标题、版本号全部靠左显示的问题
  - 添加 CSS 样式使 `.login-card` 内容居中对齐
  - Logo 图标设置 `margin: 0 auto` 居中

- ✅ **登录后重定向404错误** - 修复跳转到 `/admin/undefined` 的问题
  - 根本原因：变量名引用错误（`window.ADMIN_LOGIN_URL` 不存在）
  - 解决方案：改为使用 `window.LAYUI_CONFIG.admin_login_url`
  - 添加 fallback URL `/admin/login/` 防止配置缺失

#### AI 配置测试增强
- ✅ **"model is not found" 错误处理** - 改进 AI 配置测试的错误提示
  - 自动清理配置值（去除空格、引号、反引号）
  - 增强错误消息：包含调试信息、可能原因、解决建议
  - 前端支持多行错误信息显示（使用弹窗）

#### 服务器连接测试增强
- ✅ **"getaddrinfo failed" 错误诊断** - SSH 连接失败时提供详细诊断
  - 支持6种常见错误的智能识别：
    - DNS 解析失败（`getaddrinfo failed`）
    - 连接被拒绝（`Connection refused`）
    - 认证失败（`Authentication failed`）
    - 连接超时（`timeout`）
    - 私钥文件格式错误
    - 其他未知错误
  - 每种错误提供：
    - 服务器详细信息（名称、主机、端口、用户名）
    - 可能的原因分析（3-4条）
    - 建议的解决方案（具体操作步骤）
  - 前端优化：长错误信息使用可滚动弹窗显示

#### UI 文案优化
- ✅ **AI 日志分析按钮文案修正**
  - 修改前：`{{ t('server.aiAnalyzing') }}` → 显示 "AI 正在分析日志，请稍候..."（语义错误）
  - 修改后：`{{ t('server.aiAnalyzeBtn') }}` → 显示 "AI 日志分析"（正确）
  - 新增翻译键：中文 `'AI 日志分析'` / 英文 `'AI Log Analysis'`

#### Base URL 自动标准化
- ✅ **API 配置 Base URL 清理功能**
  - 自动去除尾部斜杠（`https://api.xxx.com/v1/` → `https://api.xxx.com/v1`）
  - 自动去除首尾空格和特殊字符（反引号、单双引号）
  - 在保存和测试时自动应用，用户无需手动处理

### 📝 修改文件清单（续）

### 待发布功能

---

## [1.0.3] - 2024-XX-XX

### ✨ 新增功能

#### 国际化增强
- ✅ 完整的菜单多语言支持（数据库字段方案）
  - Menu 模型添加 `name_en`, `name_zh_hans`, `name_zh_hant` 字段
  - API 根据用户语言偏好返回对应菜单名称
  - 后台管理界面支持编辑多语言菜单名称
  - 缺失翻译时自动回退到中文

- ✅ AI 配置管理页面完整国际化
  - 新增 20+ 个翻译键
  - 所有表单标签、按钮、提示文本支持中英文
  - 厂商选择器多语言支持（智谱 GLM、通义千问等）

- ✅ 通用翻译键补充
  - `common.id` - ID 列标题统一国际化
  - `common.save` - 保存按钮标准化

### 🐛 Bug 修复

#### 前端国际化遗漏修复
修复了以下页面中硬编码的中文文本：

1. **ai-config.html** (19 处修复)
   - 工具栏按钮："新增模型配置" → `{{ t('ai.addConfig') }}`
   - 快速选择厂商标题和厂商标签
   - 表单所有标签和占位符
   - 操作列按钮文本

2. **log.html** (1 处修复)
   - 表格列标题："ID" → `t('common.id')`

3. **role.html** (1 处修复)
   - 表格列标题："ID" → `t('common.id')`

4. **user.html** (1 处修复)
   - 表格列标题："ID" → `t('common.id')`

5. **config.html** (1 处修复)
   - 表格列标题："ID" → `t('common.id')`

6. **profile.html** (1 处修复)
   - 修正保存按钮翻译键：`profile.save.success` → `common.save`
   - 原因：原键是成功提示消息，不是按钮文本

#### 翻译文件更新
在 `i18n.js` 中添加完整的中英文翻译：

**中文翻译新增**：
```javascript
'ai.title': 'AI模型配置',
'ai.addConfig': '新增模型配置',
'ai.providerHint': '支持同一厂商配置多个模型...',
'ai.selectProvider': '快速选择厂商：',
'ai.provider.zhipu': '智谱 GLM',
'ai.provider.qwen': '通义千问',
'ai.provider.custom': '自定义',
'ai.manualInput': '手动填写',
'ai.configName': '配置名称',
'ai.apiKey': 'API Key',
'ai.baseUrl': 'API 地址',
'ai.modelName': '模型名称',
'ai.setDefault': '设为默认',
'ai.testConnection': '测试连接',
'common.id': 'ID',
'common.save': '保存',
```

**英文翻译新增**：
```javascript
'ai.title': 'AI Model Config',
'ai.addConfig': 'Add Model Config',
'ai.providerHint': 'Support multiple models from same provider...',
'ai.selectProvider': 'Quick Select Provider:',
'ai.provider.zhipu': 'Zhipu GLM',
'ai.provider.qwen': 'Qwen',
'ai.provider.custom': 'Custom',
'ai.manualInput': 'Manual Input',
'ai.configName': 'Config Name',
'ai.apiKey': 'API Key',
'ai.baseUrl': 'API Base URL',
'ai.modelName': 'Model Name',
'ai.setDefault': 'Set as Default',
'ai.testConnection': 'Test Connection',
'common.id': 'ID',
'common.save': 'Save',
```

### 📚 文档更新

#### 新增文档
- ✅ [I18N_GUIDE.md](I18N_GUIDE.md) - 国际化使用指南
  - 完整的前端国际化开发教程
  - 后端菜单多语言实现说明
  - 常用翻译键速查表
  - 最佳实践和常见问题

#### README 更新
- ✅ 功能特性中强调"完整国际化支持"
- ✅ 新增 4.5 节：国际化 (i18n) 支持
  - 语言切换步骤
  - 菜单多语言配置方法
  - 前端国际化开发示例
- ✅ 文档索引中添加 I18N 指南链接

### 🔧 技术改进

#### 代码质量
- 统一所有表格的 "ID" 列使用 `t('common.id')`
- 修正翻译键命名规范，避免语义混淆
- 完善 i18n.js 翻译键组织结构

#### 用户体验
- 英文用户界面完全可用
- 菜单名称根据用户语言自动切换
- 所有操作提示和表单验证支持双语

### 📦 打包信息
- 版本号: `1.0.3`
- 包名: `django_layuix-1.0.3-py3-none-any.whl`
- 安装命令: `pip install django-layuix --upgrade`

---

## [1.0.2] - 2024-XX-XX

### ✨ 新增功能
- 首页自定义快速链接配置 (`home_quick_links`)
- Dashboard 仪表盘动态统计卡片配置 (`home_stats_cards`)
- 系统配置支持图片上传（Logo、Favicon）
- AJAX 登出功能（确认弹窗 + 自动跳转）

### 🐛 Bug 修复
- 修复首页卡片文案修改后未生效问题（i18n 覆盖）
- 修复 home_stats_cards 配置不生效问题
- 修复迁移冲突问题

### 📚 文档更新
- [HOME_QUICK_LINKS_GUIDE.md](HOME_QUICK_LINKS_GUIDE.md)
- [AJAX_ADMIN_GUIDE.md](AJAX_ADMIN_GUIDE.md)

---

## [1.0.1] - 2024-XX-XX

### ✨ 新增功能
- RBAC 权限管理系统
- 菜单管理（树形结构）
- 角色管理（支持复制权限）
- 用户管理（支持角色分配）
- 操作日志记录
- Dashboard 仪表盘（系统监控）
- 个人中心（资料修改、密码修改）

### 🎨 主题系统
- 深色/浅色主题切换
- 25+ 种预设主题
- 主题定制能力

### 🌐 国际化基础
- 前端 i18n.js 翻译系统
- 中英文双语支持

---

## [1.0.0] - 2024-XX-XX

### 🎉 初始版本
- 基于 Layui 的 Django Admin 主题
- 现代化后台管理界面
- 极简配置，开箱即用

---

## 版本类型说明

- **主版本号 (MAJOR)**: 不兼容的 API 变更
- **次版本号 (MINOR)**: 向后兼容的功能性新增
- **修订号 (PATCH)**: 向后兼容的问题修正

---

## 贡献者

感谢所有为 django-layuix 做出贡献的开发者！

如需贡献代码或报告问题，请访问项目仓库提交 Issue 或 Pull Request。

---

**最后更新**: 2026年
**维护者**: django-layuix 团队
