# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : plugins.py
# -----------------------------
"""第三方插件注册表：发现、校验、持久化和钩子。"""
import importlib
import logging
import os
import re
import subprocess
import sys
import threading

from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import clear_url_caches
from django.utils import timezone

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = 'django_layuix.plugins'
_PLUGINS = {}
_PLUGIN_CLASSES = {}

# 插件安装状态取值。
INSTALL_STATUS_REGISTERED = 'registered'
INSTALL_STATUS_INSTALLED = 'installed'
INSTALL_STATUS_PENDING_RESTART = 'pending_restart'
INSTALL_STATUS_FAILED = 'failed'

_FIELDS = (
    'key', 'name', 'version', 'description',
    'api_prefix', 'menu_path', 'app_label',
    'dependencies', 'source', 'validation_error', 'desired_active', 'is_active',
    'module_path', 'installed_version', 'code_loaded_at', 'requires_restart',
    'install_status',
)

# 可变 URL 注册表：key -> urlpatterns 列表。
_URL_LOCK = threading.RLock()
_PLUGIN_URLPATTERNS = {}
# 插件 key -> 模块导入路径（由 plugin_loader 写入，供实例化使用）。
_PLUGIN_MODULE_PATHS = {}

_SPEC_RE = re.compile(r'^([A-Za-z0-9_.-]+)\s*(>=|==|<=|>|<)?\s*([0-9][0-9A-Za-z.\-]*)?$')


def _db():
    from .models import PluginRegistry
    return PluginRegistry.objects


def _supports_field(field_name):
    """避免迁移执行前查询不存在的字段。"""
    from .models import PluginRegistry
    return any(field.name == field_name for field in PluginRegistry._meta.get_fields())


def _supports_desired_active():
    """兼容旧调用：判断是否支持 desired_active 字段。"""
    return _supports_field('desired_active')


def _persisted_fields():
    """返回当前模型实际可用的插件字段列表。"""
    return [field for field in _FIELDS if field == 'key' or _supports_field(field)]


_VERSION_NUM_RE = re.compile(r'^\s*[vV]?(\d+(?:\.\d+)*)')
_VERSION_STAGES = {
    'dev': -3, 'alpha': -2, 'a': -2, 'beta': -1, 'b': -1,
    'rc': 0, 'pre': 0, 'c': 0, 'post': 2, 'rev': 2, 'r': 2,
}


def _version_tuple(value):
    """返回可安全比较的版本元组，兼容 1.0 / 1.0.0rc1 / 1.0.post1。"""
    text = str(value or '').strip()
    match = _VERSION_NUM_RE.match(text)
    if not match:
        return (0, 0, 0, 0, 0)
    numbers = tuple(int(part) for part in match.group(1).split('.'))
    suffix = text[match.end():].strip().lower()
    stage, stage_no = 1, 0
    if suffix:
        pre = re.search(r'(dev|alpha|a|beta|b|rc|pre|c)(\d*)', suffix)
        post = re.search(r'(post|rev|r)(\d*)', suffix)
        if pre:
            stage, stage_no = _VERSION_STAGES[pre.group(1)], int(pre.group(2) or 0)
        elif post:
            stage, stage_no = _VERSION_STAGES[post.group(1)], int(post.group(2) or 0)
    return numbers + (stage, stage_no)


def _compare_versions(current, expected, operator):
    def normalize(version):
        numbers, tail = version[:-2], version[-2:]
        return numbers + (0,) * max(0, 3 - len(numbers)) + tail

    left, right = normalize(_version_tuple(current)), normalize(_version_tuple(expected))
    if operator == '>=':
        return left >= right
    if operator == '>':
        return left > right
    if operator == '<=':
        return left <= right
    if operator == '<':
        return left < right
    return left == right


def _installed_version(package):
    normalized = package.lower().replace('_', '-')
    if normalized == 'django-layuix':
        import django_layuix
        return getattr(django_layuix, '__version__', '0.0.0')

    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(package)
    except PackageNotFoundError:
        try:
            return version(normalized)
        except PackageNotFoundError:
            return None


def _satisfies(spec):
    match = _SPEC_RE.match(str(spec).strip())
    if not match:
        return True  # Unknown spec format: do not block startup.
    package, operator, expected = match.groups()
    current = _installed_version(package)
    if current is None:
        return False
    if not operator or not expected:
        return True
    return _compare_versions(current, expected, operator)


