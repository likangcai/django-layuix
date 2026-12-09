# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : defaults.py
# -----------------------------
"""SystemConfig 默认值的唯一来源。"""
import json

import django_layuix

WEBSSH_PROXY_PATH = '/webssh/'
DEFAULT_WEBSSH_URL = 'http://localhost:8897/'

# 邮箱配置示例：发件人默认取 from_email / default_from_email
MAIL_CONFIG_EXAMPLE = {
    'host': 'smtp.example.com',
    'port': 587,
    'username': 'notify@example.com',
    'password': '请填写授权码或密码',
    'use_tls': True,
    'use_ssl': False,
    'default_from_email': 'django-layuix <notify@example.com>',
}


# 不可删除的技术标记（不出现在常规默认配置列表，但禁止从 UI 删除）
PROTECTED_INTERNAL_CONFIG_KEYS = frozenset({'menu_grouping_v2_applied'})


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def _is_proxy_url(value):
    return str(value or '').strip().rstrip('/') == WEBSSH_PROXY_PATH.rstrip('/')


def resolve_webssh_url():
    """返回真实的 WebSSH 服务地址。

    ``/webssh/`` 是 Django 侧的代理入口，不是目标服务。历史默认配置把它写进了
    SystemConfig，导致代理重定向到自身。这里统一过滤该值并按 DB → settings 顺序回退。
    """
    from django.conf import settings

    candidates = []
    try:
        from .models import SystemConfig

        row = SystemConfig.objects.filter(key='webssh_url').first()
        if row and row.value:
            candidates.append(row.value)
    except Exception:
        pass
    candidates.append(getattr(settings, 'LAYUI_CONFIG', {}).get('webssh_url', DEFAULT_WEBSSH_URL))

    for candidate in candidates:
        if candidate and not _is_proxy_url(candidate):
            return str(candidate).rstrip('/') + '/'
    return WEBSSH_PROXY_PATH


HOME_STATS_CARDS = [
    {'title': '系统用户', 'icon': 'layui-icon-user', 'color': '#1E9FFF', 'api_field': 'user_count'},
    {'title': '系统角色', 'icon': 'layui-icon-template-1', 'color': '#5FB878', 'api_field': 'role_count'},
    {'title': '菜单数量', 'icon': 'layui-icon-app', 'color': '#FFB800', 'api_field': 'menu_count'},
    {'title': '操作日志', 'icon': 'layui-icon-log', 'color': '#FF5722', 'api_field': 'log_count'},
]

