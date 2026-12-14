# 官方插件模板仓库约定

作者：影子（Yingzi）　版本：v1.2　日期：2026-12-09

适用版本：django-layuix 3.1.143+（manifest 示例最低版本为 3.1.49）

## 结论（TL;DR）

1. 当前核心通过 `PluginConfig.get_plugin_metadata()` 读取插件元数据，通过 `entry_points` 或 `INSTALLED_APPS` 发现插件；核心没有内置 `manifest.json` 加载器，但已提供独立的 i18n 注册 API。
2. 官方模板仓库应以 `manifest.json` 作为唯一约定源，`apps.py` 读取它并映射到 `PluginConfig`，避免元数据在 Python、TOML、文档三处漂移。
3. 不在核心新增 manifest 解析；核心已提供 `install_plugin` 管理命令与安装 API（`POST /admin/api/rbac/plugins/install/`，见 `PLUGIN_GUIDE.md` 第 9.1 节）；i18n 注册接口见 `django_layuix.i18n_registry.register_plugin_messages()`。
4. 官方仓库暂未提供 Cookiecutter 脚手架与发布流水线模板，按本文目录约定自建即可。

---

## 1. 推荐目录结构

```text
django-layuix-plugin-template/
├── .github/
│   └── workflows/
│       └── ci.yml                      # 安装、migrate、check、测试
├── docs/
│   ├── CONFIGURATION.md
│   └── I18N.md
├── example/
│   └── demo_site/
│       ├── manage.py
│       └── demo_site/
│           ├── settings.py             # INSTALLED_APPS 接入示例
│           └── urls.py
├── src/
│   └── django_layuix_plugin_template/
│       ├── __init__.py
│       ├── apps.py                     # PluginConfig 子类，读取 manifest.json
│       ├── urls.py                     # 业务 API 路由
│       ├── views.py                    # api_login_required / api_permission_required
│       ├── manifest.json               # 模板清单（唯一元数据约定源）
│       ├── locale/
│       │   └── zh_Hans/LC_MESSAGES/django.po
│       ├── migrations/
│       │   └── __init__.py
│       └── static/
│           └── django_layuix_plugin_template/
│               └── js/
│                   └── i18n.js         # 插件字典注册脚本
├── tests/
│   ├── test_manifest.py
│   └── test_permissions.py
├── MANIFEST.in
├── pyproject.toml
└── README.md
```

约束：

- 包名统一使用 `django_layuix_plugin_*` 前缀，Python 模块名用下划线。
- 插件静态资源放在 `static/<app_label>/` 下，不直接写入核心 `static/layui/`。
- 插件带模型或迁移时必须加入 `INSTALLED_APPS`；仅发布 API/菜单时可用 entry point 发现。
- 权限码统一使用 `<plugin_key>:<action>`，且必须在菜单/按钮声明中注册；默认 `has_permission` 对未注册权限一律拒绝，仅当 `LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS=True`（默认 `False`）时放行。

---

## 2. manifest 约定

```json
{
  "key": "template",
  "name": "插件模板",
  "version": "1.0.0",
  "description": "django-layuix 官方插件模板",
  "min_layuix_version": "3.1.49",
  "dependencies": ["django>=4.2", "django-layuix>=3.1.49"],
  "entry_point": "django_layuix_plugin_template.apps:TemplatePluginConfig",
  "api_prefix": "/admin/api/template/",
  "menu_path": "/template/home",
  "i18n": {
    "namespace": "template",
    "script": "django_layuix_plugin_template/js/i18n.js"
  },
  "menus": [
    {
      "name": "模板插件",
      "icon": "layui-icon-app",
      "path": "/template/home",
      "menu_type": 2,
      "sort": 90,
      "parent": null
    }
  ],
  "buttons": [
    {"name": "查看模板", "parent": "模板插件", "permission": "template:view", "sort": 1},
    {"name": "编辑模板", "parent": "模板插件", "permission": "template:edit", "sort": 2}
  ]
}
```

字段映射：

| manifest 字段 | `PluginConfig` 字段 | 说明 |
|---|---|---|
| `key` | `plugin_key` | 插件唯一键，系统保留键不可使用 |
| `name` | `plugin_name` | 展示名称 |
| `version` | `plugin_version` | 语义化版本 |
| `description` | `plugin_description` | 简短描述 |
| `api_prefix` | `plugin_api_prefix` | 业务 API 前缀 |
| `menu_path` | `plugin_menu_path` | 默认菜单路径 |
| `dependencies` | `plugin_dependencies` | 支持 `pkg>=1.0`、`pkg==1.0` 等写法 |
| `min_layuix_version` | `min_layuix_version` | 仅用于启动校验，不写入注册表 |
| `entry_point` | `pyproject.toml` | 独立于 `PluginConfig` 的发布元数据 |
| `i18n` / `menus` / `buttons` | 模板扩展字段 | 由 `apps.py` 与前端脚本消费 |

注意：`source`、`is_active`、`validation_error` 由核心注册表维护，不要写入 manifest。

---

## 3. apps.py 示例