def _as_lines(value):
    if isinstance(value, (list, tuple, set)):
        return '\n'.join(str(item) for item in value)
    return str(value or '')


def _is_explicit_plugin_spec(spec):
    text = str(spec or '').strip().lower()
    return text.startswith('plugin:') or text.startswith('@plugin:')


def validate_plugin_dependencies(dependencies):
    """校验 plugin:<key> 依赖存在、已启用且版本满足；包依赖仍交给 _satisfies。"""
    errors = []
    for spec in dependencies or ():
        text = str(spec).strip()
        key = _dependency_key(text)
        if not key:
            continue
        explicit = _is_explicit_plugin_spec(text)
        try:
            row = _db().filter(key=key).first()
        except Exception:
            logger.exception('Failed to validate plugin dependency %s', text)
            continue
        if not explicit and row is None:
            # 未带 plugin: 前缀且未注册时按 pip 包依赖处理
            if not _satisfies(text):
                errors.append('缺少依赖：%s' % text)
            continue
        if row is None:
            errors.append('缺少插件依赖：%s' % text)
            continue
        if not getattr(row, 'is_active', False):
            errors.append('依赖插件未启用：%s' % key)
            continue
        match = re.search(r'(>=|==|<=|>|<)\s*([0-9][0-9A-Za-z.\-]*)', text)
        if match:
            installed = getattr(row, 'installed_version', '') or getattr(row, 'version', '')
            if installed and not _compare_versions(installed, match.group(2), match.group(1)):
                errors.append('依赖插件版本不满足：%s（已安装 %s）' % (text, installed))
    return errors


def validate_plugin_metadata(metadata):
    """返回可读性良好的校验错误列表。"""
    errors = []
    minimum = metadata.get('min_layuix_version')
    if minimum and not _satisfies('django-layuix>=%s' % minimum):
        errors.append('django-layuix 版本低于插件要求的 %s' % minimum)

    dependencies = list(metadata.get('dependencies') or ())
    errors.extend(validate_plugin_dependencies(dependencies))
    for spec in dependencies:
        if _is_explicit_plugin_spec(spec):
            continue
        if not _satisfies(spec) and not _dependency_key(spec) in {
            item.get('key') for item in list_all_plugins()
        }:
            errors.append('缺少依赖：%s' % spec)
    return errors


def register_plugin_class(key, plugin_class):
    _PLUGIN_CLASSES[key] = plugin_class


def get_plugin_class(key):
    """返回已注册的插件类。"""
    return _PLUGIN_CLASSES.get(key)


def unregister_plugin_class(key):
    """移除已注册的插件类，返回旧类对象。"""
    return _PLUGIN_CLASSES.pop(key, None)


def call_plugin_hook(key, hook_name):
    """公开的钩子调用入口，供热加载器在卸载前调用。"""
    _call_hook(key, hook_name)


def set_plugin_module_path(key, module_path):
    """记录插件代码所在的模块路径。"""
    if module_path:
        _PLUGIN_MODULE_PATHS[key] = module_path
    else:
        _PLUGIN_MODULE_PATHS.pop(key, None)


def get_plugin_module_path(key):
    """返回插件代码所在的模块路径。"""
    return _PLUGIN_MODULE_PATHS.get(key, '')


def get_plugin_instance(key):
    """返回当前已注册插件类的实例；未加载代码时返回 None。"""
    return _plugin_instance(key)


def _plugin_instance(key):
    cls = _PLUGIN_CLASSES.get(key)
    if cls is None:
        return None
    app_name = getattr(cls, 'name', key)
    module = None
    module_path = _PLUGIN_MODULE_PATHS.get(key, '')
    if module_path:
        try:
            module = importlib.import_module(module_path)
        except Exception:
            module = None
    if module is None:
        try:
            module = importlib.import_module(app_name.split('.')[0])
        except Exception:
            class _DummyModule:
                __name__ = app_name
                __path__ = [os.path.dirname(__file__)]
            module = _DummyModule()
    try:
        return cls(app_name, module)
    except Exception:
        return None


