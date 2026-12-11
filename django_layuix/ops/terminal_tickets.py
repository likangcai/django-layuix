# -*- coding: utf-8 -*-
"""交互式终端短期票据的签发、校验与 Origin 判定。

浏览器先向 Django 票据端点申请短期票据，再由 Daphne 在同一端口提供 WebSocket
连接。票据写入 Django cache，凭据始终由服务端解析，前端无法传入凭据。
"""
import secrets
import time
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache

from django_layuix.rbac.pagination import get_int_setting

TICKET_CACHE_PREFIX = 'layuix:ops:terminal:'

ALLOWED_ORIGINS_SETTING = 'LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS'
TICKET_TTL_SETTING = 'LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS'
FALLBACK_TICKET_TTL_SETTING = 'LAYUIX_STREAM_TICKET_TTL_SECONDS'

DEFAULT_TICKET_TTL_SECONDS = 60
MIN_TICKET_TTL_SECONDS = 30
MAX_TICKET_TTL_SECONDS = 3600


def get_ticket_ttl_seconds():
    """票据有效期：优先终端设置，回退流媒体设置，钳制 30-3600 秒。"""
    fallback = get_int_setting(
        FALLBACK_TICKET_TTL_SETTING, DEFAULT_TICKET_TTL_SECONDS,
        minimum=MIN_TICKET_TTL_SECONDS, maximum=MAX_TICKET_TTL_SECONDS,
    )
    return get_int_setting(
        TICKET_TTL_SETTING, fallback,
        minimum=MIN_TICKET_TTL_SECONDS, maximum=MAX_TICKET_TTL_SECONDS,
    )


def _snapshot_active_role_ids(user):
    """快照当前会话生效角色，避免 WS 连接时 DSD 判定漂移。"""
    role_ids = getattr(user, '_layui_active_role_ids', None)
    if role_ids is None:
        try:
            from django_layuix.rbac.engine import get_active_role_ids
            role_ids = get_active_role_ids(user)
        except Exception:
            role_ids = None
    result = []
    for value in role_ids or ():
        try:
            role_id = int(value)
        except (TypeError, ValueError):
            continue
        if role_id not in result:
            result.append(role_id)
    return result


def issue_terminal_ticket(user, server, cols, rows, ttl=None):
    """签发票据并写入缓存，返回票据字符串。"""
    ticket = secrets.token_urlsafe(32)
    if ttl is None:
        ttl = get_ticket_ttl_seconds()
    try:
        ttl = int(ttl)
    except (TypeError, ValueError):
        ttl = DEFAULT_TICKET_TTL_SECONDS
    ttl = max(MIN_TICKET_TTL_SECONDS, min(MAX_TICKET_TTL_SECONDS, ttl))
    cache.set('%s%s' % (TICKET_CACHE_PREFIX, ticket), {
        'user_id': user.pk,
        'server_id': server.pk,
        'exp': int(time.time()) + ttl,
        'cols': cols,
        'rows': rows,
        'active_role_ids': _snapshot_active_role_ids(user),
    }, timeout=ttl)
    return ticket


def verify_terminal_ticket(ticket, consume=True):
    """校验票据结构与 exp，默认一次性消费（校验后删除缓存键）。

    这里只校验 ``exp`` 和 dict 结构；用户、服务器及权限由 WebSocket consumer
    结合票据内容与当前请求独立校验。测试可用 ``consume=False`` 反复检查票据。
    """
    if not ticket or not isinstance(ticket, str):
        return None
    cache_key = '%s%s' % (TICKET_CACHE_PREFIX, ticket)
    try:
        data = cache.get(cache_key)
    except Exception:
        # 缓存不可用时拒绝连接，不把异常（可能含 key）写到日志里。
        return None
    if not isinstance(data, dict):
        return None
    try:
        expires_at = float(data.get('exp'))
    except (TypeError, ValueError):
        return None
    if expires_at <= time.time():
        return None
    if consume:
        # cache.add 是原子占位：并发握手中只有一个请求能成功标记消费。
        consumed_key = '%s:consumed' % cache_key
        remaining = max(1, int(expires_at - time.time()) + 1)
        try:
            if not cache.add(consumed_key, '1', timeout=remaining):
                return None
            cache.delete(cache_key)
        except Exception:
            # 缓存异常时拒绝连接，避免票据在不确定状态下被重复使用。
            return None
    return data


