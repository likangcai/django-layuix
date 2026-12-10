# 配置优先级方案对比：标记字段 vs 值比较

作者：影子（Yingzi）　版本：v1.1　日期：2026-12-09

> 【边界】本文是历史设计决策记录。当前权威口径见 [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) 第 1.1 节。

## 1. 问题背景

【事实】`init_menu` 会把 `defaults.py` 的 19 项默认值写入 `sys_config` 表。早期实现是"DB 无条件覆盖 settings"，导致开发者在 `settings.py` 里的显式配置被库默认值覆盖。

【事实】历史方案（3.1.12–3.1.14）用"值比较"解决；当前实现（3.1.15+）为 `sys_config.is_default` 布尔标记，`resolve_config_value(settings_value, db_value, is_default=True)` 依据标记决定优先级（`django_layuix/rbac/defaults.py:137-152`）。

## 2. 方案 A：新增标记字段（`is_default`，最终采纳）

### 设计

在 `sys_config` 表加字段：

```python
is_default = models.BooleanField(
    default=True, verbose_name='是否为库默认值',
    help_text='True=由 init_menu 写入的库默认值；False=后台显式修改过'
)
```

- `init_menu` 写入时 `is_default=True`
- 后台「系统配置」保存时设为 `False`
- 读取时：`if row.is_default and settings显式配置: 用 settings; else: 用 DB`

### design-db 规范评估

| 维度 | 评价 |
|---|---|
| 命名 | ✅ `is_default` 符合布尔标记 `is_xxx` 约定 |
| 类型 | ✅ `BooleanField(default=True)`，NOT NULL 有默认值 |
| 迁移 | ✅ 递增迁移 `AddField(default=True)`，前向兼容，无需数据清洗 |
| 索引 | ❌ 不需要建索引——读取按 `key` 唯一键定位，标记字段不参与 WHERE/JOIN/ORDER BY；建索引违反"低基数列不建单列索引" |
| 约束 | ✅ 无新约束需求 |
| 存储成本 | 1 字节/行 × 19 行 ≈ 可忽略 |
| 审计字段 | ✅ 表已有 `create_time`/`update_time`，无需新增 |

### 优点

- **语义精确**：明确区分"库默认值"和"后台显式修改"，不依赖值比较
- **无歧义**：后台把值改回与库默认值相同时，仍能识别为"用户显式设置过"
- **JSON 类型安全**：不需要比较 JSON 字符串与解析后对象

### 缺点

- 需要 DB 字段 + 迁移（但成本低：AddField with default，无数据清洗）
- 后台所有保存路径都要设 `is_default=False`（配置页 API 一处，风险可控）
- 存量库升级时，已有行 `is_default=True`——若用户在后台改过值但升级前没有该字段，会被误判为"未改过"。**需要数据迁移探测**：把 `value != 库默认值` 的行设为 `False`

## 3. 方案 B：值比较（历史方案 3.1.12–3.1.14，已废弃）

### 设计

【事实】该历史方案在 3.1.15 被方案 A 取代；当前 `resolve_config_value` 签名如下（`django_layuix/rbac/defaults.py:137-152`）：

```python
def resolve_config_value(settings_value, db_value, is_default=True):
    if db_value is None:
        return settings_value
    if is_default and settings_value is not None and str(settings_value) != str(db_value):
        return settings_value
    return db_value
```

### design-db 规范评估

| 维度 | 评价 |
|---|---|
| 数据库变更 | ✅ **零变更**——不加字段、不加索引、不加约束 |
| 迁移成本 | ✅ 零 |
| 存储成本 | ✅ 零 |
| 索引 | ✅ 不涉及 |
| 约束 | ✅ 不涉及 |

### 优点

- **零 DB 变更**：无迁移、无锁表、无数据清洗风险
- 实现简单，一个纯函数，易测试
- 对新库和存量库行为一致

### 缺点（具体场景）

1. **JSON 值比较不可靠**（已核实）：
   - `defaults.py` 里 `home_stats_cards` 的默认值是 JSON 字符串
   - `admin.each_context` 会 `json.loads()` 成 list 再传入
   - `str(list) != str(json_string)` → 判定为"后台改过"，settings 显式配置失效
   - 【实测】当前代码碰巧返回了正确值（因为直接返回 db_value），但语义是错的
2. **"改回默认值"无法识别**：后台把 `system_name` 改成 `Django Layuix Admin`（与库默认值相同）→ 被判定为"未改过"，settings 的显式配置会重新生效
3. **默认值变更的连带影响**：库升级后 `defaults.py` 的默认值改了，老库里"曾经的默认值"变成"不等于新默认值"，会被判定为"后台改过"，settings 配置失效
4. **字符串/数字类型混用**：`rbac_max_roles_per_user` 默认值是字符串 `'0'`，settings 里可能写整数 `0`——`str(0)==str('0')` 恰好相等，但其他类型可能不等

## 4. 对比总表

| 维度 | 方案 A（标记字段） | 方案 B（值比较） |
|---|---|---|
| DB 变更 | 1 个 BooleanField + 1 个迁移 | 无 |
| 数据清洗 | 存量库需探测（1 次 RunPython） | 无 |
| 语义精确度 | 高（状态明确） | 中（依赖值相等） |
| JSON 类型 | 安全 | 需特殊处理 |
| "改回默认值" | 正确识别 | 误判 |
| 默认值变更 | 不受影响 | 误判 |
| 实现复杂度 | 中（模型+迁移+后台保存路径） | 低（一个函数） |
| 回滚成本 | 需 drop column（破坏性） | 改函数即可 |
| 性能 | 读取多一个布尔字段（可忽略） | 纯内存比较 |

## 5. 建议

【判断】**方案 A（标记字段）已是当前实现（3.1.15+）**，理由：

1. 问题根源是"状态信息缺失"——用显式状态字段表达，而不是从值反推状态，符合 design-db "用正确的数据模型表达业务语义"原则
2. 迁移成本被高估了：只是 `AddField(default=True)`，无锁表风险（19 行配置表），存量探测也只需一次 `RunPython`
3. 方案 B 的 3 个缺陷（JSON、"改回默认值"、默认值变更）都是**真实可触发**的，不是理论问题
4. 配置系统是基础设施，语义错误会持续产生难以排查的行为差异

【已实施】3.1.15 已切换到方案 A：`sys_config.is_default` 布尔标记 + 迁移 `0011_config_is_default`（AddField + RunPython 存量探测）+ 后台保存 API 标记 `is_default=False` + `init_menu --force` 重置为 True + `resolve_config_value` 改读布尔。第 6 节实施要点已全部落地。

## 6. 方案 A 实施要点（已落地）

1. 模型加 `is_default: BooleanField(default=True)`
2. 迁移 `AddField(default=True)` + `RunPython` 探测存量：`for row in SystemConfig: row.is_default = (row.value == get_default_value(row.key))`
3. 后台配置保存 API 设 `is_default=False`
4. `resolve_config_value` 改为读 `is_default` 布尔而非比较值
5. JSON 类型不再需要特殊处理（状态字段已表达语义）

## 7. 相关文档

- 当前实现：`django_layuix/rbac/defaults.py:resolve_config_value`
- 配置优先级说明：[CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) 第 1.1 节
