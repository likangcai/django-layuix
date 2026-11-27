# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @FileName  : pagination.py
# -----------------------------
"""统一服务端分页参数与响应结构。"""

DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 100


def get_page_args(request, default_size=DEFAULT_PAGE_SIZE):
    """从请求中解析 page/page_size，并限制在安全范围内。"""
    try:
        page = max(1, int(request.GET.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size') or default_size)
    except (TypeError, ValueError):
        page_size = default_size
    page_size = max(1, min(MAX_PAGE_SIZE, page_size))
    return page, page_size


def paginate_queryset(queryset, request, serializer, default_size=DEFAULT_PAGE_SIZE):
    """对 QuerySet 执行服务端分页，返回统一 payload。"""
    page, page_size = get_page_args(request, default_size)
    total = queryset.count()
    start = (page - 1) * page_size
    rows = [serializer(row) for row in queryset[start:start + page_size]]
    return {
        'list': rows,
        'total': total,
        'page': page,
        'page_size': page_size,
    }


def paginate_list(items, request, default_size=DEFAULT_PAGE_SIZE):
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
