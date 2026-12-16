# -*- coding: utf-8 -*-
"""命令黑名单读取与缓存。

启用 Redis 时由 Django cache 后端自动落 Redis；未配置 Redis 时使用 LocMemCache。
"""
import re
import time

from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

CACHE_KEY = 'layuix:ops:command-blacklist:v1'

# Django cache（Redis/内存）不可用时仍保留进程内副本，避免终端执行路径因缓存异常断开。
_MEMORY_CACHE = {}


def clear_blacklist_cache():
    """黑名单变更时主动失效，保证执行路径尽快生效。"""
    _MEMORY_CACHE.pop(CACHE_KEY, None)
    try:
        cache.delete(CACHE_KEY)
    except Exception:
        pass


def get_blacklist_patterns():
    """返回启用中的黑名单正则，优先读缓存。"""
    try:
        cached = cache.get(CACHE_KEY)
    except Exception:
        cached = None
    if isinstance(cached, list):
        return cached
    memory = _MEMORY_CACHE.get(CACHE_KEY)
    if memory and memory[0] > time.monotonic():
        return memory[1]
    from .models import CommandBlacklist

    patterns = []
    for row in CommandBlacklist.objects.filter(is_active=True).values_list('pattern', flat=True):
        pattern = str(row or '').strip()
        if pattern:
            patterns.append(pattern)
    timeout = getattr(settings, 'LAYUIX_OPS_BLACKLIST_CACHE_TTL', 300)
    _MEMORY_CACHE[CACHE_KEY] = (time.monotonic() + timeout, patterns)
    try:
        cache.set(CACHE_KEY, patterns, timeout=timeout)
    except Exception:
        pass
    return patterns


def match_blacklist(command):
    """命中黑名单时返回拦截原因，否则返回 None。"""
    text = str(command or '')
    for pattern in get_blacklist_patterns():
        try:
            if re.search(pattern, text, re.IGNORECASE):
                return _('命令已被黑名单拦截：%(command)s') % {'command': pattern}
        except re.error:
            continue
    return None