def get_allowed_origins():
    """返回显式放行的完整 Origin 元组，支持逗号分隔字符串或任意序列。"""
    configured = getattr(settings, ALLOWED_ORIGINS_SETTING, ())
    if not configured:
        return ()
    if isinstance(configured, str):
        values = configured.split(',')
    else:
        try:
            values = list(configured)
        except TypeError:
            values = [configured]
    result = []
    for item in values:
        value = str(item or '').strip().rstrip('/')
        if value and value not in result:
            result.append(value)
    return tuple(result)


def _header_value(scope, name):
    """从 ASGI scope 中读取请求头（兼容裸 host/origin 键的测试替身）。"""
    target = name.lower().encode('ascii')
    for key, value in (scope.get('headers') or ()):
        if isinstance(key, bytes) and key.lower() == target:
            if isinstance(value, bytes):
                return value.decode('latin-1')
            return str(value)
        if str(key).lower() == name.lower():
            if isinstance(value, bytes):
                return value.decode('latin-1')
            return str(value)
    return str(
        scope.get(name)
        or scope.get(name.upper())
        or scope.get('HTTP_' + name.upper())
        or ''
    )


def _normalize_origin(value):
    """规范化完整 Origin：去默认端口、统一大小写，失败返回空串。"""
    text = str(value or '').strip().rstrip('/')
    parts = urlsplit(text)
    if not parts.scheme or not parts.netloc:
        return ''
    scheme = parts.scheme.lower()
    host = (parts.hostname or '').lower()
    if not host:
        return ''
    if ':' in host:
        host = '[%s]' % host
    try:
        port = parts.port or (443 if scheme in ('https', 'wss') else 80)
    except ValueError:
        return ''
    return '%s://%s:%s' % (scheme, host, port)


def _origin_hostname(origin):
    """提取 Origin 中的主机名，只接受带 scheme 的完整 Origin。"""
    normalized = _normalize_origin(origin)
    if not normalized:
        return ''
    return (urlsplit(normalized).hostname or '').lower()


def _scope_hostname(scope):
    """提取 WS 请求 Host 的主机名，兼容 scope['server'] 回退。"""
    authority = _header_value(scope, 'host').strip()
    if not authority:
        server = scope.get('server') or ()
        if server and server[0]:
            authority = str(server[0])
            if len(server) > 1 and server[1]:
                authority = '%s:%s' % (authority, server[1])
    if not authority:
        return ''
    parts = urlsplit('//' + authority)
    return (parts.hostname or '').lower()


def is_terminal_origin_allowed(origin, scope):
    """判断 WebSocket Origin 是否放行。

    - 无 Origin 头时拒绝（不接受缺失 Origin 的隐式放行）；
    - 显式设置 ``LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS`` 时按完整 Origin 匹配；
    - 未配置时按主机名匹配（Daphne 同端口提供 HTTP/WS，端口可能不同）。
    """
    origin_text = str(origin or '').strip().rstrip('/')
    if not origin_text:
        origin_text = _header_value(scope or {}, 'origin').strip().rstrip('/')
    if not origin_text:
        return False

    allowed = get_allowed_origins()
    if allowed:
        normalized = _normalize_origin(origin_text)
        if not normalized:
            return False
        for entry in allowed:
            if _normalize_origin(entry) == normalized:
                return True
        return False

    origin_host = _origin_hostname(origin_text)
    host_name = _scope_hostname(scope or {})
    return bool(origin_host and host_name and origin_host == host_name)
