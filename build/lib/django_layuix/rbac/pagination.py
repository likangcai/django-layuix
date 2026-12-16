# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @FileName  : pagination.py
# -----------------------------
"""统一服务端分页参数与响应结构。"""
from django.conf import settings

DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 100


def get_int_setting(name, default, minimum=1, maximum=None):
    """读取整数型配置，非法值回落到默认值并钳制在安全范围内。"""
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):
        value = default
    value = max(minimum, value)
    return min(maximum, value) if maximum is not None else value


def get_default_page_size():
    return get_int_setting('LAYUIX_DEFAULT_PAGE_SIZE', DEFAULT_PAGE_SIZE)


def get_max_page_size():
    return max(get_default_page_size(), get_int_setting('LAYUIX_MAX_PAGE_SIZE', MAX_PAGE_SIZE))


def get_page_args(request, default_size=None):
    """从请求中解析 page/page_size，并限制在安全范围内。"""
    default = get_default_page_size() if default_size is None else default_size
    try:
        page = max(1, int(request.GET.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size') or default)
    except (TypeError, ValueError):
        page_size = default
    page_size = max(1, min(get_max_page_size(), int(page_size)))
    return page, page_size


def paginate_queryset(queryset, request, serializer, default_size=None):
    """对 QuerySet 执行服务端分页，返回统一 payload。"""
    page, page_size = get_page_args(request, default_size)
    try:
        total = queryset.count()
    except (AttributeError, TypeError):
        total = len(queryset)
    start = (page - 1) * page_size
    rows = [serializer(row) for row in queryset[start:start + page_size]]
    return {
        'list': rows,
        'total': total,
        'page': page,
        'page_size': page_size,
    }


def paginate_list(items, request, default_size=None):
    """对已排序的普通列表执行服务端分页。"""
    page, page_size = get_page_args(request, default_size)
    total = len(items)
    start = (page - 1) * page_size
    return {
        'list': items[start:start + page_size],
        'total': total,
        'page': page,
        'page_size': page_size,
    }