def _call_hook(key, hook_name):
    instance = _plugin_instance(key)
    if instance is None:
        return
    hook = getattr(instance, hook_name, None)
    if callable(hook):
        try:
            hook()
        except Exception:
            logger.exception('Plugin %s hook %s failed', key, hook_name)


def _was_active(key):
    try:
        return bool(_db().filter(key=key).values_list('is_active', flat=True).first())
    except Exception:
        return False


RESERVED_PLUGIN_KEYS = {'permission_catalog'}


def register_plugin(key, name, version='1.0.0', description='',
                    api_prefix='', menu_path='', app_label='',
                    dependencies=(), is_active=True, source='app',
                    validation_error='', validation_errors=None,
                    module_path='', installed_version='', code_loaded_at=None,
                    requires_restart=None, install_status=None):
    """注册或更新插件元数据。可从 AppConfig.ready() 安全调用。

    热插拔相关字段支持传入；未传入时保留已有记录的值，避免覆盖安装状态。
    """
    errors = list(validation_errors or [])
    if key in RESERVED_PLUGIN_KEYS:
        errors.append('插件键 %s 为系统保留键' % key)
        return {
            'key': key, 'name': name, 'version': version,
            'description': description, 'api_prefix': api_prefix,
            'menu_path': menu_path, 'app_label': app_label,
            'dependencies': _as_lines(dependencies), 'source': source,
            'validation_error': '\n'.join(errors), 'desired_active': False,
            'is_active': False, 'module_path': '', 'installed_version': '',
            'code_loaded_at': None, 'requires_restart': False,
            'install_status': INSTALL_STATUS_FAILED,
        }
    if validation_error:
        errors.append(validation_error)

    existing = None
    db_error = False
    try:
        existing = _db().filter(key=key).first()
    except Exception:
        logger.exception('Failed to read plugin metadata for %s', key)
        db_error = True
    if dependencies and not db_error:
        try:
            errors.extend(_dependency_cycle_errors(key, dependencies))
        except Exception:
            logger.exception('Failed to detect dependency cycle for plugin %s', key)
    error_text = '\n'.join(errors)

    previous_active = bool(getattr(existing, 'is_active', False))
    desired_active = (
        bool(getattr(existing, 'desired_active', True)) if existing else bool(is_active)
    )
    # 没有持久化状态时默认拒绝：不得仅凭声明将插件报告为启用，也不得
    # 仅凭声明触发生命周期钩子。
    effective_active = desired_active and not errors and not db_error

    previous_module_path = getattr(existing, 'module_path', '') if existing else ''
    previous_installed_version = getattr(existing, 'installed_version', '') if existing else ''
    previous_code_loaded_at = getattr(existing, 'code_loaded_at', None) if existing else None
    previous_requires_restart = bool(getattr(existing, 'requires_restart', False)) if existing else False
    previous_install_status = (
        getattr(existing, 'install_status', INSTALL_STATUS_REGISTERED)
        if existing else INSTALL_STATUS_REGISTERED
    )
    module_path = module_path or previous_module_path or _PLUGIN_MODULE_PATHS.get(key, '')
    installed_version = installed_version or previous_installed_version or version
    code_loaded_at = code_loaded_at if code_loaded_at is not None else previous_code_loaded_at
    requires_restart = previous_requires_restart if requires_restart is None else bool(requires_restart)
    install_status = install_status or previous_install_status

    data = {
        'key': key,
        'name': name,
        'version': version,
        'description': description,
        'api_prefix': api_prefix,
        'menu_path': menu_path,
        'app_label': app_label,
        'dependencies': _as_lines(dependencies),
        'source': source,
        'validation_error': error_text,
        'desired_active': desired_active,
        'is_active': effective_active,
        'module_path': module_path,
        'installed_version': installed_version,
        'code_loaded_at': code_loaded_at,
        'requires_restart': requires_restart,
        'install_status': install_status,
    }
    if db_error:
        return data

    persisted_fields = [field for field in _persisted_fields() if field != 'key']
    try:
        obj = None
        for attempt in range(2):
            try:
                with transaction.atomic():
                    obj, _ = _db().update_or_create(
                        key=key,
                        defaults={field: data[field] for field in persisted_fields},
                    )
                break
            except IntegrityError:
                if attempt == 1:
                    raise
        data['id'] = obj.id
    except Exception:
        logger.exception('Failed to persist plugin metadata for %s', key)
        return data

    _PLUGINS[key] = data
    if effective_active and not previous_active:
        _call_hook(key, 'on_enable')
    elif previous_active and not effective_active:
        _call_hook(key, 'on_disable')
    return data


