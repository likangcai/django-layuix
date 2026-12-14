# 多租户接入指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 3.1.146+

## 结论（TL;DR）

1. 1.20.0 的权限系统指南与 RBAC3 指南均注明“多租户隔离明确不做”；1.22.0+ 原待确认能力落地，提供 `Tenant` / `TenantMembership` 模型与租户列表、当前租户、切换和管理接口。
2. 新增接口注册在 `/admin/api/rbac/` 前缀下，完整路径包括 `/admin/api/rbac/tenants/`、`/admin/api/rbac/tenants/current/`、`/admin/api/rbac/tenants/switch/` 与 `/admin/api/rbac/tenants/manage/`。
3. 租户是数据隔离维度，不替代 RBAC 角色与权限：身份与权限仍走 `has_permission()`，业务查询必须额外带租户过滤。
4. 单租户模式（未开启 `LAYUIX_ENABLE_MULTI_TENANT`）下 `get_active_tenant_id()` 不采信会话或令牌中的 `tenant_id`，仅回退用户有效默认租户/最早租户（无成员返回 `None`）；批量任务列表按 `tenant_key=''` 过滤；OAuth2/设备授权在授权时固定租户，后续兑换与刷新沿用。
5. 跨租户数据共享、租户级角色继承重写、按租户分库、租户自助注册。

---

## 0. 版本口径

| 版本 | 能力状态 |
|---|---|
| 1.20.0 及以前 | 多租户明确不做；不要按本指南实现 |
| 1.22.0+ | 提供 Tenant / TenantMembership 与租户切换接口，本指南为权威说明 |

已有的 ABAC 行级策略与数据范围（见 `ABAC_GUIDE.md`）可与租户过滤叠加，但不能互相替代：ABAC 管“能不能看”，租户管“属于哪个租户”。

【开关】多租户默认关闭；接入方需显式设置 `LAYUIX_ENABLE_MULTI_TENANT = True`。四套 settings 模板已提供同名配置，默认读取环境变量 `LAYUIX_ENABLE_MULTI_TENANT`（`1` 开启、`0` 关闭）：

```python
LAYUIX_ENABLE_MULTI_TENANT = os.environ.get('LAYUIX_ENABLE_MULTI_TENANT', '0') == '1'
```

也可在 `settings.py` 直接写 `True`；修改后必须重启服务。后台“租户管理”页面只展示该开关状态，不提供运行时切换。开关关闭时租户越权校验直接放行；开启后普通用户只能访问自己已加入且启用的租户，超级管理员具备全部启用租户的访问能力，`/tenants/switch/` 对越权 `tenant_id` 返回 403。

`get_active_tenant_id()` 不再回退全库首个租户：会话或令牌中的 `tenant_id` 必须先经 `can_access_tenant()` 校验，无成员或无权限时返回 `None`。超级管理员虽有全部租户访问能力，但仍需通过 `/tenants/switch/` 明确选择租户，不会自动取首租户。

多租户开关关闭（单租户模式）时，`get_active_tenant_id()` 不采信会话或令牌中的 `tenant_id`，仅回退该用户的有效默认租户/最早租户（无成员返回 `None`）；多租户开启时还要求请求用户已认证，且会话租户只能来自同一用户，之后才回退该用户的有效默认租户/最早租户。

## 1. 模型口径（1.22.0+ 新增）

以下为接入方需要知道的最小字段口径。模型类由 1.22.0+ 的 RBAC App 提供并完成迁移，业务项目不要重复建表。

```python
class Tenant(models.Model):
    name = models.CharField(max_length=150, verbose_name='租户名称')
    code = models.CharField(max_length=100, unique=True, verbose_name='租户编码')
    description = models.TextField(blank=True, default='', verbose_name='说明')
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')


class TenantMembership(models.Model):
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE,
        related_name='memberships', verbose_name='租户',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='tenant_memberships', verbose_name='用户',
    )
    is_default = models.BooleanField(default=False, verbose_name='默认租户')
    default_key = models.CharField(
        max_length=120, null=True, blank=True, unique=True,
        editable=False, verbose_name='默认租户唯一键',
    )
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'user'], name='uk_tenant_membership_tenant_user'
            )
        ]
```

