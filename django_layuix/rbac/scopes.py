# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : scopes.py
# -----------------------------
"""1.4.1 可选数据范围层。除非业务模型显式声明 ``SCOPE_FIELD`` 且角色配置了 ``scope_node``，否则不会过滤任何数据库查询。"""
import logging

from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)


class ScopeConfigError(Exception):
    """数据范围字段注册表读取/解析失败。"""


def get_scope_hierarchy():
    return list(getattr(settings, 'LAYUIX_SCOPE_HIERARCHY', []) or [])


def visible_scope_nodes(node, depth=0):
    """根据可选配置将数据范围节点展开为其后代节点。"""
    node = str(node or '').strip()
    if not node:
        return set()

    result = {node}
    tree = getattr(settings, 'LAYUIX_SCOPE_TREE', {}) or {}
    hierarchy = get_scope_hierarchy()
    frontier = [node]

    for _ in range(max(0, int(depth or 0))):
        children = []
        for current in frontier:
            current_children = list(tree.get(current, []) or [])
            try:
                from .models import ScopeNode
                current_children.extend(
                    ScopeNode.objects.filter(
                        parent__code=current, is_active=True
                    ).values_list('code', flat=True)
                )
            except Exception:
                pass
            if not current_children and current in hierarchy:
                index = hierarchy.index(current)
                if index + 1 < len(hierarchy):
                    current_children.append(hierarchy[index + 1])
            children.extend(current_children)
        if not children:
            break
        children = [str(item) for item in children if item]
        result.update(children)
        frontier = children
    return result


def get_user_scope_nodes(user):
    """返回可见的数据范围节点；范围过滤未启用时返回 None。"""
    if user is None or not getattr(user, 'is_authenticated', False):
        return set()
    if getattr(user, 'is_superuser', False):
        return None

    roles = getattr(user, 'roles', None)
    if roles is None:
        return None
    configured = list(roles.filter(scope_node__gt='').values_list(
        'id', 'scope_node', 'scope_depth', 'status'
    ))
    if not configured:
        return None

    # 数据范围只取当前会话生效的角色：停用角色或 DSD 未激活角色不得放宽行过滤。
    try:
        from .engine import get_active_role_ids
        active_ids = get_active_role_ids(user)
    except Exception:
        active_ids = None
    effective = [
        (node, depth) for role_id, node, depth, status in configured
        if status and (active_ids is None or role_id in active_ids)
    ]
    if not effective:
        return set()

    nodes = set()
    for node, depth in effective:
        nodes.update(visible_scope_nodes(node, depth))
    return nodes


class ScopedManager(models.Manager):
    """仅在配置数据范围时按 ``SCOPE_FIELD`` 过滤的 Manager。"""

    def for_user(self, user):
        queryset = self.get_queryset()
        scope_field = getattr(self.model, 'SCOPE_FIELD', '')
        if not scope_field:
            return queryset
        nodes = get_user_scope_nodes(user)
        if nodes is None:
            return queryset
        if not nodes:
            return queryset.none()
        return queryset.filter(**{'%s__in' % scope_field: list(nodes)})


class ScopedModelMixin(models.Model):
    """为需要数据范围过滤的业务模型提供的可选 mixin。"""

    SCOPE_FIELD = ''
    objects = ScopedManager()

    class Meta:
        abstract = True


def resource_key(resource):
    """将资源标识统一为 ``app_label.ModelName``。"""
    if resource is None:
        return ''
    if isinstance(resource, str):
        return resource.strip()
    model_meta = getattr(resource, '_meta', None)
    if model_meta is None:
        return str(resource)
    return '%s.%s' % (model_meta.app_label, model_meta.object_name)


def get_scope_fields():
    """读取数据范围字段注册表。内置默认覆盖用户部门，业务模型可通过 settings 扩展。"""
    configured = getattr(settings, 'LAYUIX_SCOPE_FIELDS', None)
    fields = {
        'rbac.User': 'department__code',
    }
    if isinstance(configured, dict):
        fields.update({str(key): str(value) for key, value in configured.items() if value})
    try:
        from .models import SystemConfig

        row = SystemConfig.objects.filter(key='rbac_scope_fields').first()
        if row:
            import json

            stored = json.loads(row.value or '{}')
            if isinstance(stored, dict):
                fields.update({str(key): str(value) for key, value in stored.items() if value})
    except Exception as exc:
        # 配置损坏或查询失败时不能静默丢掉自定义绑定，否则资源会退回“不过滤”。
        logger.exception('Failed to load scope field registry')
        raise ScopeConfigError('数据范围字段配置读取失败') from exc
    return fields


def apply_scope_filter(queryset, user, resource=None):
    """按角色数据范围过滤 QuerySet；未配置范围时原样返回。

    覆盖三种声明方式，优先级由高到低：

    1. ``settings.LAYUIX_SCOPE_FIELDS['app.Model']``
    2. 模型类属性 ``SCOPE_FIELD``
    3. ``ScopedModelMixin`` 的 ``SCOPE_FIELD``（由第 2 条自然覆盖）
    """
    if queryset is None:
        return None
    nodes = get_user_scope_nodes(user)
    if nodes is None:
        return queryset
    if not nodes:
        return queryset.none()

    key = resource_key(resource or getattr(queryset, 'model', None))
    try:
        scope_field = get_scope_fields().get(key, '')
    except ScopeConfigError:
        # 注册表不可信时拒绝所有带范围用户的查询，避免跨资源越权。
        return queryset.none()
    if not scope_field:
        scope_field = getattr(getattr(queryset, 'model', None), 'SCOPE_FIELD', '')
    if not scope_field:
        return queryset
    return queryset.filter(**{'%s__in' % scope_field: list(nodes)})