def unregister_plugin(key, call_disable=True):
    """删除插件注册行并清理菜单/URL；call_disable=False 用于完整卸载避免重复钩子。"""
    if key in RESERVED_PLUGIN_KEYS:
        logger.warning('Refused to unregister reserved plugin key %s', key)
        return False
    data = _PLUGINS.get(key)
    was_active = bool(data and data.get('is_active')) or _was_active(key)
    try:
        deleted, _ = _db().filter(key=key).delete()
    except Exception:
        logger.exception('Failed to delete plugin record for %s', key)
        return False
    if not deleted:
        return False

    try:
        from .menu_registry import unregister_plugin_menus
        unregister_plugin_menus(key)
    except Exception:
        logger.exception('Failed to clean plugin menus for %s', key)

    unregister_plugin_urls(key)
    set_plugin_module_path(key, '')
    _PLUGINS.pop(key, None)
    if was_active and call_disable:
        _call_hook(key, 'on_disable')
    return True


def set_plugin_active(key, active):
    """先持久化用户意图，仅在状态切换成功后调用生命周期钩子。"""
    active = bool(active)
    supports_desired = _supports_desired_active()
    try:
        with transaction.atomic():
            record = _db().select_for_update().filter(key=key).first()
            if record is None:
                return False
            desired = bool(getattr(record, 'desired_active', True)) if supports_desired else True
            if active and record.validation_error:
                if supports_desired:
                    _db().filter(key=key).update(desired_active=True)
                if key in _PLUGINS:
                    _PLUGINS[key]['desired_active'] = True
                return False
            previous = bool(record.is_active)
            if previous == active and desired == active:
                return False
            values = {'is_active': active}
            if supports_desired:
                values['desired_active'] = active
            updated = _db().filter(key=key).update(**values)
            if not updated:
                return False
    except Exception:
        logger.exception('Failed to update active state for plugin %s', key)
        return False

    if key in _PLUGINS:
        _PLUGINS[key]['is_active'] = active
        _PLUGINS[key]['desired_active'] = active
    if active:
        # 停用状态下重启的插件不会注册菜单；重新启用时补注册，避免菜单永久缺失。
        instance = _plugin_instance(key)
        if instance is not None:
            try:
                register_plugin_menus(key, instance)
            except Exception:
                logger.exception('Failed to register menus when enabling plugin %s', key)
    _call_hook(key, 'on_enable' if active else 'on_disable')
    return True


def register_plugin_menus(key, plugin_instance):
    """注册 PluginConfig 声明的菜单和按钮。"""
    if key in RESERVED_PLUGIN_KEYS:
        logger.warning('Refused to register menus for reserved plugin key %s', key)
        return
    menus = list(getattr(plugin_instance, 'plugin_menus', ()) or ())
    buttons = list(getattr(plugin_instance, 'plugin_buttons', ()) or ())
    if not menus and not buttons:
        return
    from .permission_registry import permission_catalog

    builtin_codes = set(permission_catalog())
    conflicts = sorted({
        str(item[2]) for item in buttons
        if len(item) >= 3 and item[2] and str(item[2]) in builtin_codes
    })
    if conflicts:
        raise ValueError('插件权限码与内置权限冲突：%s' % ', '.join(conflicts))
    from .menu_registry import register_menus
    register_menus(
        menus_data=menus, buttons_data=buttons,
        skip_existing=True, plugin_key=key,
    )


