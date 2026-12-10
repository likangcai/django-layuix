# 第三方插件体系

版本：v2.2　适用版本：django-layuix 2.0.0+（完整热插拔从 2.0.0 起提供）

## 结论（TL;DR）
【事实】插件通过 `PluginConfig`、菜单声明、API 路由与数据库注册表接入后台。
【判断】插件启用状态持久化，`entry_points` 只负责发现，不覆盖管理员停用决定。
【已实现】完整热插拔已实现：纯 Python 插件可运行时安装、模块级加载/重载/卸载，URL 注册表动态拼装并自动刷新 Django URL 缓存。
【边界】带 Django 模型或 `INSTALLED_APPS` 变更的插件采用分阶段安装（安装 → 提示迁移/重启 → 生效），这是 Django 约束下的完整流程，不再写为“明确不做”。
【已实现】插件依赖可视化检查页已提供，入口在“系统管理 → 插件依赖”，新增安装入口与代码级重载/卸载提示。
【已实现】插件级配置表单见“插件配置”API。
【已实现】官方插件模板仓库约定见 `PLUGIN_TEMPLATE_REPOSITORY.md`。

---

## 1. 插件组成

| 部分 | 必需 | 说明 |
|---|---|---|
| Django App | 条件必需 | 仅带 models/migrations 或需要完整 App 生命周期时加入 `INSTALLED_APPS` |
| `PluginConfig` 子类 | 是 | 统一元数据、校验、菜单注册与生命周期钩子 |
| 菜单与按钮权限 | 否 | 在 `plugin_menus` / `plugin_buttons` 中声明 |
| API 路由 | 否 | 用 `register_plugin_urls(key, urlpatterns)` 或 `plugin_urls` 声明，核心自动拼装 |
| entry point | 否 | 独立 pip 包发布后自动被系统发现 |

## 2. 项目内插件示例

```python
# myapp/apps.py
from django_layuix.plugins import PluginConfig

class MyAppConfig(PluginConfig):
    name = 'myapp'
    label = 'myapp'

    plugin_key = 'my_crm'
    plugin_name = 'CRM 插件'
    plugin_version = '1.0.0'
    plugin_description = '客户与商机管理'
    plugin_api_prefix = '/admin/api/my_crm/'
    plugin_menu_path = '/mycrm/customers'
    plugin_dependencies = ('requests>=2.0',)
    min_layuix_version = '3.1.42'

    plugin_menus = [
        ('CRM 管理', 'layui-icon-component', '/mycrm/customers', 2, 1, None),
    ]
    plugin_buttons = [
        ('新增客户', 'CRM 管理', 'mycrm:add', 1),
    ]

    def on_enable(self):
        print('CRM enabled')

    def on_disable(self):
        print('CRM disabled')
```

```python
# settings.py
INSTALLED_APPS += ['myapp.apps.MyAppConfig']
```

执行 `python manage.py migrate && python manage.py init_menu` 即可。

## 3. 独立 pip 包插件（entry point）

第三方包在自己的 `pyproject.toml` 中声明：

```toml
[project.entry-points."django_layuix.plugins"]
my_crm = "my_crm.plugin:MyCrmPluginConfig"
```

安装该包并执行 `migrate` 后，django-layuix 在 `post_migrate` 阶段会自动：

1. 加载 `MyCrmPluginConfig`；
2. 校验依赖与版本；
3. 写入 `sys_plugin_registry`（`source='entry_point'`）；
4. 若依赖满足，自动注册声明的菜单与按钮权限。

> 注意：entry point 负责“发现与元数据注册”。若插件包含模型、迁移或需要完整的 Django App 生命周期，仍需把对应 App 加入 `INSTALLED_APPS`。

## 4. 版本与依赖校验

`plugin_dependencies` 支持 `package`、`package>=1.0`、`package==1.0` 等常见写法；`django-layuix` 与 `django_layuix` 等价。

`min_layuix_version` 用于声明最低 django-layuix 版本。

校验失败时：

- 插件在 `sys_plugin_registry.is_active` 被置为 `False`；
- 原因写入 `validation_error`；
- `on_enable()` 不会被调用；
- 系统不会因插件异常而拒绝启动。

## 5. 启用/停用

Django Admin「插件注册」提供 `is_active` 开关：

- 由停用改为启用时调用 `on_enable()`；
- 由启用改为停用时调用 `on_disable()`；
- 状态变化写入数据库，跨进程生效；
- `list_plugins()` 只返回启用且校验通过的插件。

也可编程调用：

```python
from django_layuix.rbac.plugins import set_plugin_active, unregister_plugin

set_plugin_active('my_crm', False)
unregister_plugin('my_crm')
```

## 6. API 路由注入

不要在根 `urls.py` 写业务 API，否则可能被 `/admin/` 的 catch-all 拦截：

```python
from django.contrib.admin import site
from django.urls import path, include

original = site.get_urls
def patched():
    return [path('api/my_crm/', include('my_crm.urls'))] + original()
site.get_urls = patched
```

## 7. 前端插件清单接口

```http
GET /admin/api/rbac/plugins/manifest/
```

返回每个启用插件的：

- 基础元数据：`key/name/version/api_prefix/menu_path`
- `menus`：该插件的菜单树（按 `plugin_key` 聚合）
- `permissions`：该插件的权限码列表

分离前端可据此动态挂载路由与按钮权限；服务端仍需在业务 API 上使用 `api_permission_required`。

## 8. 数据库表

