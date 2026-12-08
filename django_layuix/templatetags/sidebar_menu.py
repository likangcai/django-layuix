# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : sidebar_menu.py
# -----------------------------
"""django-layuix 侧栏菜单模板标签。"""
from django import template
from django.utils.safestring import mark_safe
register = template.Library()

_LT = chr(60)
_GT = chr(62)

# 与 SPA 外壳 index.html 的 menuPathMap 保持一致：
# 数据库种子中的前端路由 path 需要映射到静态功能页，否则服务端渲染外壳会 404。
MENU_PATH_MAP = {
    "/permission/menu": "/static/layui/pages/menu.html",
    "/permission/role": "/static/layui/pages/role.html",
    "/permission/catalog": "/static/layui/pages/permission.html",
    "/permission/user": "/static/layui/pages/user.html",
    "/system/rbac-constraints": "/static/layui/pages/constraints.html",
    "/permission/abac": "/static/layui/pages/abac.html",
    "/permission/data-scope": "/static/layui/pages/scope.html",
    "/system/scope-nodes": "/static/layui/pages/scope.html",
    "/permission-demo/orders": "/static/permission_demo/pages/order.html",
    "/static/permission_demo/pages/order.html": "/static/permission_demo/pages/order.html",
    "/profile": "/static/layui/pages/profile.html",
    "/system/log": "/static/layui/pages/log.html",
    "/system/info": "/static/layui/pages/dashboard.html",
    "/system/config": "/static/layui/pages/config.html",
    "/data/dictionary": "/static/layui/pages/dict.html",
    "/data/department": "/static/layui/pages/dept.html",
    "/data/position": "/static/layui/pages/position.html",
    "/data/region": "/static/layui/pages/region.html",
    "/data/member-level": "/static/layui/pages/member-level.html",
    "/ops/server": "/static/layui/pages/server.html",
    "/ops/ai-config": "/static/layui/pages/ai-config.html",
    "/ops/plugin-dependencies": "/static/layui/pages/plugin-dependencies.html",
    "/system/message": "/static/layui/pages/message.html",
    "/system/theme-editor": "/static/layui/pages/theme-editor.html",
    "/system/oidc-settings": "/static/layui/pages/oidc-settings.html",
    "/system/oauth2-settings": "/static/layui/pages/oauth2-settings.html",
}

def _build_menu_tree(menus, parent_id=None):
    tree = []
    for menu in menus:
        if menu.parent_id == parent_id or (menu.parent_id is None and parent_id is None):
            children = _build_menu_tree(menus, menu.id)
            tree.append({
                "id": menu.id, "parent_id": menu.parent_id,
                "name": menu.name, "name_zh_hans": menu.name_zh_hans, "name_en": menu.name_en,
                "icon": menu.icon or "layui-icon-app",
                "path": menu.path or "", "component": menu.component or "",
                "menu_type": menu.menu_type, "sort": menu.sort, "children": children,
            })
    tree.sort(key=lambda x: (x["sort"], x["id"]))
    return tree

@register.simple_tag(takes_context=True)
def render_sidebar_menu(context):
    request = context.get("request")
    if not request or not request.user.is_authenticated:
        return mark_safe("")
    from django.conf import settings
    user = request.user
    lang = getattr(user, "language", "zh-hans") if hasattr(user, "language") else "zh-hans"

    # 主题-only 模式：没有 rbac 菜单表，用硬编码的公共菜单树
    if getattr(settings, 'LAYUI_CONFIG', {}).get('theme_only'):
        tree = [
            {'id': 'core-dashboard', 'parent_id': None, 'name': '仪表盘',
             'name_zh_hans': '仪表盘', 'name_en': 'Dashboard',
             'icon': 'layui-icon-chart', 'path': '/static/layui/pages/dashboard.html',
             'component': '', 'menu_type': 2, 'sort': 1, 'children': []},
            {'id': 'core-system', 'parent_id': None, 'name': '系统管理',
             'name_zh_hans': '系统管理', 'name_en': 'System',
             'icon': 'layui-icon-set', 'path': '', 'component': '',
             'menu_type': 1, 'sort': 2, 'children': [
                 {'id': 'core-theme-editor', 'parent_id': 'core-system', 'name': '主题编辑器',
                  'name_zh_hans': '主题编辑器', 'name_en': 'Theme Editor',
                  'icon': 'layui-icon-theme', 'path': '/static/layui/pages/theme-editor.html',
                  'component': '', 'menu_type': 2, 'sort': 1, 'children': []},
             ]},
        ]
        return mark_safe(_render_tree(tree, lang, request.path))

    from django_layuix.rbac.engine import visible_menu_queryset
    qs = visible_menu_queryset(user, 'backend').order_by("sort", "id")
    tree = _build_menu_tree(qs)
    if not tree:
        return mark_safe("")
    return mark_safe(_render_tree(tree, lang, request.path))

def _render_tree(items, lang, current_path=""):
    parts = []
    for item in items:
        name = item["name"]
        if lang == "en" and item.get("name_en"):
            name = item["name_en"]
        elif lang == "zh-hans" and item.get("name_zh_hans"):
            name = item["name_zh_hans"]
        children = item.get("children", [])
        if item["menu_type"] == 1:
            parts.append(_render_dir(item, name, children, lang, current_path))
        elif item["menu_type"] == 2:
            parts.append(_render_item(item, name, current_path))
    return chr(10).join(parts)
def _render_dir(item, name, children, lang, current_path=""):
    icon = item.get("icon", "layui-icon-app")
    child_html = _render_tree(children, lang, current_path) if children else ""
    return (
        _LT + 'div class="menu-group has-children" data-menu-id="%s"' + _GT +
        _LT + 'div class="menu-group-title"' + _GT +
        _LT + 'i class="layui-icon %s menu-dir-icon"' + _GT + _LT + '/i' + _GT +
        _LT + 'i class="menu-arrow"' + _GT + _LT + '/i' + _GT +
        _LT + 'span' + _GT + '%s' + _LT + '/span' + _GT +
        _LT + '/div' + _GT +
        _LT + 'div class="sub-menu open"' + _GT + '%s' + _LT + '/div' + _GT +
        _LT + '/div' + _GT
    ) % (str(item["id"]), _ea(icon), _e(name), child_html)

def _render_item(item, name, current_path=""):
    icon = item.get("icon", "layui-icon-app")
    raw_url = item.get("path") or item.get("component") or ""
    url = MENU_PATH_MAP.get(raw_url, raw_url)
    active = ' active' if current_path and current_path.rstrip('/') == url.rstrip('/') else ''
    return (
        _LT + 'div class="menu-item' + active + '" data-url="%s" data-title="%s"' + _GT +
        _LT + 'i class="layui-icon %s menu-icon"' + _GT + _LT + '/i' + _GT +
        _LT + 'span class="menu-text"' + _GT + '%s' + _LT + '/span' + _GT +
        _LT + '/div' + _GT
    ) % (_ea(url), _ea(name), _ea(icon), _e(name))

def _e(text):
    if not text: return ""
    return (str(text)
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;')
            .replace('\'', '&#39;'))

def _ea(text):
    return _e(text)
