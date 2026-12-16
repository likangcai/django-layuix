# 运维监控与 AI 能力集成指南

作者：影子（Yingzi）　版本：v3.1.206　日期：2026-12-16

## 1. 结论（TL;DR）

2.4.98 起：AI 能力从 `django_layuix.ops` 拆为独立 `django_layuix.ai` App（`db_table` 保持 `ops_ai_model_config`，**零数据迁移**）；新增监控平台集成（11 类预置模板 + 连通性探测）；新增 Skill/MCP 客户端配置。3.1.62 起提示词（PromptTemplate）功能已移除，迁移 `ai.0005_delete_prompt_template` 以 state-only 方式移除模型状态，物理表 `ai_prompt_template` 保留但不执行 DDL。3.1.100 起 Skill 兼容官方 Agent Skills 的 `SKILL.md` 目录格式，支持 ZIP 导入与包内文件查看，并保留后台新增、编辑、删除能力。3.1.100 起 Skill 的分类/版本/标签/创建人拆为独立字段，支持 URL 与本机目录导入及包内文件管理；MCP 补齐独立分类、类型、工具列表、封面图标、批量导入/导出与模板下载。

`ai` 可单独启用（需要 `openai` 与 `PyYAML` 依赖），无需 `ops`（paramiko/arq/channels/daphne）；`ops` 仅保留 `AIModelConfig` 模型 re-export，AI 视图与旧路由已移除。

## 2. AI 独立 App

### 2.1 启用方式

```python
INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ai',      # 新增：AI 能力（模型配置/日志分析/Skill/MCP）
    # 'django_layuix.ops',   # 可选：服务器管理与后台终端（需要 paramiko/arq/channels/daphne）
    ...
]
```

```bash
pip install django-layuix[ai]     # 安装 openai 与 PyYAML 依赖
```

### 2.2 兼容性

- 物理表 `ops_ai_model_config` 未改名、未重建；已有 AI 配置原样保留
- 3.0.0 起**不再保留 AI 旧接口兼容**：ops 的视图 re-export、旧路由已移除；`AIModelConfig` 模型 re-export 仍保留在 `ops/models.py`（向后兼容），前端统一调用 `/admin/api/ai/*`
- `ai_analyze_log` 已迁入 `django_layuix.ai.views`，路由为 `/admin/api/ai/analyze-log/`
- SSH 默认启用严格主机密钥校验（`LAYUIX_OPS_STRICT_HOST_KEY_CHECKING=True`），可通过 `LAYUIX_OPS_KNOWN_HOSTS_FILE` 指定额外 known_hosts；关闭严格校验属于兼容旧环境，不推荐
- 命令执行日志入库前会对密码、Bearer Token、`token=`、`api_key=` 和私钥块脱敏；危险命令黑名单只作辅助纵深防御，不能替代目标机 sudoers 权限约束
- ARQ 定时任务支持标准五段 cron：worker 每分钟动态读取启用的任务并按五段表达式判断命中；后台新建/修改任务无需重启 worker（3.1.52+）。3.1.54 起单个任务执行异常只记录含任务 ID 的错误日志并跳过，不影响同轮后续任务
- 3.1.192 起统一采用动态命令黑名单：除「运维工作台 → 命令黑名单」中启用的规则外，其他命令均允许执行；存量写死的白名单配置已移除（详见 10.3）
- 批量执行支持 `request_id` 或 `X-Idempotency-Key` 幂等键；3.1.52 起不再按 10 秒时间桶生成键，同一键在 `LAYUIX_OPS_IDEMPOTENCY_TTL` 内复用首次结果
- Server、Credential、ScheduledCommand 新增 `version` 乐观锁字段；编辑提交会携带版本，版本过期返回 409，提示刷新后重试
- `server:terminal` 仅用于连接测试与按黑名单策略校验的命令执行；完整交互 Shell 需单独的 `server:terminal_shell`，票据 API 与 WebSocket 均校验该权限（3.1.52+）
- 后台终端的票据一次性、默认 60 秒有效；3.1.54 起核销改为缓存原子占位标记，并发握手仅一个请求能成功消费，防止票据重放；旧终端跳转兼容项已移除，3.1.53 起不再保留兼容入口，完整终端由 Channels/ASGI 服务器承载
- 【迁移】`ai.0001_initial` 为 state-only 迁移（`SeparateDatabaseAndState`），不执行 DDL

## 3. AI 能力配置

页面：`/static/layui/pages/ai-capabilities.html`，菜单名为“AI 能力”。模型配置、Skill 和 MCP 客户端分别对应页面的三个 Tab，默认打开“模型配置”。

旧地址 `/static/layui/pages/ai-config.html` 仅保留兼容跳转，自动进入统一页面的 `#config`；旧“AI 配置”菜单已移除。后端接口和数据模型没有合并。

