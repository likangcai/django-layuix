# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : permission_registry.py
# -----------------------------
"""内置页面、按钮和字段的集中权限目录。权限只有在注册为状态启用的 ``Menu`` 行且权限码非空后才可用；随后由角色分配决定用户是否可使用该权限。"""
from functools import lru_cache

from django.conf import settings
from django.utils import timezone


PAGE_PERMISSIONS = {
    '/static/layui/pages/dashboard.html': 'dashboard:view',
    '/static/layui/pages/menu.html': 'menu:view',
    '/static/layui/pages/role.html': 'role:view',
    '/static/layui/pages/user.html': 'user:view',
    '/static/layui/pages/log.html': 'log:view',
    '/static/layui/pages/config.html': 'config:view',
    '/static/layui/pages/dict.html': 'dict:view',
    '/static/layui/pages/permission.html': 'permission:view',
    '/static/layui/pages/dept.html': 'dept:view',
    '/static/layui/pages/position.html': 'position:view',
    '/static/layui/pages/region.html': 'region:view',
    '/static/layui/pages/member-level.html': 'member_level:view',
    '/static/layui/pages/ai-config.html': 'ai_config:view',
    '/static/layui/pages/ai-capabilities.html': 'ai_config:view',
    '/static/layui/pages/monitor.html': 'server:view',
    '/static/layui/pages/ops-automation.html': 'server:view',
    '/static/layui/pages/server.html': 'server:view',
    '/static/layui/pages/log-analysis.html': 'server:view_log',
    '/static/layui/pages/abac.html': 'abac:view',
    '/static/layui/pages/abac-debug.html': 'abac:debug',
    '/static/layui/pages/scope.html': 'scope:view',
    '/static/layui/pages/constraints.html': 'constraint:view',
    '/static/layui/pages/profile.html': 'profile:view',
    '/static/layui/pages/token.html': 'token:view',
    '/static/layui/pages/position-change.html': 'position_change:view',
    '/static/layui/pages/job-level.html': 'job_level:view',
    '/static/layui/pages/frontend.html': 'frontend:view',
    '/static/layui/pages/plugin-dependencies.html': 'plugin:view',
    '/static/layui/pages/theme-editor.html': 'theme:view',
    '/static/layui/pages/message.html': 'message:view',
    '/static/layui/pages/oidc-settings.html': 'oidc:manage',
    '/static/layui/pages/oauth2-settings.html': 'oauth2:manage',
    '/static/layui/pages/tenant-settings.html': 'tenant:manage',
    '/static/layui/pages/batch-task.html': 'batch:view',
    '/static/permission_demo/pages/order.html': 'permission_demo:view',
    '/static/store/pages/product.html': 'product:view',
    '/static/store/pages/category.html': 'category:view',
    '/static/store/pages/order.html': 'store_order:view',
}

PAGE_PERMISSION_CODES = frozenset(PAGE_PERMISSIONS.values())

BUTTON_ACTIONS = {
    'view': ('查看', 'View'),
    'add': ('新增', 'Add'),
    'edit': ('编辑', 'Edit'),
    'delete': ('删除', 'Delete'),
    'copy': ('复制', 'Copy'),
    'export': ('导出', 'Export'),
    'import': ('导入', 'Import'),
    'assign': ('分配', 'Assign'),
    'reset_password': ('重置密码', 'Reset password'),
    'toggle_status': ('启用/禁用', 'Toggle status'),
    'test': ('测试连接', 'Test connection'),
    'set_default': ('设为默认', 'Set default'),
    'view_log': ('查看日志', 'View log'),
    'terminal': ('终端连接', 'Terminal'),
    'send': ('发送消息', 'Send'),
    'approve': ('审批', 'Approve'),
    'manage': ('管理', 'Manage'),
}

