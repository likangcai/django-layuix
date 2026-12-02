# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : menu_declarative.py
# -----------------------------
"""从 JSON 文件声明菜单，并接入现有菜单注册流程。

归一化后的数据结构为 ``{'menus': [...], 'buttons': [...]}``；写入数据库时
需映射到 ``register_menus(menus_data=..., buttons_data=...)``，或直接调用
``register_declarative_menus`` 自动完成映射。
模块本身不导入 Django，声明式加载可在未配置 Django 的环境中执行。
"""
import json
import os
from collections import Counter
from collections.abc import Mapping

MENU_SECTION_KEYS = ('menus', 'menus_data', 'menu')
BUTTON_SECTION_KEYS = ('buttons', 'buttons_data', 'button')
MESSAGE_SECTION_KEYS = ('messages', 'i18n', 'translations')


def _first_value(mapping, keys, default=None):
    """按顺序从映射中取第一个存在的键。"""
    for key in keys:
        if key in mapping:
            return mapping[key]
    return default


def _read_document(path):
    """读取 JSON 声明文件；其他格式不受支持，避免额外依赖。"""
    file_path = os.fspath(path)
    suffix = os.path.splitext(file_path)[1].lower()
    if suffix != '.json':
        raise ValueError('不支持的菜单文件格式：%s，仅支持 .json' % suffix)
    with open(file_path, 'r', encoding='utf-8') as handle:
        return json.load(handle)


def _as_text(value, label, allow_empty=True):
    """把字段统一为字符串，并按需检查是否为空。"""
    if value is None:
        text = ''
    elif isinstance(value, str):
        text = value.strip()
    else:
        text = str(value).strip()
    if not allow_empty and not text:
        raise ValueError('%s 不能为空' % label)
    return text


def _as_int(value, label, default=0):
    """把排序、菜单类型等字段统一为整数。"""
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        raise ValueError('%s 必须是整数' % label)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass
    raise ValueError('%s 必须是整数' % label)


def _children_of(item):
    """读取嵌套子菜单，兼容 children / submenus 两种写法。"""
    children = _first_value(item, ('children', 'submenus'), ())
    if children is None:
        return ()
    if not isinstance(children, (list, tuple)):
        raise ValueError('menus.children 必须是列表')
    return children


def _normalize_menu_item(item, parent_name, label):
    """把单条菜单声明转换为 register_menus 所需的六元组。"""
    if isinstance(item, Mapping):
        name = _first_value(item, ('name', 'title', 'label'))
        name = _as_text(name, '%s.name' % label, allow_empty=False)
        children = _children_of(item)
        raw_type = _first_value(item, ('menu_type', 'type'))
        menu_type = (
            1 if children else 2
        ) if raw_type is None else _as_int(raw_type, '%s.menu_type' % label)
        icon = _as_text(_first_value(item, ('icon', 'layui_icon')), '%s.icon' % label)
        path = _as_text(_first_value(item, ('path', 'url', 'route')), '%s.path' % label)
        sort = _as_int(
            _first_value(item, ('sort', 'order', 'sort_order')), '%s.sort' % label,
        )
        explicit_parent = _first_value(item, ('parent', 'parent_name', 'parent_menu'))
        parent = parent_name if explicit_parent is None else (
            _as_text(explicit_parent, '%s.parent' % label) or None
        )
    elif isinstance(item, (list, tuple)):
        fields = list(item)
        if len(fields) == 5:
            fields.append(parent_name)
        elif len(fields) == 6:
            if fields[5] is None:
                fields[5] = parent_name
        else:
            raise ValueError(
                '%s 应为 6 元素元组 (name, icon, path, menu_type, sort, parent)' % label
            )
        name, icon, path, menu_type, sort, parent = fields
        name = _as_text(name, '%s[0]' % label, allow_empty=False)
        icon = _as_text(icon, '%s[1]' % label)
        path = _as_text(path, '%s[2]' % label)
        menu_type = _as_int(menu_type, '%s[3]' % label)
        sort = _as_int(sort, '%s[4]' % label)
        parent = _as_text(parent, '%s[5]' % label) or None
        children = ()
    else:
        raise TypeError('%s 必须是字典或元组' % label)

    if menu_type not in (1, 2, 3):
        raise ValueError('%s.menu_type 只能是 1(目录)、2(菜单)、3(按钮)' % label)
    return (name, icon, path, menu_type, sort, parent), children


