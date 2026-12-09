# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : layui_tags.py
# -----------------------------
from django import template
from django.conf import settings

import django_layuix

register = template.Library()

# 静态资源版本号：直接使用包版本，升版时浏览器缓存自动失效
_STATIC_VERSION = django_layuix.__version__


def _get_db_config(key, default=''):
    """从数据库读取配置，settings 作为兜底"""
    config = getattr(settings, 'LAYUI_CONFIG', {})
    settings_value = config.get(key, default)
    if config.get('theme_only'):
        return settings_value
    try:
        from django_layuix.rbac.defaults import resolve_config_value
        from django_layuix.rbac.models import SystemConfig
        db_config = SystemConfig.objects.filter(key=key).first()
        if db_config:
            return resolve_config_value(settings_value, db_config.value, db_config.is_default)
    except Exception:
        pass
    return settings_value


@register.simple_tag
def layui_config(key, default=''):
    """获取配置值：优先数据库，其次 settings，最后使用默认值。"""
    return _get_db_config(key, default)


@register.simple_tag
def layui_version():
    """返回 Layui 版本。"""
    return getattr(settings, 'LAYUI_VERSION', '2.13.9')


@register.simple_tag
def layui_cdn():
    """返回 Layui 资源地址（默认使用本地内置文件）。"""
    return getattr(settings, 'LAYUI_CDN', '/static/layui/lib/')


@register.simple_tag
def system_name():
    """从配置返回系统名称（优先数据库，settings 回退）。"""
    return _get_db_config('system_name', 'Django Layuix Admin')


@register.simple_tag
def static_version():
    """返回用于缓存刷新的静态资源版本号。"""
    return _STATIC_VERSION


@register.simple_tag
def system_version():
    """返回系统版本。"""
    return _get_db_config('system_version', django_layuix.__version__)


@register.simple_tag
def system_description():
    """返回系统描述。"""
    return _get_db_config('system_description', '')


@register.simple_tag
def frontend_url():
    """返回前端站点地址。"""
    return _get_db_config('frontend_url', '')


@register.simple_tag
def logo_url():
    """返回 Logo 地址。"""
    return _get_db_config('logo_url', '')


@register.simple_tag
def logo_icon():
    """返回 Logo 图标类名。"""
    return _get_db_config('logo_icon', 'layui-icon-code-circle')


@register.simple_tag
def favicon_url():
    """返回 Favicon 地址。"""
    return _get_db_config('favicon_url', '')


@register.simple_tag
def login_bg_type():
    """返回登录背景类型。"""
    return _get_db_config('login_bg_type', 'gradient')


@register.simple_tag
def login_bg_value():
    """返回登录背景值。"""
    return _get_db_config('login_bg_value', 'linear-gradient(135deg, #2d3a4b 0%, #1a1a2e 100%)')


@register.simple_tag
def login_bg_image():
    """返回登录背景图片地址。"""
    return _get_db_config('login_bg_image', '')


@register.simple_tag
def copyright_text():
    """返回版权文本。"""
    return _get_db_config('copyright', '')


@register.simple_tag
def supported_languages():
    """返回支持的语言。"""
    return getattr(settings, 'LAYUI_LANGUAGES',
                   [('zh-hans', '简体中文'), ('en', 'English')])


@register.simple_tag
def webssh_url():
    """返回真实的 WebSSH 服务地址（过滤 Django 代理入口）。"""
    from django_layuix.rbac.defaults import resolve_webssh_url

    return resolve_webssh_url()
