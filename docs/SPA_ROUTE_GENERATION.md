# 从 currentUser.menus 生成 Vue Router 动态路由

作者：影子（Yingzi）　版本：v1.0　日期：2026-12-01

适用版本：django-layuix 1.17.0+（原 1.12.0 候选池能力）；Vue Router 4.x

## 结论（TL;DR）

【事实】`/admin/api/rbac/userinfo/` 返回 `currentUser.menus`（已按后台可见性、角色与插件状态过滤的菜单树）和 `currentUser.permissions`（生效权限码数组）。
【判断】前端仍应按 `menu.permission` 二次过滤，但服务端业务接口必须独立鉴权，前端过滤只用于路由可见性与体验。
【本期不做】不改动后台菜单结构、不提供后端路由生成接口、不承诺 Vue 2 / Vue Router 3 兼容。
【边界】本项目不规定 `component` 到前端组件的映射规则；后端仅透传字符串，由具体 SPA 项目自行约定。

---

## 1. 数据契约

`currentUser.menus` 中的节点字段以实际接口为准：

| 字段 | 用途 |
|---|---|
| `id` / `parent_id` | 菜单树关系 |
| `name` | 菜单标题，已按用户语言本地化 |
| `path` | 菜单路径，例如 `/system/menu` |
| `component` | 前端组件标识，可为空 |
| `menu_type` | `1` 目录、`2` 菜单、`3` 按钮权限 |
| `permission` | 权限码，例如 `menu:view` |
| `sort` | 排序值 |
| `children` | 子菜单数组 |

`currentUser.permissions` 来自 `get_effective_permissions(user)`，包含角色继承后的权限码。超级用户以 `is_superuser` 标记放行。

---

## 2. 完整 JS 示例

以下示例可直接放到 `src/router/index.js`（或其他使用 ESM 写法的入口文件）；`COMPONENTS` 由业务项目补充。