def _flatten_menus(raw_menus):
    """展平菜单树；嵌套 children 的父菜单名自动继承上级名称。"""
    if raw_menus is None:
        return []
    if isinstance(raw_menus, Mapping):
        raw_menus = [raw_menus]
    if not isinstance(raw_menus, (list, tuple)):
        raise ValueError('menus 必须是列表')

    flattened = []

    def walk(items, parent_name, prefix):
        for index, item in enumerate(items):
            label = '%s[%d]' % (prefix, index)
            menu, children = _normalize_menu_item(item, parent_name, label)
            flattened.append(menu)
            if children:
                walk(children, menu[0], '%s.children' % label)

    walk(raw_menus, None, 'menus')
    return flattened


def _validate_menus(menus):
    """检查菜单名称重复与声明内的父子循环引用。"""
    names = [menu[0] for menu in menus]
    duplicates = [name for name, count in Counter(names).items() if count > 1]
    if duplicates:
        raise ValueError('菜单名称重复：%s' % '、'.join(duplicates))

    parent_map = {menu[0]: menu[5] for menu in menus}
    for name in names:
        seen = {name}
        current = parent_map.get(name)
        while current in parent_map:
            if current in seen:
                raise ValueError('菜单父子关系存在循环：%s' % current)
            seen.add(current)
            current = parent_map.get(current)


def _normalize_button_item(item, label):
    """把单条按钮声明转换为 register_menus 所需的四元组。"""
    if isinstance(item, Mapping):
        name = _first_value(item, ('name', 'title', 'label'))
        parent = _first_value(item, ('parent', 'parent_menu', 'parent_name', 'menu'))
        permission = _first_value(item, ('permission', 'code', 'perm'))
        sort = _first_value(item, ('sort', 'order', 'sort_order'))
    elif isinstance(item, (list, tuple)):
        fields = list(item)
        if len(fields) == 3:
            fields.append(0)
        if len(fields) != 4:
            raise ValueError(
                '%s 应为 4 元素元组 (name, parent, permission, sort)' % label
            )
        name, parent, permission, sort = fields
    else:
        raise TypeError('%s 必须是字典或元组' % label)

    name = _as_text(name, '%s.name' % label, allow_empty=False)
    parent = _as_text(parent, '%s.parent' % label, allow_empty=False)
    permission = _as_text(permission, '%s.permission' % label, allow_empty=False)
    sort = _as_int(sort, '%s.sort' % label)
    return name, parent, permission, sort


def _flatten_buttons(raw_buttons):
    """展平按钮声明。"""
    if raw_buttons is None:
        return []
    if isinstance(raw_buttons, Mapping):
        raw_buttons = [raw_buttons]
    if not isinstance(raw_buttons, (list, tuple)):
        raise ValueError('buttons 必须是列表')
    return [
        _normalize_button_item(item, 'buttons[%d]' % index)
        for index, item in enumerate(raw_buttons)
    ]


def _extract_messages(data):
    """提取并校验插件文案段，结构为 {lang: {key: value}}。"""
    if not isinstance(data, Mapping):
        return {}
    raw = _first_value(data, MESSAGE_SECTION_KEYS, {})
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ValueError('messages / i18n 必须是字典')

    messages = {}
    for lang, values in raw.items():
        language = _as_text(lang, 'messages.<lang>', allow_empty=False)
        if not isinstance(values, Mapping):
            raise ValueError('messages.%s 必须是字典' % language)
        messages[language] = dict(values)
    return messages


def _extract_sections(data):
    """从声明文档中取出菜单段与按钮段。"""
    if isinstance(data, (list, tuple)):
        return data, []
    if not isinstance(data, Mapping):
        raise ValueError('菜单声明文件的根节点必须是字典或列表')
    menus = _first_value(data, MENU_SECTION_KEYS, [])
    buttons = _first_value(data, BUTTON_SECTION_KEYS, [])
    return menus, buttons