一个用户通过 `TenantMembership` 关联多个租户；切换租户只改变会话中的当前租户，不改变用户的角色或权限码。`get_active_tenant_id()` 只会在该用户有效的 `TenantMembership`（优先 `is_default`，否则最早一条）中选择，不再回退全库首个租户；session/token 声明的 `tenant_id` 必须先通过 `can_access_tenant()` 校验，无成员或无权限返回 `None`。

## 2. 接口（1.22.0+ 新增）

| 方法 | 完整路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/tenants/current/` | 返回当前租户与可切换租户列表 |
| POST | `/admin/api/rbac/tenants/switch/` | 切换当前租户，写入会话 |

响应沿用统一包装 `{code: 200, msg: "success", data: ...}`：

```json
{
  "code": 200,
  "msg": "success",
  "data": {
    "enabled": true,
    "tenant": {"id": 1, "name": "示例租户", "code": "demo", "description": "", "status": true},
    "available": [1, 2]
  }
}
```

```bash
TOKEN='<项目自带 Bearer Token>'

# 读取当前租户
curl -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8000/admin/api/rbac/tenants/current/'

# 切换租户
curl -X POST -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id": 2}' \
  'http://127.0.0.1:8000/admin/api/rbac/tenants/switch/'
```

【安全】开启 `LAYUIX_ENABLE_MULTI_TENANT=True` 后，`tenant_id` 只能取当前用户已加入且 `status=True` 的租户（超级管理员可取全部启用租户）；服务端必须重新校验成员关系，不能相信前端传来的租户快照，越权返回 403。切换写请求同样受写接口 Token 规则约束。

## 3. 业务侧租户过滤最小示例

```python
# demo/tenant_middleware.py
# 1.22.0+：TenantMembership 由 RBAC App 提供，按该版本实际导入路径引入
from django_layuix.rbac.models import TenantMembership


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant = None
        request.tenant_membership = None
        user = getattr(request, 'user', None)
        session = getattr(request, 'session', None)
        tenant_id = session.get('layuix_active_tenant_id') if session is not None else None

        if tenant_id and user is not None and getattr(user, 'is_authenticated', False):
            membership = TenantMembership.objects.filter(
                user=user, tenant_id=tenant_id, status=True,
            ).select_related('tenant').first()
            if membership is not None:
                request.tenant_membership = membership
                request.tenant = membership.tenant

        return self.get_response(request)
```

```python
# demo/views.py
from django.http import JsonResponse
from django_layuix.rbac.permissions import api_login_required, has_permission
from demo.models import Order

PERMISSION = 'order:view'  # 业务自定义权限码，需先注册


@api_login_required
def list_orders(request):
    if not has_permission(request.user, PERMISSION, request):
        return JsonResponse({'code': 403, 'msg': '无权限'}, status=403)
    tenant = getattr(request, 'tenant', None)
    if tenant is None:
        return JsonResponse({'code': 400, 'msg': '未选择租户'}, status=400)
    rows = Order.objects.filter(tenant=tenant).values('id', 'name')
    return JsonResponse({'code': 200, 'msg': 'success', 'data': list(rows)})