```python
# src/django_layuix_plugin_template/apps.py
import json
from pathlib import Path

from django_layuix.plugins import PluginConfig

MANIFEST_PATH = Path(__file__).with_name('manifest.json')
MANIFEST = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))


def _menu_tuple(item):
    # 6 元组：名称、图标、路径、菜单类型、排序、父菜单名称
    return (
        item['name'], item.get('icon', ''), item.get('path', ''),
        int(item.get('menu_type', 2)), int(item.get('sort', 0)), item.get('parent'),
    )


def _button_tuple(item):
    # 4 元组：名称、父菜单名称、权限码、排序
    return (item['name'], item['parent'], item['permission'], int(item.get('sort', 0)))


class TemplatePluginConfig(PluginConfig):
    name = 'django_layuix_plugin_template'
    label = 'django_layuix_plugin_template'
    verbose_name = MANIFEST['name']

    plugin_key = MANIFEST['key']
    plugin_name = MANIFEST['name']
    plugin_version = MANIFEST['version']
    plugin_description = MANIFEST.get('description', '')
    plugin_api_prefix = MANIFEST.get('api_prefix', '')
    plugin_menu_path = MANIFEST.get('menu_path', '')
    plugin_dependencies = tuple(MANIFEST.get('dependencies') or ())
    min_layuix_version = MANIFEST.get('min_layuix_version')

    plugin_menus = tuple(_menu_tuple(item) for item in MANIFEST.get('menus') or ())
    plugin_buttons = tuple(_button_tuple(item) for item in MANIFEST.get('buttons') or ())

    def on_enable(self):
        # 插件启用后的初始化逻辑；不要在此处直接写数据库迁移。
        pass

    def on_disable(self):
        # 插件停用后的清理逻辑；菜单由核心按 plugin_key 回收。
        pass
```

发布配置：

```toml
# pyproject.toml
[project.entry-points."django_layuix.plugins"]
django_layuix_plugin_template = "django_layuix_plugin_template.apps:TemplatePluginConfig"
```

```python
# example/demo_site/settings.py（包含模型或迁移时需要）
INSTALLED_APPS += ['django_layuix_plugin_template.apps.TemplatePluginConfig']
```

后台菜单与按钮由核心在迁移后调用 `register_plugin_menus(key, instance)` 注册；按钮的 `parent` 必须与 `plugin_menus` 中的菜单名称一致。

---

## 4. API 与权限声明示例

```python
# src/django_layuix_plugin_template/views.py
from django.http import JsonResponse
from django_layuix.rbac.permissions import api_login_required, api_permission_required


@api_login_required
@api_permission_required('template:view')
def overview(request):
    return JsonResponse({'code': 200, 'data': {'plugin': 'template'}})
```

```python
# src/django_layuix_plugin_template/urls.py
from django.urls import path
from .views import overview

urlpatterns = [path('overview/', overview, name='template_overview')]
```

插件 API 应沿用后台 `/admin/api/...` 前缀挂载方式；不要在根 `urls.py` 裸挂业务路由，以免被后台 catch-all 拦截。API 必须自行声明权限装饰器，前端隐藏按钮不能替代服务端鉴权。

---

## 5. i18n 注册示例

1. 核心 `i18n.js` 暴露 `I18N.messages` 与 `t(key, params)`，没有 `register` 接口；新文案默认不应侵入核心字典。
2. 模板仓库使用带命名空间的字典合并脚本，且只补缺失键，不覆盖核心键。

```js
// static/django_layuix_plugin_template/js/i18n.js
(function (global) {
    'use strict';

    var dictionaries = {
        'zh-hans': {
            'template.title': '模板插件',
            'template.overview': '插件概览',
            'template.permission.view': '查看模板'
        },
        'en': {
            'template.title': 'Template Plugin',
            'template.overview': 'Plugin overview',
            'template.permission.view': 'View template'
        }
    };

    function registerI18n() {
        var I18N = global.I18N;
        if (!I18N || !I18N.messages) {
            setTimeout(registerI18n, 50);
            return false;
        }
        Object.keys(dictionaries).forEach(function (lang) {
            var target = I18N.messages[lang] || (I18N.messages[lang] = {});
            Object.keys(dictionaries[lang]).forEach(function (key) {
                if (!Object.prototype.hasOwnProperty.call(target, key)) {
                    target[key] = dictionaries[lang][key];
                }
            });
        });
        if (global.document && typeof global.renderI18n === 'function') {
            global.renderI18n();
        }
        return true;
    }

    global.PluginTemplateI18n = {register: registerI18n};
    return registerI18n();
})(window);
```

页面接入顺序：

```html
<script src="/static/layui/js/i18n.js"></script>
<script src="/static/django_layuix_plugin_template/js/i18n.js"></script>
```

所有文案使用 `data-i18n="template.overview"` 或 `{{ t('template.overview') }}`；键名必须以插件 key 作为命名空间前缀。

---

## 6. 验收清单

- [ ] `manifest.json` 与 `PluginConfig` 字段一一对应，版本号与依赖写法一致。
- [ ] entry point 指向 `PluginConfig` 子类；包含模型时同步加入 `INSTALLED_APPS`。
- [ ] 菜单为 6 元组、按钮为 4 元组，按钮父菜单名称与菜单名称完全匹配。
- [ ] 业务 API 使用 `api_login_required` 与 `api_permission_required`。
- [ ] i18n 脚本只补缺失键，不覆盖核心字典，并可由页面重复调用。
- [ ] 依赖不满足时插件保持停用，错误信息可在 Django Admin「插件注册」中查看。
