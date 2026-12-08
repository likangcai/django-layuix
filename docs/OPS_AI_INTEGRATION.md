# 运维监控与 AI 能力集成指南

作者：影子（Yingzi）　版本：v1.1　日期：2026-12-08

## 1. 结论（TL;DR）

【事实】2.4.98 起：AI 能力从 `django_layuix.ops` 拆为独立 `django_layuix.ai` App（`db_table` 保持 `ops_ai_model_config`，**零数据迁移**）；新增监控平台集成（11 类预置模板 + 连通性探测）；新增提示词/Skill/MCP 客户端配置。

【判断】`ai` 可单独启用（只需 `openai` 依赖），无需 `ops`（paramiko/webssh）；`ops` 中 AI 相关 import 全部 re-export 保持向后兼容。

## 2. AI 独立 App

### 2.1 启用方式

```python
INSTALLED_APPS = [
    'django_layuix',
    'django_layuix.rbac',
    'django_layuix.ai',      # 新增：AI 能力（模型配置/日志分析/提示词/Skill/MCP）
    # 'django_layuix.ops',   # 可选：服务器管理（需要 paramiko/webssh）
    ...
]
```

```bash
pip install django-layuix[ai]     # 只装 openai 依赖
```

### 2.2 兼容性

- 【事实】物理表 `ops_ai_model_config` 未改名、未重建；已有 AI 配置原样保留
- 【事实】`from django_layuix.ops.models import AIModelConfig` 仍可用（re-export）
- 【事实】旧 API `/admin/api/ops/ai/config/*` 保留；新 API `/admin/api/ai/config/*` 为权威入口
- 【迁移】`ai.0001_initial` 为 state-only 迁移（`SeparateDatabaseAndState`），不执行 DDL

## 3. AI 能力配置

页面：`/static/layui/pages/ai-capabilities.html`（从 AI 配置页可跳转）

| 能力 | 模型 | API | 说明 |
|---|---|---|---|
| 提示词 | `PromptTemplate` | `/api/ai/prompts/` | 支持 `{{变量}}`，`/render/` 端点预览渲染结果 |
| Skill | `SkillDefinition` | `/api/ai/skills/` | 技能提示词 + JSON 配置 + 启停 |
| MCP 客户端 | `MCPServer` | `/api/ai/mcp-servers/` | STDIO 命令 / HTTP URL、请求头、环境变量、超时 |

【事实】三类资源共用 CRUD 实现（`ai_resource_list/save/delete`），权限码沿用 `ai_config:view/edit/delete`。

## 4. 运维监控平台集成

页面：`/static/layui/pages/monitor.html`（运维管理菜单）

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

【事实】健康检查只发 GET 请求到用户配置的 URL + path，不执行脚本、不解析响应体为代码；URL 由管理员在后台配置，属于信任输入。
【边界】本功能是**配置跳转与连通性探测**，不采集指标、不存储监控数据；深度集成需使用各平台原生 API。

## 5. API 清单

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/admin/api/ai/config/list/` | AI 模型配置列表 |
| GET/POST/DELETE | `/admin/api/ai/prompts/`、`/skills/`、`/mcp-servers/` | AI 资源 CRUD |
| POST | `/admin/api/ai/prompts/<id>/render/` | 提示词变量渲染 |
| GET | `/admin/api/ops/monitor/list/` | 监控平台列表 |
| POST | `/admin/api/ops/monitor/save/` | 保存监控平台 |
| DELETE | `/admin/api/ops/monitor/<id>/delete/` | 删除监控平台 |
| POST | `/admin/api/ops/monitor/<id>/check/` | 连通性探测 |

## 6. 数据库设计说明

- `ai_prompt_template`、`ai_skill_definition`、`ai_mcp_server`：`code` 唯一、启用状态索引、JSON 配置字段
- `ops_monitor_platform`：`code` 唯一、`(is_active,category)` 组合索引、记录最近检查结果
- 【事实】拆 App 未新增数据迁移：AI 物理表沿用原名，ops 迁移中的 DeleteModel 与 ai 迁移的 CreateModel 均为 state-only，不执行 DDL