```

把中间件加入 `MIDDLEWARE` 时，应放在 Django `AuthenticationMiddleware` 与 `SessionMiddleware` 之后。所有业务列表、详情、导出接口都要带 `tenant=request.tenant`，不能只在菜单层做隔离。

## 4. 前端切换后刷新上下文

```js
async function switchTenant(tenantId, token) {
  const res = await fetch('/admin/api/rbac/tenants/switch/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': 'Bearer ' + token
    },
    body: JSON.stringify({tenant_id: tenantId})
  }).then(function (r) { return r.json(); });

  if (!res || res.code !== 200) throw new Error((res && res.msg) || '切换失败');

  // 切换后重新拉取用户信息与动态路由，避免沿用旧租户的菜单缓存
  await fetch('/admin/api/rbac/userinfo/', {
    headers: {'Authorization': 'Bearer ' + token}
  }).then(function (r) { return r.json(); });
  await fetch('/admin/api/rbac/current-user/routes/', {
    headers: {'Authorization': 'Bearer ' + token}
  }).then(function (r) { return r.json(); });
}
```

`/current-user/routes/` 是 1.22.0+ 新增的 SPA 路由接口，详见 `INTEGRATION_GUIDE.md` 第 8 节。

## 5. 消息类接口的租户上下文

多租户开启时，消息渠道、模板、发送与发送记录（日志）接口必须先取得明确的租户上下文；无可用租户上下文时统一返回 403，不再退化为全表查询。涉及 `GET/POST /admin/api/rbac/message/channels/`、`/admin/api/rbac/message/templates/`、`POST /admin/api/rbac/message/send/` 与 `GET /admin/api/rbac/message/logs/` 等接口（详见 `MESSAGE_PUSH_GUIDE.md`）。

租户上下文来自会话或令牌声明，但必须先经 `can_access_tenant()` 校验；`get_active_tenant_id()` 不再回退全库首个租户，无成员或无权限返回 `None`。超级管理员虽有全部租户访问能力，仍需通过 `/tenants/switch/` 明确选择租户，不会自动取首租户。

## 6. 单租户模式、批量任务与授权链路

- 单租户模式下 `get_active_tenant_id()` 不采信会话/令牌中的 `tenant_id`，仅回退用户有效默认租户/最早租户（无成员返回 `None`）；业务侧不要据此推断租户，也不应把空租户当作"全库可见"。
- 批量任务列表 `GET /admin/api/rbac/batch-tasks/` 在单租户模式按 `tenant_key=''` 过滤；多租户开启且无可用租户时返回空列表，不会混入其他租户任务。写入仍按 `(task_key, tenant_id)` 定位，单租户对应 `tenant_key=''`。
- 带租户作用域的模型（如 `BatchTask`）其 `tenant_key` 只能由 `tenant_id` 派生：`tenant_id` 非空为 `t:<tenant_id>`，否则为空串。**任何写入路径**都遵循该规则，包括 `save()`、管理 API 与 `bulk_create()` / `bulk_update()` 等 ORM 批量写入；`bulk_create()` 自动补写派生值，`bulk_update()` 剔除 `tenant` / `tenant_id` / `tenant_key` 后重新派生。业务代码不得手工写入任意 `tenant_key`。
- 🔴 **禁止** 通过 `QuerySet.update()` 直接修改 `tenant` / `tenant_id` / `tenant_key` 租户三字段（会抛 `ValueError`）；变更租户请使用 `save()` 或 `bulk_update()` 并只修改 `tenant_id`，派生值随之更新。
- OAuth2 授权码与设备码在授权/确认时固定租户，授权码兑换、设备轮询与 refresh 沿用该租户声明；多租户无租户上下文时授权码请求被拒绝（详见 `OAUTH2_GUIDE.md`）。

## 7. 验收清单

- [ ] 开启 `LAYUIX_ENABLE_MULTI_TENANT=True` 后，普通用户只能切换到自己已加入的有效租户；越权 `tenant_id` 返回 403。
- [ ] `get_active_tenant_id()` 对 session/token 中的 `tenant_id` 先经 `can_access_tenant()` 校验；无成员或无权限返回 `None`，不回退全库首个租户。
- [ ] 未选择租户时业务接口拒绝返回数据，而不是退化为全表查询。
- [ ] 消息渠道/模板/发送/日志接口在多租户开启且无租户上下文时返回 403，不再退化全表。
- [ ] 所有列表/详情/导出 SQL 均带租户条件，ABAC 行级策略仍独立生效。
- [ ] 切换租户后 `/userinfo/` 与 `/current-user/routes/` 重新加载，无旧租户菜单残留。
- [ ] 开启多租户开关后，超级管理员具备全部启用租户的访问能力；普通用户仍通过 `TenantMembership` 限定可访问租户；超管不会自动取首租户，仍需显式切换。
- [ ] 单租户模式下会话/令牌中的 `tenant_id` 不被采信，仅回退用户有效默认租户/最早租户（无成员返回 `None`）。
- [ ] 单租户模式下批量任务列表只返回 `tenant_key=''` 的任务，多租户无租户上下文时返回空列表。
- [ ] 所有租户作用域写入（含 `bulk_create()` / `bulk_update()`）均按 `tenant_id` 派生 `tenant_key`；`QuerySet.update()` 直改 `tenant` / `tenant_id` / `tenant_key` 被拒绝。
- [ ] 授权码与设备码在授权/确认时固定租户，兑换、轮询与 refresh 沿用原租户声明。
