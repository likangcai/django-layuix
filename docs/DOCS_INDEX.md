# 文档索引与有效性说明
作者：影子（Yingzi）　版本：v2.24　日期：2026-12-11

## 1. 结论（TL;DR）
1. 当前项目版本为 3.1.60；判断功能是否已实现，以 `CHANGELOG.md`、本索引和对应专项指南为准。
2. 1.11.0 路线图中的 M-00～M-05、S-01、S-02、S-04 均已落地；页面上看不到部分功能，不是代码缺失，而是旧库通过普通 `init_menu` 升级时未补注册新菜单与权限。1.11.13 已修复该初始化缺口。
3. 历史评审、旧版升级说明、过期快速上手与路线图文档已删除（可从 Git 历史恢复），不再作为当前能力依据。
4. 新增功能说明只更新专项指南与 `CHANGELOG.md`，不再复制大段历史评审内容。
5. 文档中的文件名（如 `CONFIG_REFERENCE.md`）均以本索引所在的 `docs/` 目录为基准；`CHANGELOG.md` 保留历史原文中的 `docs/` 前缀作为史实，不作为当前路径规范。

## 2. 当前权威文档（3.1.60）

| 文档 | 状态 | 用途 |
|---|---|---|
| `CHANGELOG.md` | 权威 | 版本变更、已实现能力、破坏性变更 |
| `TOKEN_AUTH_GUIDE.md` | 权威 | Token 认证、设备维度、写接口强制 Token、过期清理 |
| `PERMISSION_SYSTEM_GUIDE.md` | 权威 | RBAC 权限总体能力与边界 |
| `RBAC3_GUIDE.md` | 权威 | 角色继承、SSD/DSD、约束与强制鉴权 |
| `ABAC_GUIDE.md` | 权威 | ABAC 表达式、行级/字段级过滤、命中日志有界（200）与调试接口 |
| `DATA_MANAGEMENT_GUIDE.md` | 权威 | 字典、部门、岗位、地区、会员等级、职级 |
| `DATA_DICTIONARY_GUIDE.md` | 权威 | 数据字典与字段口径 |
| `MENU_EXTENSION_GUIDE.md` | 权威 | 菜单扩展与前后台可见性 |
| `../deliverables/product-strategy/需求池判定与版本策略-2026-12-01.md` | 权威 | 31 项需求分类、版本策略与待确认边界 |
| `ASYNC_TASK_EXAMPLES.md` | 权威 | Celery / django-Q 集成与批量进度反馈示例 |
| `SPA_ROUTE_GENERATION.md` | 权威 | Vue Router 动态路由生成示例 |
| `PLUGIN_TEMPLATE_REPOSITORY.md` | 权威 | 官方插件模板仓库约定 |
| `MULTI_TENANT_GUIDE.md` | 权威 | 多租户模型、上下文与隔离边界（无首租户回退、消息接口无租户上下文 403） |
| `OAUTH2_GUIDE.md` | 权威 | OAuth2 + OIDC 服务端接入与流程（公开客户端强制 PKCE、discovery/JWKS/id_token/RS256） |
| `DJANGO_Q_INTEGRATION.md` | 权威 | django-Q 任务与监控页集成；批量任务页为卡片网格列表，`/batch-tasks/update/` 按 `(tenant_key, task_key)` upsert（见 CHANGELOG 2.4.84、3.1.24） |
| `CHANNELS_PERMISSION_GUIDE.md` | 权威 | Channels 握手鉴权与权限复核 |
| `MESSAGE_PUSH_GUIDE.md` | 权威 | 消息推送渠道配置（请求头/JSON 正文左右输入）、`body_json` 示例、SSRF/重定向防护、API 与发送记录 |
| `FRONTEND_COMPONENT_GUIDE.md` | 权威 | 设计 token、公共表格/弹窗、虚拟表格与分页 |
| `I18N_GUIDE.md` | 权威 | 语言切换、中英文前端字典、`I18N.zhToEn` 源文案层、菜单多语言与 API 双向翻译（需与 `i18n.js` 及 `locale/` 同步） |
| `RELEASE_GUIDE.md` | 权威 | Tag 触发测试、构建与 PyPI 发布 |
| `COMPATIBILITY.md` | 权威 | Python/Django 支持矩阵 |
| `HOME_QUICK_LINKS_GUIDE.md` | 权威 | 首页快捷链接配置 |
| `THEME_SYSTEM_GUIDE.md` | 权威 | 浅色/深色/高对比度三套主题；主题编辑器与 UserProfile 偏好需 RBAC，主题-only 仅本地切换 |
| `FRONTEND_MENU_GUIDE.md` | 权威 | 前后台菜单可见性 |
| `INTEGRATION_GUIDE.md` | 权威 | 认证桥接、DRF/Ninja 适配器 |
| `INSTALLATION_TIERS.md` | 权威 | 三级安装模型（主题-only/核心 RBAC/完整套件）与各层职责边界 |
| `CONFIG_REFERENCE.md` | 权威 | 全部配置项清单、默认值、来源与优先级规则 |
| `../django_layuix/settings_templates/README.md` | 权威 | 分场景 settings 模板（主题/RBAC/ops/ai/all）使用说明 |
| `CONFIG_PRIORITY_DESIGN.md` | 历史参考 | 配置优先级两方案对比；当前权威口径以 `CONFIG_REFERENCE.md` 1.1 节为准 |
| `OPS_AI_INTEGRATION.md` | 权威 | AI 独立 App、提示词/Skill/MCP、运维监控平台集成配置、后台内终端（Channels/Daphne WebSocket） |
| `PLUGIN_GUIDE.md` | 权威 | 插件注册、菜单/API、热插拔与依赖治理 |
| `AJAX_ADMIN_GUIDE.md` | 权威 | AJAX Admin 增强能力 |
| `FRONTEND_SDK_GUIDE.md` | 权威 | 前后端分离权限 SDK |

