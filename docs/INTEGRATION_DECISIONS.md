# django-layuix 集成兼容性决策清单

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-08

## 1. 结论（TL;DR）

【事实】本次外部审查提出 5 类问题和 4 项建议。已修复 3 项可在代码层确定处理的问题：`0001_initial.py` 的 `replaces` 残留、`OperationLog.user` 反向名冲突、文档缺口。
【判断】剩余 4 项属于产品架构决策（主题-only 安装、用户同步命令、用户模型中间表、存量数据迁移），会影响包结构和用户升级路径，**不在本次工程修复范围内**，列入决策清单等待拍板。
【本期不做】主题-only 安装拆分、用户同步 management command、`LayuixUser` 中间表重构。

## 2. 已处理项（工程修复）

| 编号 | 级别 | 问题 | 处理 |
|---|---|---|---|
| F-01 | 高 | `0001_initial.py` 残留 `replaces`（30 个从未发布的旧迁移），已有库 loader 剔除 0001 导致 `InconsistentMigrationHistory` | 删除 `replaces`；加测试防回归；迁移图一致性验证通过 |
| F-02 | 中 | `OperationLog.user` FK 无 `related_name`，与宿主同名模型默认反向名冲突 | 加 `related_name='+'`；新增递增迁移 `0008` |
| F-03 | 中 | `UserProfile(AbstractUser)` 与宿主自建用户模型 E304 冲突 | 不改模型（破坏性）；在 `INTEGRATION_GUIDE.md` 明确"二选一，不共存"边界 |

## 3. 待决策项

### D-01：主题-only 安装模式

【事实】用户反馈多数集成方只需要替换 admin 皮肤（simpleui 同级），不需要 RBAC/数据管理/运维能力。当前 `django_layuix` 核心 AppConfig 会 patch `admin.site`，但 `django_layuix.rbac` 是独立 App，不强制。
【判断】技术上**已经支持**只装核心包（`INSTALLED_APPS` 只放 `django_layuix`），但文档未把它作为一等安装模式说明。
【建议】不拆包，只在 README 增加"主题-only 模式"配置段落，成本低、无升级风险。
【待确认】是否要在 `LAYUI_CONFIG` 加 `theme_only=True` 显式开关（会引入新配置项，需要版本兼容处理）。

### D-02：存量用户数据迁移工具

【事实】切换到 `AUTH_USER_MODEL = django_layuix_rbac.UserProfile` 后，宿主旧用户表（`sys_user` 或 `auth_user`）数据需手工 `INSERT INTO ... SELECT`；`phone`、`create_time` 等 NOT NULL 无默认值列会拦住直接拷贝。
【判断】这是**项目初始化期**的一次性成本，不是运行期缺陷；提供一个保守的 management command 可以降低切换门槛，但需要明确字段映射策略，否则容易写错数据。
【建议】先文档化标准 SQL 模板（含 NOT NULL 列处理），观察真实使用反馈后再决定是否做命令。
【待确认】是否要求命令支持密码哈希原样迁移（`password` 字段直接拷贝）与角色映射。

### D-03：`LayuixUser` 中间表重构

【事实】当前 `rbac` 模型中多处外键指向 `settings.AUTH_USER_MODEL`，宿主切换 `AUTH_USER_MODEL` 时，`makemigrations` 会把这些外键变更写入**宿主项目的迁移目录**，污染宿主代码库。
【判断】改为独立的 `LayuixUser` 中间表可以解耦，但会改变整个 RBAC 的用户归属语义，属于 C 类系统级重构，影响面覆盖所有用户相关 API 与权限判定。
【建议】本期不做；在集成指南中标注该边界，提醒宿主在项目初始化期确定 `AUTH_USER_MODEL`。
【待确认】是否列入下个大版本（3.x）路线图。

### D-04：`UserProfile` 的 `groups`/`user_permissions` 加 `related_name`

【事实】给继承自 `AbstractUser` 的 M2M 字段加 `related_name='+'` 可以消除 E304 冲突，但会破坏 Django admin 的标准权限 UI 依赖（它使用 `user.groups` 正向访问器——正向不受影响，但反向访问器变化影响 `Group.user_set`）。
【判断】当前项目要求 `AUTH_USER_MODEL` 指向 `UserProfile`，不与宿主用户模型共存，E304 场景本身是**配置错误**而非库缺陷。改模型的收益低于破坏性成本。
【建议】不改模型，用文档边界（F-03）替代。
【待确认】如果有用户确实需要"双用户模型共存"，再单独评估。

## 4. 已核实的非问题

| 项 | 结论 |
|---|---|
| wheel 含演示数据 | 【事实】wheel 201 个文件中无 `example/` 目录、`store`/`permission_demo` 应用；演示数据只存在于示例项目，库使用者不会触发 |
| 核心库 `post_migrate` 写演示数据 | 【事实】核心库钩子只发现插件、写 18 项系统配置、修复权限路径，不写演示数据 |
| `sys_user` NOT NULL 列多 | 【事实】`phone`/`create_time` 等列均有 `default` 或 `auto_now_add`，直接 INSERT 指定列即可；属于使用方法问题，非缺陷 |

## 5. 验收标准

- F-01：`0001_initial.py` 无 `replaces`；`makemigrations --check --dry-run` 无输出；已有库执行 `migrate` 不报 `InconsistentMigrationHistory`
- F-02：`OperationLog.user` 反向访问器不产生 `operationlog_set`；`0008` 迁移可正常应用
- F-03：集成指南含用户模型二选一说明
- D-01～D-04：本清单保留，等待产品决策后更新状态

## 6. 决策清单

| 编号 | 决策问题 | 建议 | 状态 |
|---|---|---|---|
| D-01 | 是否增加主题-only 显式开关 | 只补文档，不加开关 | 待确认 |
| D-02 | 是否做用户同步 command | 先文档化 SQL 模板 | 待确认 |
| D-03 | 是否重构为 `LayuixUser` 中间表 | 列入 3.x 路线图评估 | 待确认 |
| D-04 | 是否给 UserProfile 加 `related_name` | 不改模型，文档边界替代 | 待确认 |
