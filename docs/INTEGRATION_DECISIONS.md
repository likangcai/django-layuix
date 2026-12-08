# django-layuix 集成兼容性决策清单

作者：影子（Yingzi）　版本：v1.1　日期：2026-12-08

## 1. 结论（TL;DR）

【事实】外部审查提出 5 类问题和 4 项架构建议。截至 2.4.94，D-01（主题-only 模式）与 D-02（存量用户迁移）已完成实现；D-03（`LayuixUser` 中间表）经评估结论为"延后"；D-04（UserProfile related_name）按决策不改模型。

【判断】4 项决策均已有明确结论，无遗留待确认项。唯一需要后续跟进的是 D-03 若列入 3.x 路线图时的重新评估。

## 2. 已处理项（工程修复）

| 编号 | 级别 | 问题 | 处理 |
|---|---|---|---|
| F-01 | 高 | `0001_initial.py` 残留 `replaces`（30 个从未发布的旧迁移），已有库 loader 剔除 0001 导致 `InconsistentMigrationHistory` | 删除 `replaces`；加测试防回归；迁移图一致性验证通过 |
| F-02 | 中 | `OperationLog.user` FK 无 `related_name`，与宿主同名模型默认反向名冲突 | 加 `related_name='+'`；新增递增迁移 `0008` |
| F-03 | 中 | `UserProfile(AbstractUser)` 与宿主自建用户模型 E304 冲突 | 不改模型（破坏性）；在 `INTEGRATION_GUIDE.md` 明确"二选一，不共存"边界 |

## 3. 决策项（均已定稿）

### D-01：主题-only 安装模式（✅ 已实现）

【决策】不拆包；README 增加"主题-only 模式"配置段落；`LAYUI_CONFIG` 新增 `theme_only=True` 显式开关。兼容处理简单——`theme_only` 是普通字典键，旧配置无此键时走原逻辑，零破坏。

【实现】
- `django_layuix/admin.py`：`theme_only=True` 时 `each_context()` 不查询 `SystemConfig` 表，直接用 settings 配置
- `django_layuix/templatetags/layui_tags.py`：`_get_db_config()` 同样跳过 DB 查询
- `README.md`：快速开始新增主题-only 安装示例
- 测试：`test_theme_only_skips_db_config_lookup` 用 mock 验证不查库

【边界】主题-only 模式不提供 RBAC 菜单、访问令牌、消息推送、组织人事等页面；后续需要时再加入 `django_layuix.rbac` 并按标准配置设置 `AUTH_USER_MODEL`。

### D-02：存量用户数据迁移工具（✅ 已实现）

【决策】文档化 SQL 模板 + 提供 `import_auth_users` management command；命令必须支持密码哈希原样迁移与角色映射。

【实现】
- `django_layuix/rbac/management/commands/import_auth_users.py`：
  - 从宿主旧用户表导入用户到 `sys_user`
  - `password` 字段直接拷贝（不调用 `set_password`），旧系统密码哈希继续可用
  - `--role` 给所有用户绑定角色；`--role-map 'is_staff=editor'` 按源表字段映射角色
  - `--source-table`、`--username-column` 做标识符白名单校验，防止 SQL 注入
  - `--dry-run` 预览、`--skip-existing` 跳过已存在用户
- `INTEGRATION_GUIDE.md` 第 10.1 节：命令用法 + 手写 SQL 模板（含 NOT NULL 列处理）
- README 命令表与各命令用法段同步
- 测试：`test_import_auth_users_preserves_password_hash_and_maps_role` 验证哈希原样迁移与角色绑定

【事实】`phone`、`create_time` 等 NOT NULL 列由模型默认值填充；手写 INSERT ... SELECT 时需显式给值（MySQL 严格模式不隐式套默认值）。

### D-03：`LayuixUser` 中间表重构（⏸ 延后，不建议本期做）

