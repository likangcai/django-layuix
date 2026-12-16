# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : custom_theme.py
# -----------------------------
"""任意颜色主题：变量白名单、校验与 CSS 导出。"""
import re

HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$')

THEME_VARIABLES = [
    ('primary', '--primary-color', '主色'),
    ('primaryHover', '--primary-hover', '主色悬停'),
    ('success', '--success-color', '成功色'),
    ('warning', '--warning-color', '警告色'),
    ('danger', '--danger-color', '危险色'),
    ('info', '--info-color', '信息色'),
    ('bgPrimary', '--bg-primary', '页面背景'),
    ('bgSecondary', '--bg-secondary', '次级背景'),
    ('cardBg', '--card-bg', '卡片背景'),
    ('textPrimary', '--text-primary', '主文字'),
    ('textSecondary', '--text-secondary', '次级文字'),
    ('borderColor', '--border-color', '边框色'),
    ('cardBorder', '--card-border', '卡片边框'),
]

DEFAULT_THEME = {
    'primary': '#1e9fff',
    'primaryHover': '#1785d4',
    'success': '#5FB878',
    'warning': '#FFB800',
    'danger': '#FF5722',
    'info': '#01AAED',
    'bgPrimary': '#f0f2f5',
    'bgSecondary': '#f6f7f9',
    'cardBg': '#ffffff',
    'textPrimary': '#1f2329',
    'textSecondary': '#646a73',
    'borderColor': '#f0f0f0',
    'cardBorder': '#dee0e3',
}

KEY_TO_VAR = {key: css_var for key, css_var, _label in THEME_VARIABLES}


def _expand_hex(value):
    value = value.strip()
    if re.match(r'^#[0-9a-fA-F]{3}$', value):
        return '#' + ''.join(char * 2 for char in value[1:])
    return value


def normalize_theme(data):
    """只保留白名单内的合法颜色，缺失值回退默认主题。"""
    result = dict(DEFAULT_THEME)
    if not isinstance(data, dict):
        return result
    for key, _css_var, _label in THEME_VARIABLES:
        value = data.get(key)
        if isinstance(value, str) and HEX_COLOR.match(value.strip()):
            result[key] = _expand_hex(value)
    return result


def build_theme_css(data):
    """导出可覆盖 admin.css 的 CSS 变量片段。"""
    theme = normalize_theme(data)
    lines = ['/* django-layuix custom theme */', ':root {']
    for key, css_var, _label in THEME_VARIABLES:
        lines.append('    %s: %s;' % (css_var, theme[key]))
    lines.append('}')
    return '\n'.join(lines) + '\n'


def theme_variables_for_frontend(data):
    """输出给前端直接写入 style 的 CSS 变量映射。"""
    theme = normalize_theme(data)
    return {KEY_TO_VAR[key]: theme[key] for key, _css_var, _label in THEME_VARIABLES}
