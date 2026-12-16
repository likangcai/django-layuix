# -*- coding: utf-8 -*-
"""命令黑名单读取与缓存。

启用 Redis 时由 Django cache 后端自动落 Redis；未配置 Redis 时使用带 TTL 的
进程内缓存。规则支持正则表达式与字符串包含两种匹配方式。
"""
import re
import time

from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

CACHE_KEY = 'layuix:ops:command-blacklist:v2'
LEGACY_CACHE_KEY = 'layuix:ops:command-blacklist:v1'
ANSI_CSI_RE = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')

# Django cache（Redis/内存）不可用时仍保留进程内副本，避免执行路径因缓存异常断开。
_MEMORY_CACHE = {}


def clear_blacklist_cache():
    """黑名单变更时主动失效，保证执行路径尽快生效。"""
    _MEMORY_CACHE.pop(CACHE_KEY, None)
    try:
        cache.delete(CACHE_KEY)
        cache.delete(LEGACY_CACHE_KEY)
    except Exception:
        pass


def get_blacklist_rules():
    """返回启用中的黑名单规则，优先读缓存。"""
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

    rules = []
    for row in CommandBlacklist.objects.filter(is_active=True).values_list(
        'match_type', 'pattern'
    ):
        match_type, pattern = row
        pattern = str(pattern or '').strip()
        if pattern:
            rules.append({'match_type': match_type, 'pattern': pattern})
    timeout = getattr(settings, 'LAYUIX_OPS_BLACKLIST_CACHE_TTL', 300)
    _MEMORY_CACHE[CACHE_KEY] = (time.monotonic() + timeout, rules)
    try:
        cache.set(CACHE_KEY, rules, timeout=timeout)
    except Exception:
        pass
    return rules


# 兼容旧调用方；名称保留，返回值改为规则字典列表。
get_blacklist_patterns = get_blacklist_rules


def normalize_command_for_policy(command):
    """去除 bracketed paste / 终端控制序列，避免粘贴命令绕过匹配。"""
    return ANSI_CSI_RE.sub('', str(command or ''))


def match_blacklist(command):
    """命中黑名单时返回拦截原因，否则返回 None。"""
    text = normalize_command_for_policy(command)
    for rule in get_blacklist_rules():
        pattern = rule.get('pattern', '')
        match_type = rule.get('match_type', 'regex')
        matched = False
        if match_type == 'contains':
            matched = pattern.lower() in text.lower()
        else:
            try:
                matched = bool(re.search(pattern, text, re.IGNORECASE))
            except re.error:
                continue
        if matched:
            return _('命令已被黑名单拦截：%(command)s') % {'command': pattern}
    return None
