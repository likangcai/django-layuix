# ABAC 表达式权限使用指南

版本：v1.1　适用版本：django-layuix 1.4.2+（命中日志、RLock 与深拷贝等能力需 3.1.23+）

## 结论（TL;DR）
【事实】1.4.2 提供 `AbacPolicy` 与无外部依赖的安全表达式引擎，支持行级和字段级控制。
【判断】未配置任何策略时全部放行；命中 deny 时拒绝；超级管理员默认豁免。
【已实现】`expression_to_q()` 可将简单表达式下推为 ORM `Q` 对象。
【已实现】`simulate_policy()` 提供模拟回放，并写入内存命中日志；日志由 `ABAC_HIT_LOG_MAXLEN=200` 限定为最多 200 条的有上限环形缓冲，不会无界增长。命中日志的读写由 `threading.RLock` 保护，`get_abac_hit_log()` 在锁内返回深拷贝一致快照，调用方修改嵌套对象不会影响内部日志（该锁为进程内锁，不跨 worker）。
【部分实现】已提供 5 个内置策略模板；在线模板市场仍未实现。

---

## 1. 字段与动作速查

| 字段 | 含义 | 示例 |
|---|---|---|
| 资源 | 策略作用对象。会匹配资源标识、模型标签或 `app.Model` | `store.Order`、`order:view` |
| 动作 | 业务操作类型。由调用方传入 `filter_queryset()` / `filter_fields()` | `view`、`add`、`edit`、`delete`、`*` |
| 字段 | 留空为行级策略；填写字段名则为字段级策略 | 留空、`cost`、`phone` |
| 效果 | 命中后的结果。`deny` 优先于 `allow` | `allow`、`deny` |
| 优先级 | 数值越小越先匹配 | `10`、`100` |
| 表达式 | 返回 `true` 时策略命中 | `resource.amount > 10000` |

`view` 表示“查看类操作”，通常对应列表、详情、导出等读取接口。它不是框架自动根据 HTTP GET 推断出来的，而是业务代码调用 ABAC 时传入的 `action` 参数：

```python
filter_queryset(queryset, request.user, 'view', 'store.Order')
filter_fields(request.user, 'view', 'store.Order', ['id', 'amount', 'cost'])
```

如果业务代码传入的是 `export`，则应创建 `action = 'export'` 的策略；传 `*` 的策略会对所有动作生效。

## 2. 表达式语法

| 类型 | 示例 | 说明 |
|---|---|---|
| 逻辑运算 | `and` / `or` / `not` | 支持括号调整优先级 |
| 比较运算 | `==` `!=` `>` `>=` `<` `<=` | 数字、字符串、布尔值比较 |
| 包含判断 | `'finance' in user.roles` | 判断右侧列表/字符串是否包含左侧值 |
| 包含判断 | `user.roles contains 'finance'` | 与上例等价 |
| 路径访问 | `resource.amount`、`user.department` | 只能读取上下文中的字段 |
| 字面量 | `'文本'`、`123`、`true`、`false`、`null` | 不使用 `eval` |

表达式不能调用函数、导入模块或访问上下文外的 Python 对象。非法表达式会在 API 保存时被拒绝。

## 3. 后台 UI 示例

进入：

```text
权限管理 → ABAC 策略
```

新建策略示例：

```text
名称:     大额订单需财务角色
资源:     store.Order
动作:     view
字段:     （留空，表示行级）
效果:     拒绝
优先级:   10
表达式:   resource.amount > 10000 and 'finance' not in user.roles
```

保存后，普通用户查看 `store.Order` 时：

- `amount <= 10000`：允许。
- `amount > 10000` 且没有 `finance` 角色：拒绝。
- 超级管理员：默认豁免。

## 4. API 创建示例

```http
POST /admin/api/rbac/abac-policies/
Content-Type: application/json
```

```json
{
  "name": "大额订单需财务角色",
  "resource": "store.Order",
  "action": "view",
  "field": "",
  "effect": "deny",
  "expression": "resource.amount > 10000 and 'finance' not in user.roles",
  "priority": 10,
  "is_active": true
}
```

其它端点：