def discover_entry_point_plugins():
    """发现已安装第三方包发布的插件。"""
    from importlib.metadata import entry_points

    try:
        eps = entry_points()
        candidates = (
            eps.select(group=ENTRY_POINT_GROUP)
            if hasattr(eps, 'select') else eps.get(ENTRY_POINT_GROUP, [])
        )
    except Exception:
        return []

    discovered = []
    for entry in candidates:
        try:
            cls = entry.load()
            if not isinstance(cls, type) or not hasattr(cls, 'get_plugin_metadata'):
                raise TypeError('entry point must point to a PluginConfig subclass')
            key = entry.name or cls.plugin_key or cls.label
            register_plugin_class(key, cls)
            instance = _plugin_instance(key)
            if instance is None:
                raise TypeError('cannot instantiate plugin config')
            metadata = instance.get_plugin_metadata()
            metadata['key'] = key
            metadata.pop('min_layuix_version', None)
            metadata['validation_errors'] = instance.validate_plugin()
            registered = register_plugin(source='entry_point', **metadata)
            if registered.get('is_active'):
                register_plugin_menus(key, instance)
            discovered.append(registered)
        except Exception:
            logger.exception('Failed to load plugin entry point %s', entry.name)
    return discovered


def list_plugins():
    """将持久化记录与进程内注册表合并。"""
    merged = {}
    persisted_keys = set()
    try:
        for row in _db().order_by('key').values(*_persisted_fields()):
            persisted_keys.add(row['key'])
            if row['is_active']:
                merged[row['key']] = dict(row)
    except Exception:
        logger.exception('Failed to list persisted plugins')
        raise

    for key, value in _PLUGINS.items():
        if key not in persisted_keys and value.get('is_active', True):
            merged[key] = dict(value)

    return [merged[key] for key in sorted(merged)]


def list_all_plugins():
    """返回全部插件（含停用/失败/待重启），用于依赖与安装状态展示。"""
    result = {}
    try:
        for row in _db().order_by('key').values(*_persisted_fields()):
            result[row['key']] = dict(row)
    except Exception:
        logger.exception('Failed to list all persisted plugins')
        raise

    for key, value in _PLUGINS.items():
        if key not in result:
            item = dict(value)
            item.setdefault('module_path', _PLUGIN_MODULE_PATHS.get(key, ''))
            item.setdefault('installed_version', item.get('version', ''))
            item.setdefault('code_loaded_at', None)
            item.setdefault('requires_restart', False)
            item.setdefault('install_status', INSTALL_STATUS_REGISTERED)
            result[key] = item
    return [result[key] for key in sorted(result)]


# ---------------------------------------------------------------------------
# 可变 URL 路由注册表
# ---------------------------------------------------------------------------

def register_plugin_urls(key, urlpatterns):
    """注册插件 URL，并刷新 Django URL 缓存。"""
    patterns = list(urlpatterns or [])
    with _URL_LOCK:
        _PLUGIN_URLPATTERNS[key] = patterns
    clear_url_caches()
    return patterns


def unregister_plugin_urls(key):
    """注销插件 URL，并刷新 Django URL 缓存；返回是否曾经存在。"""
    with _URL_LOCK:
        removed = _PLUGIN_URLPATTERNS.pop(key, None)
    if removed is not None:
        clear_url_caches()
    return bool(removed)


def get_plugin_urlpatterns():
    """返回所有已注册插件 URL 的扁平列表（按 key 排序保证稳定）。"""
    with _URL_LOCK:
        patterns = []
        for key in sorted(_PLUGIN_URLPATTERNS):
            patterns.extend(_PLUGIN_URLPATTERNS[key])
        return patterns


# ---------------------------------------------------------------------------
# 插件依赖图：环检测 / 拓扑校验
# ---------------------------------------------------------------------------

def _dependency_key(value):
    """从依赖声明中解析插件 key。

    支持 ``plugin:<key>`` / ``@plugin:<key>`` 显式前缀；未带前缀时若依赖名
    与已注册插件 key 一致，也按插件依赖处理（其余视为包依赖）。
    """
    text = str(value or '').strip()
    for prefix in ('@plugin:', 'plugin:'):
        if text.lower().startswith(prefix):
            remainder = text[len(prefix):].strip()
            return re.split(r'[<>=!~\[\s,;]', remainder, 1)[0].strip() if remainder else ''
    return re.split(r'[<>=!~\[\s,;]', text, 1)[0].strip()


def _records_for_graph():
    """读取全部注册行的依赖声明，用于构建依赖图。"""
    records = []
    try:
        for row in _db().values('key', 'dependencies'):
            records.append({'key': row['key'], 'dependencies': row['dependencies']})
    except Exception:
        records = [
            {'key': item['key'], 'dependencies': item.get('dependencies', '')}
            for item in list_all_plugins()
        ]
    return records


