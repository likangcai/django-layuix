# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : init_menu.py
# -----------------------------
"""
初始化默认菜单数据
用法:
  python manage.py init_menu             # 初始化菜单、角色、系统配置（已存在则跳过）
  python manage.py init_menu --force     # 强制更新所有菜单、角色权限、系统配置（重置为默认值）
  python manage.py init_menu --fix-icons # 修复数据库中可能存在的无效 Layui 图标

"""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.db import transaction
from django_layuix.rbac.defaults import get_default_configs
from django_layuix.rbac.models import (
    Dictionary, DictionaryItem, Menu, Role, SystemConfig,
)

# 内置菜单历史错误路径自愈表：仅当 path 命中确切错误值时纠正，
# 不覆盖管理员为这些菜单自定义的其他路径。
SERVER_MENU_WRONG_PATHS = (
    '/static/layui/pages/monitor.html',
    '/ops/server',
    '/static/layui/pages/ai-config.html',
)
SERVER_MENU_PATH = '/static/layui/pages/server.html'
# 旧运维自动化入口：仅精确匹配 name + path 才收敛/清理，避免误删管理员自定义菜单。
OPS_AUTOMATION_MENU_NAME = '运维自动化'
OPS_AUTOMATION_MENU_PATH = '/static/layui/pages/ops-automation.html'
AI_MENU_WRONG_PATHS = (
    '/static/layui/pages/ai-config.html',
)
AI_MENU_PATH = '/static/layui/pages/ai-capabilities.html'


