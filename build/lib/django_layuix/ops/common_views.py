# -*- coding: utf-8 -*-
"""运维通用 helper：请求体解析、数据范围过滤、输入解析与幂等键。

从 ops.views 拆分；业务模块统一从本模块导入，避免与 views 循环依赖。
"""
import hashlib
import json
import re

from django.db.models import Q
from django.utils.timezone import localtime

from django_layuix.rbac.scopes import get_user_scope_nodes

# ==================== 通用 helper ====================
def fmt_time(dt, format_str='%Y-%m-%d %H:%M:%S'):
    """将 timezone-aware datetime 转为当前时区后格式化"""
    if dt is None:
        return ''
    return localtime(dt).strftime(format_str)


def get_request_body(request):
    """获取解析后的请求体；JSON 数组/标量等非对象输入按空字典处理。"""
    try:
        if request.content_type == 'application/json':
            parsed = json.loads(request.body)
            return parsed if isinstance(parsed, dict) else {}
        return request.POST.dict()
    except (json.JSONDecodeError, ValueError):
        return {}


def _visible_credentials(queryset, user):
    """凭据列表与绑定选项按当前用户可见的数据范围过滤。"""
    nodes = get_user_scope_nodes(user)
    if nodes is None:
        return queryset
    if not nodes:
        return queryset.none()
    return queryset.filter(scope_node__in=list(nodes))


def _ensure_scope_allowed(request, scope_node):
    """限定带数据范围的用户不能创建/迁移到自身可见范围外的数据。"""
    nodes = get_user_scope_nodes(getattr(request, 'user', None))
    if nodes is None:
        return True
    value = str(scope_node or '').strip()
    return bool(value) and value in nodes


def _ensure_server_scope_allowed(request, scope_node):
    """限定带数据范围的用户不能创建/迁移到自身可见范围外的服务器。"""
    return _ensure_scope_allowed(request, scope_node)


def _visible_ssh_operation_logs(queryset, user):
    """优先按日志范围快照过滤，兼容未快照的历史日志。"""
    nodes = get_user_scope_nodes(user)
    if nodes is None:
        return queryset
    if not nodes:
        return queryset.none()
    return queryset.filter(
        Q(scope_node__in=list(nodes))
        | (Q(scope_node='') & Q(server__scope_node__in=list(nodes)))
    )


def _visible_scheduled_commands(queryset, user):
    """仅保留至少有一台关联服务器位于用户可见范围内的定时任务。"""
    nodes = get_user_scope_nodes(user)
    if nodes is None:
        return queryset
    if not nodes:
        return queryset.none()
    return queryset.filter(servers__scope_node__in=list(nodes)).distinct()


def _parse_active_credential(value, user=None, expected_cred_type=None, expected_scope=None):
    """解析复用凭据：空值解绑；仅接受可见、启用且类型/范围匹配的凭据。"""
    from .models import Credential

    raw = str(value or '').strip()
    if not raw:
        return True, None
    try:
        credential_id = int(raw)
    except (TypeError, ValueError):
        return False, None
    queryset = _visible_credentials(
        Credential.objects.filter(pk=credential_id, is_active=True), user
    )
    credential = queryset.first()
    if not credential:
        return False, None
    if expected_cred_type and credential.cred_type != expected_cred_type:
        return False, None
    if expected_scope is not None and (credential.scope_node or '') != (expected_scope or ''):
        return False, None
    return True, credential


def credential_has_auth_material(credential, auth_type, inline_password='', inline_private_key=''):
    """判断服务器最终生效的认证材料是否足够。"""
    if auth_type == 'key':
        return bool(
            (credential and credential.cred_type == 'key' and credential.private_key)
            or inline_private_key
        )
    # 密码认证允许留空以兼容历史配置与无需密码的测试服务器；
    # 密钥认证必须持有私钥，否则会静默退化为错误的认证方式。
    return True


# ==================== 输入解析 helper ====================
def _parse_int(value, default, minimum, maximum):
    """把外部输入解析为限定范围内的整数，非法时返回默认值。"""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_port(value):
    """校验端口输入，非法时返回 None。"""
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def _parse_pk(value):
    """解析主键；空值返回 None，非法值返回 0。"""
    if value in (None, ''):
        return None
    try:
        pk = int(value)
    except (TypeError, ValueError):
        return 0
    return pk if pk > 0 else 0


def _parse_bool(value, default=True):
    """解析常见布尔输入，非法值回落到默认值。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    normalized = str(value).strip().lower()
    if normalized in ('1', 'true', 'yes', 'on', '是', '启用'):
        return True
    if normalized in ('0', 'false', 'no', 'off', '否', '停用'):
        return False
    return default


def _parse_choice(value, choices, default):
    """解析枚举输入，非法值回落到默认值。"""
    normalized = str(value or '').strip().lower()
    return normalized if normalized in choices else default


def _code_exists(model, code, exclude_pk=None):
    # 统一按大小写不敏感校验，避免 MySQL/PG 默认排序规则差异导致重复 code。
    queryset = model.objects.filter(code__iexact=code)
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def _parse_version(value, current):
    """解析乐观锁版本；缺失表示旧客户端，非法值返回 None 让调用方拒绝。"""
    if value in (None, ''):
        return current
    try:
        version = int(value)
    except (TypeError, ValueError):
        return None
    return version if version >= 0 else None


def _batch_idempotency_key(request, body):
    """生成批量执行的幂等键：显式键按用户命名空间隔离，派生键仍含用户维度。"""
    user = getattr(request, 'user', None)
    user_pk = getattr(user, 'pk', None) or 'anonymous'
    explicit = request.headers.get('X-Idempotency-Key') or body.get('request_id')
    if explicit:
        normalized = str(explicit).strip()
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,128}', normalized):
            return None
        namespaced = 'explicit:%s:%s' % (user_pk, normalized)
        return hashlib.sha256(namespaced.encode('utf-8')).hexdigest()
    raw = json.dumps({
        'user': user_pk,
        'server_ids': body.get('server_ids'),
        'command': body.get('command'),
        'timeout': body.get('timeout'),
    }, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()