def build_dependency_graph(records=None):
    """返回 {key: {依赖 key}}，只包含指向已注册插件的边。"""
    if records is None:
        records = _records_for_graph()
    keys = {str(item.get('key') or '') for item in records}
    graph = {}
    for item in records:
        key = str(item.get('key') or '')
        deps = set()
        for line in _as_lines(item.get('dependencies') or ()).splitlines():
            dep_key = _dependency_key(line)
            if dep_key and dep_key in keys and dep_key != key:
                deps.add(dep_key)
        graph[key] = deps
    return graph


def detect_dependency_cycles(records=None):
    """检测插件依赖环，返回环路径列表；无环返回空列表。"""
    graph = build_dependency_graph(records)
    cycles = []
    visited = set()
    stack = []
    on_stack = set()

    def visit(node):
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for dep in sorted(graph.get(node, ())):
            if dep not in visited:
                visit(dep)
            elif dep in on_stack:
                index = stack.index(dep)
                cycles.append(stack[index:] + [dep])
        stack.pop()
        on_stack.discard(node)

    for key in sorted(graph):
        if key not in visited:
            visit(key)
    return cycles


def find_dependents(key, records=None):
    """返回直接依赖指定插件的插件 key 列表。"""
    graph = build_dependency_graph(records)
    return sorted(item for item, deps in graph.items() if key in deps)


def _dependency_cycle_errors(key, dependencies):
    """检查新增/更新插件的依赖是否引入环，返回错误文本列表。"""
    records = _records_for_graph()
    records.append({'key': key, 'dependencies': _as_lines(dependencies)})
    cycles = detect_dependency_cycles(records)
    return ['插件依赖存在环：%s' % ' -> '.join(cycle) for cycle in cycles]


# ---------------------------------------------------------------------------
# 完整热插拔：pip 安装 / 代码安装 / 卸载
# ---------------------------------------------------------------------------

def _pip_install(package, timeout=120):
    """用当前解释器执行 pip 安装（标准库 subprocess，无 shell 拼接）。"""
    command = [sys.executable, '-m', 'pip', 'install', package]
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError('pip 安装超时（%s 秒）' % timeout)
    except Exception as exc:
        raise RuntimeError('pip 安装执行失败：%s' % exc)
    if result.returncode != 0:
        raise RuntimeError('pip 安装失败：%s' % ((result.stdout or '')[-500:]))
    return result.stdout or ''


def _needs_restart_error(exc):
    """判断异常是否属于 Django 模型/INSTALLED_APPS 约束，需要分阶段安装。"""
    message = str(exc)
    markers = (
        'INSTALLED_APPS', 'app_label', "doesn't declare an explicit app_label",
        "isn't in an application", "Apps aren't loaded yet",
    )
    return any(marker in message for marker in markers)


def _register_pending_plugin(key, module_path, error_text):
    """分阶段安装：先写注册表并提示迁移/重启，不加载代码。"""
    try:
        data = register_plugin(
            key=key, name=key, version='1.0.0', source='installed',
            is_active=False, module_path=module_path, installed_version='',
            requires_restart=True, install_status=INSTALL_STATUS_PENDING_RESTART,
            validation_errors=[error_text],
        )
    except Exception:
        logger.exception('Failed to record pending plugin %s', key)
        data = {
            'key': key, 'name': key, 'version': '1.0.0', 'dependencies': '',
            'source': 'installed', 'is_active': False, 'module_path': module_path,
            'installed_version': '', 'code_loaded_at': None,
            'requires_restart': True, 'install_status': INSTALL_STATUS_PENDING_RESTART,
            'validation_error': error_text,
        }
    data.update({
        'code_loaded': False,
        'urls_registered': False,
        'menus_registered': 0,
        'requires_restart': True,
        'install_status': INSTALL_STATUS_PENDING_RESTART,
        'message': '插件已登记，待执行迁移并重启服务后加载；当前尚未生效。',
    })
    return data