| Tab | 模型 / 接口 | 说明 |
|---|---|---|
| 模型配置 | `AIModelConfig` / `/admin/api/ai/config/*` | 管理模型供应商、API Key、Base URL、默认模型与连通性测试 |
| Skill | `SkillDefinition` / `/admin/api/ai/skills/` | 官方 `SKILL.md` 字段 + 独立分类/版本/标签/创建人 + 技能正文；支持 ZIP/URL/目录导入与包内文件管理 |
| MCP 客户端 | `MCPServer` / `/admin/api/ai/mcp-servers/` | 独立分类/类型/工具/封面 + STDIO 命令或 HTTP URL；支持批量导入、导出与模板下载，凭据不明文回传 |

页面通过 hash 定位 Tab：`#config`、`#skills`、`#mcp-servers`。权限码保持 `ai_config:view/add/edit/delete/test/set_default`，本期不新增权限码。

> AI 日志分析提示词（3.1.158+）：默认使用服务端内置 `system_prompt`，要求区分日志事实与推测、保留关键证据并按 P0/P1/P2 给出修复建议。可在 `settings.py` 设置 `LAYUIX_AI_LOG_ANALYSIS_PROMPT` 整体覆盖默认提示词；留空则使用内置提示词。日志分析页还可选择已启用的 Skill，把该 Skill 的 `prompt`（为空时取 `description`）追加到本次系统提示词；不选择 Skill 时不注入。日志分析页的“返回”会关闭当前子 Tab 并恢复到进入前的上一个 Tab（3.1.193 起）；独立页面则使用浏览器后退或来源地址回退。

> 概念区分：`/ai-code-review`、`/pm-master`、`/Frontend Design Optimizer` 是开发工具侧提供的辅助 Skill，用于代码审查、产品分析和前端设计优化；它们不是本后台页面中的 Skill 记录或 MCP 客户端。后台“AI 能力”页管理的是业务数据，不会自动把开发侧 Skill 注册为页面记录。

### 3.1 Skill 官方包兼容（3.1.100+）

Skill 支持官方 Agent Skills 目录约定：ZIP 顶层必须只有一个目录，且该目录名必须与 `SKILL.md` frontmatter 的 `name` 一致；`SKILL.md` 必须包含 `name` 与 `description`，可选字段为 `license`、`compatibility`、`metadata`、`allowed-tools`。`name` 只允许 1–64 位小写字母、数字和连字符，不能首尾或连续使用连字符；`metadata` 必须是字符串到字符串的映射。