## 3. 历史归档

历史评审、旧版升级说明、过期路线图与快速上手文档已删除（可从 Git 历史恢复）；当前能力以第 2 节权威文档与 `CHANGELOG.md` 为准。

## 4. 历史路线图落地状态（已归档）

| 编号 | 功能 | 当前状态 | 菜单/权限情况 |
|---|---|---|---|
| M-00 | 文档口径纠偏 | 已落地 | 文档类，无需菜单/权限 |
| M-01 | 高对比度独立主题 | 已落地 | 主题入口，非菜单项 |
| M-02 | API 中文文案英文化 | 已落地 | 复用既有权限码 |
| M-03 | 设备维度 Token 管理页 | 已落地 | 菜单“访问令牌”，权限 `token:view`，按钮 `token:delete` |
| M-04 | 过期 Token 定时清理 | 已落地 | 管理命令/Celery 任务，无独立菜单 |
| M-05 | 调岗审批流与附件 | 已落地 | 菜单“调岗审批”，权限 `position_change:view/add/approve` |
| S-01 | 职级管理独立实体 | 已落地 | 菜单“职级管理”，权限 `job_level:view/add/edit/delete` |
| S-02 | 任职历史批量导出 | 已落地 | 用户页“任职记录”弹窗入口，复用 `user:view` |
| S-03 | 原计划项 | 已取消 | 路线图已标注取消 |
| S-04 | Django `<7` 上限 | 已落地 | 兼容性配置，无菜单/权限 |
| C-01 | Vue/React Router SSR 预取示例 | 未实现 | 未排期（原 1.12.0 候选池编号，项目未发布 1.12.0） |

### 4.1 为什么有些功能页面上看不到
M-03、M-05、S-01 的代码、页面和权限声明早已存在，但旧库执行普通 `init_menu` 时，只要检测到“权限管理”菜单已存在就会跳过 `_init_menus()`；后续补齐函数又没有覆盖这三个新菜单。因此老库升级后菜单和权限不会落库，管理员也看不到入口。

1.11.13 已新增 `_ensure_111_menus()`，普通 `init_menu` 也会幂等补齐：

- 菜单：调岗审批、职级管理、访问令牌
- 页面权限：`position_change:view`、`job_level:view`、`token:view`
- 按钮权限：`position_change:add/approve`、`job_level:add/edit/delete`、`token:delete`
- 同步把新菜单授权给管理员角色

当前开发库已执行普通 `init_menu`，上述菜单、权限和管理员授权均已确认存在。

## 5. 当前边界（截至 3.1.60）

| 项 | 状态 | 说明 |
|---|---|---|
| 繁体中文 | 明确不做 | `name_zh_hant` 字段已移除 |
| 日语 | 未实现 | 需扩展菜单字段与前端字典 |
| 多租户隔离 | 已实现 | 租户/成员模型、租户上下文、切换 API 与“系统管理 → 租户管理”页面，见 `MULTI_TENANT_GUIDE.md` |
| 批量任务进度 | 已实现 | `/batch-tasks/` 进度 API 与“系统管理 → 批量任务”管理页，见 `DJANGO_Q_INTEGRATION.md` |
| OAuth2 / OpenID Connect 服务端 | 已实现 | OAuth2 全流程 + OIDC discovery、JWKS、RS256 `id_token`、密钥轮换，并提供 OAuth2/OIDC 管理界面，见 `OAUTH2_GUIDE.md` |
| 插件热插拔与运行时卸载 | 已实现 | 纯 Python 插件支持模块级安装/加载/重载/卸载；模型或 `INSTALLED_APPS` 变更分阶段迁移/重启，见 `PLUGIN_GUIDE.md` |
| 网格/小区级地区数据 | 明确不做 | 1.10.77 已取消，当前到村/社区级 |
| Vue/React Router SSR 预取示例 | 未实现 | C-01，未排期（原 1.12.0 候选池编号，项目未发布 1.12.0） |

## 6. 去重原则

- 同一能力只在一个专项指南中维护详细说明；其他文档只保留链接。
- 历史评审报告不回头改写历史事实，过期文档直接删除（可从 Git 历史恢复）。
- `CHANGELOG.md` 与本文档是当前状态的唯一权威口径。
- README 的详细文档索引链接本文件，不再重复列出历史评审报告。