def recover_pending_plugin(key):
    """重启/迁移后恢复一个待重启插件：重新加载代码、注册菜单/URL 并转正状态。"""
    from .plugin_loader import get_plugin_meta, load_plugin_code

    try:
        record = _db().filter(key=key).first()
    except Exception:
        logger.exception('Failed to read pending plugin %s', key)
        return {'key': key, 'recovered': False, 'reason': '读取注册行失败'}
    if (record is None or getattr(record, 'install_status', '') != INSTALL_STATUS_PENDING_RESTART
            or not getattr(record, 'module_path', '')):
        return {'key': key, 'recovered': False, 'reason': '无可恢复的待重启记录'}

    try:
        load_plugin_code(key, record.module_path)
    except Exception as exc:
        logger.exception('Failed to recover pending plugin %s', key)
        _db().filter(key=key).update(
            validation_error=str(exc), install_status=INSTALL_STATUS_FAILED,
        )
        return {'key': key, 'recovered': False, 'reason': str(exc)}

    instance = _plugin_instance(key)
    if instance is None:
        return {'key': key, 'recovered': False, 'reason': '无法实例化插件配置类'}
    metadata = instance.get_plugin_metadata()
    metadata.pop('min_layuix_version', None)
    errors = validate_plugin_metadata(metadata)
    errors.extend(_dependency_cycle_errors(key, metadata.get('dependencies') or ()))
    if errors:
        _db().filter(key=key).update(
            validation_error='\n'.join(errors), install_status=INSTALL_STATUS_FAILED,
        )
        return {'key': key, 'recovered': False, 'reason': '\n'.join(errors)}

    plugin_urls = list(getattr(instance, 'plugin_urls', ()) or ())
    if plugin_urls:
        register_plugin_urls(key, plugin_urls)
    register_plugin_menus(key, instance)
    meta = get_plugin_meta(key)
    _db().filter(key=key).update(
        validation_error='', requires_restart=False, install_status=INSTALL_STATUS_INSTALLED,
        is_active=True, desired_active=True,
        installed_version=meta.get('plugin_version') or metadata.get('version', '1.0.0'),
        code_loaded_at=meta.get('code_loaded_at'),
    )
    if key in _PLUGINS:
        _PLUGINS[key].update({
            'validation_error': '', 'requires_restart': False,
            'install_status': INSTALL_STATUS_INSTALLED, 'is_active': True,
            'desired_active': True,
        })
    return {'key': key, 'recovered': True, 'menus_registered': _count_plugin_menus(key)}


def recover_pending_plugins():
    """恢复全部待重启插件；供 post_migrate 调用。"""
    try:
        keys = list(_db().filter(
            install_status=INSTALL_STATUS_PENDING_RESTART, module_path__gt=''
        ).values_list('key', flat=True))
    except Exception:
        logger.exception('Failed to list pending plugins for recovery')
        return []
    return [recover_pending_plugin(key) for key in keys]


def _snapshot_menus():
    """记录安装前全部菜单归属，供失败回滚时区分新建与被认领。"""
    from .models import Menu
    try:
        return dict(Menu.all_objects.values_list('id', 'plugin_key'))
    except Exception:
        logger.exception('Failed to snapshot menus for plugin rollback')
        return {}


def _restore_menus(snapshot):
    """只删除本次新建菜单，并把被认领的既有菜单恢复原归属。"""
    if snapshot is None:
        return
    from .models import Menu
    try:
        current_ids = set(Menu.all_objects.values_list('id', flat=True))
        created_ids = current_ids - set(snapshot)
        if created_ids:
            Menu.all_objects.filter(id__in=created_ids).delete()
        for menu_id, owner in snapshot.items():
            Menu.all_objects.filter(id=menu_id).exclude(plugin_key=owner).update(plugin_key=owner)
    except Exception:
        logger.exception('Failed to restore menus after plugin rollback')


