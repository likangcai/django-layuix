# django-Q 集成与监控页指南

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.22.0+（原待确认能力落地）

## 结论（TL;DR）

【事实】1.17.0 起 `ASYNC_TASK_EXAMPLES.md` 已给出 django-Q 的业务侧提交、进度回调与前端轮询示例；1.20.0 的监控页仍标注为 PoC。
【事实】1.22.0+ 原待确认的 django-Q 监控页落地：采用“只读代理视图 + RBAC 权限码”接入，不把 django-q 变成 django-layuix 的运行时依赖。
【事实】1.22.0+ 提供 `/admin/api/rbac/batch-tasks/`，统一暴露批量任务进度列表：权限 `batch:view`，响应 `data.list` / `data.total`，任务字段为 `task_key` / `name` / `status` / `total` / `completed` / `percent` / `message` / `update_time` / `tenant_id`。
【判断】任务提交与进度查询复用 Web 侧的 `api_login_required`、`api_permission_required`；worker 必须重新加载用户并用 `has_permission()` 复核，不能信任请求方传来的权限快照。
【本期不做】不把 django-q 加入核心依赖、不提供任务热插拔、未挂 django-q 自带管理视图；1.22.0+ 在 `rbac/urls.py` 新增通用批量任务接口。

---

## 0. 版本口径

| 版本 | 能力状态 |
|---|---|
| 1.17.0～1.20.0 | 仅业务侧示例；django-Q 监控页为待 PoC，不写入正式能力清单 |
| 1.22.0+ | 监控入口与 `/batch-tasks/` 进度接口落地；本指南为权威说明 |
| 3.1.41+ | 批量写入派生 `tenant_key`、`QuerySet.update` 拒绝租户字段；`0015` 归一化去重取代 `0013` 保留策略 |

1.20.0 中 `ASYNC_TASK_EXAMPLES.md` 的 PoC 约束在该版本仍有效；升级到 1.22.0+ 后以本指南为准。

## 1. 最小可运行配置

```bash
pip install "django-q"
python manage.py migrate
python manage.py qcluster
```

```python
# settings.py
INSTALLED_APPS += ['django_q']

Q_CLUSTER = {
    'name': 'layuix',
    'orm': 'default',
    'workers': 2,
    'timeout': 90,
    'retry': 120,
    'bulk': 10,
}

# 进度缓存；生产建议配置 Redis 以共享撤销与进度状态
CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
}
```

`qcluster` 是 django-q 提供的管理命令；django-layuix 不负责启动 worker。

## 2. 提交任务与进度写回

以下示例是业务应用代码，不属于 django-layuix 核心包；权限码 `demo:export` 需先在菜单/按钮管理中注册，否则 `has_permission()` 会按“未注册权限默认拒绝”处理。

```python
# demo/rbac_context.py
from django.contrib.auth import get_user_model
from django_layuix.rbac.engine import get_effective_permissions
from django_layuix.rbac.permissions import has_permission

PERMISSION = 'demo:export'


def build_context(user):
    """Web 请求侧构造只读上下文；不用于授权判断。"""
    return {
        'user_id': user.pk,
        'permissions': sorted(get_effective_permissions(user)),
        'language': getattr(user, 'language', 'zh-hans'),
    }


def load_authorized_user(context):
    """Worker 侧重新加载用户，按当前权限复核。"""
    user_model = get_user_model()
    user = user_model.objects.get(pk=context['user_id'], is_active=True)
    if not has_permission(user, PERMISSION):
        raise PermissionError('用户已不具备 %s 权限' % PERMISSION)
    return user
```

```python
# demo/progress.py
from django.core.cache import cache

PREFIX = 'demo:task-progress:'


def make_progress(job_id):
    def emit(percent, status, done=False, error=''):
        cache.set(PREFIX + job_id, {
            'percent': max(0, min(100, int(percent))),
            'status': status,
            'done': done,
            'error': error,
        }, 300)
    return emit


def read_progress(job_id):
    return cache.get(PREFIX + job_id) or {
        'percent': 0, 'status': '准备中', 'done': False, 'error': '',
    }
```