导入接口为 `POST /admin/api/ai/skills/import/`，可提交 `file`（本地 ZIP）或 `url`（远程 ZIP）；`POST /admin/api/ai/skills/import-directory/` 接收浏览器目录选择器提交的 `files` 与对齐的 `paths`。包内文件以相对路径保存到 `SkillDefinition.package_files`，UTF-8 文本直接存储，二进制文件按 base64 存储；可通过 `GET /admin/api/ai/skills/<id>/file/?path=相对路径` 查看，通过 `POST/DELETE /admin/api/ai/skills/<id>/file/manage/` 新增或删除。后端校验上传 10MB、单文件 2MB、解压总量 20MB、文件数 200，并拒绝绝对路径、`..`、反斜杠与 Zip Slip 路径。URL 导入复用 AI Base URL 的 SSRF 规则，重定向同样校验，默认拒绝内网、环路、链路本地、保留地址与云元数据地址；需要放通私有地址时应设置 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True`。

字段映射如下：

| 官方字段 | 平台字段 | 说明 |
|---|---|---|
| `name` | `code` / `name` | 同时作为 ZIP 顶层目录名校验依据；`code` 仍是平台唯一键 |
| `description` | `description` | SKILL.md 必填描述，也是独立表单项 |
| `license` / `compatibility` / `allowed-tools` | 同名平台字段 | 表单与详情均可见 |
| `metadata.category` / `config.category` | `category` | 3.1.100 起为独立字段，导入时自动回填 |
| `metadata.version` / `config.version` | `version` | 独立字段，卡片与详情展示 |
| `metadata.tags` / `config.tags` | `tags` | 独立 JSON 数组，表单以逗号分隔编辑 |
| SKILL.md 正文 | `prompt` | 保留 Markdown 正文，手工编辑仍可修改，并在保存时同步回写包内 `SKILL.md` |
| 操作人 / 创建时间 | `creator` / `create_time` | 创建或导入时写入，卡片与详情展示 |

导入按 `code` 或 `name` 匹配已有技能并覆盖更新，`source` 标记为 `zip`、`url` 或 `directory`；后台手工新建标记为 `manual`，编辑保留既有 `source`，不会清除未提交的包文件。查看、新增、编辑、删除仍使用原 `ai_config` 权限码，导入允许 `add` 或 `edit` 权限。分页列表额外支持 `category`、`source`、`type` 查询参数，关键字覆盖名称、标识、描述、分类与标签。

从 3.1.114 起，后台手工新建/编辑表单也产出完整标准包：frontmatter 字段与 `prompt` 正文实时生成 `SKILL.md` 预览并写入 `package_files`；同一表单以结构化列表管理 `scripts/`、`references/`、`assets/` 等捆绑资源，显示类型与大小；文本文件可展开查看/编辑，二进制文件通过上传替换，原始 JSON 折叠展示。支持文件与目录上传，常见文本格式按文本存储，其余按 base64 存储。编辑回显使用 `GET /admin/api/ai/skills/<id>/bundle/`（不返回 `SKILL.md`）；路径安全、单文件 2MB、总量 20MB 与文件数上限与导入一致，通过表单删除已有资源仍需 `ai_config:delete`。预览使用 layui `code` 模块渲染带行号的 `SKILL.md`。

### 3.2 MCP 服务市场字段（3.1.100+）

MCP 在既有 `transport`、`command`、`url`、`headers`、`env`、`timeout` 之外新增独立字段：

| 字段 | 说明 |
|---|---|
| `category` | 服务市场分类，独立于传输方式；卡片 Tab 与筛选按此字段统计 |
| `type` | 服务类型（官方 / 社区 / 自定义），与 `transport` 分开 |
| `tools` | 工具列表，允许字符串或对象数组；列表返回 `tool_count` |
| `cover` | 封面图标，accept 图标类名或 emoji |

`POST /admin/api/ai/mcp-servers/import/` 支持批量新增或按 `code` 覆盖更新，单次最多 200 条；`GET /admin/api/ai/mcp-servers/export/` 导出列表，`GET /admin/api/ai/mcp-servers/template/` 返回模板。导出与模板只回传凭据是否已配置（`headers_set` / `env_set`），不下发请求头与环境变量明文。前端筛选支持传输方式、类型、状态（启用/停用/有工具/无工具）与分类 Tab 组合。

## 4. 运维监控平台集成

页面：`/static/layui/pages/monitor.html`（运维管理菜单）

监控平台和服务器管理是两个独立菜单：服务器管理维护 SSH 目标机、凭据和批量执行；监控平台只维护第三方平台入口与连通性探测。两者共用运维权限底座，但没有合并成一个页面。

### 4.1 预置平台

点击"初始化常用平台模板"一次性添加 11 类平台（URL 为 `localhost` 占位，需编辑成实际地址）：

| 分类 | 平台 |
|---|---|
| 指标监控 | Prometheus、Grafana、Zabbix、Netdata、夜莺 Nightingale |
| 链路追踪 | SkyWalking、OpenTelemetry Collector、Zipkin |
| 日志 | Kibana |
| 持续集成 | Jenkins |
| 基础设施 | NGINX Status |

### 4.2 配置字段

| 字段 | 说明 |
|---|---|
| `url` | 平台首页 URL，用于一键跳转 |
| `health_path` | 健康检查路径（GET），2xx 视为连通正常；留空不检查 |
| `auth_token` | 可选，健康检查请求的 Bearer Token（展示时不回显） |
| `category` | 分类筛选 |
| `icon` | Layui 图标类名 |

### 4.3 安全边界

1. 健康检查只发 GET 请求到用户配置的 URL + path，不执行脚本、不解析响应体为代码；URL 由管理员在后台配置，属于信任输入。
2. 本功能是**配置跳转与连通性探测**，不采集指标、不存储监控数据；深度集成需使用各平台原生 API。

## 5. API 清单

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/admin/api/ai/config/list/` | AI 模型配置列表 |
| GET/POST/DELETE | `/admin/api/ai/skills/`、`/mcp-servers/` | AI 资源查看、新增/编辑、删除 |
| POST | `/admin/api/ai/skills/import/` | 导入 SKILL.md 目录 ZIP 包或远程 ZIP URL |
| POST | `/admin/api/ai/skills/import-directory/` | 从本机目录导入技能包 |
| GET | `/admin/api/ai/skills/<id>/bundle/` | 查看可编辑捆绑资源清单（不含 `SKILL.md`） |
| GET | `/admin/api/ai/skills/<id>/file/?path=...` | 查看技能包内文件 |
| POST/DELETE | `/admin/api/ai/skills/<id>/file/manage/` | 新增/编辑或删除技能包内文件 |
| POST | `/admin/api/ai/mcp-servers/import/` | 批量导入 MCP 服务 |
| GET | `/admin/api/ai/mcp-servers/export/` | 导出 MCP 服务（凭据脱敏） |
| GET | `/admin/api/ai/mcp-servers/template/` | 下载 MCP 导入模板 |
| GET | `/admin/api/ops/monitor/list/` | 监控平台列表 |
| POST | `/admin/api/ops/monitor/save/` | 保存监控平台 |
| DELETE | `/admin/api/ops/monitor/<id>/delete/` | 删除监控平台 |
| POST | `/admin/api/ops/monitor/<id>/check/` | 连通性探测 |

## 6. 数据库设计说明