PERMISSION_PREFIX_LABELS = {
    'dashboard': ('仪表盘', 'Dashboard'),
    'menu': ('菜单管理', 'Menu'),
    'role': ('角色管理', 'Role'),
    'user': ('用户管理', 'User'),
    'log': ('操作日志', 'Operation Log'),
    'config': ('系统配置', 'System Config'),
    'dict': ('字典管理', 'Dictionary'),
    'permission': ('权限总览', 'Permission'),
    'dept': ('部门管理', 'Department'),
    'position': ('岗位管理', 'Position'),
    'region': ('地区管理', 'Region'),
    'member_level': ('会员等级', 'Member Level'),
    'ai_config': ('AI 配置', 'AI Config'),
    'server': ('服务器管理', 'Server'),
    'abac': ('ABAC 策略', 'ABAC Policy'),
    'scope': ('数据范围', 'Data Scope'),
    'constraint': ('角色约束', 'Role Constraint'),
    'profile': ('个人中心', 'Profile'),
    'frontend': ('前台预览', 'Frontend'),
    'permission_demo': ('权限演示', 'Permission Demo'),
    'product': ('商品管理', 'Product'),
    'category': ('分类管理', 'Category'),
    'store_order': ('订单管理', 'Order'),
    'message': ('消息推送', 'Message Push'),
    'batch': ('批量任务', 'Batch Task'),
    'job_level': ('职级管理', 'Job Level'),
    'plugin': ('插件管理', 'Plugin'),
    'position_change': ('调岗审批', 'Position Change'),
    'tenant': ('租户管理', 'Tenant'),
    'token': ('访问令牌', 'Access Token'),
    'theme': ('主题编辑器', 'Theme Editor'),
    'oidc': ('OIDC 设置', 'OIDC Settings'),
    'oauth2': ('OAuth2 管理', 'OAuth2 Management'),
}

PERMISSION_LABELS = {
    'abac:debug': ('ABAC 策略调试', 'ABAC Policy Debugger'),
    'server:view_log': ('查看服务器日志', 'View Server Log'),
    'server:terminal': ('服务器终端', 'Server Terminal'),
    'server:terminal_shell': ('完整终端', 'Full Shell Terminal'),
    'position_change:approve': ('审批调岗申请', 'Approve Position Change'),
    'position_change:add': ('新建调岗申请', 'Create Position Change'),
    'position_change:view': ('申请记录', 'Change Requests'),
    'plugin:view': ('插件依赖查看', 'View Plugin Dependencies'),
    'plugin:edit': ('插件配置', 'Plugin Configuration'),
    'token:view': ('访问令牌', 'Access Tokens'),
    'token:delete': ('撤销令牌', 'Revoke Token'),
    'tenant:manage': ('租户管理', 'Tenant Management'),
    'oidc:manage': ('OIDC 密钥管理', 'OIDC Key Management'),
    'oauth2:manage': ('OAuth2 管理', 'OAuth2 Management'),
    'batch:view': ('批量任务', 'Batch Tasks'),
    'batch:edit': ('批量任务更新', 'Update Batch Task'),
}

EXTRA_PERMISSION_CODES = {
    'position_change:approve',
    'message:send',
}