```python
# demo/views_q.py
import json
import uuid

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_q.tasks import async_task
from django_layuix.rbac.permissions import api_login_required, api_permission_required
from demo.rbac_context import PERMISSION, build_context


@csrf_exempt
@api_login_required
@api_permission_required(PERMISSION)
def start_export_q(request):
    payload = json.loads(request.body or '{}')
    job_id = uuid.uuid4().hex
    async_task(
        'demo.tasks_q.export_orders_q',
        job_id,
        build_context(request.user),
        int(payload.get('total', 100)),
    )
    return JsonResponse({'code': 200, 'msg': 'success', 'data': {'task_id': job_id}})
```

```python
# demo/tasks_q.py
from demo.progress import make_progress
from demo.rbac_context import load_authorized_user


def export_orders_q(job_id, context, total):
    user = load_authorized_user(context)  # 权限复核，失败即终止
    emit = make_progress(job_id)
    emit(0, '准备中')
    for index in range(total):
        # 示例：以复核后的用户身份处理一条业务数据
        emit(
            int((index + 1) * 100 / max(total, 1)),
            '正在处理第 %d/%d 条' % (index + 1, total),
        )
    emit(100, '导出完成', done=True)
```

## 3. 批量进度接口（1.22.0+ 新增）

完整路径：`/admin/api/rbac/batch-tasks/`（注册在 `/admin/api/rbac/` 前缀下）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/admin/api/rbac/batch-tasks/` | 批量任务进度列表（分页） |
| POST | `/admin/api/rbac/batch-tasks/update/` | 创建或更新（upsert）批量任务进度，需 `batch:edit` |

【事实】响应沿用项目统一包装：`{"code": 200, "msg": "success", "data": ...}`；`data` 为 `{list, total, page, page_size}`，`list` 每项包含 `task_key` / `name` / `status` / `total` / `completed` / `percent` / `message` / `update_time` / `tenant_id`（`rbac/enterprise_views.py:1144-1163`）。
【判断】接口要求 `batch:view` 权限；多租户模式下按租户过滤，服务端仍需校验登录状态。

【事实】`POST /admin/api/rbac/batch-tasks/update/` 采用 upsert 语义，唯一键为 `(tenant_key, task_key)`：单租户模式 `tenant_key=''`，同一 `task_key` 重复提交为幂等更新；多租户模式 `tenant_key='t:<tenant_id>'`，不同租户的同名 `task_key` 可共存。该写接口要求 `batch:edit` 权限，多租户开启且无可用租户时返回 403。

【事实】`tenant_key` 始终由 `tenant_id` 派生：`tenant_id` 非空为 `t:<tenant_id>`，否则为空串。`BatchTask.objects.bulk_create()` 会先按该规则为每个对象写入 `tenant_key`；`bulk_update()` 会剔除 `tenant` / `tenant_id` / `tenant_key` 后补回派生的 `tenant_key`，避免 ORM 批量写入绕过 `save()` 留下空值或陈旧值。

【事实】`BatchTask.objects.update()` 对 `tenant`、`tenant_id`、`tenant_key` 租户三字段显式拒绝并抛出 `ValueError`，提示改用 `save()` 或 `bulk_update()`；其他字段的 `update()` 不受影响。

【事实】递增迁移 `0013_batch_task_scope_key` 新增 `tenant_key` 并按 `(tenant_key, task_key)` 回填去重（每组保留最新一条），以该二元唯一约束替代旧的单列租户唯一约束。3.1.41 起由递增迁移 `0015_batch_task_tenant_key_normalize` 取代该保留策略：先批量归一化全部 `tenant_key`，再对重复分组按 `status=success` 优先、`update_time` / `id` 降序排序，只保留第一条并删除其余，最后重建 `(tenant_key, task_key)` 唯一约束；升级时无需手工清理。

```bash
# 查询批量任务进度列表
curl -H 'Authorization: Bearer <TOKEN>' \
  'http://127.0.0.1:8000/admin/api/rbac/batch-tasks/?page=1&page_size=20'
