# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : i18n_registry.py
# -----------------------------
"""第三方插件 i18n 文案注册表。

本模块只依赖标准库，可在未配置 Django 的环境下直接导入。
注册表结构固定为 ``{plugin_key: {lang: messages}}``，对外返回深拷贝，
避免调用方修改返回值时污染注册表。
"""
import copy
import threading

# 插件文案注册表：插件键 -> 语言码 -> 文案字典
_PLUGIN_MESSAGES = {}
_REGISTRY_LOCK = threading.RLock()


def _normalize_key(value, label):
    """把插件键与语言码统一为去掉首尾空白的字符串。"""
    if value is None:
        return ''
    if not isinstance(value, str):
        value = str(value)
    key = value.strip()
    if not key:
        raise ValueError('%s 不能为空' % label)
    return key


def _copy_messages(messages):
    """校验并复制文案字典，保持返回值结构稳定。"""
    if messages is None:
        return {}
    if not hasattr(messages, 'items'):
        raise TypeError('messages 必须是字典或实现了 items() 的映射对象')
    return copy.deepcopy(dict(messages))


def register_plugin_messages(plugin_key, lang, messages):
    """注册指定插件、指定语言的文案；同 key 后注册覆盖前注册。

    Args:
        plugin_key: 插件标识，例如 ``my_crm``。
        lang: 语言码，例如 ``zh-hans``、``en``。
        messages: 文案字典，例如 ``{'title': '客户管理'}``。

    Returns:
        dict: 合并后该插件、该语言的文案副本。
    """
    key = _normalize_key(plugin_key, 'plugin_key')
    language = _normalize_key(lang, 'lang')
    payload = _copy_messages(messages)

    with _REGISTRY_LOCK:
        languages = _PLUGIN_MESSAGES.setdefault(key, {})
        current = languages.setdefault(language, {})
        current.update(payload)
        return copy.deepcopy(current)


def get_plugin_messages(lang=None):
    """获取已注册的插件文案副本。

    Args:
        lang: 语言码。传入时返回 ``{plugin_key: messages}``；
            不传时返回完整的 ``{plugin_key: {lang: messages}}``。

    Returns:
        dict: 始终返回字典，且为深拷贝，可安全修改。
    """
    with _REGISTRY_LOCK:
        if lang is None:
            return copy.deepcopy(_PLUGIN_MESSAGES)

        language = _normalize_key(lang, 'lang')
        return {
            key: copy.deepcopy(languages[language])
            for key, languages in _PLUGIN_MESSAGES.items()
            if language in languages
        }


def clear_plugin_messages(plugin_key=None):
    """清理插件文案。

    Args:
        plugin_key: 插件标识。传入时只清理该插件；不传时清空全部注册表。

    Returns:
        int: 被移除的插件命名空间数量。
    """
    with _REGISTRY_LOCK:
        if plugin_key is None:
            count = len(_PLUGIN_MESSAGES)
            _PLUGIN_MESSAGES.clear()
            return count

        key = _normalize_key(plugin_key, 'plugin_key')
        if key not in _PLUGIN_MESSAGES:
            return 0
        del _PLUGIN_MESSAGES[key]
        return 1