- `ai_skill_definition`、`ai_mcp_server`：`code` 唯一、启用状态索引、JSON 配置字段；3.1.64 起 `ai_skill_definition` 通过 `django_layuix_ai.0006_skill_package_fields` 新增官方 frontmatter 字段、`package_files` 与 `source`；3.1.65 起 `django_layuix_ai.0007_skill_mcp_market_fields` 新增 Skill 的 `category` / `version` / `tags` / `creator` 与 MCP 的 `category` / `type` / `cover` / `tools`，并从旧 `config` 回填字段
- `ops_monitor_platform`：`code` 唯一、`(is_active,category)` 组合索引、记录最近检查结果
- 拆 App 本身未新增数据表：AI 物理表沿用原名，ops 迁移中的 DeleteModel 与 ai 迁移的 CreateModel 均为 state-only，不执行 DDL；3.1.62 起 `ai.0005_delete_prompt_template` 同样以 state-only 方式移除 `PromptTemplate` 模型状态，物理表 `ai_prompt_template` 保留但不执行 DDL；3.1.64 的 `0006_skill_package_fields`、3.1.65 的 `0007_skill_mcp_market_fields` 与 3.1.159 的 `0008_aimodelconfig_max_tokens` 均为递增迁移

## 7. 运维凭据加密（2.4.99+）

1. 历史版本 `ops_server.password` / `private_key` 明文入库，且 `server_detail` API 曾原样返回。
2. 

- 字段级 Fernet 加密：主密钥读 settings `LAYUIX_OPS_FERNET_KEY`，未配置时回退同名环境变量；未配置时**明确报错、不静默降级**。密钥不落数据库，数据库只保存密文
- `Server.set_password()/get_password()`、`set_private_key()/get_private_key()` 提供显式接口；`save()` 自动加密明文输入
- 存量兼容：Fernet 密文以 `gAAAAA` 开头；历史明文读取时原样返回、保存时自动加密，无需停机迁移
- SSH 连接使用解密后的值；`server_detail` 只返回 `password_set`/`private_key_set` 标记，不再回显明文
- 提供 `generate_ops_key` 与 `encrypt_ops_credentials` 两个管理命令

```bash
python manage.py generate_ops_key
export LAYUIX_OPS_FERNET_KEY='<生成的密钥>'
python manage.py encrypt_ops_credentials --dry-run
python manage.py encrypt_ops_credentials
```

也可在 settings.py 显式设置（模板已提供同名项，值仍从环境变量读取）：

```python
LAYUIX_OPS_FERNET_KEY = os.environ.get('LAYUIX_OPS_FERNET_KEY', '')
LAYUIX_OPS_FERNET_OLD_KEYS = [
    key.strip() for key in os.environ.get('LAYUIX_OPS_FERNET_OLD_KEYS', '').split(',')
    if key.strip()
]
```

1. 密钥由部署方保管，丢失后已加密凭据无法恢复；项目不落盘密钥、不提供密钥找回。
2. 密钥轮换（3.1.11+）：把旧密钥加入 settings `LAYUIX_OPS_FERNET_OLD_KEYS`（列表/元组）或同名环境变量（逗号分隔），再执行 `python manage.py encrypt_ops_credentials --rotate`，覆盖 Server/Credential/MonitorPlatform 的 password/private_key/auth_token。

## 8. 参考项目对标

本项目定位为轻量 Admin 扩展：监控平台只做配置跳转与连通性探测，不搬运 AdminSet / Spug / OpsAnt / Orion / Rancher 等项目的完整运维能力。

## 9. 批量执行、审计与 ARQ 定时任务（3.1.0+）

### 9.1 SSH 凭据管理

`ops.Credential` 集中存放密码/私钥（Fernet 加密，同 Server 凭据），`Server.credential_id` 可引用已启用且类型、数据范围均匹配的复用凭据；`get_ssh_client()` 优先使用匹配凭据，未配置或不匹配时回退 Server 内嵌字段。3.1.52 起服务器表单与 `/admin/api/ops/servers/` 创建/更新接口可直接配置或解绑 `credential_id`，空值表示解绑。3.1.176 起 `Credential.scope_node` 接入 RBAC 数据范围：凭据列表、绑定、保存和删除按用户可见范围过滤，`ops.0009` 迁移会让已有凭据继承绑定服务器范围，并把服务器内嵌密码/私钥非破坏性迁移为可复用凭据后回绑，原字段保留用于回滚。服务器表单以“复用凭据优先”，内嵌字段收进兼容高级区；多台服务器共用密钥时优先绑定凭据。
【API】`/admin/api/ops/credentials/`（列表）、`/save/`（新建/更新）、`/<id>/delete/`（删除）。列表返回 `password_set` / `private_key_set` / `server_count` / `scope_node`，不回显秘密正文；掩码 `******` 表示不修改原值。
3.1.196 起密钥类型凭据必须填写私钥，服务器创建/更新会校验最终认证材料（密钥认证必须有私钥；密码认证保持历史兼容）。`ops.0012` 会停用存量缺失认证材料的凭据，升级后需在凭据列表检查并补齐。

### 9.2 SSH 操作审计