# 代码中实际存在鉴权点或前端权限判断的权限码。
# 目录只注册真实权限，避免“前缀 × 动作”笛卡尔积产生幽灵权限。
ENFORCED_PERMISSION_CODES = frozenset({
    'abac:add', 'abac:delete', 'abac:edit', 'abac:view',
    'batch:edit', 'batch:view',
    'ai_config:add', 'ai_config:delete', 'ai_config:edit',
    'ai_config:set_default', 'ai_config:test', 'ai_config:view',
    'config:add', 'config:delete', 'config:edit', 'config:view',
    'constraint:add', 'constraint:delete', 'constraint:edit', 'constraint:view',
    'dashboard:view',
    'dept:add', 'dept:delete', 'dept:edit', 'dept:view',
    'dict:add', 'dict:delete', 'dict:edit', 'dict:view',
    'job_level:add', 'job_level:delete', 'job_level:edit', 'job_level:view',
    'log:view',
    'member_level:add', 'member_level:delete', 'member_level:edit', 'member_level:view',
    'menu:add', 'menu:delete', 'menu:edit', 'menu:view',
    'message:edit', 'message:send', 'message:view',
    'permission:edit', 'permission:view',
    'plugin:view', 'plugin:edit',
    'position:add', 'position:delete', 'position:edit', 'position:view',
    'position_change:add', 'position_change:approve', 'position_change:view',
    'region:add', 'region:delete', 'region:edit', 'region:view',
    'role:add', 'role:copy', 'role:delete', 'role:edit', 'role:view',
    'scope:add', 'scope:delete', 'scope:edit', 'scope:view',
    'tenant:manage', 'theme:view', 'oidc:manage', 'oauth2:manage',
    'server:add', 'server:delete', 'server:edit', 'server:terminal',
    'server:terminal_shell', 'server:view', 'server:view_log',
    'token:delete', 'token:view',
    'user:add', 'user:delete', 'user:edit', 'user:reset_password',
    'user:toggle_status', 'user:view',
})


def is_page_permission(code):
    """判断权限码是否为页面权限，不再依赖 path 是否为空。"""
    return str(code or '').strip() in PAGE_PERMISSION_CODES


def page_paths_for_permission(code):
    """返回权限码可对应的全部页面路径，按钮权限按前缀关联到对应页面。"""
    code = str(code or '').strip()
    if not code:
        return []
    paths = [path for path, page_code in PAGE_PERMISSIONS.items() if page_code == code]
    if paths:
        return paths
    prefix = code.partition(':')[0]
    return [
        path for path, page_code in PAGE_PERMISSIONS.items()
        if page_code.partition(':')[0] == prefix
    ]


def page_path_for_permission(code):
    """返回权限码的默认页面路径，保持既有调用方契约。"""
    paths = page_paths_for_permission(code)
    return paths[0] if paths else ''


def _table_columns(table_name):
    """返回当前数据库中指定表的列名集合。"""
    from django.db import connection

    with connection.cursor() as cursor:
        if table_name not in connection.introspection.table_names(cursor):
            return set()
        return {
            column.name
            for column in connection.introspection.get_table_description(cursor, table_name)
        }


def repair_permission_paths(model=None):
    """为权限目录中的页面和按钮权限补齐所属页面路径。

    历史迁移可传入旧模型状态；当前历史表结构缺少 `deleted_at` 时走原始 SQL。
    """
    from django.db import connection
    from .models import Menu as CurrentMenu

    Menu = model or CurrentMenu

    columns = _table_columns('sys_menu')
    if 'deleted_at' in columns:
        updated = 0
        rows = Menu._base_manager.filter(permission__gt='').select_related('parent')
        for row in rows.iterator():
            # 同一权限码可能对应多个内置页面（如 server:view）。若当前路径
            # 已是其中一个合法页面，保留它，避免把服务器管理改回监控平台。
            allowed_paths = page_paths_for_permission(row.permission)
            path = page_path_for_permission(row.permission)
            if allowed_paths and row.path in allowed_paths:
                continue
            if not path and row.parent_id and row.parent.path:
                path = row.parent.path
            if not path or row.path == path:
                continue
            Menu._base_manager.filter(pk=row.pk).update(
                path=path, update_time=timezone.now()
            )
            updated += 1
        if updated:
            clear_permission_registry_cache()
        return updated

    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT %s, %s, %s, %s FROM %s'
            % (quote('id'), quote('permission'), quote('path'), quote('parent_id'), quote('sys_menu'))
        )
        rows = [
            {'id': item[0], 'permission': item[1] or '', 'path': item[2] or '', 'parent_id': item[3]}
            for item in cursor.fetchall()
        ]
        parent_paths = {row['id']: row['path'] for row in rows}
        updated = 0
        for row in rows:
            # 兼容历史表结构：同样保留任意合法页面路径，不强制回退到首个映射。
            allowed_paths = page_paths_for_permission(row['permission'])
            path = page_path_for_permission(row['permission'])
            if allowed_paths and row['path'] in allowed_paths:
                continue
            if not path and row['parent_id']:
                path = parent_paths.get(row['parent_id'], '')
            if not path or row['path'] == path:
                continue
            cursor.execute(
                'UPDATE %s SET %s = %%s, %s = %%s WHERE %s = %%s'
                % (quote('sys_menu'), quote('path'), quote('update_time'), quote('id')),
                [path, timezone.now(), row['id']],
            )
            updated += 1
    if updated:
        clear_permission_registry_cache()
    return updated