```

```js
// 前端轮询；batchProgress 是项目已有组件，见 FRONTEND_SDK_GUIDE.md
function watchBatchTask(taskKey, token) {
  var progress = LayuiUI.batchProgress({
    id: 'q-export-' + taskKey,
    title: '批量导出',
    percent: 0,
    status: '准备中',
    autoClose: 1800
  });
  progress.start();

  var timer = setInterval(function () {
    fetch('/admin/api/rbac/batch-tasks/?page=1&page_size=100', {
      headers: {'Authorization': 'Bearer ' + token}
    }).then(function (res) { return res.json(); }).then(function (res) {
      if (!res || res.code !== 200 || !res.data) return;
      var rows = res.data.list || [];
      var data = null;
      for (var i = 0; i < rows.length; i++) {
        if (rows[i].task_key === taskKey) { data = rows[i]; break; }
      }
      if (!data) return;
      progress.update({percent: data.percent || 0, status: data.message || '处理中'});
      if (!data.total || data.completed < data.total) return;
      clearInterval(timer);
      progress.finish({status: data.message || '导出完成'});
    });
  }, 1000);
}
```

## 4. django-Q 监控页（1.22.0+ 新增）

【事实】1.20.0 的 PoC 已确认：iframe 直接嵌入 django-q 自带监控视图无法可靠携带 Bearer/X-Token。
【判断】正式方案是业务侧只读代理视图：复用 `api_login_required` 与 `api_permission_required`，只向前端返回统计摘要；django-q 自带视图不直接暴露给浏览器。

权限码建议：`task:q_monitor:view`，需先注册到权限目录并授权给管理员角色；菜单指向下面的代理地址。

```python
# demo/q_monitor_views.py
from django.http import JsonResponse
from django_q.models import OrmQ, Success, Failure, Schedule
from django_layuix.rbac.permissions import api_login_required, api_permission_required


@api_login_required
@api_permission_required('task:q_monitor:view')
def q_monitor_summary(request):
    return JsonResponse({
        'code': 200,
        'msg': 'success',
        'data': {
            'queued': OrmQ.objects.count(),
            'success': Success.objects.count(),
            'failure': Failure.objects.count(),
            'schedule': Schedule.objects.count(),
        },
    })
```

```python
# myproject/urls.py（在既有 urlpatterns 上追加）
from django.urls import path
from demo.q_monitor_views import q_monitor_summary

urlpatterns += [
    path('admin/api/demo/q-monitor/summary/', q_monitor_summary, name='demo_q_monitor_summary'),
]
```

前端只请求该代理地址并展示统计卡片；不要在所有权情况下把 django-q 管理视图挂载到 admin site。多 worker 下以数据库为准，缓存进度仅用于展示节流。

【边界】监控页只读；不提供任务重试、删除、调度编辑入口。需要这些操作时另行立项，并按写接口规则强制 Token 与审计日志。

## 5. 验收清单

- [ ] `python manage.py qcluster` 正常启动，任务入队后能写回 `percent / status / done / error`。
- [ ] Worker 重新加载用户并调用 `has_permission()`；撤销权限后旧任务立即终止。
- [ ] `/admin/api/rbac/batch-tasks/` 要求 `batch:view` 权限，响应为 `{code: 200, msg, data: {list, total}}`。
- [ ] `POST /batch-tasks/update/` 按 `(tenant_key, task_key)` upsert：单租户 `tenant_key=''` 同 `task_key` 幂等，多租户 `t:<tenant_id>` 可共存；0015 迁移完成批量归一化与 success 优先去重。
- [ ] `bulk_create()` / `bulk_update()` 均按 `tenant_id` 派生 `tenant_key`；`QuerySet.update()` 修改 `tenant` / `tenant_id` / `tenant_key` 抛 `ValueError`。
- [ ] 监控代理返回 401/403 时不泄露 django-q 内部数据，且菜单权限码已注册并授权。
- [ ] 核心依赖未新增 django-q，未挂 django-q 自带管理视图；1.22.0+ 已在 `rbac/urls.py` 新增通用批量任务接口。