def _parse_declarative_data(data):
    """校验并归一化已解析的 JSON 文档，供文件与文本入口共用。"""
    raw_menus, raw_buttons = _extract_sections(data)
    # 即使加载入口不返回文案，也在这里校验其结构，便于 dry-run 一次检查完整文件。
    messages = _extract_messages(data)
    menus = _flatten_menus(raw_menus)
    _validate_menus(menus)
    buttons = _flatten_buttons(raw_buttons)
    return {'menus': menus, 'buttons': buttons}, messages


def _parse_declarative_menus(path):
    """读取、校验并归一化声明文件。"""
    return _parse_declarative_data(_read_document(path))


def _parse_declarative_content(content):
    """解析 JSON 文本内容；只支持 JSON，不尝试推断其他格式。"""
    if isinstance(content, bytes):
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('JSON 内容不是有效的 UTF-8 文本：%s' % exc) from exc
    elif isinstance(content, str):
        text = content.lstrip('\ufeff')
    else:
        raise TypeError('JSON 内容必须是字符串或字节')
    if not text.strip():
        raise ValueError('JSON 内容不能为空')
    try:
        data = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ValueError('非法 JSON：%s' % exc) from exc
    return _parse_declarative_data(data)


def load_declarative_menus(path):
    """加载声明式菜单文件，返回可直接传给 register_menus 的数据结构。

    Args:
        path: JSON 文件路径。

    Returns:
        dict: ``{'menus': [六元组...], 'buttons': [四元组...]}``。

    Example:
        >>> data = load_declarative_menus('menus.json')
        >>> register_menus(menus_data=data['menus'], buttons_data=data['buttons'])
    """
    result, _ = _parse_declarative_menus(path)
    return result


def register_declarative_menus(path, plugin_key='', dry_run=False, skip_existing=False):
    """注册声明式菜单；dry_run=True 时只加载校验，不写数据库。

    Args:
        path: JSON 文件路径。
        plugin_key: 写入菜单归属的插件标识。
        dry_run: 为 True 时不调用 register_menus，也不注册文案。
        skip_existing: 是否跳过已存在的菜单/按钮。

    Returns:
        dict: 与 load_declarative_menus 相同的归一化数据。
    """
    result, messages = _parse_declarative_menus(path)
    if dry_run:
        return result

    from django_layuix.rbac.menu_registry import register_menus

    register_menus(
        menus_data=result['menus'],
        buttons_data=result['buttons'],
        skip_existing=skip_existing,
        plugin_key=plugin_key,
    )

    if messages:
        from django_layuix.i18n_registry import register_plugin_messages

        for lang, payload in messages.items():
            register_plugin_messages(plugin_key or '', lang, payload)

    return result


def parse_declarative_menus_content(content):
    """解析并校验 JSON 文本，返回与 ``load_declarative_menus`` 一致的数据结构。

    Args:
        content: JSON 文本，允许 ``str`` 或 ``bytes``（UTF-8/UTF-8 BOM）。

    Returns:
        dict: ``{'menus': [六元组...], 'buttons': [四元组...]}``。

    Raises:
        ValueError: 内容为空、非法 JSON、重复名称或父子循环等校验失败。
        TypeError: 内容类型不是字符串或字节。

    Author: 影子
    """
    result, _ = _parse_declarative_content(content)
    return result


def register_declarative_menus_content(content, plugin_key='', skip_existing=False):
    """解析 JSON 文本并注册菜单、按钮权限及可选文案。

    Args:
        content: JSON 文本，允许 ``str`` 或 ``bytes``。
        plugin_key: 写入菜单归属的插件标识。
        skip_existing: 是否跳过已存在的菜单/按钮。

    Returns:
        dict: 与 ``parse_declarative_menus_content`` 相同的归一化数据。

    Author: 影子
    """
    result, messages = _parse_declarative_content(content)

    from django_layuix.rbac.menu_registry import register_menus

    register_menus(
        menus_data=result['menus'],
        buttons_data=result['buttons'],
        skip_existing=skip_existing,
        plugin_key=plugin_key,
    )

    if messages:
        from django_layuix.i18n_registry import register_plugin_messages

        for lang, payload in messages.items():
            register_plugin_messages(plugin_key or '', lang, payload)

    return result
