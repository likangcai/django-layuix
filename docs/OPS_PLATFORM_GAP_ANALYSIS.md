# 运维平台对标差距分析

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-08

## 1. 结论（TL;DR）

【事实】用户提供了 5 个参考项目链接：AdminSet、Spug、OpsAnt、Orion、Rancher。本次逐一核对官网/README 的真实功能清单，并与 django-layuix 2.4.98 的 `ops` 实现做对比。
【判断】这些项目全是**独立运维平台**（Spug 4.0、Orion、Rancher 是完整产品），而 django-layuix 是 **Django Admin 主题库 + 轻量扩展**。不应把它们的全部能力搬进主题库；应只吸收与"轻量 Admin 扩展"定位相符的高频能力。
【风险】核对中发现一处**真实安全隐患**：`ops_server.password` 与 `private_key` 明文存储（见 3.1），优先级高于任何新功能。

## 2. 参考项目真实能力（来自官方 README/官网）

| 项目 | 官方描述的核心能力 | 技术栈 |
|---|---|---|
| AdminSet | CMDB 资产管理、自动化配置、作业调度、监控系统（MySQL 存监控数据）、工单系统、WebSSH、RBAC | Django 4.2 / Python 3.12 |
| Spug | 主机分组管理/批量在线执行/在线终端、文件管理与分发、构建部署（审核/灰度/回滚）、流水线（参数/构建/远程命令/通知节点）、任务计划(cron/interval)、配置中心(KV/text/json)、监控中心(站点/端口/进程/ping/脚本)、告警中心(邮件/微信/钉钉/飞书)、凭据管理、LDAP+MFA | Python 3.8+ / Django 4.2 / React |
| OpsAnt | 多云管理、云原生运维平台（该仓库主要是 Docker 部署项目，源码在 opsant-backend/opsant-frontend 子项目） | Django + Vue |
| Orion (orion-ops) | 机器管理/监控报警、Web 终端（**录屏回放**、强制下线、监视）、WebSftp（**断点续传**、批量上传下载）、批量执行、调度任务、环境隔离、环境变量（properties/json/yml/xml 占位符替换）、应用构建发布、流水线、操作日志全记录 | SpringBoot / Vue |
| Rancher | 企业级 Kubernetes 多集群管理、容器工作负载、多团队集群隔离、应用商店、集成 Prometheus 监控 | Go / Kubernetes |

【事实】Rancher 属于数据中心级 K8s 管理平台，与本项目定位不在同一量级，仅作为"监控平台跳转列表"中的一个可配置目标，不作为功能对标对象。

## 3. 差距分析

### 3.1 🔴 安全隐患（应优先处理）

【事实】`django_layuix/ops/models.py:Server` 中：

```python
password = models.CharField(max_length=500, blank=True, default='', verbose_name='密码')
private_key = models.TextField(blank=True, default='', verbose_name='私钥')
```

两者**明文入库**。而 Spug 有独立"凭据管理"、Orion 有"凭据集中存放 + 共享"。
【判断】这是当前 ops 模块最值得先修的问题，优先级高于新增任何功能。
【建议】最小方案：用 `cryptography.Fernet`（项目已依赖 `cryptography>=42`）做字段级加解密，提供 `set_password()`/`get_password()` 接口，API 返回永远脱敏；兼容存量明文（读取时识别是否为 Fernet 密文，是则解密，否则原样返回）。

### 3.2 值得补的轻量高频能力

| 能力 | 参考来源 | 当前状态 | 建议 |
|---|---|---|---|
| 凭据管理 | Spug / Orion | 无独立凭据，密码绑在 Server 行上 | 新建 `Credential` 模型（密码/私钥/证书），Server 改为外键引用；可与 3.1 合并做 |
| 批量命令执行 | Spug / Orion / AdminSet | 只有单机 `server_exec` | 扩展为多 Server ID 并发执行，复用已有 `get_ssh_client()`；执行历史落库 |
| 定时任务 | Spug / Orion / AdminSet | 无 | 基于已有 `django-Q`/Celery 集成点扩展 cron 执行命令；需评估部署依赖 |
| 操作审计 | Orion「操作日志全记录」 | 有 RBAC `OperationLog`，但 SSH 命令执行未接入 | 把 `server_exec` / 批量执行写入 OperationLog |

### 3.3 不建议搬入的能力

| 能力 | 来源 | 理由 |
|---|---|---|
| 流水线编排 / 灰度发布 / 回滚 | Spug / Orion | 独立发布平台的核心，实现成本远超"Admin 扩展"定位 |
| K8s 多集群管理 / 应用商店 | Rancher | 完全不同量级；作为可跳转的外部平台即可 |
| Web 终端录屏回放 / 断点续传 | Orion | 需额外存储与前端播放器，属于堡垒机范畴 |
| 工单系统 | AdminSet | 属于 ITSM，与本项目业务域不同 |
| 配置中心(KV/JSON) | Spug | RBAC 已有 `SystemConfig`，避免重复造轮子 |

### 3.4 监控平台集成的再核对

【事实】2.4.98 已实现的 `MonitorPlatform`（11 类预置 + 连通性探测 + 一键跳转）与参考项目的"监控"不是同一层：
- Spug/Orion 的监控中心是**自建采集**（站点/端口/进程/ping/脚本）
- 我的实现是**外部平台导航 + 探测**，不做数据采集

【判断】这个定位差异是合理的——避免与 Prometheus/夜莺等重复造轮子。文档 `OPS_AI_INTEGRATION.md` 已标注该边界。

## 4. 建议优先级

| 优先级 | 项 | 是否需数据迁移 | 是否需用户决策 |
|---|---|---|---|
| P0 | Server 凭据加密（3.1） | 需（存量明文转密文） | 否（安全修复，建议直接做） |
| P1 | 凭据管理独立模型（3.2 第一项） | 需 | 是（是否改变 Server 数据结构） |
| P1 | 批量命令执行 + 审计（3.2 第二、四项） | 否（新增执行记录表） | 是（并发上限、超时策略） |
| P2 | 定时任务（3.2 第三项） | 否 | 是（依赖 Celery 还是 django-Q） |

## 5. 待确认

- 【待确认】是否按 P0→P1→P2 顺序实施？还是只做 P0 安全修复？
- 【待确认】凭据加密密钥来源：环境变量（推荐）还是自动生成并落盘？后者需明确密钥文件位置与备份责任。
- 【待确认】批量执行的并发上限与超时策略。
- 【待确认】定时任务依赖 Celery 还是 django-Q（项目两者都已集成，需选一个作为 ops 默认）。

## 6. 相关文档

- 当前实现说明：`OPS_AI_INTEGRATION.md`
- 数据库设计核查：`DATABASE_DESIGN_REVIEW.md`