```js
// src/router/index.js
import { createRouter, createWebHistory } from 'vue-router'

// 业务项目维护“组件标识 -> 组件工厂”白名单，避免后端字符串直接触发任意动态 import。
const COMPONENTS = {
  '/dashboard': () => import('@/views/Dashboard.vue'),
  '/system/menu': () => import('@/views/system/MenuView.vue'),
  '/system/role': () => import('@/views/system/RoleView.vue'),
  '/system/user': () => import('@/views/system/UserView.vue'),
  '/system/config': () => import('@/views/system/ConfigView.vue'),
  '/plugin/dependencies': () => import('@/views/plugin/PluginDependencies.vue')
}

const AdminLayout = () => import('@/layouts/AdminLayout.vue')

const staticRoutes = [
  { path: '/login', name: 'login', component: () => import('@/views/Login.vue'), meta: { public: true } },
  { path: '/403', name: 'forbidden', component: () => import('@/views/Forbidden.vue'), meta: { public: true } },
  { path: '/404', name: 'not-found', component: () => import('@/views/NotFound.vue'), meta: { public: true } }
]

// fallback 路由放在最后：未知路径统一进入 404，已登录但无权限的路径由权限过滤后落到 404/403。
const fallbackRoute = {
  path: '/:pathMatch(.*)*',
  name: 'fallback',
  redirect: () => ({ name: 'not-found' })
}

const router = createRouter({
  history: createWebHistory(),
  routes: [...staticRoutes, fallbackRoute]
})

let mountedRoutes = []

function asArray(value) {
  return Array.isArray(value) ? value : []
}

function normalizePath(value) {
  const raw = String(value == null ? '' : value).trim()
  if (!raw) return ''
  const withSlash = raw.startsWith('/') ? raw : '/' + raw
  return withSlash.replace(/\/{2,}/g, '/').replace(/\/$/, '') || '/'
}

function joinPath(parent, child) {
  const normalizedChild = normalizePath(child)
  if (!normalizedChild) return normalizePath(parent) || '/'
  if (normalizedChild.startsWith('/')) return normalizedChild
  const base = normalizePath(parent) || ''
  return (base + '/' + normalizedChild).replace(/\/{2,}/g, '/')
}

function routeName(menu, path) {
  const base = String(menu.id || path || 'route').replace(/[^A-Za-z0-9_-]/g, '_')
  return 'menu-' + base
}

function resolveComponent(menu, fullPath) {
  const candidates = [menu.component, fullPath].filter(Boolean)
  for (const candidate of candidates) {
    if (COMPONENTS[candidate]) return COMPONENTS[candidate]
  }
  return null
}

function canAccess(menu, currentUser) {
  if (currentUser.is_superuser) return true
  const code = String(menu.permission || '').trim()
  if (!code) return true // 目录节点通常不带权限码
  const permissions = asArray(currentUser.permissions)
  return permissions.indexOf(code) > -1
}

function filterMenus(menus, currentUser) {
  return asArray(menus).reduce((result, menu) => {
    if (!canAccess(menu, currentUser)) return result

    const children = filterMenus(menu.children, currentUser)
    const component = resolveComponent(menu, normalizePath(menu.path))
    const isDirectory = Number(menu.menu_type) === 1 || children.length > 0
    // 目录没有组件但有可访问子节点时保留为布局壳；完全不可解析的节点直接丢弃。
    if (!children.length && !component && isDirectory) return result

    result.push({ ...menu, children, _component: component })
    return result
  }, [])
}

function firstChildPath(children) {
  for (const child of children) {
    if (child.children && child.children.length) {
      return firstChildPath(child.children)
    }
    const path = normalizePath(child.path)
    if (path) return path
  }
  return '/404'
}

function toRoutes(menu, parentPath, currentUser) {
  const ownPath = normalizePath(menu.path)
  // 没有路径的分组节点把子节点提升到当前层级，避免生成重复路由。
  if (!ownPath) {
    return asArray(menu.children).reduce(
      (routes, child) => routes.concat(toRoutes(child, parentPath, currentUser)),
      []
    )
  }

  const fullPath = joinPath(parentPath, ownPath)
  const children = asArray(menu.children).reduce(
    (routes, child) => routes.concat(toRoutes(child, fullPath, currentUser)),
    []
  )
  const component = menu._component || resolveComponent(menu, fullPath)
  const meta = {
    title: menu.name,
    icon: menu.icon,
    permission: menu.permission || '',
    menuId: menu.id
  }

  if (children.length) {
    return [{
      path: fullPath,
      name: routeName(menu, fullPath),
      component: component || AdminLayout,
      redirect: component ? undefined : { path: firstChildPath(children) },
      meta,
      children
    }]
  }

  if (!component) return []
  return [{ path: fullPath, name: routeName(menu, fullPath), component, meta }]
}

export function buildDynamicRoutes(currentUser) {
  // 后端已过滤一次；这里再做一次权限码过滤，避免菜单缓存与权限变更不同步。
  const menus = filterMenus(currentUser && currentUser.menus, currentUser || {})
  return menus.reduce(
    (routes, menu) => routes.concat(toRoutes(menu, '/', currentUser || {})),
    []
  )
}

export function applyUserRoutes(currentUser) {
  mountedRoutes.forEach((route) => {
    if (route.name && router.hasRoute(route.name)) router.removeRoute(route.name)
  })
  mountedRoutes = buildDynamicRoutes(currentUser)
  mountedRoutes.forEach((route) => router.addRoute(route))
  return mountedRoutes
}

export function loadCurrentUser() {
  return fetch('/admin/api/rbac/userinfo/', { credentials: 'same-origin' })
    .then((response) => {
      if (response.status === 401) throw new Error('登录已过期')
      return response.json()
    })
    .then((res) => {
      if (!res || res.code !== 200) throw new Error((res && res.msg) || '用户信息读取失败')
      return res.data || {}
    })
}

// 应用启动或重新登录后调用：
// loadCurrentUser().then(applyUserRoutes)
export default router
```

---

## 3. 关键行为说明

1. **权限码过滤**：`canAccess` 以 `menu.permission` 对齐 `currentUser.permissions`；超级用户直接放行。按钮权限码（`menu_type === 3`）不会生成路由，但可在页面内按同一函数控制按钮显示。
2. **目录与叶子**：有子菜单且没有组件映射的节点使用 `AdminLayout` 作为布局壳；无路径的分组节点把子节点提升到当前层级。
3. **组件白名单**：后端 `component` 只是字符串标识，必须经 `COMPONENTS` 映射，不能直接拼进 `import()`。
4. **fallback**：`/:pathMatch(.*)*` 已预注册为最低优先级路由；动态路由被移除后，旧路径自动落到 404，不会残留可访问页面。
5. **重复注册**：切换账号时先 `removeRoute`，再 `addRoute`，避免同名路由覆盖或旧路由残留。
6. **服务端兜底**：前端隐藏入口不代表接口安全；所有业务 API 仍需 `api_permission_required(...)` 或等价鉴权。

---

## 4. 验收清单

- [ ] 从 `/admin/api/rbac/userinfo/` 取得 `menus` 与 `permissions` 后可生成完整路由树。
- [ ] 去掉某权限码后，对应菜单不会生成路由，刷新后访问其路径进入 404。
- [ ] 超级用户能看到全部已注册菜单；普通用户只看到权限码匹配的菜单。
- [ ] 目录节点可正确展开子路由，叶子节点组件由白名单映射。
- [ ] 二次登录不会重复注册同名路由，也没有上一次账号的动态路由残留。