def repair_permission_menu_names():
    """把历史数据库中以权限码作为名称的菜单改为可读名称。"""
    from django.db import connection
    from django.db.models import Q
    from .models import Menu

    columns = _table_columns('sys_menu')
    if 'deleted_at' in columns:
        updated = 0
        rows = Menu._base_manager.exclude(permission='').filter(
            Q(name__contains=':') | Q(name='')
        )
        for row in rows.iterator():
            name = permission_label(row.permission, 'zh-hans')
            name_en = permission_label(row.permission, 'en')
            if row.name == name and row.name_en == name_en:
                continue
            Menu._base_manager.filter(pk=row.pk).update(
                name=name, name_zh_hans=name, name_en=name_en,
                update_time=timezone.now(),
            )
            updated += 1
        if updated:
            clear_permission_registry_cache()
        return updated

    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT %s, %s, %s, %s, %s FROM %s WHERE %s <> %%s'
            % (
                quote('id'), quote('permission'), quote('name'),
                quote('name_zh_hans'), quote('name_en'), quote('sys_menu'),
                quote('permission'),
            ),
            [''],
        )
        rows = [
            {
                'id': item[0], 'permission': item[1] or '', 'name': item[2] or '',
                'name_zh_hans': item[3] or '', 'name_en': item[4] or '',
            }
            for item in cursor.fetchall()
        ]
        updated = 0
        for row in rows:
            if ':' not in row['name'] and row['name']:
                continue
            name = permission_label(row['permission'], 'zh-hans')
            name_en = permission_label(row['permission'], 'en')
            if row['name'] == name and row['name_en'] == name_en:
                continue
            cursor.execute(
                'UPDATE %s SET %s = %%s, %s = %%s, %s = %%s, %s = %%s WHERE %s = %%s'
                % (
                    quote('sys_menu'), quote('name'), quote('name_zh_hans'),
                    quote('name_en'), quote('update_time'), quote('id'),
                ),
                [name, name, name_en, timezone.now(), row['id']],
            )
            updated += 1
    if updated:
        clear_permission_registry_cache()
    return updated


def permission_label(code, lang='zh-hans'):
    """把权限码转换为用户可读的菜单名称，避免权限目录显示 ``ai_config:view``。"""
    code = str(code or '').strip()
    use_en = lang == 'en'
    exact = PERMISSION_LABELS.get(code)
    if exact:
        return exact[1] if use_en else exact[0]
    prefix, sep, action = code.partition(':')
    if not sep:
        return code
    prefix_label = PERMISSION_PREFIX_LABELS.get(prefix, (prefix, prefix))
    action_label = BUTTON_ACTIONS.get(action, (action, action))
    left = prefix_label[1] if use_en else prefix_label[0]
    right = action_label[1] if use_en else action_label[0]
    return '%s-%s' % (left, right)


_PERMISSION_REGISTRY_CACHE = {}


_SYS_MENU_TABLE_EXISTS = None


def _sys_menu_table_exists():
    global _SYS_MENU_TABLE_EXISTS
    if _SYS_MENU_TABLE_EXISTS is None:
        from django.db import connection
        _SYS_MENU_TABLE_EXISTS = 'sys_menu' in connection.introspection.table_names()
    return _SYS_MENU_TABLE_EXISTS