1. `ops.SshOperationLog` 记录数据来源（`single` 单机执行 / `batch` 批量执行 / `scheduled` 定时任务 / `terminal` 终端）、操作人、目标服务器、命令、退出码、输出摘要、耗时、成功标志与批次 ID。单机 `server_exec` 与批量执行均写审计；完整终端另写一条 `<interactive shell> | input: ...` 审计，其中输入 transcript 为脱敏后最近 4000 字符，不包含完整票据。3.1.206 起存量记录按 `batch_id` 前缀与终端命令特征回填来源；列表与详情均展示数据来源。
2. **为什么要截断**：SSH 输出可能极大（`cat` 大文件/日志 tail/`find /`），全量入库会撑爆审计表并拖慢列表查询，且输出中可能含密码/令牌回显——摘要存储降低泄露面。审计目标是"谁在何时执行了什么命令、结果如何"，不是完整输出归档；交互 Shell 的输入 transcript 同样受长度上限与脱敏约束。
【配置】`LAYUIX_OPS_AUDIT_OUTPUT_LIMIT`（默认 2000 字符，`0` 表示不截断，需自行评估存储与合规风险）。列表 API 固定截 200 字符显示；详情 API `/admin/api/ops/ssh-logs/<id>/` 返回存储的完整摘要。
【API】`GET /admin/api/ops/ssh-logs/`，支持 `server_id`/`success`/`batch_id` 过滤。
只保存输出摘要不保存完整输出，避免日志表膨胀；危险命令黑名单在审计前拦截（被拦截命令不写入审计，因为未执行）。

### 9.3 批量命令执行

【API】`POST /admin/api/ops/batch-exec/`，请求体 `{"server_ids":[1,2],"command":"uptime","timeout":30}`。
ThreadPoolExecutor 默认并发上限 10（`LAYUIX_OPS_BATCH_MAX_WORKERS`，硬上限 50），单次目标数上限 100（`LAYUIX_OPS_BATCH_MAX_SERVERS`）；返回每服务器结果（含 `create_time` 批次创建时间与 `execute_time` 单机开始执行时间）+ `batch_id` + 成功计数；所有结果均写审计并落库到 `ops_batch_execution_result`，可用 `GET /admin/api/ops/batch-exec/results/` 在服务重启或缓存过期后继续查询。3.1.52 起幂等键仅由 `request_id` / `X-Idempotency-Key` 与请求内容组成，不再附加 10 秒时间桶；结果在 `LAYUIX_OPS_IDEMPOTENCY_TTL` 内复用，执行锁 TTL 覆盖最长任务时长。

### 9.4 ARQ 定时任务

3.1.189 起列表接口返回 `create_time`（创建时间）与 `last_run_at`（最后执行时间），页面列表同步展示创建时间列。