def install_plugin(key, module_path, package=None):
    """完整安装插件，返回 (data, error)；失败时回滚，不留半加载状态。"""
    if not key or not module_path:
        return None, 'key 与 module_path 不能为空'
    if key in RESERVED_PLUGIN_KEYS:
        return None, '插件键 %s 为系统保留键' % key

    from .plugin_loader import get_plugin_meta, load_plugin_code, unload_plugin_code

    # 依赖环检测：先确认现有注册表自身无环。
    existing_cycles = detect_dependency_cycles(_records_for_graph())
    if existing_cycles:
        return None, '依赖图中已存在环：%s' % ' -> '.join(existing_cycles[0])

    if package:
        try:
            _pip_install(package)
        except Exception as exc:
            return None, str(exc)

    try:
        load_plugin_code(key, module_path)
    except Exception as exc:
        if _needs_restart_error(exc):
            return _register_pending_plugin(key, module_path, str(exc)), None
        return None, '插件代码加载失败：%s' % exc

    urls_registered = False
    record_written = False
    menu_snapshot = _snapshot_menus()
    try:
        instance = _plugin_instance(key)
        if instance is None:
            raise RuntimeError('无法实例化插件配置类')
        metadata = instance.get_plugin_metadata()
        metadata.pop('min_layuix_version', None)
        metadata['key'] = key
        validation_errors = list(instance.validate_plugin() or ())
        cycle_errors = _dependency_cycle_errors(key, metadata.get('dependencies') or ())
        if cycle_errors:
            raise ValueError(cycle_errors[0])
        metadata['validation_errors'] = validation_errors

        plugin_urls = list(getattr(instance, 'plugin_urls', ()) or ())
        if plugin_urls:
            register_plugin_urls(key, plugin_urls)
            urls_registered = True

        register_plugin_menus(key, instance)
        menus_registered = _count_plugin_menus(key)

        meta = get_plugin_meta(key)
        data = register_plugin(
            key=key, source='installed', module_path=module_path,
            installed_version=meta.get('plugin_version') or metadata.get('version', '1.0.0'),
            code_loaded_at=meta.get('code_loaded_at'),
            requires_restart=False, install_status=INSTALL_STATUS_INSTALLED,
            **{name: value for name, value in metadata.items() if name != 'key'},
        )
        record_written = True
        data.update({
            'code_loaded': True,
            'urls_registered': urls_registered,
            'menus_registered': menus_registered,
            'requires_restart': False,
            'install_status': INSTALL_STATUS_INSTALLED,
            'module_path': module_path,
            'installed_version': data.get('installed_version') or data.get('version'),
            'code_loaded_at': data.get('code_loaded_at'),
        })
        return data, None
    except Exception as exc:
        logger.exception('安装插件后处理失败：%s', key)
        if record_written:
            try:
                _db().filter(key=key).delete()
            except Exception:
                pass
        if urls_registered:
            unregister_plugin_urls(key)
        _restore_menus(menu_snapshot)
        unload_plugin_code(key)
        _PLUGINS.pop(key, None)
        return None, '插件注册失败：%s' % exc


def _count_plugin_menus(key):
    """统计插件拥有的菜单数量。"""
    try:
        from .models import Menu
        return Menu.objects.filter(plugin_key=key).count()
    except Exception:
        return 0


def full_unload_plugin(key):
    """完整卸载：代码、URL、菜单与注册行；返回 (result, error)。"""
    if key in RESERVED_PLUGIN_KEYS:
        return None, '系统保留插件不可卸载'

    dependents = find_dependents(key)
    if dependents:
        return {
            'plugin_key': key, 'unloaded': False, 'menus_removed': 0,
            'code_unloaded': False, 'requires_restart': True,
            'dependents': dependents,
        }, '存在依赖该插件的插件：%s，请先卸载依赖方' % ', '.join(dependents)

    from .plugin_loader import is_code_loaded, unload_plugin_code

    code_unloaded = False
    if is_code_loaded(key):
        code_unloaded = bool(unload_plugin_code(key))
    else:
        # 旧插件（无 module_path）沿用原有停用钩子。
        _call_hook(key, 'on_disable')

    menus_removed = _count_plugin_menus(key)
    unregister_plugin_urls(key)
    if not unregister_plugin(key, call_disable=False):
        return None, '插件注册行删除失败'

    # 配置属于插件生命周期，卸载时一并删除，避免残留敏感值与跨安装周期串扰。
    try:
        from .models import PluginConfig
        PluginConfig.objects.filter(plugin_key=key).delete()
    except Exception:
        logger.exception('Failed to clean config for unloaded plugin %s', key)

    return {
        'plugin_key': key,
        'unloaded': True,
        'menus_removed': menus_removed,
        'code_unloaded': code_unloaded,
        'requires_restart': False,
        'dependents': [],
    }, None
