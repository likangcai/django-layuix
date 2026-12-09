# 认证与权限桥接指南

版本：v1.12　适用版本：django-layuix 3.1.21+

## 1. 结论

【事实】核心桥接层只依赖 Django，不依赖 DRF 或 Django Ninja；DRF/Ninja 均为可选适配器。
【判断】认证/权限桥接应当是**通用能力**，不绑定任何第三方业务项目。核心层不引入第三方 Web 框架，而是提供两个标准入口：

1. `django_layuix.integrations.auth`：通用认证桥接。
2. `django_layuix.rbac.permissions.has_permission()`：统一权限判定。

需要 DRF 的项目安装 DRF 后，可选用 `django_layuix.integrations.drf` 适配器；不需要 DRF 的项目继续使用现有 Django 原生视图。

## 2. 通用认证桥接

所有 RBAC API 的登录装饰器都委托给 `authenticate_request()`，它按优先级遍历已注册认证器：

| 认证器 | 默认优先级 | 说明 |
|---|---|---|
| `session` | 0 | Django Session |
| `settings:*` | 50+ | `LAYUI_RBAC_AUTHENTICATORS` 配置 |
| `simplejwt` | 50 | 仅在 DRF/SimpleJWT 已安装时注册 |
| `layuix_token` | 100 | 项目自带的 Bearer Token |

自定义认证器示例：

```python
# myproject/auth_bridge.py
def authenticate_by_header(request):
    token = request.META.get('HTTP_X_API_TOKEN')
    if not token:
        return None
    # 返回已认证的 Django User 对象
    return MyTokenService.verify(token)
```

```python
# settings.py
LAYUI_RBAC_AUTHENTICATORS = [
    'myproject.auth_bridge.authenticate_by_header',
]
```

也可以运行时注册：

```python
from django_layuix.integrations.auth import register_authenticator

register_authenticator(authenticate_by_header, name='my_header', priority=40)
```

## 3. 统一权限判定

```python
from django_layuix.rbac.permissions import has_permission

has_permission(request.user, 'project:create', request)
```

该函数对任意 Django User 对象生效，内部仍走 `UserProfile.has_perm()`，因此 RBAC1 继承、SSD/DSD、前置角色和角色级基数都保持一致。

## 4. DRF 适配器（可选）

安装 DRF 后：

```python
# settings.py
INSTALLED_APPS += ['rest_framework']

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'django_layuix.integrations.drf.SimpleJWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'django_layuix.integrations.drf.LayuiRBACPermission',
    ],
}
```

视图声明权限码：

```python
class ProjectViewSet(ModelViewSet):
    layui_permission = 'project:view'

    layui_permission_map = {
        'create': 'project:add',
        'update': 'project:edit',
        'destroy': 'project:delete',
    }
```

`LayuiRBACPermission.has_object_permission()` 默认复用同一判定；如需对象级规则，可在视图中覆盖。

## 5. 前后端分离场景

对于已有 JWT 认证和 DRF 的 Django 项目，无需改造成项目自带 Token：

1. 保留项目现有的 JWT 认证方式，并通过通用认证桥接注册认证器。
2. 在 DRF 视图使用 `LayuiRBACPermission`。
3. 将业务菜单写入 `sys_menu.permission`，例如 `project:add`。
4. 前端菜单/按钮由 `/admin/api/rbac/userinfo/` 与 `/admin/api/rbac/menus/frontend/` 提供。
5. 服务端由 `LayuiRBACPermission` 强制校验，前端隐藏只是体验优化。

这样后台与前端共享同一套用户、角色和权限数据，但认证方式可以保持项目现状。

## 6. Django Ninja 适配器（可选）

Django Ninja 直接使用 Django `HttpRequest`，因此通用认证桥接天然可用。额外提供两个可选工具，且不在核心依赖中引入 Ninja：

```python
# ninja_project/api.py
from ninja import NinjaAPI
from django_layuix.integrations.ninja import LayuiNinjaAuth, ninja_permission_required

api = NinjaAPI(auth=LayuiNinjaAuth())

@api.get('/projects/')
@ninja_permission_required('project:view')
def list_projects(request):
    return {'user': request.user.username}
```

- `LayuiNinjaAuth`：复用认证器注册表（Session、项目 Token、SimpleJWT 等）。
- `ninja_permission_required(code)`：校验失败时抛 Ninja `HttpError`（401/403），同时支持同步与异步视图。
- Ninja 未安装时，导入该模块会给出明确 `ImportError`，核心启动不受影响。