【启用】`pip install django-layuix[ops]`（含 `arq>=0.26`），在项目建 worker 配置：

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
export LAYUIX_ARQ_REDIS_URL='redis://127.0.0.1:6379/0'
python -m arq myproject.arq_worker.WorkerSettings
```

`ops.ScheduledCommand` 通过后台配置 cron（5 段）、命令、目标服务器；3.1.52 起 `build_worker_settings()` 只注册一个 arq cron job，**每分钟动态轮询**数据库中的启用任务并按五段表达式判断命中。后台新建/修改任务无需重启 worker；`build_cron_jobs(rows)` 保留 `rows` 参数只为兼容旧调用方，不再生成启动时快照。3.1.54 起 `poll_scheduled_commands()` 对单个任务执行做异常隔离：捕获异常后记录含任务 ID 的错误日志并继续本轮后续任务，任一任务失败不再中断整轮调度。
【Cron 支持】遵循**标准 cron 语义**：分钟/小时/星期字段支持 `*`、数字、`*/n`（如 `*/5` 每 5 分钟）、区间 `1-5`、列表 `1,3,5` 及组合 `1-5/2`。星期字段 `0`/`7` 均为周日、`1`~`6` 为周一至周六，内部自动转换为 Python `datetime.weekday()` 编号（0=周一…6=周日）。日/月字段在轮询命中时参与过滤。
**未启动 worker 时任务不会执行**：这是 ARQ 的架构——Web 界面保存的是**配置**，到点执行命令的是独立后台进程（worker）。示例工程已提供 `example/myproject/arq_worker.py`（含 `DJANGO_SETTINGS_MODULE` 与 `django.setup()`）；实际项目若没有该文件，需按上方示例创建，再常驻运行 `python -m arq myproject.arq_worker.WorkerSettings`，定时任务才会真正触发。worker 只负责定时任务，不提供 HTTP / WebSocket / 后台终端 SSH，也不需要旧 webssh 服务。

## 10. 3.1.50 安全收紧与数据范围节点

本节汇总 3.1.50 对运维链路的四项加固。其中配置项均在 settings.py 中读取（需重启），默认值与包内一致；README、示例工程与 `ops`/`all`/`rbac`/`ai` 四套场景模板已同步。

### 10.1 日志目录白名单

`LAYUIX_OPS_LOG_ALLOWED_DIRS`（默认 `'/var/log,/var/logs,/data/logs,/opt/logs'`，3.1.59 起移除 `/home`）限制远程日志查看可访问的目录。调用 `POST /admin/api/ops/servers/<id>/log/` 时，`log_path` 必须落在白名单目录或其子目录下；白名单外的绝对路径与 `../` 目录穿越一律返回 400，不再只靠 Shell 特殊字符过滤。取值支持逗号分隔字符串（如示例默认值）或字符串序列（如 `('/var/log', '/data/logs')`）。部署时按实际日志落盘位置收窄，例如只保留 `'/var/log,/data/logs'`；修改后需重启进程。

### 10.2 SSH 输出总字节上限

`LAYUIX_OPS_SSH_OUTPUT_LIMIT`（默认 `1048576` 字节，即 1 MiB；取值范围钳制到 `1024`–`10485760`）限制单机与批量 SSH 命令执行读取的输出体积，达到上限即截断（截断后仍继续排空通道，避免远端因缓冲区写满而阻塞），避免 `cat` 大文件、`find /` 等把内存、响应体与审计链路撑满。它与 `LAYUIX_OPS_AUDIT_OUTPUT_LIMIT` 是两个独立层次：前者约束传输和入库前的原始输出体积，后者约束审计表落库的摘要字符数；两者同时生效。需要调大时显式设置该值，但不得超过硬上限。

### 10.3 动态命令黑名单

3.1.192 起命令策略从白名单改为黑名单：只有命中黑名单的命令会被拒绝，`du -h`、`curl`、`mysql` 等常规命令默认可直接使用。

- 规则保存在 `ops_command_blacklist`，可在「运维工作台 → 命令黑名单」新增、编辑、查看、停用或删除；列表按创建时间倒序展示。`match_type` 支持 `regex`（正则表达式）与 `contains`（字符串包含，忽略大小写），`pattern` 按所选类型匹配命令原文。
- 迁移 `ops.0011` 已将原有写死的高危规则转为初始数据，包括根目录删除、磁盘覆写、格式化、关机重启、反弹 Shell、远程脚本执行，以及 `docker`/`kubectl`/`systemctl` 的写子命令。
- 规则对所有执行命令的入口统一生效：单机执行、批量执行、定时任务与交互式终端；终端在收到回车时按行校验。
- 读取优先走 Django cache：配置 Redis 时自动落在 Redis，否则使用带 TTL 的进程内缓存；缓存 key 为 `layuix:ops:command-blacklist:v2`（`v1` 仅作遗留兼容并在变更时清理），TTL 由 `LAYUIX_OPS_BLACKLIST_CACHE_TTL` 控制（默认 300 秒）。规则新增/修改/删除会立即失效当前进程缓存并删除共享缓存；多进程且无 Redis 时，其他进程最多在 TTL 后自然同步。
- 老配置 `LAYUIX_OPS_COMMAND_WHITELIST` / `LAYUIX_OPS_ALLOWED_COMMANDS` 已废弃，不再参与校验。

### 10.4 Server / Credential / 审计日志的 scope_node 数据范围节点

3.1.50 起 `ops.Server` 声明 `SCOPE_FIELD = 'scope_node'`，通过 `scope_node` 字段接入 RBAC 数据范围层：

- `scope_node` 取值为后台「数据范围节点」（`sys_scope_node.code`）或 `LAYUIX_SCOPE_TREE` 中定义的节点编码；节点层级由 `LAYUIX_SCOPE_HIERARCHY` / `LAYUIX_SCOPE_TREE` 与节点表共同决定，详见 `RBAC3_GUIDE.md` 与 `CONFIG_REFERENCE.md` 第 3.1 节；
- 服务器列表、详情、测试连接、日志查看与单机执行等查询统一经 `apply_scope_filter(queryset, request.user)` 过滤，字段解析优先级为 `LAYUIX_SCOPE_FIELDS` 注册表、再回退模型 `SCOPE_FIELD`：超级管理员、以及未配置任何生效角色 `scope_node` 的用户看到全量；配置了的普通用户只能看到自己角色节点及其按 `scope_depth` 展开的后代节点；角色节点全部失效时返回空结果，不会退回全量；
- 存量服务器的 `scope_node` 为空，过滤不生效，行为与旧版本一致；需要按地域/团队隔离 SSH 目标机时，再为服务器和角色填写相同编码的节点。
- 3.1.176 起 `ops.Credential` 同样声明 `SCOPE_FIELD = 'scope_node'`；凭据必须与服务器的认证类型和范围匹配后才能绑定，避免跨范围隐式复用。
- 3.1.184 起 `ops.SshOperationLog` 新增 `scope_node` 快照，`ops.0010` 迁移回填存量日志；服务器删除后，受限用户仍可按原范围查看保留的审计记录。

## 11. 后台内终端（3.1.52+）

服务器列表点击「终端」后，在后台打开新 Tab（`/static/layui/pages/server-terminal.html?id=<服务器ID>`），使用 xterm.js 提供交互式 Shell。该方案由 Django Channels Consumer + Paramiko 实现，入口是标准 ASGI `ProtocolTypeRouter`；代码不绑定 Daphne，任何支持 WebSocket 的 ASGI 服务器都可在同一端口同时提供 HTTP 与 WebSocket，不需要另起独立 WS 进程。3.1.194 起终端固定使用 xterm 深色画布，并在工具栏提示“在终端内输入命令、回车执行，命中黑名单会被拦截”；命令在回车时按整行校验，粘贴内容会先去除终端控制序列。

权限模型：**`server:terminal` 仅覆盖连接测试、单机执行与批量执行的按黑名单策略校验的命令；只有 `server:terminal_shell` 才授予完整交互 Shell**。票据 API 与 WebSocket Consumer 都强制校验 `server:terminal_shell`，前端列表的「终端」按钮也按该权限显示。

### 11.1 启动支持 WebSocket 的 ASGI 服务器

示例工程需配置 `ASGI_APPLICATION = 'myproject.asgi.application'` 与 `CHANNEL_LAYERS`（如 `channels.layers.InMemoryChannelLayer`）。Daphne 由 `[ops]` extra 提供，是默认示例；其它服务器需自行安装：

```bash
# Daphne（ops extra 默认提供）
daphne -b 0.0.0.0 -p 8000 myproject.asgi:application