```text
GET    /admin/api/rbac/abac-policies/
GET    /admin/api/rbac/abac-policies/<id>/
PUT    /admin/api/rbac/abac-policies/<id>/
DELETE /admin/api/rbac/abac-policies/<id>/
POST   /admin/api/rbac/abac-check/
```

## 5. 行级权限示例

在业务 API 中替换普通查询：

```python
from django_layuix.rbac.abac import filter_queryset


def order_list(request):
    queryset = filter_queryset(
        Order.objects.all(),
        request.user,
        'view',
        'store.Order',
    )
    return JsonResponse({'data': list(queryset.values())})
```

`filter_queryset()` 当前为 Python 层逐行评估，并按主键生成过滤后的 QuerySet；另有 `expression_to_q()` 可将简单表达式下推为 ORM `Q` 对象。内部使用 `iterator(chunk_size=1000)` 分批读取，可通过 `chunk_size` 参数调整；数据量大时仍建议先按业务条件缩小 QuerySet，再调用 `filter_queryset()`。

## 6. 字段级权限示例

先创建字段白名单策略：

```text
名称:     成本字段仅财务可见
资源:     store.Order
动作:     view
字段:     cost
效果:     允许
优先级:   10
表达式:   'finance' in user.roles
```

业务代码：

```python
from django_layuix.rbac.abac import filter_fields


def order_detail(request, pk):
    order = Order.objects.get(pk=pk)
    fields = filter_fields(
        request.user,
        'view',
        'store.Order',
        ['id', 'amount', 'cost'],
    )
    data = {field: getattr(order, field) for field in fields}
    return JsonResponse(data)
```

没有 `finance` 角色时，`cost` 会从返回字段中移除。

## 7. 策略调试

```http
POST /admin/api/rbac/abac-check/
```

```json
{
  "user_id": 3,
  "action": "view",
  "resource": "store.Order",
  "context": {
    "resource": {"amount": 20000}
  }
}
```

返回：

```json
{
  "code": 200,
  "data": {
    "allowed": false,
    "matched": [12],
    "errors": []
  }
}
```

`matched` 是命中的策略 ID；`errors` 返回表达式求值错误，便于排查策略配置问题。

【事实】命中日志是进程内环形缓冲：`ABAC_HIT_LOG_MAXLEN=200`，`deque(maxlen=200)` 写满后新记录覆盖最旧记录，避免无界增长；它仅用于模拟与诊断，不写数据库，进程重启后清空。命中日志的追加、清空与读取统一由 `threading.RLock`（`_ABAC_HIT_LOG_LOCK`）保护，避免并发迭代与写入穿插。该锁只在当前 Python 进程内有效，不跨 worker/进程：多 worker 部署时每个 worker 各持有一份独立日志与锁。调试接口 `POST /admin/api/rbac/abac/debug/` 仍只返回最近 20 条（`hits`），与该上限相互独立；其 `hits` 是尽力而为快照，不保证跨 worker 完整或全局时序一致。

【事实】`get_abac_hit_log()` 在 `RLock` 保护下逐条 `copy.deepcopy`，返回锁内一致快照，而不只是列表/外层字典的浅拷贝；调用方修改返回记录中的嵌套对象（如 `context` 里的字典或列表）不会影响内部日志，诊断接口读取的仍是原始记录。

## 8. 常见策略模板

内置模板见 `load_abac_templates()`（`rbac/data/abac_templates.json`）；以下为常见示例，实际管理页以内置模板为准。

### 8.1 只看本人创建的数据

```text
字段:     （留空）
效果:     允许
表达式:   resource.owner_id == user.id
```

### 8.2 只在本部门查看

```text
字段:     （留空）
效果:     允许
表达式:   resource.department == user.department
```

### 8.3 工作时间限制

```text
字段:     （留空）
效果:     拒绝
表达式:   time.hour < 9 or time.hour >= 18
```

### 8.4 敏感字段需要审批角色

```text
字段:     salary
效果:     允许
表达式:   'hr' in user.roles or 'admin' in user.roles
```

## 9. 决策规则

1. 没有匹配策略：允许。
2. 命中任意 `deny`：拒绝。
3. 字段白名单：存在字段级 `allow` 策略时，必须至少命中一条才可见。
4. 超级管理员：默认豁免。
5. 表达式错误：记录到检查结果并按拒绝处理，避免关键 deny 策略因上下文缺失被跳过。