【判断】不需要为 Ninja 单独维护第二套权限数据；它与 DRF、原生视图共用 `has_permission()` 与 RBAC3/RBAC4 引擎。
- 【本期不做】独立 Ninja 示例项目：当前指南已给出可直接复用的配置片段。
- 【本期不做】Ninja 对象级权限钩子：当前仅提供操作级权限装饰器。
- 【本期不做】SimpleJWT 适配独立拆包：当前按需导入，不增加核心依赖。

## 7. 是否需要引入 DRF

【判断】不需要为了桥接而把 DRF 引入核心依赖：

- 当前 django-layuix 是轻量 Django App，核心 API 用原生视图已足够。
- DRF 项目通过可选适配器接入，不污染非 DRF 用户。
- 统一的是认证和权限协议，不是 Web 框架。

只有当你的项目本身已经重度依赖 DRF 的 Serializer、ViewSet、Router 和 OpenAPI 时，才需要安装 DRF；django-layuix 不要求也不强制。

---

## 8. Django + Vue3 前后端分离接入

适用版本：django-layuix 1.22.0+（原待确认能力落地）　作者：影子（Yingzi）

【事实】既有接口 `/admin/api/rbac/login/`、`/admin/api/rbac/userinfo/`、`/admin/api/rbac/menus/frontend/` 已覆盖登录、用户信息与菜单数据；1.22.0+ 新增 `/admin/api/rbac/current-user/routes/`，直接返回当前用户可访问的 SPA 路由。
【判断】服务端生成路由只用于入口可见性与体验；所有业务 API 仍必须由 `api_permission_required()` 或等价鉴权兜底。
【事实】后台写请求默认要求显式 Token（`ApiOriginGuardMiddleware`），跨域 SPA 应使用 Bearer Token，不依赖会话 Cookie 的 SameSite 行为。

### 8.1 新增路由接口契约（1.22.0+）

`GET /admin/api/rbac/current-user/routes/` 响应沿用 `{code: 200, msg: "success", data: ...}`：

| 字段 | 说明 |
|---|---|
| `data.routes` | 当前用户可访问路由数组，节点含 `name`、`path`、`component`、`meta` |
| `data.permissions` | 当前用户生效权限码，与 `/userinfo/` 一致 |

【判断】`component` 是前端组件标识字符串，不是可执行的 import 路径；必须在 SPA 侧白名单映射，避免任意动态导入。

### 8.2 最小可运行示例

```js
// src/api/layuix.js
const TOKEN_KEY = 'layuix_access_token';

export async function login(username, password) {
  const res = await fetch('/admin/api/rbac/login/', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({username: username, password: password})
  }).then(function (r) { return r.json(); });
  if (!res || res.code !== 200) throw new Error((res && res.msg) || '登录失败');
  const token = res.data.access_token;
  sessionStorage.setItem(TOKEN_KEY, token);
  return token;
}

export function authHeaders() {
  const token = sessionStorage.getItem(TOKEN_KEY);
  return token ? {'Authorization': 'Bearer ' + token} : {};
}

export async function loadCurrentUserRoutes() {
  const res = await fetch('/admin/api/rbac/current-user/routes/', {
    headers: authHeaders()
  }).then(function (r) { return r.json(); });
  if (!res || res.code !== 200) throw new Error((res && res.msg) || '路由读取失败');
  return res.data || {routes: [], permissions: []};
}
```

```js
// src/router/index.js
import { createRouter, createWebHistory } from 'vue-router'
import { loadCurrentUserRoutes } from '@/api/layuix'

const COMPONENTS = {
  '/dashboard': () => import('@/views/Dashboard.vue'),
  '/system/user': () => import('@/views/system/UserView.vue')
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {path: '/login', name: 'login', component: () => import('@/views/Login.vue')}
  ]
})

let mountedRoutes = []

export async function applyLayuixRoutes() {
  const data = await loadCurrentUserRoutes()
  mountedRoutes.forEach(function (route) {
    if (router.hasRoute(route.name)) router.removeRoute(route.name)
  })
  mountedRoutes = (data.routes || []).map(function (item) {
    return {
      name: item.name,
      path: item.path,
      component: COMPONENTS[item.component || item.path] ||
        (() => import('@/views/NotFound.vue')),
      meta: item.meta || {}
    }
  })
  mountedRoutes.forEach(function (route) { router.addRoute(route) })
  return mountedRoutes
}

export default router
```