def clear_permission_registry_cache():
    """菜单注册状态变更后清空权限码缓存。"""
    _PERMISSION_REGISTRY_CACHE.clear()


def _allow_unregistered():
    return bool(getattr(settings, 'LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS', False))


def is_registered_permission(permission_code):
    """判断权限码是否存在为启用的菜单注册项。内置权限码在初始化前通过集中目录可用；一旦存在对应的 ``sys_menu`` 行，其启用/可见状态即为权威状态，因此停用已注册权限会立即生效。自定义权限码必须注册为启用菜单行。"""
    if not permission_code:
        return False
    cached = _PERMISSION_REGISTRY_CACHE.get(permission_code)
    if cached is not None:
        return cached
    if _allow_unregistered():
        _PERMISSION_REGISTRY_CACHE[permission_code] = True
        return True
    builtin = permission_code in permission_catalog()
    if not _sys_menu_table_exists():
        result = builtin
    else:
        from .models import Menu

        rows = Menu.objects.filter(permission=permission_code)
        if not builtin:
            result = rows.filter(status=True, visible=True).exists()
        elif not rows.exists():
            result = True
        else:
            catalog_rows = rows.filter(plugin_key='permission_catalog')
            if catalog_rows.exists():
                result = catalog_rows.filter(status=True, visible=True).exists()
            else:
                business_rows = rows.exclude(plugin_key='permission_catalog')
                if business_rows.exists():
                    result = business_rows.filter(status=True, visible=True).exists()
                else:
                    result = builtin
    _PERMISSION_REGISTRY_CACHE[permission_code] = result
    return result


def permission_for_path(path):
    """解析前端页面路径所需的权限码。"""
    if not path:
        return ''
    clean = str(path).split('?', 1)[0].split('#', 1)[0]
    if clean in PAGE_PERMISSIONS:
        return PAGE_PERMISSIONS[clean]
    for prefix, code in PAGE_PERMISSIONS.items():
        if clean.endswith(prefix.split('/')[-1]):
            return code
    return ''


@lru_cache(maxsize=1)
def permission_catalog():
    """返回实际可鉴权的页面/按钮权限码集合。"""
    codes = set(PAGE_PERMISSIONS.values())
    codes.update(EXTRA_PERMISSION_CODES)
    codes.update(ENFORCED_PERMISSION_CODES)
    return sorted(codes)


def _button_prefixes():
    prefixes = set()
    for code in PAGE_PERMISSIONS.values():
        if ':' in code:
            prefixes.add(code.split(':', 1)[0])
    prefixes.update([
        'menu', 'role', 'user', 'config', 'dict', 'server', 'ai_config',
        'abac', 'scope', 'constraint', 'profile', 'product',
        'category', 'store_order', 'permission_demo',
    ])
    return prefixes


def build_permission_code(prefix, action):
    """为菜单/动作组合构建规范权限码。"""
    prefix = str(prefix or '').strip().strip(':').lower()
    action = str(action or '').strip().lower()
    if not prefix or action not in BUTTON_ACTIONS:
        return ''
    return '%s:%s' % (prefix, action)


def _catalog_node(parent, code, defaults):
    """每个上级/权限码只返回一条目录行，并合并历史重复项。"""
    from .models import Menu

    rows = list(Menu.objects.filter(parent=parent, permission=code).order_by('id'))
    if rows:
        keeper = rows[0]
        changes = {}
        if keeper.name == code or ':' in keeper.name:
            changes['name'] = permission_label(code)
            changes['name_zh_hans'] = permission_label(code, 'zh-hans')
            changes['name_en'] = permission_label(code, 'en')
        if (
            keeper.plugin_key == 'permission_catalog'
            and 'path' in defaults
            and keeper.path != defaults['path']
        ):
            changes['path'] = defaults['path']
        if changes:
            changes['update_time'] = timezone.now()
            Menu.objects.filter(pk=keeper.pk).update(**changes)
        for duplicate in rows[1:]:
            keeper.roles.add(*duplicate.roles.all())
            duplicate.delete()
        return keeper, False
    try:
        return Menu.objects.get_or_create(
            parent=parent, permission=code, defaults=defaults,
        )
    except Exception:
        row = Menu.objects.filter(parent=parent, permission=code).order_by('id').first()
        return row, False