| 表 | 用途 |
|---|---|
| `sys_plugin_registry` | 插件元数据、来源、依赖、校验错误、启停状态 |
| `sys_menu.plugin_key` | 菜单/按钮归属的插件标识 |

## 9. 完整热插拔（运行时安装 / 加载 / 重载 / 卸载）

热插拔由 `django_layuix.rbac.plugin_loader` 实现：使用 `threading.RLock` 保护内存注册表，
`importlib.invalidate_caches()` + `sys.modules` 包级清理 + `PluginConfig` 子类重新发现完成
模块级替换；重载失败会回滚旧类对象与模块缓存，不留半加载状态。插件 URL 由可变注册表动态拼装，
增删时调用 `django.urls.clear_url_caches()`，无需重启即可生效。

### 9.1 纯 Python 插件：即时生效

不含 Django 模型、不需要修改 `INSTALLED_APPS` 的插件，可在运行时完成完整生命周期：

- 安装：`POST /admin/api/rbac/plugins/install/`，入参 `{"key": "...", "module_path": "...", "package": "可选"}`；
- 代码级重载：`POST /admin/api/rbac/plugins/<key>/reload/`，替换 `sys.modules` 中的包与子模块，更新类缓存；
- 完整卸载：`POST /admin/api/rbac/plugins/<key>/unload/`，同时移除 Python 代码、插件 URL、菜单与注册行；
- 状态查询：`GET /admin/api/rbac/plugins/install-status/`，返回 `plugins`（含停用/失败项，每项含
  `install_status` / `module_path` / `installed_version` / `requires_restart` / `code_loaded_at`）与顶层
  `requires_restart` key 列表。

安装接口返回 `install_status='pending_restart'` 时表示仅完成登记、代码尚未加载，消息为“已登记，待迁移/重启后生效”，前端按“已登记待生效”展示。

所有写接口要求 `plugin:edit` 权限，查询接口要求 `plugin:view` 权限。
前端“系统管理 → 插件依赖”页面提供安装入口与代码级重载/卸载提示。

```python
# 编程调用示例
from django_layuix.rbac.plugins import install_plugin, full_unload_plugin
from django_layuix.rbac.plugin_loader import reload_plugin_code, is_code_loaded

data, error = install_plugin('my_crm', 'my_crm.apps')
if not error and is_code_loaded('my_crm'):
    reload_plugin_code('my_crm')
result, error = full_unload_plugin('my_crm')
```

### 9.2 带 Django 模型或 INSTALLED_APPS 变更：分阶段安装

Django 的 app registry 在进程启动时固化，模型与 `INSTALLED_APPS` 无法在不重启的进程中安全替换。
这类插件采用分阶段安装，属于 Django 约束下的完整流程：

1. 调用安装 API/命令，传入模块路径；加载器发现模型/app 相关异常时不中断服务；
2. 系统写入注册行，标记 `requires_restart=True`、`install_status='pending_restart'`、`is_active=False`，并记录原因；
3. 管理员执行 `python manage.py migrate`，必要时把插件 App 加入 `INSTALLED_APPS`；
4. 按插件要求配置 `INSTALLED_APPS` 后执行迁移并重启；`post_migrate` 会自动恢复 `pending_restart` 记录，
   重新加载代码、注册菜单/URL 并转正为 `installed`。恢复失败时写入 `validation_error` 并标记 `failed`。

`POST /admin/api/rbac/plugins/<key>/reload/` 对未加载代码的待重启插件执行“停用→启用”回退，不做代码级替换；
已加载代码的插件执行代码级重载，并重新注册菜单与 URL。当前未启用的插件重载时不会改变启用状态。

### 9.3 命令行安装

```bash
python manage.py install_plugin my_crm my_crm.apps --package my-crm==1.0.0
```

命令复用同一安装器，输出中文提示（模块路径、版本、安装状态、菜单数量、是否需迁移/重启）。
`--package` 通过 `sys.executable -m pip install` 安装，带超时与错误捕获，不使用 shell 拼接。

### 9.4 依赖图与安装状态

依赖声明支持 `plugin:<key>` / `@plugin:<key>` 显式插件依赖；未带前缀时若依赖名与已注册插件 key 一致，
也按插件依赖处理，其余按包依赖交给 `importlib.metadata` 校验。安装与卸载前会做环检测：

- 安装引入环时直接拒绝并回滚；
- 卸载存在依赖方时拒绝，返回 `dependents` 列表与 `requires_restart=True`。

`PluginRegistry` 新增字段：`module_path`、`installed_version`、`code_loaded_at`、
`requires_restart`、`install_status`（`registered` / `installed` / `pending_restart` / `failed`）。

## 10. 约束

- 插件 API 必须自行挂 `api_permission_required`，否则只有登录校验。
- 插件按钮权限码不得与内置权限目录冲突；冲突时菜单注册直接失败，避免授权插件菜单后获得内置权限。
- `PluginConfig.enabled` 与 `PluginRegistry.is_active` 联动：显式保存 `enabled` 时会同步插件启停状态；未传 `enabled` 时保留原值。
- 插件菜单 `path` 若是业务路径，后端 `django_layuix/templatetags/sidebar_menu.py` 的 `MENU_PATH_MAP` 与前端路由映射需同步。
- 分阶段安装的插件必须完成“迁移 + 重启 + 启用”三步后才生效；纯 Python 插件无需重启。
- 多进程部署时，代码级热插拔仅作用于当前进程；其它进程将在重启或收到相同安装命令后生效。