HOME_QUICK_LINKS = [
    {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
    {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
    {'name': 'GitHub', 'icon': 'layui-icon-github', 'url': 'https://github.com/likangcai/django-layuix'},
    {'name': 'Gitee', 'icon': 'layui-icon-gitee', 'url': 'https://gitee.com/yingzi_shadow/django-layuix'},
]


def get_default_configs():
    """按稳定顺序返回全部 SystemConfig 行。"""
    return [
        {'key': 'system_name', 'value': 'Django Layuix Admin', 'description': '系统名称，显示在浏览器标题栏和侧边栏', 'config_type': 'string', 'sort': 1},
        {'key': 'system_version', 'value': django_layuix.__version__, 'description': '系统版本号', 'config_type': 'string', 'sort': 2},
        {'key': 'system_description', 'value': '', 'description': '系统描述信息（显示在管理后台底部）', 'config_type': 'text', 'sort': 3},
        {'key': 'logo_icon', 'value': 'layui-icon-code-circle', 'description': 'Logo图标（layui图标类名）', 'config_type': 'string', 'sort': 4},
        {'key': 'logo_url', 'value': '', 'description': 'Logo图片URL（设置后替换图标，支持本地上传）', 'config_type': 'image', 'sort': 5},
        {'key': 'favicon_url', 'value': '', 'description': '浏览器标签页图标URL（支持ICO/PNG/SVG，支持本地上传）', 'config_type': 'image', 'sort': 6},
        {'key': 'copyright', 'value': '', 'description': '版权信息（显示在登录页和管理后台底部）', 'config_type': 'string', 'sort': 7},
        {'key': 'frontend_url', 'value': '', 'description': '前端页面地址（顶部"查看站点"按钮跳转地址）', 'config_type': 'url', 'sort': 8},
        {'key': 'webssh_url', 'value': DEFAULT_WEBSSH_URL, 'description': 'WebSSH 服务地址（用于服务器终端功能）', 'config_type': 'url', 'sort': 9},
        {'key': 'login_bg_type', 'value': 'gradient', 'description': '登录页背景类型：gradient(渐变)/color(纯色)/image(图片)', 'config_type': 'string', 'sort': 10},
        {'key': 'login_bg_value', 'value': 'linear-gradient(135deg, #2d3a4b 0%, #1a1a2e 100%)', 'description': '登录页背景渐变/颜色值（当type为gradient或color时生效）', 'config_type': 'color', 'sort': 11},
        {'key': 'login_bg_image', 'value': '', 'description': '登录页背景图片URL（当type为image时生效，支持本地上传）', 'config_type': 'image', 'sort': 12},
        {'key': 'home_stats_cards', 'value': _json(HOME_STATS_CARDS), 'description': '首页统计卡片配置（JSON 格式）', 'config_type': 'json', 'sort': 13},
        {'key': 'home_quick_links', 'value': _json(HOME_QUICK_LINKS), 'description': '首页快速链接配置（JSON 格式）', 'config_type': 'json', 'sort': 14},
        {'key': 'rbac_max_roles_per_user', 'value': '0', 'description': 'RBAC2：每个用户最多可分配角色数，0表示不限', 'config_type': 'integer', 'sort': 15},
        {'key': 'rbac_prerequisite_strategy', 'value': 'auto_grant', 'description': 'RBAC4：前置角色策略 auto_grant/reject', 'config_type': 'string', 'sort': 16},
        {'key': 'rbac_dsd_strategy', 'value': 'greedy', 'description': 'RBAC4：DSD 激活策略 greedy/explicit', 'config_type': 'string', 'sort': 17},
        {'key': 'mail_config', 'value': _json(MAIL_CONFIG_EXAMPLE),
         'description': '邮箱推送配置（JSON）：host/port/username/password/use_tls/use_ssl/default_from_email；发件人默认使用 default_from_email',
         'config_type': 'json', 'sort': 18},
        {'key': 'allow_registration', 'value': 'false',
         'description': '是否开放用户自助注册（布尔）：true/false 或 1/0，后台可动态开启',
         'config_type': 'boolean', 'sort': 19},
    ]


def as_bool(value, default=False):
    """统一的真值判断，兼容历史数据中的多种写法。

    真值：True / 1 / '1' / 'true' / 'True' / 'yes' / 'on' / 'active' / '是' / '启用'
    假值：False / 0 / '0' / 'false' / 'False' / 'no' / 'off' / '' / None
    其他值返回 default。
    """
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = str(value).strip().lower()
    if normalized in ('1', 'true', 'yes', 'on', 'active', '是', '启用'):
        return True
    if normalized in ('0', 'false', 'no', 'off', '否', '禁用'):
        return False
    return default


def get_default_value(key):
    """返回某个系统配置项的库默认值；不存在返回 None。"""
    for item in get_default_configs():
        if item['key'] == key:
            return item['value']
    return None


def resolve_config_value(settings_value, db_value, is_default=True):
    """解析配置优先级，基于 SystemConfig.is_default 标记。

    优先级规则：
    1. 后台改过的值（is_default=False）→ DB 优先
    2. 仍是库默认值（is_default=True）且 settings 显式配置 → settings 优先
    3. 都没有 → 库默认值（db_value）

    【为什么不用值比较】值比较无法识别"后台改回默认值"、库默认值变更等场景，
    用显式布尔标记表达状态更准确。
    """
    if db_value is None:
        return settings_value
    if is_default and settings_value is not None and str(settings_value) != str(db_value):
        return settings_value
    return db_value

