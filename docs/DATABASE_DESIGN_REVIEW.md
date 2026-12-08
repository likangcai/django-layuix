# 数据库设计评估：LayuixUser 中间表与当前 schema

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-08

## 1. 结论（TL;DR）

【判断】**LayuixUser 中间表不必要，不建议做**。它只解决"宿主 makemigrations 污染"一个文档层问题，却引入 1:1 回填、JWT 失效、JOIN 成本与 CASCADE 归属变更等真实风险。
【事实】当前 schema 基础扎实：34 张表统一 `sys_` 前缀、统一 `create_time`/`update_time` 命名，所有外键均有索引，无表超过 21 列。
【处理】本次仅实施 2 项低风险索引优化（无数据迁移）；其余 4 项改进因需数据迁移或改变语义，列为建议不擅自执行。

## 2. LayuixUser 中间表评估

### 2.1 它解决什么

【事实】当前 `rbac/models.py` 有 11 处外键指向 `settings.AUTH_USER_MODEL`（行号：247 `AuthToken.user`、439 `OperationLog.user`、733 `TenantMembership.user`、806 `OAuth2AuthorizationCode.user`、904 `OAuth2Token.user`、951 `OAuth2DeviceCode.user`、1025 `BatchTask.owner`、1209 `PositionAssignment.changed_by`、1256/1260 `PositionChangeRequest.applicant/approver`、1292 `PositionChangeAttachment.uploaded_by`）。宿主切换 `AUTH_USER_MODEL` 时，`makemigrations` 会把这些外键变更写入**宿主项目的迁移目录**。

【判断】这是**开发期产物**，不影响运行期正确性，也不影响库使用者（库要求 `AUTH_USER_MODEL` 固定指向 `UserProfile`）。

### 2.2 它引入什么新问题

| 问题 | 证据 | 影响 |
|---|---|---|
| JWT 失效 | `token_auth.py` 用 `user.id` 签发/校验 JWT 并作缓存键 | 换 ID 后所有存量令牌失效 |
| 回填风险 | 需 `RunPython` 按现有 `user_id` 回填 11 列 | 可空行无法回填；CASCADE 归属变化 |
| JOIN 成本 | 每次权限判定多一次 1:1 JOIN | `permissions.py`/`engine.py` 的 `user.roles.has_perm` 路径变长 |
| 循环依赖 | `UserProfile.roles/department/positions` 定义在用户模型上 | 中间表与用户模型职责重叠 |

### 2.3 决策

【决策】不做。维持 `docs/INTEGRATION_DECISIONS.md` D-03 的"延后"结论。若未来列入 3.x，需先解决 JWT 兼容与 1:1 回填方案。

## 3. 当前 schema 合理性核查

### 3.1 符合规范的部分

- **命名一致**：34 张表全部 `sys_` 前缀；时间字段全部 `create_time`/`update_time`（无 `created_at` 混用），符合 design-db "一个项目只能选一种审计风格"
- **外键索引完整**：脚本扫描 34 个模型，所有 `many_to_one` 字段均被 Django 自动索引或显式索引覆盖，无遗漏
- **表宽度合理**：最大 `UserProfile` 21 列（含 `AbstractUser` 继承字段），无超过 50 列的表
- **组合索引充分**：软删除表普遍以 `deleted_at` 为索引首列（如 `idx_oplog_deleted_status_time`），符合最左前缀原则
- **迁移递增**：`0001`~`0008` 递增，新增字段均用增量迁移，未修改历史迁移

### 3.2 已确认的改进点

| 编号 | 问题 | 证据 | 处理 |
|---|---|---|---|
| DB-01 | `TenantMembership` 高频查询 `filter(user, status, is_default)` 缺对应组合索引；唯一约束 `(tenant,user)` 的 user 非左前缀 | `enterprise.py:65/93` 查询模式 vs `models.py:745-749` 约束 | ✅ 本次加 `idx_tenant_mem_user_st_default` |
| DB-02 | `AuthToken` 查询 `filter(user).order_by('-issued_at')`，现有索引不含 `issued_at`，需 filesort | `views.py:844` vs `models.py:275-278` | ✅ 本次加 `idx_auth_token_user_issued` |

### 3.3 需数据迁移、本次不做的高成本项

| 编号 | 问题 | 证据 | 建议 |
|---|---|---|---|
| DB-03 | `Menu.catalog_key` 为 `unique=True` 且带软删除，软删后同名 catalog_key 无法重建 | `models.py:43-46` + `62` | 改为 `UniqueConstraint(fields=['catalog_key','deleted_at'])` 或软删时置 NULL；需清洗存量数据 |
| DB-04 | "同类型同租户唯一默认模板"仅靠应用层 `_clear_default_template` 保证 | `views.py:1207-1220` | 加条件唯一约束 `condition=Q(is_default=True)`；需先清洗重复数据 |
| DB-05 | `TenantMembership.is_default` 无 DB 约束却被当作默认租户依据 | `enterprise.py:66` | 加条件唯一约束 `condition=Q(is_default=True, status=True)`；需数据清洗 |
| DB-06 | `theme` 用中文值（`choices=[('默认浅色','默认浅色')]`）；`OperationLog.status` 用 `IntegerField` 而非 `BooleanField`；`Region.sort` 用 `BigIntegerField` | `models.py:383-387/447/1326` | 统一为机器码 + 合适类型；需数据迁移，影响前端 |

【判断】DB-03~DB-06 都有真实收益，但都需要数据迁移或改变对外语义，属于"需要用户确认的破坏性变更"，不擅自执行。

## 4. 本次实施的改动

- 新增迁移：`0009_index_optimizations.py`
- `TenantMembership` 加索引 `(user, status, is_default)`
- `AuthToken` 加索引 `(user, -issued_at)`
- 无数据迁移、无字段类型变更、无语义变更

## 5. 验收标准

- `makemigrations --check --dry-run` 无输出
- 迁移 `0009` 可在空库与已有库上正常应用
- 现有测试全部通过