def register_page_permissions():
    """将全部内置页面与按钮权限码注册为权限节点。"""
    from .models import Menu, Role

    parent = Menu.objects.filter(name='权限目录').order_by('id').first()
    if parent is None:
        parent = Menu.objects.create(
            name='权限目录',
            icon='layui-icon-vercode',
            menu_type=1,
            plugin_key='permission_catalog',
            sort=9999,
            status=True,
            visible=True,
            backend_visible=False,
            frontend_visible=False,
        )
    button_parent = Menu.objects.filter(
        parent=parent, name='按钮权限目录'
    ).order_by('id').first()
    if button_parent is None:
        button_parent = Menu.objects.create(
            parent=parent,
            name='按钮权限目录',
            icon='layui-icon-vercode',
            menu_type=1,
            plugin_key='permission_catalog',
            sort=2,
            status=True,
            visible=True,
            backend_visible=False,
            frontend_visible=False,
        )
    created = []
    page_codes = set(PAGE_PERMISSIONS.values())
    for path, code in sorted(PAGE_PERMISSIONS.items()):
        menu, is_new = _catalog_node(parent, code, {
            'name': permission_label(code, 'zh-hans'),
            'name_zh_hans': permission_label(code, 'zh-hans'),
            'name_en': permission_label(code, 'en'),
            'menu_type': 3,
            'plugin_key': 'permission_catalog',
            'sort': 1,
            'status': True,
            'visible': True,
            'backend_visible': False,
            'frontend_visible': False,
            'path': path,
        })
        if is_new:
            created.append(code)

    for code in permission_catalog():
        if code in page_codes:
            continue
        menu, is_new = _catalog_node(button_parent, code, {
            'name': permission_label(code, 'zh-hans'),
            'name_zh_hans': permission_label(code, 'zh-hans'),
            'name_en': permission_label(code, 'en'),
            'menu_type': 3,
            'plugin_key': 'permission_catalog',
            'sort': 2,
            'status': True,
            'visible': True,
            'backend_visible': False,
            'frontend_visible': False,
            'path': '',
        })
        if is_new:
            created.append(code)
    Menu.objects.filter(pk__in=[parent.pk, button_parent.pk]).update(
        plugin_key='permission_catalog', permission_source='builtin'
    )
    Menu.objects.filter(parent_id__in=[parent.pk, button_parent.pk]).update(
        plugin_key='permission_catalog', permission_source='builtin'
    )
    from django.db import IntegrityError

    for menu in Menu.objects.filter(
        plugin_key='permission_catalog', permission__gt='', catalog_key__isnull=True
    ).order_by('id'):
        try:
            menu.save(update_fields=['catalog_key'])
        except IntegrityError:
            # 保留历史重复记录可读；第一条记录持有唯一键。
            continue
    # 清理旧版本笛卡尔积生成的幽灵权限；仅处理内置目录节点，不触碰业务自定义权限。
    stale_codes = Menu.all_objects.filter(
        plugin_key='permission_catalog', permission_source='builtin'
    ).exclude(permission='').exclude(
        permission__in=set(permission_catalog())
    )
    stale_codes.delete()

    admin_role = Role.objects.filter(code='admin').first()
    if admin_role:
        admin_role.menus.add(parent)
        admin_role.menus.add(button_parent)
        catalog_codes = permission_catalog()
        for menu in Menu.objects.filter(permission__in=catalog_codes):
            admin_role.menus.add(menu)
    repair_permission_menu_names()
    repair_permission_paths()
    clear_permission_registry_cache()
    return created
