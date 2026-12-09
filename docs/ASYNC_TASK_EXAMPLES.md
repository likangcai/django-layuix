# 异步任务集成示例（Celery / django-Q）

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.17.0+（原 1.12.0 候选池能力）

## 结论（TL;DR）

【事实】django-layuix 自带 RBAC 权限判定、用户信息接口与前端实时通道；Celery、django-Q 属于业务侧选型，核心包不绑定任何任务队列。
【判断】异步任务应复用 Web 请求侧的 RBAC 权限码，但工作进程必须重新查询用户并按当前权限复核，不能只相信前端传来的权限快照。
【本期不做】不新增后端任务 API、不引入 Celery/django-Q 依赖、不改动核心路由。
【版本边界】django-Q 监控页 PoC 结论仅适用 1.17.0–1.20.0；1.22.0+ 以 `DJANGO_Q_INTEGRATION.md` 为准，业务侧 Celery/django-Q 示例仍有效。

---

## 0. 公共约定

### 0.1 权限上下文

- Web 侧沿用 `django_layuix.rbac.permissions` 的 `api_login_required`、`api_permission_required`。
- 任务入参只携带 `user_id` 与只读上下文（`permissions`、`roles`、`language`）；权限码必须在菜单/按钮管理中已注册，否则统一权限判定会拒绝。
- Worker 侧重新加载用户，并通过 `has_permission(user, code)` 复核；权限被撤销后，旧任务不得继续执行敏感逻辑。
- 前端 `currentUser` 来自 `GET /admin/api/rbac/userinfo/`，与任务接口使用同一套权限码。

### 0.2 进度上下文

后端仅负责产出结构化进度：

```json
{
  "percent": 42,
  "status": "正在处理第 42/100 条",
  "done": false,
  "error": ""
}
```

前端把该结构映射为 `LayuiUI.batchProgress(options)`：

```js
var task = LayuiUI.batchProgress({
    id: 'demo-export',
    title: '批量导出',
    percent: 0,
    status: '准备中',
    autoClose: 1800
});
task.start();

function applyProgress(data) {
    data = data || {};
    task.update({
        percent: data.percent || 0,
        status: data.status || '处理中'
    });
    if (data.done) {
        if (data.error) {
            task.finish({status: '失败：' + data.error, autoClose: false});
        } else {
            task.finish({status: '导出完成'});
        }
    }
}
```

`autoClose` 支持 `true`（默认约 1200 ms 后关闭）、数字毫秒数与 `false`（保持可见，需调用 `task.close()` 清理）。进度条渲染在顶层文档，样式复用 `--primary-color`、`--card-bg`、`--text-primary` 等现有主题变量。

### 0.3 业务侧通用代码

以下文件均属于接入方业务应用，不属于 django-layuix 核心包；路径仅用于示例。

```python
# demo/rbac_context.py
from django.contrib.auth import get_user_model
from django_layuix.rbac.engine import get_effective_permissions
from django_layuix.rbac.permissions import has_permission

PERMISSION = 'demo:export'


def build_context(user):
    """Web 请求侧构造只读上下文；不用于授权判断。"""
    roles = []
    if hasattr(user, 'roles'):
        roles = [
            {'id': role.id, 'code': role.code}
            for role in user.roles.filter(status=True)
        ]
    return {
        'user_id': user.pk,
        'permissions': sorted(get_effective_permissions(user)),
        'roles': roles,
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
    """任务侧进度回调：只写结构化状态，不直接操作浏览器。"""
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
        'percent': 0, 'status': '准备中', 'done': False, 'error': ''
    }
```

---

## 1. Celery 最小可用集成

### 1.1 配置

```python
# settings.py
CELERY_BROKER_URL = 'redis://127.0.0.1:6379/1'
CELERY_RESULT_BACKEND = 'redis://127.0.0.1:6379/2'
```

### 1.2 提交任务

```python
# demo/views.py
import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django_layuix.rbac.permissions import api_login_required, api_permission_required
from demo.rbac_context import PERMISSION, build_context
from demo.tasks import export_orders


@csrf_exempt
@api_login_required
@api_permission_required(PERMISSION)
def start_export(request):
    payload = json.loads(request.body or '{}')
    result = export_orders.delay(build_context(request.user), int(payload.get('total', 100)))
    return JsonResponse({'code': 200, 'data': {'task_id': result.id}})
```

### 1.3 任务与进度回调

```python
# demo/tasks.py
from celery import shared_task
from demo.progress import make_progress
from demo.rbac_context import load_authorized_user


@shared_task(bind=True)
def export_orders(self, context, total):
    user = load_authorized_user(context)  # 权限复核，失败即终止
    emit = make_progress(self.request.id)
    emit(0, '准备中')

    for index in range(total):
        # 示例：以当前用户身份处理一条业务数据
        process_one_row(user, index)
        percent = int((index + 1) * 100 / max(total, 1))
        status = '正在处理第 %d/%d 条' % (index + 1, total)
        emit(percent, status)
        self.update_state(state='PROGRESS', meta={'percent': percent, 'status': status})

    emit(100, '导出完成', done=True)
    return {'user_id': context['user_id'], 'total': total}
```

### 1.4 业务侧进度查询接口

该接口由接入方自行提供，django-layuix 不内置；仍需挂同一权限码。

