# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01 22:00
# @FileName  : plugin_loader.py
# -----------------------------
"""插件 Python 模块级热加载器。

负责插件代码的导入、重载、卸载以及类缓存管理。所有内存注册表操作均由
``threading.RLock`` 保护；任何一步失败都会回滚，不留半加载状态。
"""
import importlib
import logging
import sys
import threading

from django.utils import timezone

from django_layuix.plugins import PluginConfig

from . import plugins as plugin_registry

logger = logging.getLogger(__name__)

# 保护本模块内存注册表的可重入锁。
_LOCK = threading.RLock()
# key -> 已加载的插件模块对象。
_LOADED_MODULES = {}
# key -> 声明的模块导入路径。
_MODULE_PATHS = {}
# key -> 进程内元数据（加载时间、类名、版本等）。
_PLUGIN_META = {}

# 当 module_path 指向包时，依次尝试这些子模块寻找 PluginConfig 子类。
_CONFIG_SUBMODULES = ('apps', 'plugin', 'config', 'handlers')


def _is_related(name, module_path):
    """判断 sys.modules 中的模块名是否属于目标插件包。"""
    root = module_path.split('.')[0]
    return name == root or name.startswith(root + '.')


def _snapshot_modules(module_path):
    """返回目标包及其子模块在 sys.modules 中的当前映射。"""
    return {
        name: module for name, module in list(sys.modules.items())
        if _is_related(name, module_path)
    }


def _purge_modules(module_path):
    """从 sys.modules 移除目标包及其子模块，返回被移除的映射以便回滚。"""
    removed = {}
    for name in list(sys.modules):
        if _is_related(name, module_path):
            removed[name] = sys.modules.pop(name)
    return removed


def _restore_modules(snapshot):
    """恢复一份 sys.modules 快照。"""
    sys.modules.update(snapshot)


def _find_plugin_class(module, module_path):
    """在模块中查找 PluginConfig 子类，优先取模块自身定义的类。"""
    candidates = []
    for name in dir(module):
        obj = getattr(module, name, None)
        if (isinstance(obj, type) and issubclass(obj, PluginConfig)
                and obj is not PluginConfig):
            candidates.append(obj)
    if not candidates:
        return None

    own = [item for item in candidates
           if getattr(item, '__module__', '') == module_path]
    if own:
        return own[0]

    root = module_path.split('.')[0]
    prefixed = [item for item in candidates
                if getattr(item, '__module__', '').split('.')[0] == root]
    if prefixed:
        return prefixed[0]

    # 允许模块从其它位置 re-export 插件类。
    return candidates[0]


def _import_plugin_class(module_path):
    """导入模块并返回 (module, plugin_class, class_source_path)。"""
    importlib.invalidate_caches()
    module = importlib.import_module(module_path)
    cls = _find_plugin_class(module, module_path)
    class_source = module_path
    if cls is None and hasattr(module, '__path__'):
        for sub in _CONFIG_SUBMODULES:
            sub_path = '%s.%s' % (module_path, sub)
            try:
                sub_module = importlib.import_module(sub_path)
            except (ImportError, ModuleNotFoundError):
                continue
            cls = _find_plugin_class(sub_module, sub_path)
            if cls is not None:
                class_source = sub_path
                break
    if cls is None:
        raise ValueError('模块 %s 中未发现 PluginConfig 子类' % module_path)
    return module, cls, class_source


def _build_metadata(cls, module_path, class_source):
    """构造进程内元数据。"""
    return {
        'module_path': module_path,
        'class_source': class_source,
        'class_name': cls.__name__,
        'plugin_version': getattr(cls, 'plugin_version', '1.0.0') or '1.0.0',
        'code_loaded_at': timezone.now(),
    }


def load_plugin_code(key, module_path):
    """加载插件代码，返回插件类；失败时回滚，不留半加载状态。"""
    if not key or not module_path:
        raise ValueError('key 与 module_path 不能为空')

    with _LOCK:
        # 同一 key 换 module_path 时先清理旧模块，避免旧类残留在 sys.modules。
        old_path = _MODULE_PATHS.get(key)
        if old_path and old_path != module_path:
            _purge_modules(old_path)
            _LOADED_MODULES.pop(key, None)
            _PLUGIN_META.pop(key, None)
        before_modules = set(sys.modules)
        try:
            module, cls, class_source = _import_plugin_class(module_path)
            metadata = _build_metadata(cls, module_path, class_source)
        except Exception:
            logger.exception('加载插件代码失败：%s (%s)', key, module_path)
            # 仅清理本次导入新增的模块，避免影响已存在的同名依赖。
            for name in list(sys.modules):
                if name not in before_modules and _is_related(name, module_path):
                    sys.modules.pop(name, None)
            raise

        # 全部成功后一次性提交内存状态。
        _LOADED_MODULES[key] = module
        _MODULE_PATHS[key] = module_path
        _PLUGIN_META[key] = metadata
        plugin_registry.register_plugin_class(key, cls)
        plugin_registry.set_plugin_module_path(key, module_path)
        return cls


def reload_plugin_code(key):
    """代码级重载：清除旧模块并重新导入，失败时回滚旧类对象与模块。"""
    with _LOCK:
        module_path = _MODULE_PATHS.get(key)
        if not module_path:
            raise ValueError('插件 %s 未由本加载器加载，无法执行代码级重载' % key)

        old_cls = plugin_registry.get_plugin_class(key)
        old_module = _LOADED_MODULES.get(key)
        old_meta = dict(_PLUGIN_META.get(key) or {})
        old_modules = _purge_modules(module_path)
        try:
            module, cls, class_source = _import_plugin_class(module_path)
            metadata = _build_metadata(cls, module_path, class_source)
        except Exception:
            logger.exception('重载插件代码失败：%s (%s)', key, module_path)
            _restore_modules(old_modules)
            # 恢复旧类对象，保证进程内插件注册表仍可用。
            if old_cls is not None:
                plugin_registry.register_plugin_class(key, old_cls)
            else:
                plugin_registry.unregister_plugin_class(key)
            if old_module is not None:
                _LOADED_MODULES[key] = old_module
            _PLUGIN_META[key] = old_meta
            raise

        _LOADED_MODULES[key] = module
        _PLUGIN_META[key] = metadata
        plugin_registry.register_plugin_class(key, cls)
        return cls


def unload_plugin_code(key):
    """卸载插件代码：先调用 on_disable，再清理 sys.modules 与类缓存。"""
    with _LOCK:
        module_path = _MODULE_PATHS.get(key)
        if not module_path:
            return False
        # 类对象仍在缓存中时调用禁用钩子，保证钩子能找到自身实现。
        plugin_registry.call_plugin_hook(key, 'on_disable')
        _purge_modules(module_path)
        _LOADED_MODULES.pop(key, None)
        _MODULE_PATHS.pop(key, None)
        _PLUGIN_META.pop(key, None)
        plugin_registry.unregister_plugin_class(key)
        plugin_registry.set_plugin_module_path(key, '')
        return True


def get_plugin_meta(key):
    """返回插件进程内元数据的副本。"""
    with _LOCK:
        return dict(_PLUGIN_META.get(key) or {})


def get_module_path(key):
    """返回插件已加载的模块路径。"""
    with _LOCK:
        return _MODULE_PATHS.get(key, '')


def is_code_loaded(key):
    """判断插件代码是否由本加载器加载。"""
    with _LOCK:
        return key in _MODULE_PATHS