【事实】当前 `rbac/models.py` 有 11 处外键指向 `settings.AUTH_USER_MODEL`（`AuthToken.user`、`OperationLog.user`、`TenantMembership.user`、`OAuth2AuthorizationCode.user`、`OAuth2Token.user`、`OAuth2DeviceCode.user`、`BatchTask.owner`、`PositionAssignment.changed_by`、`PositionChangeRequest.applicant/approver`、`PositionChangeAttachment.uploaded_by`）。宿主切换 `AUTH_USER_MODEL` 时，`makemigrations` 会把外键变更写入宿主项目迁移目录，污染宿主代码库。

【评估结论】
- **收益**：仅消除宿主 makemigrations 污染
- **成本**：覆盖全部用户 API 与权限判定的 C 类重构。`token_auth.py` 用 `user.id` 签发/校验 JWT 并作缓存键；`permissions.py`/`engine.py` 依赖 `user.roles.has_perm`；`views.py`、`enterprise.py`、`middleware.py` 大量函数需适配
- **迁移风险**：须新增 `LayuixUser` 并用 `RunPython` 回填 11 列；JWT 中 `user_id` 与缓存键仍指向旧 id 会导致令牌失效；可空行无法回填；CASCADE 归属变化
- **判断**：成本远大于收益

【决策】延后；维持"项目初始化期确定 `AUTH_USER_MODEL`"的边界文档。若列入 3.x 路线图需重新评估。

### D-04：`UserProfile` 的 `groups`/`user_permissions` 加 `related_name`（✅ 决策：不改）

【事实】给继承自 `AbstractUser` 的 M2M 字段加 `related_name='+'` 可消除 E304 冲突，但改变 `Group.user_set` 反向访问器，影响 Django admin 标准权限 UI。

【决策】不改模型。当前项目要求 `AUTH_USER_MODEL` 指向 `UserProfile`，不与宿主用户模型共存；E304 场景本质是"双用户模型共存"的配置错误，不是库缺陷。用 `INTEGRATION_GUIDE.md` 的"二选一，不共存"边界（F-03）替代。

【边界】如果未来出现"双用户模型共存"的真实需求，再单独评估。

## 4. 已核实的非问题

| 项 | 结论 |
|---|---|
| wheel 含演示数据 | 【事实】wheel 201 个文件中无 `example/` 目录、`store`/`permission_demo` 应用；演示数据只存在于示例项目，库使用者不会触发 |
| 核心库 `post_migrate` 写演示数据 | 【事实】核心库钩子只发现插件、写 18 项系统配置、修复权限路径，不写演示数据 |
| `sys_user` NOT NULL 列多 | 【事实】`phone`/`create_time` 等列均有 `default` 或 `auto_now_add`；`import_auth_users` 命令自动处理，手写 SQL 模板也已文档化 |

## 5. 验收标准

- F-01：`0001_initial.py` 无 `replaces`；`makemigrations --check --dry-run` 无输出；已有库执行 `migrate` 不报 `InconsistentMigrationHistory`
- F-02：`OperationLog.user` 反向访问器不产生 `operationlog_set`；`0008` 迁移可正常应用
- F-03：集成指南含用户模型二选一说明
- D-01：`theme_only=True` 时不查 `SystemConfig`；README 有主题-only 安装段落
- D-02：`import_auth_users --dry-run` 可预览；实际导入保留密码哈希；角色映射生效
- D-03：评估结论已记录，本期不改代码
- D-04：模型未改，文档边界已记录

## 6. 决策状态汇总

| 编号 | 决策问题 | 结论 | 状态 |
|---|---|---|---|
| D-01 | 主题-only 显式开关 | 加 `theme_only=True`，不拆包 | ✅ 已实现 |
| D-02 | 用户同步 command | 文档 SQL 模板 + `import_auth_users` 命令 | ✅ 已实现 |
| D-03 | `LayuixUser` 中间表 | 延后，成本大于收益；如列入 3.x 重新评估 | ⏸ 已评估 |
| D-04 | UserProfile `related_name` | 不改模型，文档边界替代 | ✅ 已决策 |
