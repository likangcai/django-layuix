# -*- coding: utf-8 -*-
"""命令黑名单管理 API。"""
import re

from django.db.models import Q
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required,
)
from django_layuix.rbac.views import error_response, success_response
from django.utils.translation import gettext_lazy as _

from .common_views import _parse_bool, _parse_choice, fmt_time, get_request_body
from .models import CommandBlacklist


def _serialize(row):
    return {
        'id': row.pk, 'name': row.name,
        'match_type': row.match_type, 'pattern': row.pattern,
        'description': row.description, 'is_active': row.is_active,
        'create_time': fmt_time(row.create_time),
        'update_time': fmt_time(row.update_time),
    }


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def command_blacklist_list(request):
    """GET /api/ops/command-blacklist/ - 黑名单列表。"""
    queryset = CommandBlacklist.objects.order_by('-create_time', '-id')
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(pattern__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    is_active = request.GET.get('is_active', '')
    if is_active in ('0', '1'):
        queryset = queryset.filter(is_active=(is_active == '1'))
    return success_response(paginate_queryset(queryset, request, _serialize))


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def command_blacklist_save(request):
    """POST /api/ops/command-blacklist/save/ - 新建或更新规则。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    pattern = str(body.get('pattern') or '').strip()
    description = str(body.get('description') or '').strip()
    if not name or not pattern:
        return error_response(_('名称与匹配规则不能为空'), 400)
    match_type = _parse_choice(body.get('match_type'), ('regex', 'contains'), 'regex')
    if match_type == 'regex':
        try:
            re.compile(pattern)
        except re.error as exc:
            return error_response(_('匹配规则不是有效的正则表达式：%(error)s') % {'error': str(exc)}, 400)
    pk = body.get('id')
    queryset = CommandBlacklist.objects.all()
    if pk:
        obj = queryset.filter(pk=pk).first()
        if not obj:
            return error_response(_('规则不存在'), 404)
    else:
        if queryset.filter(name=name).exists():
            return error_response(_('规则名称已存在'), 400)
        obj = CommandBlacklist(name=name)
    duplicate = queryset.filter(name=name).exclude(pk=obj.pk).exists()
    if duplicate:
        return error_response(_('规则名称已存在'), 400)
    obj.name = name
    obj.match_type = match_type
    obj.pattern = pattern
    obj.description = description
    obj.is_active = _parse_bool(body.get('is_active'), True)
    obj.save()
    return success_response({'id': obj.pk}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def command_blacklist_delete(request, pk):
    """POST|DELETE /api/ops/command-blacklist/<id>/delete/ - 删除规则。"""
    if request.method not in ('POST', 'DELETE'):
        return error_response('Method not allowed', 405)
    obj = CommandBlacklist.objects.filter(pk=pk).first()
    if not obj:
        return error_response(_('规则不存在'), 404)
    obj.delete()
    return success_response(msg=_('删除成功'))