【边界】前端隐藏入口不代表接口安全；切换账号或租户后先 `removeRoute` 再 `addRoute`，并重新拉取 `/userinfo/` 与 `/current-user/routes/`（多租户见 `MULTI_TENANT_GUIDE.md`）。

---

## 9. django-Q 监控页接入

适用版本：django-layuix 1.22.0+（原待确认能力落地）　作者：影子（Yingzi）

【事实】1.17.0～1.22.0 中 django-Q 监控页仅为 PoC，未进入正式菜单与权限体系；1.22.0+ 原待确认能力落地，采用“业务侧只读代理 + 权限码”的方式接入。
【判断】iframe 直接嵌入 django-q 自带视图无法可靠携带 Bearer/X-Token；代理视图复用 `api_login_required` 与 `api_permission_required('task:q_monitor:view')`，只返回统计摘要。
【处理】权限码 `task:q_monitor:view` 需先注册到权限目录并授权；菜单指向业务侧代理地址（如 `/admin/api/demo/q-monitor/summary/`），不要把 django-q 管理视图直接挂到 admin site。
【边界】监控页只读，不提供任务重试、删除或调度编辑；完整配置、任务提交、进度接口与验收清单见 `DJANGO_Q_INTEGRATION.md`。


---

## 10. 用户模型集成边界

【事实】启用 `django_layuix.rbac` 时，项目必须设置 `AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'`。`UserProfile` 继承 `AbstractUser`，Django 要求同一项目中只能有一个启用的 `AbstractUser` 具体子类。

【风险】如果宿主项目**保留自建的 `AbstractUser` 子类**（如 `users.User`）并同时启用 `django_layuix.rbac`，Django 的 `auth.E304` 检查会报错：两者都定义了 `groups` / `user_permissions` 反向访问器，且未定制 `related_name`。

【处理】二选一，不要共存：

1. **推荐**：采用 `django_layuix_rbac.UserProfile` 作为唯一用户模型，宿主业务表通过 `AUTH_USER_MODEL` 外键引用它；存量用户数据用数据迁移脚本导入（见下文）。
2. 宿主必须保留自己的用户模型时：不要启用 `django_layuix.rbac`，只安装核心主题包（见 `INTEGRATION_DECISIONS.md` D-01）。

【事实】`OperationLog.user` 外键已设置 `related_name='+'`，不会在宿主项目产生 `operationlog_set` 反向访问器冲突。

【边界】切换 `AUTH_USER_MODEL` 属于项目初始化期决策，运行中切换需要数据迁移。

### 10.1 存量用户导入

提供 `import_auth_users` 命令，从宿主旧用户表导入用户到 `sys_user`：

```bash
# 预览（不写库）
python manage.py import_auth_users --source-table auth_user --dry-run

# 导入并给所有用户绑定 admin 角色（密码哈希原样迁移）
python manage.py import_auth_users --source-table auth_user --role admin

# 按源表字段映射角色：is_staff 非 0 的用户绑定 editor 角色
python manage.py import_auth_users --source-table users_user --role-map 'is_staff=editor' --skip-existing
```

【事实】命令直接拷贝 `password` 字段（不调用 `set_password`），旧系统密码哈希继续可用；`phone`、`create_time` 等 NOT NULL 列由模型默认值填充，不需要在 SQL 中显式指定。
【边界】命令要求 `AUTH_USER_MODEL = django_layuix_rbac.UserProfile`；源表名与列名只允许字母数字下划线，防止 SQL 注入；导入前建议先 `--dry-run` 预览。

如需手写 SQL（例如源表结构与 Django 完全不同），按以下模板处理 NOT NULL 列：

```sql
INSERT INTO sys_user (
    username, password, email, first_name, last_name,
    is_active, is_staff, is_superuser,
    phone, theme, language, create_time, update_time
)
SELECT
    username, password, email, first_name, last_name,
    is_active, is_staff, is_superuser,
    '', '默认浅色', 'zh-hans', NOW(), NOW()
FROM auth_user
WHERE username NOT IN (SELECT username FROM sys_user);
```

【事实】`phone` 有 `default=''`、`theme`/`language` 有默认值、`create_time`/`update_time` 有 `auto_now_add/auto_now`，但直接写 INSERT ... SELECT 时这些列必须显式给值（MySQL 严格模式不隐式套默认值）。