# Uvicorn
uvicorn myproject.asgi:application --host 0.0.0.0 --port 8000

# Gunicorn + UvicornWorker
gunicorn myproject.asgi:application -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000

# Hypercorn
hypercorn myproject.asgi:application --bind 0.0.0.0:8000

# Granian
granian --interface asgi myproject.asgi:application --host 0.0.0.0 --port 8000
```

Gunicorn 默认 WSGI worker 与 uWSGI WSGI 模式**不支持**终端 WebSocket；uWSGI 的 WebSocket 插件不是本项目支持的部署路径。Django 原生 `runserver` 不提供 WebSocket；若在 `INSTALLED_APPS` 前置 `daphne`，Daphne 会覆盖 `runserver` 为 ASGI 模式，仅用于本地开发。生产环境放在反向代理后时，需确保代理转发 `Upgrade` / `Connection` 头。

**启动矩阵**（按启用的能力选择进程）：

| 能力 | 需要的进程 / 命令 | 备注 |
|------|------------------|------|
| 常规页面、服务器管理、批量执行、日志查看 | `python manage.py runserver`（开发）或任意 ASGI/WSGI 服务器 | 不涉及 WebSocket |
| 后台交互终端（SSH） | Daphne / Uvicorn / Hypercorn / Granian / Gunicorn + UvicornWorker 启动 `myproject.asgi:application` | 任选支持 WebSocket 的 ASGI 服务器，同端口提供 HTTP + WS；终端 SSH 由 Channels Consumer + Paramiko 建立，不需要另起独立 WS 进程 |
| ARQ 定时任务 | 另起 `python -m arq myproject.arq_worker.WorkerSettings` | worker **只负责定时任务**，需与 Web 进程并行常驻；项目没有 `myproject/arq_worker.py` 时按第 9.4 节创建，否则定时任务不会执行 |
| 旧 webssh 独立服务 | **不需要** | `/webssh/` 代理路由与 `webssh` 依赖已在 3.1.53 移除，不再启动 |

同时启用终端与定时任务时：ASGI Web 进程与 arq worker 各起一个进程、互不替代。

### 11.2 架构与数据流

```text
浏览器 xterm.js -> WebSocket /ws/ops/ssh/<id>/ -> Channels Consumer -> Paramiko -> SSH
```

1. 浏览器先 `POST /admin/api/ops/servers/<id>/terminal-ticket/`（需 `server:terminal_shell` 权限且服务器在数据范围内）申请票据；票据默认 60 秒有效（`LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS`，钳制 30–3600）且**一次性消费**，缓存值绑定 `user_id`、`server_id`、`cols`、`rows`、`exp` 与签发票据时的生效角色快照。
2. 响应只返回 `ticket`、`ws_url` 等字段，不含 `host`、`username`、`password` 或 `private_key`；`LAYUIX_OPS_TERMINAL_WS_BASE_URL` 留空时默认使用当前请求的 host 与协议（HTTP 对应 `ws://`，HTTPS 对应 `wss://`）生成 `ws(s)://<当前主机>/ws/ops/ssh/<server_id>/?ticket=<ticket>`，与页面共用 Daphne 的同一端口；也可用 `LAYUIX_OPS_TERMINAL_WS_BASE_URL` 覆盖基址。
3. WebSocket 握手缺少 `Origin` 头时直接拒绝（close 1008）；随后 Consumer 消费票据：3.1.54 起以缓存 `add` 写入 `<cache_key>:consumed` 原子占位（TTL 覆盖票据剩余有效期），成功者才删除原票据键，冲突或缓存异常一律拒绝，防止并发握手重放；之后恢复角色快照、复核 `server:terminal_shell` 与服务器数据范围。
4. 服务端通过 `Server.get_ssh_client()` / `resolve_credentials()` 解析凭据并建立 SSH 连接；凭据只在服务端解析，前端只收发 Base64 编码的 `input` / `resize` / `output` 消息，无法传入凭据。连接最长存活 `LAYUIX_OPS_TERMINAL_MAX_SECONDS` 秒（默认 3600）。
5. 审计记录命令 `<interactive shell> | input: ...`，输入 transcript 经脱敏后仅保留最近 4000 字符；输出摘要仍按 `LAYUIX_OPS_AUDIT_OUTPUT_LIMIT` 截断，不写完整票据。
6. 浏览器终端页使用包内本地 xterm 资源：`/static/layui/lib/xterm/xterm.js`、`xterm.css` 与 `/static/layui/lib/xterm/addon-fit.js`；部署时需确保这些静态文件随 `collectstatic` 发布，无需公网 CDN。