```python
# demo/views.py
from celery.result import AsyncResult
from django.http import JsonResponse
from django_layuix.rbac.permissions import api_login_required, api_permission_required
from demo.progress import PREFIX, read_progress
from demo.rbac_context import PERMISSION


@api_login_required
@api_permission_required(PERMISSION)
def export_progress(request):
    task_id = request.GET.get('task_id', '')
    if not task_id:
        return JsonResponse({'code': 400, 'msg': '缺少 task_id'}, status=400)

    data = read_progress(task_id)
    result = AsyncResult(task_id)
    if result.state == 'FAILURE':
        data.update({'done': True, 'status': '任务失败', 'error': str(result.info)})
    elif result.state == 'SUCCESS' and not data.get('done'):
        data.update({'percent': 100, 'status': '导出完成', 'done': True})
    return JsonResponse({'code': 200, 'data': data})
```

### 1.5 前端监听

```js
// demo 页面：提交后调用 watchExportTask(taskId)
function watchExportTask(taskId) {
    var progress = LayuiUI.batchProgress({
        id: 'celery-export-' + taskId,
        title: '批量导出',
        percent: 0,
        status: '准备中',
        autoClose: 1800
    });
    progress.start();

    var timer = null;
    function stop() {
        if (timer) clearInterval(timer);
        timer = null;
    }
    function poll() {
        var url = '/admin/api/demo/export/progress/?task_id=' + encodeURIComponent(taskId);
        getApi(url, function (res) {
            if (!res || res.code !== 200 || !res.data) return;
            applyForTask(res.data);
        });
    }
    function applyForTask(data) {
        progress.update({percent: data.percent || 0, status: data.status || '处理中'});
        if (!data.done) return;
        stop();
        if (data.error) {
            progress.finish({status: '失败：' + data.error, autoClose: false});
        } else {
            progress.finish({status: '导出完成'});
        }
    }

    timer = setInterval(poll, 1000);
    poll();
}
```

---

## 2. django-Q 最小可用集成

### 2.1 配置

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
```

启动工作进程：`python manage.py qcluster`。

### 2.2 提交任务

django-Q 的示例使用业务侧 `job_id` 串起进度，便于前端查询；它不是 django-q 内部任务 ID。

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
    return JsonResponse({'code': 200, 'data': {'task_id': job_id}})
```

### 2.3 任务与进度回调

```python
# demo/tasks_q.py
from demo.progress import make_progress
from demo.rbac_context import load_authorized_user


def export_orders_q(job_id, context, total):
    user = load_authorized_user(context)  # 与 Celery 共用 RBAC 复核
    emit = make_progress(job_id)
    emit(0, '准备中')

    for index in range(total):
        process_one_row(user, index)
        emit(
            int((index + 1) * 100 / max(total, 1)),
            '正在处理第 %d/%d 条' % (index + 1, total),
        )

    emit(100, '导出完成', done=True)
```

### 2.4 业务侧进度查询接口

```python
# demo/views_q.py
from django.http import JsonResponse
from django_layuix.rbac.permissions import api_login_required, api_permission_required
from demo.progress import read_progress
from demo.rbac_context import PERMISSION


@api_login_required
@api_permission_required(PERMISSION)
def export_progress_q(request):
    job_id = request.GET.get('task_id', '')
    if not job_id:
        return JsonResponse({'code': 400, 'msg': '缺少 task_id'}, status=400)
    return JsonResponse({'code': 200, 'data': read_progress(job_id)})
```

前端复用第 1.5 节的 `watchExportTask(taskId)`，仅需把查询地址换成 `/admin/api/demo/export-q/progress/`；进度到顶后同样调用 `progress.finish(...)`，最终展示由 `batchProgress` 负责。

### 2.5 django-Q 监控页 PoC 边界（1.17.0–1.20.0）

【版本边界】本节 PoC 结论仅适用 1.17.0–1.20.0；1.22.0+ 以 `DJANGO_Q_INTEGRATION.md` 为准；业务侧 Celery/django-Q 示例仍有效。
【事实】1.17.0–1.20.0 中仓库未声明 django-q 依赖、未提供监控路由，也没有把 django-q 自带监控视图纳入 RBAC 菜单与权限体系。
【判断】1.17.0–1.20.0 的实现只能把“监控页”列为待 PoC，不得当作已交付能力对外承诺。

PoC 必须验证：

1. 监控入口是否作为菜单注册，并绑定已注册权限码（建议单独的 `demo:q_monitor:view`，不要直接复用 `config:view`）；
2. django-q 自带视图与 `api_login_required` / Token 解析是否兼容；若iframe 内无法携带 Bearer/X-Token，应由业务侧只读代理视图转发；
3. 集群任务状态、成功/失败结果、进度缓存三者的一致性，以及多 worker 下的轮询频率；
4. `batchProgress` 所需字段与 django-q 状态字段的映射边界，失败态是否保留进度条供人工处理；
5. 停用/卸载任务能力后，菜单、权限码与监控入口是否同步清理。

PoC 不包含：修改核心 `urls.py`、发布正式监控页、承诺任务热插拔、把 django-q 作为 django-layuix 运行时依赖。

---

## 3. 验收清单

- [ ] 任务接口与进度接口均返回 `{code: 200, data: ...}` 结构，并由 `api_permission_required` 保护。
- [ ] Worker 重新加载用户并调用 `has_permission`，不信任请求方传入的权限数组。
- [ ] 进度回调只写入结构化状态，浏览器侧统一通过 `LayuiUI.batchProgress` 渲染。
- [ ] 失败态调用 `finish({autoClose: false})`，成功态允许自动关闭。
- [ ] 后台接口权限码已注册到菜单/按钮，否则 `has_permission` 会按“未注册权限默认拒绝”处理。
- [ ] django-Q 监控页 PoC 结论仅适用 1.17.0–1.20.0；1.22.0+ 以 `DJANGO_Q_INTEGRATION.md` 为准。