class Command(BaseCommand):
    help = '初始化默认菜单和角色数据（包含图标修复功能）'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            dest='force',
            default=False,
            help='强制更新菜单数据（保留角色权限关联）',
        )
        parser.add_argument(
            '--fix-icons',
            action='store_true',
            dest='fix_icons',
            default=False,
            help='修复数据库中无效的 Layui 图标（原 fix_icons 命令功能）',
        )

    def handle(self, *args, **options):
        force = options.get('force', False)
        fix_icons = options.get('fix_icons', False)

        # --fix-icons 模式：仅修复图标，不初始化菜单
        if fix_icons:
            self._fix_icons()
            return

        # 菜单最终分组已迁移后，保留管理员自定义的排序与分组。
        # 通过快照实现：初始化前记录，所有 _ensure_* 执行后恢复。
        # 只恢复仍存在的菜单，不影响新建菜单的初始排序。
        menu_order_snapshot = None
        if not force:
            applied = SystemConfig.objects.filter(
                key='menu_grouping_v2_applied', value__in=('1', 'true', 'True')
            ).exists()
            if applied:
                menu_order_snapshot = {
                    row.pk: (row.sort, row.parent_id)
                    for row in Menu.objects.all().only('pk', 'sort', 'parent_id')
                }

        # 检查 rbac 核心菜单是否已存在（通过检查'权限管理'目录菜单）
        # 不使用 Menu.objects.exists()，因为其他 app（如 store）可能已通过 auto_register_admin_apps 创建了菜单
        try:
            rbac_menu_exists = Menu.objects.filter(name='权限管理').exists()
        except Exception:
            # 如果表不存在（例如首次迁移前），则视为不存在
            rbac_menu_exists = False
            
        if rbac_menu_exists and not force:
            self.stdout.write(self.style.WARNING('rbac 菜单数据已存在，跳过菜单初始化。'))
            self._ensure_rbac3_menu()
            self._ensure_142_menus()
        else:
            if force and rbac_menu_exists:
                self.stdout.write(self.style.WARNING('使用 --force 模式，将更新现有 rbac 菜单数据（保留角色权限关联）'))
            self._init_menus(force)

        self._ensure_140_menus(force=force)
        self._ensure_111_menus()
        self._ensure_data_menus()
        self._ensure_permission_menu()
        self._ensure_1170_menus()
        self._ensure_1180_menus()
        self._ensure_oidc_menu()
        self._ensure_oauth2_menu()
        self._ensure_tenant_and_batch_menus()

        # 无论菜单是否已存在，都继续执行角色和配置的初始化
        # 这确保了即使其他 app 抢跑了菜单注册，角色和配置也能正确创建
        from django_layuix.rbac.permission_registry import register_page_permissions
        created_permissions = register_page_permissions()
        if created_permissions:
            self.stdout.write(self.style.SUCCESS('  注册权限目录 %s 项' % len(created_permissions)))

        # 权限目录注册可能创建同名菜单，分组迁移放到其后统一合并与归位。
        self._ensure_menu_grouping_v2(force=force)

        # 恢复管理员自定义排序：覆盖分组迁移与所有 _ensure_* 的重置，
        # 但不影响新建菜单（快照中没有它们）。
        if menu_order_snapshot is not None:
            self._restore_menu_order(menu_order_snapshot)

        # 内置菜单路径自愈：非 --force 也执行。放在 register_page_permissions()
        # 之后，避免 repair_permission_paths() 再次把路径规范化为错误值。
        self._repair_builtin_menu_paths()
        # 运维入口收敛：服务器菜单承载统一工作台，旧运维自动化菜单按 name+path 清理。
        self._ensure_unified_ops_workbench()

        self._init_roles(force)
        self._init_default_configs(force)
        self._init_default_dictionaries()
        from django_layuix.rbac.region_seed import seed_regions_if_empty

        seeded = seed_regions_if_empty(
            include_villages=getattr(settings, 'LAYUI_RBAC_SEED_VILLAGES', False),
        )
        if seeded:
            self.stdout.write(self.style.SUCCESS(
                '  初始化地区数据 %s 条' % seeded['total']
            ))
        self.stdout.write(self.style.SUCCESS('\n初始化完成！'))

    def _ensure_rbac3_menu(self):
        """为 RBAC3 之前创建的安装补齐约束管理菜单。"""
        parent = Menu.objects.filter(name='权限管理').first()
        if not parent:
            return
        menu, created = self._get_or_create_menu(
            name='约束管理',
            defaults={
                'name_en': 'Constraints',
                'name_zh_hans': '约束管理',
                'icon': 'layui-icon-auz',
                'path': '/system/rbac-constraints',
                'menu_type': 2,
                'sort': 4,
                'parent': parent,
                'status': True,
                'visible': True,
                'backend_visible': True,
                'frontend_visible': True,
            },
        )
        if created:
            admin_role = Role.objects.filter(code='admin').first()
            if admin_role:
                admin_role.menus.add(menu)
            self.stdout.write(self.style.SUCCESS('  创建菜单: 约束管理 (RBAC3)'))

    def _migrate_scope_menu(self):
        """Move legacy 组织节点 menu to 权限管理 → 数据范围."""
        parent = Menu.objects.filter(name='权限管理').first()
        if not parent:
            return
        legacy = list(Menu.objects.filter(name__in=['组织节点', '数据范围']).order_by('id'))
        if not legacy:
            return
        menu = legacy[0]
        menu.name = '数据范围'
        menu.name_en = 'Data Scope'
        menu.name_zh_hans = '数据范围'
        menu.icon = 'layui-icon-tree'
        menu.path = '/permission/data-scope'
        menu.parent = parent
        menu.sort = 6
        menu.save()
        for duplicate in legacy[1:]:
            duplicate.delete()

    def _ensure_142_menus(self):
        """为 1.4.2 之前创建的安装补齐 ABAC 策略和数据范围菜单。"""
        specs = [
            ('ABAC 策略', 'ABAC Policies', 'ABAC 策略', 'layui-icon-auz', '/permission/abac', 6, '权限管理'),
            ('数据范围', 'Data Scope', '数据范围', 'layui-icon-tree', '/permission/data-scope', 8, '权限管理'),
        ]
        self._migrate_scope_menu()
        for name, name_en, name_zh, icon, path, sort, parent_name in specs:
            parent = Menu.objects.filter(name=parent_name).first()
            if not parent:
                continue
            menu, created = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en, 'name_zh_hans': name_zh, 'icon': icon,
                    'path': path, 'menu_type': 2, 'sort': sort, 'parent': parent,
                    'status': True, 'visible': True,
                    'backend_visible': True, 'frontend_visible': True,
                },
            )
            updated = []
            if menu.sort != sort:
                menu.sort = sort
                updated.append('sort')
            if menu.path != path:
                menu.path = path
                updated.append('path')
            if updated:
                menu.save(update_fields=updated)
            if created:
                admin_role = Role.objects.filter(code='admin').first()
                if admin_role:
                    admin_role.menus.add(menu)

    def _ensure_111_menus(self):
        """为 1.11.0 之前创建的安装补齐新增功能菜单与页面权限。"""
        parent_names = ['权限管理', '组织人事', '系统管理']
        parents = {name: Menu.objects.filter(name=name).first() for name in parent_names}
        self_profile = Menu.objects.filter(name='个人中心').first()
        if self_profile and '个人中心' not in parents:
            parents['个人中心'] = self_profile

        specs = [
            ('调岗审批', 'Position Changes', '调岗审批', 'layui-icon-form',
             '/static/layui/pages/position-change.html', 'position_change:view', 4, '组织人事'),
            ('职级管理', 'Job Levels', '职级管理', 'layui-icon-senior',
             '/static/layui/pages/job-level.html', 'job_level:view', 3, '组织人事'),
            ('访问令牌', 'Access Tokens', '访问令牌', 'layui-icon-key',
             '/static/layui/pages/token.html', 'token:view', 8, '权限管理'),
        ]
        admin_role = Role.objects.filter(code='admin').first()
        created_names = []
        for name, name_en, name_zh, icon, path, permission, sort, parent_name in specs:
            parent = parents.get(parent_name)
            if not parent:
                continue
            menu, created = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en, 'name_zh_hans': name_zh, 'icon': icon,
                    'path': path, 'permission': permission, 'menu_type': 2,
                    'sort': sort, 'parent': parent,
                    'status': True, 'visible': True,
                    'backend_visible': True, 'frontend_visible': True,
                },
            )
            updated = []
            if parent and menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.path != path:
                menu.path = path
                updated.append('path')
            if menu.permission != permission:
                menu.permission = permission
                updated.append('permission')
            if menu.sort != sort:
                menu.sort = sort
                updated.append('sort')
            if updated:
                menu.save(update_fields=updated)
            if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
                admin_role.menus.add(menu)
            if created:
                created_names.append(name)
        if created_names:
            self.stdout.write(self.style.SUCCESS(
                '  创建菜单: %s' % ' / '.join(created_names)
            ))

    def _ensure_1170_menus(self):
        """修复插件管理路径与访问令牌权限归属。"""
        admin_role = Role.objects.filter(code='admin').first()

        system_parent = Menu.objects.filter(
            name='系统管理', parent__isnull=True
        ).order_by('id').first()
        if system_parent:
            menu = Menu.objects.filter(name='插件依赖').order_by('id').first()
            if not menu:
                menu = Menu.objects.create(
                    name='插件依赖', name_en='Plugin Management',
                    name_zh_hans='插件管理', icon='layui-icon-component',
                    path='/ops/plugin-dependencies', permission='plugin:view',
                    menu_type=2, sort=5, parent=system_parent,
                    status=True, visible=True,
                    backend_visible=True, frontend_visible=True,
                )
                self.stdout.write(self.style.SUCCESS('  创建菜单: 插件管理'))
            else:
                updated = []
                if menu.parent_id != system_parent.pk:
                    menu.parent = system_parent
                    updated.append('parent')
                if menu.name_en != 'Plugin Management':
                    menu.name_en = 'Plugin Management'
                    updated.append('name_en')
                if menu.name_zh_hans != '插件管理':
                    menu.name_zh_hans = '插件管理'
                    updated.append('name_zh_hans')
                if menu.sort != 5:
                    menu.sort = 5
                    updated.append('sort')
                if menu.path != '/ops/plugin-dependencies':
                    menu.path = '/ops/plugin-dependencies'
                    updated.append('path')
                if menu.permission != 'plugin:view':
                    menu.permission = 'plugin:view'
                    updated.append('permission')
                if updated:
                    menu.save(update_fields=updated)
            if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
                admin_role.menus.add(menu)

        permission_parent = Menu.objects.filter(
            name='权限管理', parent__isnull=True
        ).order_by('id').first()
        token = Menu.objects.filter(name='访问令牌').order_by('id').first()
        if permission_parent and token:
            updated = []
            if token.parent_id != permission_parent.pk:
                token.parent = permission_parent
                updated.append('parent')
            if token.sort != 8:
                token.sort = 8
                updated.append('sort')
            if token.path != '/static/layui/pages/token.html':
                token.path = '/static/layui/pages/token.html'
                updated.append('path')
            if token.permission != 'token:view':
                token.permission = 'token:view'
                updated.append('permission')
            if updated:
                token.save(update_fields=updated)
            if admin_role and not admin_role.menus.filter(pk=token.pk).exists():
                admin_role.menus.add(token)

    def _ensure_1180_menus(self):
        """为消息推送补齐系统管理菜单。"""
        parent = Menu.objects.filter(name='系统管理', parent__isnull=True).order_by('id').first()
        if not parent:
            return
        menu = Menu.objects.filter(name='消息推送').order_by('id').first()
        if not menu:
            menu = Menu.objects.create(
                name='消息推送', name_en='Message Push', name_zh_hans='消息推送',
                icon='layui-icon-email', path='/system/message',
                permission='message:view', menu_type=2, sort=4, parent=parent,
                status=True, visible=True,
                backend_visible=True, frontend_visible=True,
            )
            self.stdout.write(self.style.SUCCESS('  创建菜单: 消息推送'))
        else:
            updated = []
            if menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.sort != 4:
                menu.sort = 4
                updated.append('sort')
            if menu.path != '/system/message':
                menu.path = '/system/message'
                updated.append('path')
            if menu.permission != 'message:view':
                menu.permission = 'message:view'
                updated.append('permission')
            if updated:
                menu.save(update_fields=updated)
        admin_role = Role.objects.filter(code='admin').first()
        if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
            admin_role.menus.add(menu)

    def _ensure_oidc_menu(self):
        """为 OIDC 签名密钥管理补齐权限管理菜单。"""
        parent = Menu.objects.filter(name='权限管理', parent__isnull=True).order_by('id').first()
        if not parent:
            return
        menu = Menu.objects.filter(name='OIDC 管理').order_by('id').first()
        if not menu:
            menu = Menu.objects.create(
                name='OIDC 管理', name_en='OIDC Management', name_zh_hans='OIDC 管理',
                icon='layui-icon-key', path='/static/layui/pages/oidc-settings.html',
                permission='oidc:manage', menu_type=2, sort=10, parent=parent,
                status=True, visible=True,
                backend_visible=True, frontend_visible=True,
            )
            self.stdout.write(self.style.SUCCESS('  创建菜单: OIDC 管理'))
        else:
            updated = []
            if menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.icon != 'layui-icon-key':
                menu.icon = 'layui-icon-key'
                updated.append('icon')
            if menu.path != '/static/layui/pages/oidc-settings.html':
                menu.path = '/static/layui/pages/oidc-settings.html'
                updated.append('path')
            if menu.permission != 'oidc:manage':
                menu.permission = 'oidc:manage'
                updated.append('permission')
            if menu.sort != 10:
                menu.sort = 10
                updated.append('sort')
            if updated:
                menu.save(update_fields=updated)
        admin_role = Role.objects.filter(code='admin').first()
        if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
            admin_role.menus.add(menu)

    def _ensure_oauth2_menu(self):
        """为 OAuth2 管理补齐权限管理菜单，图标复用已验证的 layui-icon-key。"""
        parent = Menu.objects.filter(name='权限管理', parent__isnull=True).order_by('id').first()
        if not parent:
            return
        menu = Menu.objects.filter(name='OAuth2 管理').order_by('id').first()
        if not menu:
            menu = Menu.objects.create(
                name='OAuth2 管理', name_en='OAuth2 Management', name_zh_hans='OAuth2 管理',
                icon='layui-icon-key', path='/static/layui/pages/oauth2-settings.html',
                permission='oauth2:manage', menu_type=2, sort=11, parent=parent,
                status=True, visible=True,
                backend_visible=True, frontend_visible=True,
            )
            self.stdout.write(self.style.SUCCESS('  创建菜单: OAuth2 管理'))
        else:
            updated = []
            if menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.icon != 'layui-icon-key':
                menu.icon = 'layui-icon-key'
                updated.append('icon')
            if menu.path != '/static/layui/pages/oauth2-settings.html':
                menu.path = '/static/layui/pages/oauth2-settings.html'
                updated.append('path')
            if menu.permission != 'oauth2:manage':
                menu.permission = 'oauth2:manage'
                updated.append('permission')
            if menu.sort != 11:
                menu.sort = 11
                updated.append('sort')
            if updated:
                menu.save(update_fields=updated)
        admin_role = Role.objects.filter(code='admin').first()
        if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
            admin_role.menus.add(menu)

    def _ensure_tenant_and_batch_menus(self):
        """补齐租户管理、批量任务与 ABAC 调试的后台菜单，按最终结构分组。"""
        parents = {
            name: Menu.objects.filter(name=name, parent__isnull=True).order_by('id').first()
            for name in ('权限管理', '数据管理')
        }
        specs = [
            ('租户管理', 'Tenant Management', '租户管理', 'layui-icon-group',
             '/static/layui/pages/tenant-settings.html', 'tenant:manage', 9, '权限管理'),
            ('批量任务', 'Batch Tasks', '批量任务', 'layui-icon-table',
             '/static/layui/pages/batch-task.html', 'batch:view', 4, '数据管理'),
            ('ABAC 调试', 'ABAC Debugger', 'ABAC 调试', 'layui-icon-auz',
             '/static/layui/pages/abac-debug.html', 'abac:debug', 7, '权限管理'),
        ]
        admin_role = Role.objects.filter(code='admin').first()
        created_names = []
        for name, name_en, name_zh, icon, path, permission, sort, parent_name in specs:
            parent = parents.get(parent_name)
            if not parent:
                continue
            menu, created = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en, 'name_zh_hans': name_zh, 'icon': icon,
                    'path': path, 'permission': permission, 'menu_type': 2,
                    'sort': sort, 'parent': parent,
                    'status': True, 'visible': True,
                    'backend_visible': True, 'frontend_visible': True,
                },
            )
            updated = []
            if menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.icon != icon:
                menu.icon = icon
                updated.append('icon')
            if menu.path != path:
                menu.path = path
                updated.append('path')
            if menu.permission != permission:
                menu.permission = permission
                updated.append('permission')
            if menu.sort != sort:
                menu.sort = sort
                updated.append('sort')
            if updated:
                menu.save(update_fields=updated)
            if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
                admin_role.menus.add(menu)
            if created:
                created_names.append(name)
        if created_names:
            self.stdout.write(self.style.SUCCESS(
                '  创建菜单: %s' % ' / '.join(created_names)
            ))

    def _restore_menu_order(self, snapshot):
        """恢复用户自定义的菜单排序与父级，仅恢复快照中仍存在的菜单。

        父级若已被删除则跳过恢复，避免产生悬空外键。
        """
        existing = {row.pk: row for row in Menu.objects.all().only('pk', 'sort', 'parent_id')}
        restored = 0
        for pk, (sort, parent_id) in snapshot.items():
            menu = existing.get(pk)
            if menu is None:
                continue
            if parent_id and parent_id not in existing:
                continue
            if menu.sort != sort or menu.parent_id != parent_id:
                menu.sort = sort
                menu.parent_id = parent_id
                menu.save(update_fields=['sort', 'parent'])
                restored += 1
        if restored:
            self.stdout.write(self.style.SUCCESS('  恢复 %s 项菜单自定义排序' % restored))

    def _repair_builtin_menu_paths(self):
        """自愈内置菜单的历史错误 path（不区分 --force，每次初始化都执行）。

        仅当 path 命中已知错误值时才纠正，绝不覆盖管理员自定义的其他路径。
        放在 register_page_permissions() 之后调用，避免其 repair_permission_paths()
        再次把权限目录/菜单路径规范化为错误值。
        """
        repairs = (
            ('服务器管理', SERVER_MENU_WRONG_PATHS, SERVER_MENU_PATH),
            ('AI 能力', AI_MENU_WRONG_PATHS, AI_MENU_PATH),
        )
        changed = []
        for name, wrong_paths, correct_path in repairs:
            for menu in Menu.objects.filter(name=name, path__in=wrong_paths).order_by('id'):
                old_path = menu.path
                menu.path = correct_path
                menu.save(update_fields=['path'])
                changed.append('%s: %s -> %s' % (name, old_path, correct_path))
        for item in changed:
            self.stdout.write(self.style.SUCCESS('  自愈菜单路径 %s' % item))
        return changed

    def _ensure_unified_ops_workbench(self):
        """把运维入口收敛到唯一的服务器工作台，幂等清理旧“运维自动化”菜单。

        仅按 name + path 精确匹配内置旧菜单，管理员自定义路径的同名菜单不受影响。
        服务器菜单保留内部 name 与 server:view 权限码，只更新展示名与路径。
        """
        server_menu = Menu.objects.filter(
            name='服务器管理', path=SERVER_MENU_PATH
        ).order_by('id').first()
        if server_menu:
            updated = []
            if server_menu.name_zh_hans != '运维管理':
                server_menu.name_zh_hans = '运维管理'
                updated.append('name_zh_hans')
            if server_menu.name_en != 'Ops Workbench':
                server_menu.name_en = 'Ops Workbench'
                updated.append('name_en')
            if server_menu.permission != 'server:view':
                server_menu.permission = 'server:view'
                updated.append('permission')
            if updated:
                server_menu.save(update_fields=updated)

        legacy = Menu.objects.filter(
            name=OPS_AUTOMATION_MENU_NAME, path=OPS_AUTOMATION_MENU_PATH
        ).order_by('id')
        removed = 0
        for menu in legacy:
            if server_menu:
                Menu.objects.filter(parent=menu).update(parent=server_menu)
            menu.delete()
            removed += 1
        if removed:
            self.stdout.write(self.style.SUCCESS(
                '  收敛旧运维自动化菜单 %s 项' % removed
            ))
        return removed

    def _ensure_menu_grouping_v2(self, force=False):
        """按最终信息架构统一菜单父级与排序，保持权限码和页面路径不变。

        只执行一次；--force 时重新应用。避免每次 init_menu 覆盖管理员自定义排序。
        """
        flag_key = 'menu_grouping_v2_applied'
        applied = SystemConfig.objects.filter(
            key=flag_key, value__in=('1', 'true', 'True')
        ).exists()
        if applied and not force:
            return
        group_specs = [
            ('权限管理', 'Permission', '权限管理', 'layui-icon-auz', 1),
            ('组织人事', 'Organization', '组织人事', 'layui-icon-group', 2),
            ('系统管理', 'System', '系统管理', 'layui-icon-set', 3),
            ('运维管理', 'Operations', '运维管理', 'layui-icon-console', 4),
            ('数据管理', 'Data', '数据管理', 'layui-icon-table', 5),
        ]
        groups = {}
        for name, name_en, name_zh, icon, sort in group_specs:
            group, _ = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en, 'name_zh_hans': name_zh, 'icon': icon,
                    'path': '', 'menu_type': 1, 'sort': sort, 'parent': None,
                    'status': True, 'visible': True,
                    'backend_visible': True, 'frontend_visible': True,
                },
            )
            if group.sort != sort:
                group.sort = sort
                group.save(update_fields=['sort'])
            groups[name] = group

        profile = Menu.objects.filter(name='个人中心').order_by('id').first()
        if profile and profile.permission != 'profile:view':
            profile.permission = 'profile:view'
            profile.save(update_fields=['permission'])

        from django.apps import apps as django_apps
        ops_installed = django_apps.is_installed('django_layuix.ops')
        ai_installed = django_apps.is_installed('django_layuix.ai')

        specs = [
            ('用户管理', '权限管理', 1, None, None),
            ('角色管理', '权限管理', 2, None, None),
            ('菜单管理', '权限管理', 3, None, None),
            ('权限总览', '权限管理', 4, '权限目录', 'Permission Catalog'),
            ('约束管理', '权限管理', 5, None, None),
            ('ABAC 策略', '权限管理', 6, None, None),
            ('ABAC 调试', '权限管理', 7, None, None),
            ('数据范围', '权限管理', 8, None, None),
            ('访问令牌', '权限管理', 9, None, None),
            ('租户管理', '权限管理', 10, None, None),
            ('OIDC 管理', '权限管理', 11, None, None),
            ('OAuth2 管理', '权限管理', 12, None, None),
            ('部门管理', '组织人事', 1, None, None),
            ('岗位管理', '组织人事', 2, None, None),
            ('职级管理', '组织人事', 3, None, None),
            ('调岗审批', '组织人事', 4, None, None),
            ('系统配置', '系统管理', 1, None, None),
            ('个人中心', '系统管理', 2, None, None),
            ('主题编辑器', '系统管理', 3, None, None),
            ('消息推送', '系统管理', 4, None, None),
            ('插件依赖', '系统管理', 5, '插件管理', 'Plugin Management'),
            ('服务器管理', '运维管理', 1, '运维管理', 'Ops Workbench'),
            ('监控平台', '运维管理', 4, None, None),
            ('AI 能力', '运维管理', 2, None, None),
            ('操作日志', '运维管理', 3, '操作日志', 'Operation Log'),
            ('字典管理', '数据管理', 1, None, None),
            ('地区管理', '数据管理', 2, None, None),
            ('会员等级', '数据管理', 3, None, None),
            ('批量任务', '数据管理', 4, None, None),
        ]
        if not ops_installed:
            specs = [item for item in specs if item[0] not in (
                '服务器管理', '监控平台'
            )]
        if not ai_installed:
            specs = [item for item in specs if item[0] != 'AI 能力']
        for name, group_name, sort, display_zh, display_en in specs:
            menu, _ = self._get_or_create_menu(name=name)
            parent = groups.get(group_name)
            if not menu or not parent:
                continue
            updated = []
            if menu.parent_id != parent.pk:
                menu.parent = parent
                updated.append('parent')
            if menu.sort != sort:
                menu.sort = sort
                updated.append('sort')
            if display_zh and menu.name_zh_hans != display_zh:
                menu.name_zh_hans = display_zh
                updated.append('name_zh_hans')
            if display_en and menu.name_en != display_en:
                menu.name_en = display_en
                updated.append('name_en')
            if updated:
                menu.save(update_fields=updated)
            for role in menu.roles.all():
                if not role.menus.filter(pk=parent.pk).exists():
                    role.menus.add(parent)
        SystemConfig.objects.update_or_create(
            key=flag_key,
            defaults={
                'value': 'true',
                'description': '技术标记：菜单最终分组结构已迁移，普通初始化保留自定义排序（此配置不可删除）',
                'config_type': 'boolean',
            },
        )

    def _get_or_create_menu(self, defaults=None, **lookup):
        """按查询条件获取或创建菜单，并合并历史重复行。

        Menu.name 没有唯一约束，旧库可能出现同名按钮/菜单。直接调用
        get_or_create 会抛出 MultipleObjectsReturned，导致 init_menu 中断。
        这里以最小 id 为规范行，将重复行的角色关联与子菜单迁移到规范行后删除。
        """
        defaults = defaults or {}
        queryset = Menu.objects.filter(**lookup).order_by('id')
        menu = queryset.first()
        if menu is None:
            return Menu.objects.create(**lookup, **defaults), True
        with transaction.atomic():
            for duplicate in queryset.exclude(pk=menu.pk):
                for role in duplicate.roles.all():
                    menu.roles.add(role)
                Menu.objects.filter(parent=duplicate).update(parent=menu)
                self.stdout.write(
                    '  合并重复菜单: %s (#%s -> #%s)'
                    % (duplicate.name, duplicate.pk, menu.pk)
                )
                duplicate.delete()
        return menu, False

    def _get_organization_group(self):
        """获取或创建组织人事分组，避免 Menu.name 无唯一约束时触发 MultipleObjectsReturned。"""
        group = Menu.objects.filter(
            name='组织人事', parent__isnull=True
        ).order_by('id').first()
        if group:
            return group, False
        return Menu.objects.create(
            name='组织人事', name_en='Organization', name_zh_hans='组织人事',
            icon='layui-icon-group', path='', menu_type=1, sort=2,
            parent=None, status=True, visible=True,
            backend_visible=True, frontend_visible=True,
        ), True

    def _ensure_data_menus(self):
        """为已有安装补齐数据管理菜单。"""
        group, group_created = self._get_or_create_menu(
            name='数据管理',
            defaults={
                'name_en': 'Data', 'name_zh_hans': '数据管理',
                'icon': 'layui-icon-table', 'path': '', 'menu_type': 1,
                'sort': 4, 'parent': None, 'status': True, 'visible': True,
                'backend_visible': True, 'frontend_visible': True,
            },
        )
        permission_group, _ = self._get_or_create_menu(
            name='权限管理',
            defaults={
                'name_en': 'Permission', 'name_zh_hans': '权限管理',
                'icon': 'layui-icon-auz', 'path': '', 'menu_type': 1,
                'sort': 1, 'parent': None, 'status': True, 'visible': True,
                'backend_visible': True, 'frontend_visible': True,
            },
        )
        org_group, _ = self._get_organization_group()
        specs = [
            ('字典管理', 'Dictionary', '字典管理', 'layui-icon-read',
             '/data/dictionary', 'dict:view', 1, group),
            ('部门管理', 'Departments', '部门管理', 'layui-icon-group',
             '/data/department', 'dept:view', 1, org_group),
            ('岗位管理', 'Positions', '岗位管理', 'layui-icon-user',
             '/data/position', 'position:view', 2, org_group),
            ('地区管理', 'Regions', '地区管理', 'layui-icon-location',
             '/data/region', 'region:view', 2, group),
            ('会员等级', 'Member Levels', '会员等级', 'layui-icon-diamond',
             '/data/member-level', 'member_level:view', 3, group),
        ]
        admin_role = Role.objects.filter(code='admin').first()
        created_any = False
        for name, name_en, name_zh, icon, path, permission, sort, target_group in specs:
            menu, created = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en, 'name_zh_hans': name_zh,
                    'icon': icon, 'path': path, 'permission': permission,
                    'menu_type': 2, 'sort': sort, 'parent': target_group,
                    'status': True, 'visible': True,
                    'backend_visible': True, 'frontend_visible': True,
                },
            )
            updated_fields = []
            if menu.permission != permission:
                menu.permission = permission
                updated_fields.append('permission')
            if menu.parent_id != target_group.pk:
                menu.parent = target_group
                updated_fields.append('parent')
            if menu.sort != sort:
                menu.sort = sort
                updated_fields.append('sort')
            if menu.path != path:
                menu.path = path
                updated_fields.append('path')
            if updated_fields:
                menu.save(update_fields=updated_fields)
            if created and admin_role:
                admin_role.menus.add(menu)
            created_any = created_any or created
        if admin_role:
            admin_role.menus.add(group)
            admin_role.menus.add(permission_group)
            admin_role.menus.add(org_group)
        if created_any or group_created:
            self.stdout.write(self.style.SUCCESS('  创建菜单: 数据管理 / 组织人事 / 部门 / 岗位 / 地区 / 会员等级'))

    def _ensure_permission_menu(self):
        parent = Menu.objects.filter(name='权限管理').first()
        if not parent:
            return
        menu, created = self._get_or_create_menu(
            name='权限总览',
            defaults={
                'name_en': 'Permission Catalog',
                'name_zh_hans': '权限目录',
                'icon': 'layui-icon-vercode',
                'path': '/permission/catalog',
                'permission': 'permission:view',
                'menu_type': 2,
                'sort': 4,
                'parent': parent,
                'status': True,
                'visible': True,
                'backend_visible': True,
                'frontend_visible': True,
            },
        )
        updated = []
        if menu.name_zh_hans != '权限目录':
            menu.name_zh_hans = '权限目录'
            updated.append('name_zh_hans')
        if menu.sort != 4:
            menu.sort = 4
            updated.append('sort')
        if menu.parent_id != parent.pk:
            menu.parent = parent
            updated.append('parent')
        if menu.path != '/permission/catalog':
            menu.path = '/permission/catalog'
            updated.append('path')
        if updated:
            menu.save(update_fields=updated)
        if created:
            admin_role = Role.objects.filter(code='admin').first()
            if admin_role:
                admin_role.menus.add(menu)
            self.stdout.write(self.style.SUCCESS('  创建菜单: 权限目录'))

    def _ensure_140_menus(self, force=False):
        """为 1.14.0 之前创建的安装补齐组织人事菜单分组。"""
        group, group_created = self._get_organization_group()
        top_level_sorts = {
            '权限管理': 1, '组织人事': 2, '系统管理': 3,
            '运维管理': 4, '数据管理': 5,
        }
        for name, sort in top_level_sorts.items():
            menu = Menu.objects.filter(name=name, parent__isnull=True).first()
            if menu and menu.sort != sort:
                menu.sort = sort
                menu.save(update_fields=['sort'])

        specs = [
            ('部门管理', 'Departments', '部门管理', 'layui-icon-group',
             '/data/department', 'dept:view', 1),
            ('岗位管理', 'Positions', '岗位管理', 'layui-icon-user',
             '/data/position', 'position:view', 2),
            ('职级管理', 'Job Levels', '职级管理', 'layui-icon-senior',
             '/static/layui/pages/job-level.html', 'job_level:view', 3),
            ('调岗审批', 'Position Changes', '调岗审批', 'layui-icon-form',
             '/static/layui/pages/position-change.html', 'position_change:view', 4),
        ]
        admin_role = Role.objects.filter(code='admin').first()
        changed = []
        for name, name_en, name_zh, icon, path, permission, sort in specs:
            menu = Menu.objects.filter(name=name).order_by('id').first()
            if not menu:
                menu = Menu.objects.create(
                    name=name, name_en=name_en, name_zh_hans=name_zh,
                    icon=icon, path=path, permission=permission,
                    menu_type=2, sort=sort, parent=group,
                    status=True, visible=True,
                    backend_visible=True, frontend_visible=True,
                )
                changed.append(name)
            else:
                updated = []
                if menu.parent_id != group.pk:
                    menu.parent = group
                    updated.append('parent')
                if menu.sort != sort:
                    menu.sort = sort
                    updated.append('sort')
                if (force and menu.path != path) or not menu.path:
                    menu.path = path
                    updated.append('path')
                if (force and menu.permission != permission) or not menu.permission:
                    menu.permission = permission
                    updated.append('permission')
                if updated:
                    menu.save(update_fields=updated)
                    changed.append(name)
            if admin_role and not admin_role.menus.filter(pk=menu.pk).exists():
                admin_role.menus.add(menu)
        if admin_role and not admin_role.menus.filter(pk=group.pk).exists():
            admin_role.menus.add(group)
        if group_created or changed:
            self.stdout.write(self.style.SUCCESS(
                '  调整菜单: 组织人事 / %s' % (' / '.join(changed) if changed else '新建分组')
            ))

    def _init_menus(self, force=False):
        """初始化菜单数据"""
        from django.apps import apps as django_apps
        ops_installed = django_apps.is_installed('django_layuix.ops')
        ai_installed = django_apps.is_installed('django_layuix.ai')

        # 创建菜单
        # （名称、英文名、中文名、图标、路径、菜单类型、排序、上级名称或空）
        # menu_type: 1=目录, 2=菜单
        menus_data = [
            # ---- 仪表盘 ----
            ('仪表盘', 'Dashboard', '仪表盘', 'layui-icon-chart', '/static/layui/pages/dashboard.html', 2, 0, None),

            # ---- 权限管理 ----
            ('权限管理', 'Permission', '权限管理', 'layui-icon-auz', '', 1, 1, None),
            ('用户管理', 'User', '用户管理', 'layui-icon-username', '/permission/user', 2, 1, '权限管理'),
            ('角色管理', 'Role', '角色管理', 'layui-icon-group', '/permission/role', 2, 2, '权限管理'),
            ('菜单管理', 'Menu', '菜单管理', 'layui-icon-menu-fill', '/permission/menu', 2, 3, '权限管理'),
            ('约束管理', 'Constraints', '约束管理', 'layui-icon-auz', '/system/rbac-constraints', 2, 5, '权限管理'),
            ('ABAC 策略', 'ABAC Policies', 'ABAC 策略', 'layui-icon-auz', '/permission/abac', 2, 6, '权限管理'),
            ('ABAC 调试', 'ABAC Debugger', 'ABAC 调试', 'layui-icon-auz', '/static/layui/pages/abac-debug.html', 2, 7, '权限管理'),
            ('数据范围', 'Data Scope', '数据范围', 'layui-icon-tree', '/permission/data-scope', 2, 8, '权限管理'),
            ('访问令牌', 'Access Tokens', '访问令牌', 'layui-icon-key', '/static/layui/pages/token.html', 2, 9, '权限管理'),
            ('租户管理', 'Tenant Management', '租户管理', 'layui-icon-group', '/static/layui/pages/tenant-settings.html', 2, 10, '权限管理'),
            ('OIDC 管理', 'OIDC Management', 'OIDC 管理', 'layui-icon-key', '/static/layui/pages/oidc-settings.html', 2, 11, '权限管理'),
            ('OAuth2 管理', 'OAuth2 Management', 'OAuth2 管理', 'layui-icon-key', '/static/layui/pages/oauth2-settings.html', 2, 12, '权限管理'),

            # ---- 组织人事 ----
            ('组织人事', 'Organization', '组织人事', 'layui-icon-group', '', 1, 2, None),
            ('部门管理', 'Departments', '部门管理', 'layui-icon-group', '/data/department', 2, 1, '组织人事'),
            ('岗位管理', 'Positions', '岗位管理', 'layui-icon-user', '/data/position', 2, 2, '组织人事'),
            ('职级管理', 'Job Levels', '职级管理', 'layui-icon-senior', '/static/layui/pages/job-level.html', 2, 3, '组织人事'),
            ('调岗审批', 'Position Changes', '调岗审批', 'layui-icon-form', '/static/layui/pages/position-change.html', 2, 4, '组织人事'),

            # ---- 系统管理 ----
            ('系统管理', 'System', '系统管理', 'layui-icon-set', '', 1, 3, None),
            ('系统配置', 'Config', '系统配置', 'layui-icon-set-sm', '/system/config', 2, 1, '系统管理'),
            ('个人中心', 'Profile', '个人中心', 'layui-icon-user', '/static/layui/pages/profile.html', 2, 2, '系统管理'),
            ('主题编辑器', 'Theme Editor', '主题编辑器', 'layui-icon-theme', '/static/layui/pages/theme-editor.html', 2, 3, '系统管理'),
            ('消息推送', 'Message Push', '消息推送', 'layui-icon-email', '/system/message', 2, 4, '系统管理'),
            ('插件依赖', 'Plugin Management', '插件管理', 'layui-icon-component', '/ops/plugin-dependencies', 2, 5, '系统管理'),

            # ---- 运维管理 ----
            ('运维管理', 'Operations', '运维管理', 'layui-icon-console', '', 1, 4, None),
            ('服务器管理', 'Ops Workbench', '运维管理', 'layui-icon-console', '/ops/server', 2, 1, '运维管理'),
            ('监控平台', 'Monitor Platforms', '监控平台', 'layui-icon-console', '/static/layui/pages/monitor.html', 2, 4, '运维管理'),
            ('AI 能力', 'AI Capabilities', 'AI 能力', 'layui-icon-light', '/static/layui/pages/ai-capabilities.html', 2, 2, '运维管理'),
            ('操作日志', 'Operation Log', '操作日志', 'layui-icon-log', '/system/log', 2, 3, '运维管理'),

            # ---- 数据管理 ----
            ('数据管理', 'Data', '数据管理', 'layui-icon-table', '', 1, 5, None),
            ('字典管理', 'Dictionary', '字典管理', 'layui-icon-read', '/data/dictionary', 2, 1, '数据管理'),
            ('批量任务', 'Batch Tasks', '批量任务', 'layui-icon-table', '/static/layui/pages/batch-task.html', 2, 4, '数据管理'),
        ]

        # 只写入当前模式真正安装的 App 所提供的菜单，避免 rbac/ops/ai 分场景模板
        # 出现“菜单可见但 API 404/500”的能力泄漏。
        if not ops_installed:
            menus_data = [
                item for item in menus_data
                if item[0] not in ('服务器管理', '监控平台')
            ]
        if not ai_installed:
            menus_data = [
                item for item in menus_data
                if item[0] != 'AI 能力'
            ]

        created = {}
        for name, name_en, name_zh_hans, icon, path, menu_type, sort, parent_name in menus_data:
            parent = created.get(parent_name) if parent_name else None
            menu, is_new = self._get_or_create_menu(
                name=name,
                defaults={
                    'name_en': name_en,
                    'name_zh_hans': name_zh_hans,
                    'icon': icon,
                    'path': path,
                    'menu_type': menu_type,
                    'sort': sort,
                    'parent': parent,
                    'status': True,
                    'visible': True,
                    'backend_visible': True,
                    'frontend_visible': True,
                }
            )
            # 如果菜单已存在，在 --force 模式下更新所有字段，否则只更新名称
            if not is_new:
                updated = False
                if force:
                    # --force 模式：更新所有字段（但保留角色关联）
                    if menu.name_en != name_en:
                        menu.name_en = name_en
                        updated = True
                    if menu.name_zh_hans != name_zh_hans:
                        menu.name_zh_hans = name_zh_hans
                        updated = True
                    if menu.icon != icon:
                        menu.icon = icon
                        updated = True
                    if menu.path != path:
                        menu.path = path
                        updated = True
                    if menu.menu_type != menu_type:
                        menu.menu_type = menu_type
                        updated = True
                    if menu.sort != sort:
                        menu.sort = sort
                        updated = True
                    if parent and menu.parent_id != parent.id:
                        menu.parent = parent
                        updated = True
                    if menu.backend_visible != True:
                        menu.backend_visible = True
                        updated = True
                    if menu.frontend_visible != True:
                        menu.frontend_visible = True
                        updated = True
                else:
                    # 非 --force 模式：更新名称、排序和父级，保持侧栏结构与种子一致
                    if menu.name_en != name_en:
                        menu.name_en = name_en
                        updated = True
                    if menu.name_zh_hans != name_zh_hans:
                        menu.name_zh_hans = name_zh_hans
                        updated = True
                    if menu.sort != sort:
                        menu.sort = sort
                        updated = True
                    if parent and menu.parent_id != parent.id:
                        menu.parent = parent
                        updated = True
                if updated:
                    menu.save()
                    if force:
                        self.stdout.write(f'  更新菜单: {name} (所有字段)')
                    else:
                        self.stdout.write(f'  更新菜单: {name} (name_en, name_zh_hans)')
            created[name] = menu
            if is_new:
                self.stdout.write(self.style.SUCCESS(f'  创建菜单: {name}'))
            elif not updated:
                self.stdout.write(f'  菜单已存在: {name}')

        # AI 配置已合并为 AI 能力的一个 Tab，清理旧版本菜单及其按钮。
        legacy_ai_config = Menu.all_objects.filter(
            name='AI 配置', path='/ops/ai-config'
        ).first()
        if legacy_ai_config:
            Menu.all_objects.filter(parent=legacy_ai_config).delete()
            legacy_ai_config.delete()
            self.stdout.write(self.style.SUCCESS('  已移除旧菜单: AI 配置'))

        from django_layuix.rbac.menu_permissions import MENU_VIEW_PERMISSIONS
        for menu_name, permission in MENU_VIEW_PERMISSIONS.items():
            menu = Menu.objects.filter(name=menu_name).first()
            if menu and menu.permission != permission:
                menu.permission = permission
                menu.save(update_fields=['permission'])

        # 创建按钮级权限（menu_type=3）
        # （名称、英文名、中文名、上级菜单、权限码、排序）
        buttons_data = [
            # 菜单管理下：新增菜单、编辑菜单、删除菜单
            ('新增菜单', 'Add Menu', '新增菜单', created['菜单管理'], 'menu:add', 1),
            ('编辑菜单', 'Edit Menu', '编辑菜单', created['菜单管理'], 'menu:edit', 2),
            ('删除菜单', 'Delete Menu', '删除菜单', created['菜单管理'], 'menu:delete', 3),
            # 调岗审批下：新建申请、审批
            ('新建调岗申请', 'Add Position Change', '新建调岗申请', created['调岗审批'], 'position_change:add', 1),
            ('审批调岗申请', 'Approve Position Change', '审批调岗申请', created['调岗审批'], 'position_change:approve', 2),
            # 角色管理下：新增角色、编辑角色、删除角色、复制角色
            ('新增角色', 'Add Role', '新增角色', created['角色管理'], 'role:add', 1),
            ('编辑角色', 'Edit Role', '编辑角色', created['角色管理'], 'role:edit', 2),
            ('删除角色', 'Delete Role', '删除角色', created['角色管理'], 'role:delete', 3),
            ('复制角色', 'Copy Role', '复制角色', created['角色管理'], 'role:copy', 4),
            # 用户管理下：新增用户、编辑用户、删除用户、重置密码、启用/禁用
            ('新增用户', 'Add User', '新增用户', created['用户管理'], 'user:add', 1),
            ('编辑用户', 'Edit User', '编辑用户', created['用户管理'], 'user:edit', 2),
            ('删除用户', 'Delete User', '删除用户', created['用户管理'], 'user:delete', 3),
            ('重置密码', 'Reset Password', '重置密码', created['用户管理'], 'user:reset_password', 4),
            ('启用/禁用', 'Toggle Status', '启用/禁用', created['用户管理'], 'user:toggle_status', 5),
            # 职级管理下：新增、编辑、删除
            ('新增职级', 'Add Job Level', '新增职级', created['职级管理'], 'job_level:add', 1),
            ('编辑职级', 'Edit Job Level', '编辑职级', created['职级管理'], 'job_level:edit', 2),
            ('删除职级', 'Delete Job Level', '删除职级', created['职级管理'], 'job_level:delete', 3),
            # 操作日志下：（只读，无按钮权限）
            # 个人中心下：（只读，无按钮权限）
            ('撤销令牌', 'Revoke Token', '撤销令牌', created['访问令牌'], 'token:delete', 1),
            # 系统配置下：新增配置、编辑配置、删除配置
            ('新增配置', 'Add Config', '新增配置', created['系统配置'], 'config:add', 1),
            ('编辑配置', 'Edit Config', '编辑配置', created['系统配置'], 'config:edit', 2),
            ('删除配置', 'Delete Config', '删除配置', created['系统配置'], 'config:delete', 3),
        ]
        if ops_installed and '服务器管理' in created:
            buttons_data.extend([
                ('查看服务器', 'View Servers', '查看服务器', created['服务器管理'], 'server:view', 0),
                ('新增服务器', 'Add Server', '新增服务器', created['服务器管理'], 'server:add', 1),
                ('编辑服务器', 'Edit Server', '编辑服务器', created['服务器管理'], 'server:edit', 2),
                ('删除服务器', 'Delete Server', '删除服务器', created['服务器管理'], 'server:delete', 3),
                ('查看日志', 'View Log', '查看日志', created['服务器管理'], 'server:view_log', 4),
                ('终端连接', 'Terminal', '终端连接', created['服务器管理'], 'server:terminal', 5),
                ('完整终端', 'Full Shell Terminal', '完整终端', created['服务器管理'], 'server:terminal_shell', 6),
            ])
        if ai_installed and 'AI 能力' in created:
            buttons_data.extend([
                ('查看 AI 配置', 'View AI Config', '查看 AI 配置', created['AI 能力'], 'ai_config:view', 0),
                ('新增 AI 配置', 'Add AI Config', '新增 AI 配置', created['AI 能力'], 'ai_config:add', 1),
                ('编辑 AI 配置', 'Edit AI Config', '编辑 AI 配置', created['AI 能力'], 'ai_config:edit', 2),
                ('删除 AI 配置', 'Delete AI Config', '删除 AI 配置', created['AI 能力'], 'ai_config:delete', 3),
                ('测试连接', 'Test Connection', '测试连接', created['AI 能力'], 'ai_config:test', 4),
                ('设为默认', 'Set Default', '设为默认', created['AI 能力'], 'ai_config:set_default', 5),
            ])
        for btn_name, btn_name_en, btn_name_zh_hans, parent_menu, permission, sort in buttons_data:
            btn, is_new = self._get_or_create_menu(
                name=btn_name,
                defaults={
                    'name_en': btn_name_en,
                    'name_zh_hans': btn_name_zh_hans,
                    'parent': parent_menu,
                    'icon': '',
                    'path': '',
                    'component': '',
                    'menu_type': 3,
                    'permission': permission,
                    'sort': sort,
                    'status': True,
                    'visible': True,
                    'backend_visible': True,
                    'frontend_visible': True,
                }
            )
            # 如果按钮已存在，在 --force 模式下更新所有字段，否则只更新名称
            if not is_new:
                updated = False
                if force:
                    # --force 模式：更新所有字段
                    if btn.name_en != btn_name_en:
                        btn.name_en = btn_name_en
                        updated = True
                    if btn.name_zh_hans != btn_name_zh_hans:
                        btn.name_zh_hans = btn_name_zh_hans
                        updated = True
                    if btn.parent_id != parent_menu.id:
                        btn.parent = parent_menu
                        updated = True
                    if btn.permission != permission:
                        btn.permission = permission
                        updated = True
                    if btn.sort != sort:
                        btn.sort = sort
                        updated = True
                    if btn.backend_visible != True:
                        btn.backend_visible = True
                        updated = True
                    if btn.frontend_visible != True:
                        btn.frontend_visible = True
                        updated = True
                else:
                    # 非 --force 模式：只更新名称字段
                    if btn.name_en != btn_name_en:
                        btn.name_en = btn_name_en
                        updated = True
                    if btn.name_zh_hans != btn_name_zh_hans:
                        btn.name_zh_hans = btn_name_zh_hans
                        updated = True
                if updated:
                    btn.save()
                    if force:
                        self.stdout.write(f'  更新按钮权限: {btn_name} (所有字段)')
                    else:
                        self.stdout.write(f'  更新按钮权限: {btn_name} (name_en, name_zh_hans)')
            if is_new:
                self.stdout.write(self.style.SUCCESS(f'  创建按钮权限: {btn_name} ({permission})'))
            else:
                self.stdout.write(f'  按钮权限已存在: {btn_name}')

    def _init_roles(self, force=False):
        """初始化默认角色"""
        # 创建默认角色
        admin_role, created = Role.objects.get_or_create(
            name='管理员',
            defaults={
                'code': 'admin',
                'description': '系统管理员，拥有所有权限',
                'is_system': True,
                'status': True,
            }
        )
        if created:
            # 给管理员角色分配所有菜单
            admin_role.menus.set(Menu.objects.all())
            # 把 admin 超级用户加入管理员角色
            User = get_user_model()
            admin_user = User.objects.filter(is_superuser=True).first()
            if admin_user:
                admin_user.roles.add(admin_role)
            self.stdout.write(self.style.SUCCESS(f'  创建角色: 管理员'))
        else:
            # --force 模式下，重新同步管理员角色的所有菜单权限
            if force:
                admin_role.menus.set(Menu.objects.all())
                self.stdout.write(self.style.SUCCESS(f'  已同步管理员角色权限（共 {Menu.objects.count()} 个菜单）'))
            else:
                self.stdout.write(f'  角色已存在: 管理员')

        # 创建注册用户角色
        registered_role, created = Role.objects.get_or_create(
            name='注册用户',
            defaults={
                'code': 'registered',
                'description': '前端注册用户，默认权限',
                'is_system': True,
                'status': True,
            }
        )
        if created:
            # 注册用户默认只能访问仪表盘和个人中心（需要同时绑定父目录和子菜单）
            dashboard = Menu.objects.filter(name='仪表盘').first()
            permission_management = Menu.objects.filter(name='权限管理', parent__isnull=True).first()
            system_management = Menu.objects.filter(name='系统管理', parent__isnull=True).first()
            personal_center = Menu.objects.filter(name='个人中心').first()
            token_management = Menu.objects.filter(name='访问令牌').first()
            menus_to_bind = []
            if dashboard:
                menus_to_bind.append(dashboard)
            if permission_management:
                menus_to_bind.append(permission_management)
            if system_management:
                menus_to_bind.append(system_management)
            if personal_center:
                menus_to_bind.append(personal_center)
            if token_management:
                menus_to_bind.append(token_management)
            if menus_to_bind:
                registered_role.menus.set(menus_to_bind)
            self.stdout.write(self.style.SUCCESS(f'  创建角色: 注册用户'))
        else:
            # --force 模式下，重新同步注册用户的默认权限
            if force:
                dashboard = Menu.objects.filter(name='仪表盘').first()
                permission_management = Menu.objects.filter(name='权限管理', parent__isnull=True).first()
                system_management = Menu.objects.filter(name='系统管理', parent__isnull=True).first()
                personal_center = Menu.objects.filter(name='个人中心').first()
                token_management = Menu.objects.filter(name='访问令牌').first()
                menus_to_bind = []
                if dashboard:
                    menus_to_bind.append(dashboard)
                if permission_management:
                    menus_to_bind.append(permission_management)
                if system_management:
                    menus_to_bind.append(system_management)
                if personal_center:
                    menus_to_bind.append(personal_center)
                if token_management:
                    menus_to_bind.append(token_management)
                if menus_to_bind:
                    registered_role.menus.set(menus_to_bind)
                self.stdout.write(self.style.WARNING(f'  已重置注册用户权限'))
            else:
                self.stdout.write(f'  角色已存在: 注册用户')

        # 创建普通用户角色
        normal_user_role, created = Role.objects.get_or_create(
            name='普通用户',
            defaults={
                'code': 'normal_user',
                'description': '普通用户，拥有基本功能权限',
                'is_system': True,
                'status': True,
            }
        )
        if created:
            # 普通用户可以访问：仪表盘、用户管理及其按钮权限、个人中心、操作日志
            dashboard = Menu.objects.filter(name='仪表盘').first()
            permission_management = Menu.objects.filter(name='权限管理', parent__isnull=True).first()
            user_management = Menu.objects.filter(name='用户管理').first()
            system_management = Menu.objects.filter(name='系统管理', parent__isnull=True).first()
            ops_management = Menu.objects.filter(name='运维管理', parent__isnull=True).first()
            personal_center = Menu.objects.filter(name='个人中心').first()
            operation_log = Menu.objects.filter(name='操作日志').first()
            token_management = Menu.objects.filter(name='访问令牌').first()
            
            # 获取用户管理下的按钮权限
            add_user_btn = Menu.objects.filter(name='新增用户', parent=user_management).first() if user_management else None
            edit_user_btn = Menu.objects.filter(name='编辑用户', parent=user_management).first() if user_management else None
            delete_user_btn = Menu.objects.filter(name='删除用户', parent=user_management).first() if user_management else None
            toggle_status_btn = Menu.objects.filter(name='启用/禁用', parent=user_management).first() if user_management else None
            
            menus_to_bind = []
            if dashboard:
                menus_to_bind.append(dashboard)
            if permission_management:
                menus_to_bind.append(permission_management)
            if user_management:
                menus_to_bind.append(user_management)
            if system_management:
                menus_to_bind.append(system_management)
            if ops_management:
                menus_to_bind.append(ops_management)
            if personal_center:
                menus_to_bind.append(personal_center)
            if operation_log:
                menus_to_bind.append(operation_log)
            if token_management:
                menus_to_bind.append(token_management)
            
            # 添加按钮权限
            if add_user_btn:
                menus_to_bind.append(add_user_btn)
            if edit_user_btn:
                menus_to_bind.append(edit_user_btn)
            if delete_user_btn:
                menus_to_bind.append(delete_user_btn)
            if toggle_status_btn:
                menus_to_bind.append(toggle_status_btn)
            
            if menus_to_bind:
                normal_user_role.menus.set(menus_to_bind)
            self.stdout.write(self.style.SUCCESS(f'  创建角色: 普通用户'))
        else:
            # --force 模式下，重新同步普通用户的默认权限
            if force:
                dashboard = Menu.objects.filter(name='仪表盘').first()
                permission_management = Menu.objects.filter(name='权限管理', parent__isnull=True).first()
                user_management = Menu.objects.filter(name='用户管理').first()
                system_management = Menu.objects.filter(name='系统管理', parent__isnull=True).first()
                ops_management = Menu.objects.filter(name='运维管理', parent__isnull=True).first()
                personal_center = Menu.objects.filter(name='个人中心').first()
                operation_log = Menu.objects.filter(name='操作日志').first()
                token_management = Menu.objects.filter(name='访问令牌').first()
                
                # 获取用户管理下的按钮权限
                add_user_btn = Menu.objects.filter(name='新增用户', parent=user_management).first() if user_management else None
                edit_user_btn = Menu.objects.filter(name='编辑用户', parent=user_management).first() if user_management else None
                delete_user_btn = Menu.objects.filter(name='删除用户', parent=user_management).first() if user_management else None
                toggle_status_btn = Menu.objects.filter(name='启用/禁用', parent=user_management).first() if user_management else None
                
                menus_to_bind = []
                if dashboard:
                    menus_to_bind.append(dashboard)
                if permission_management:
                    menus_to_bind.append(permission_management)
                if user_management:
                    menus_to_bind.append(user_management)
                if system_management:
                    menus_to_bind.append(system_management)
                if ops_management:
                    menus_to_bind.append(ops_management)
                if personal_center:
                    menus_to_bind.append(personal_center)
                if operation_log:
                    menus_to_bind.append(operation_log)
                if token_management:
                    menus_to_bind.append(token_management)
                
                # 添加按钮权限
                if add_user_btn:
                    menus_to_bind.append(add_user_btn)
                if edit_user_btn:
                    menus_to_bind.append(edit_user_btn)
                if delete_user_btn:
                    menus_to_bind.append(delete_user_btn)
                if toggle_status_btn:
                    menus_to_bind.append(toggle_status_btn)
                
                if menus_to_bind:
                    normal_user_role.menus.set(menus_to_bind)
                self.stdout.write(self.style.WARNING(f'  已重置普通用户权限'))
            else:
                self.stdout.write(f'  角色已存在: 普通用户')

    def _init_default_configs(self, force=False):
        """初始化默认系统配置项"""
        self.stdout.write(self.style.MIGRATE_HEADING('\n  初始化系统配置:'))
        configs = [
            (cfg['key'], cfg['value'], cfg['description'], cfg['config_type'], cfg['sort'])
            for cfg in get_default_configs()
        ]
        created_count = 0
        updated_count = 0
        skipped_count = 0
        for key, value, desc, config_type, sort in configs:
            try:
                cfg = SystemConfig.objects.get(key=key)
                if key == 'system_version' and cfg.value != value:
                    cfg.value = value
                    cfg.save(update_fields=['value'])
                    self.stdout.write(self.style.SUCCESS(f'  同步配置: {key} -> {value}'))
                if force:
                    # --force 模式：更新为默认值
                    cfg.value = value
                    cfg.description = desc
                    cfg.config_type = config_type
                    cfg.sort = sort
                    cfg.is_default = True  # --force 明确重置为库默认值
                    cfg.save()
                    updated_count += 1
                    self.stdout.write(self.style.WARNING(f'  更新配置: {key} (重置为默认值)'))
                else:
                    skipped_count += 1
                    self.stdout.write(f'  配置已存在: {key}')
            except SystemConfig.DoesNotExist:
                # 配置不存在，创建新的
                SystemConfig.objects.create(
                    key=key,
                    value=value,
                    description=desc,
                    config_type=config_type,
                    sort=sort,
                )
                created_count += 1
                self.stdout.write(self.style.SUCCESS(f'  创建配置: {key}'))
        
        if force:
            if updated_count > 0:
                self.stdout.write(self.style.SUCCESS(f'  已更新 {updated_count} 个系统配置为默认值。'))
        elif created_count > 0:
            self.stdout.write(self.style.SUCCESS(f'  成功创建 {created_count} 个系统配置。'))
        elif skipped_count > 0:
            self.stdout.write(self.style.WARNING(f'  提示：{skipped_count} 个系统配置已存在，未作修改。如需重置为默认值，请使用 --force 参数。'))

    def _init_default_dictionaries(self):
        """写入可复用字典种子，不覆盖后续修改。"""
        defaults = [
            ('sys_common_status', '通用状态', '启用与停用状态', [
                ('启用', '1', True), ('停用', '0', False),
            ]),
            ('sys_user_gender', '用户性别', '用户资料性别选项', [
                ('男', '1', True), ('女', '2', False), ('保密', '0', False),
            ]),
            ('sys_notice_type', '通知类型', '站内通知分类', [
                ('通知', '1', True), ('公告', '2', False),
            ]),
        ]
        created = 0
        for code, name, description, options in defaults:
            dictionary, is_new = Dictionary.objects.get_or_create(
                code=code,
                defaults={
                    'name': name,
                    'description': description,
                    'is_system': True,
                    'status': True,
                },
            )
            if is_new:
                created += 1
            for index, (label, value, is_default) in enumerate(options):
                DictionaryItem.objects.get_or_create(
                    dictionary=dictionary,
                    value=value,
                    defaults={
                        'label': label,
                        'sort': index + 1,
                        'status': True,
                        'is_default': is_default,
                    },
                )
        if created:
            self.stdout.write(self.style.SUCCESS('  初始化内置字典 %s 项' % created))

    def _fix_icons(self):
        """修复数据库中无效的 Layui 图标（原 fix_icons 命令功能）"""
        # 图标映射：错误图标 -> 正确图标
        icon_mapping = {
            'layui-icon-menu': 'layui-icon-menu-fill',      # 菜单
            'layui-icon-template': 'layui-icon-menu-fill', # 菜单(init_data.py错误)
            'layui-icon-server': 'layui-icon-console',     # 服务器->控制台
            'layui-icon-website': 'layui-icon-console',    # 服务器(init_data.py错误)
            'layui-icon-brain': 'layui-icon-light',         # AI/大脑 -> 太阳/智能
            'layui-icon-checkin': 'layui-icon-form',        # 签到 -> 表单
            'layui-icon-rank': 'layui-icon-senior',         # 职级 -> 高级/资历
        }
        self.stdout.write(self.style.MIGRATE_HEADING('\n修复 Layui 图标:'))
        updated_count = 0
        for old_icon, new_icon in icon_mapping.items():
            menus = Menu.objects.filter(icon=old_icon)
            count = menus.count()
            if count > 0:
                menus.update(icon=new_icon)
                self.stdout.write(self.style.SUCCESS(
                    f'  ✓ 更新 {count} 个菜单: {old_icon} → {new_icon}'
                ))
                updated_count += count
            else:
                self.stdout.write(f'  跳过 {old_icon} (未找到使用该图标的菜单)')

        if updated_count > 0:
            self.stdout.write(self.style.SUCCESS(f'\n总计更新 {updated_count} 个菜单图标'))
        else:
            self.stdout.write(self.style.WARNING('\n没有需要更新的图标'))