### 11.3 Origin 校验与跨域

WebSocket 握手时，**缺少 `Origin` 头直接拒绝**；同源请求按主机名放行（页面与 WebSocket 由同一 Daphne 进程在同一端口提供）。其余 Origin 默认拒绝；确需跨域部署时，显式配置：

```python
LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS = (
    'https://admin.example.com',
    'https://ops.example.com',
)
```

该配置支持逗号分隔字符串或字符串序列，元素为完整 Origin（scheme + host + port），修改后需重启 Daphne 进程。同源放行不会读取此配置，不要用它替代票据鉴权、权限与数据范围校验。

### 11.4 权限注册与升级

运行 `python manage.py init_menu` 会幂等注册「完整终端」按钮权限 `server:terminal_shell`；`example/menus.json` 已同步该条目。既有角色不会自动获得新权限，升级后管理员需在「角色管理」中重新分配 `server:terminal_shell`。未分配该权限的账号仍可使用 `server:terminal` 执行按黑名单策略校验的命令，但无法申请完整 Shell 票据。

### 11.5 旧兼容入口移除

旧独立终端跳转入口及配套系统配置**已移除，3.1.53 起不再保留兼容入口**。升级请注意：

1. 运行 `python manage.py init_menu` 幂等注册 `server:terminal_shell` 按钮权限；既有角色不会自动获得新权限，管理员需在「角色管理」中重新分配。
2. 后台终端 WebSocket 必须以支持 WebSocket 的 ASGI 服务器启动（见 11.1 节）；Django 原生 `runserver` 不提供终端 WebSocket。
3. 终端页使用包内本地 xterm 资源：`/static/layui/lib/xterm/xterm.js`、`xterm.css`、`addon-fit.js`；不依赖公网 CDN，正式部署请执行 `collectstatic` 并托管 `STATIC_ROOT`。

## 12. 3.1.59 安全配置与代码结构

### 12.1 AI Base URL 私网限制

`LAYUIX_AI_ALLOW_PRIVATE_BASE_URL` 默认 `False`。`django_layuix/ai/views.py` 在保存 AI 模型配置与发起请求前都调用 `_validate_ai_base_url()`：只允许 `http` / `https`，拒绝控制字符、引号，拒绝解析到私网、回环、链路本地、保留、组播、未指定地址及云元数据（含 IPv4-mapped / 6to4）的地址。

本机或容器联调需要 `http://127.0.0.1:8080/v1` 时，才显式设置 `LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True`；该开关只放开 IP 段检查，协议与字符校验始终生效，**仅供测试用途**，生产环境不要开启。正式部署保持默认即可，AI 服务应是公网可达地址。

### 12.2 客户端 IP 与代理信任

`LAYUIX_TRUST_X_FORWARDED_FOR` 默认 `False`，`LAYUIX_TRUSTED_PROXY_IPS` 默认 `()`（空）。操作日志中间件 `rbac/middleware.py:_get_client_ip()` 只有同时满足「开关闭合为 True」且 `REMOTE_ADDR` 命中代理白名单时，才取 `X-Forwarded-For` 首段，并校验其为合法 IP；否则一律用 `REMOTE_ADDR`。登录失败限流同样默认不采信 XFF。只有确实部署在反向代理之后，才开启开关并填写代理出口 IP，切勿把公网入口加入白名单。

### 12.3 iframe 与 X-Frame-Options

后台菜单页使用同源 iframe。官方场景模板与示例工程保留 `django.middleware.clickjacking.XFrameOptionsMiddleware`，并设置 `X_FRAME_OPTIONS = 'SAMEORIGIN'`；无需再移除中间件。跨站嵌入才需要 `LAYUIX_IFRAME_CROSS_ORIGIN=True`，并自行评估点击劫持风险。

### 12.4 ops 视图拆分与依赖

- `ops/views.py` 已按职责拆分为 `server_views.py`（服务器 CRUD / 日志查看 / 终端票据）、`command_views.py`（单机与批量执行）、`audit_views.py`（SSH 审计）、`credential_views.py`（凭据）、`scheduled_views.py`（定时任务）、`monitor_views.py`（监控平台）及 `common_views.py`（通用 helper）；命令安全校验、审计脱敏、终端 transcript 掩码集中到 `ops/security.py`。`views.py` 现在只做 import / re-export，`urls.py`、ARQ worker 与既有测试从 `ops.views` 导入的名称和 `mock.patch` 补丁点保持不变。
- 插件依赖校验的重复「缺少依赖」提示已修复，`validate_plugin_metadata()` 不再对同一依赖重复追加错误。
- `arq` 已在 `pyproject.toml` 的 `ops` / `all` extras 中声明并写入 `uv.lock`，`pip install django-layuix[ops]` / `[all]` 会安装该依赖，无需额外手动安装。
