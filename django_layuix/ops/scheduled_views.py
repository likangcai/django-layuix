# -*- coding: utf-8 -*-
"""ARQ 定时任务视图：列表、新建/更新与删除。"""
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required, has_permission,
)
from django_layuix.rbac.scopes import apply_scope_filter, get_user_scope_nodes
from django_layuix.rbac.views import error_response, success_response

from .common_views import (
    _code_exists, _parse_bool, _parse_int, _parse_pk, _parse_version,
    _visible_scheduled_commands, fmt_time, get_request_body,
)
from .security import check_command_safety

# ==================== ARQ 定时任务 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def scheduled_command_list(request):
    """GET /api/ops/scheduled-commands/ - 定时任务列表。"""
    from .models import ScheduledCommand

    def serialize(s):
        return {
            'id': s.pk, 'name': s.name, 'code': s.code,
            'cron_expression': s.cron_expression, 'command': s.command,
            'server_ids': list(s.servers.values_list('pk', flat=True)),
            'timeout': s.timeout, 'is_active': s.is_active, 'version': s.version,
            'create_time': fmt_time(s.create_time),
            'last_run_at': fmt_time(s.last_run_at), 'description': s.description,
        }
    queryset = _visible_scheduled_commands(
        ScheduledCommand.objects.prefetch_related('servers').all(), request.user
    )
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(command__icontains=keyword) | Q(description__icontains=keyword)
        )
    is_active = request.GET.get('is_active', '')
    if is_active in ('0', '1'):
        queryset = queryset.filter(is_active=(is_active == '1'))
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
def scheduled_command_save(request):
    """POST /api/ops/scheduled-commands/save/ - 新建或更新定时任务。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import ScheduledCommand

    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('任务 ID 无效'), 400)
    required = 'server:edit' if pk else 'server:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    cron_expression = str(body.get('cron_expression') or '').strip()
    parts = cron_expression.split()
    if len(parts) != 5:
        return error_response(_('Cron 表达式必须为 5 段'), 400)
    # 用与实际调度相同的解析器校验全段，避免非法值导致 worker 启动失败
    try:
        from django_layuix.integrations.arq import parse_cron_field
        parse_cron_field(parts[0], 0, 59)
        parse_cron_field(parts[1], 0, 23)
        parse_cron_field(parts[2], 1, 31)
        parse_cron_field(parts[3], 1, 12)
        parse_cron_field(parts[4], 0, 7)
    except ValueError as exc:
        return error_response(_('Cron 表达式无效：%s') % exc, 400)
    command = str(body.get('command') or '').strip()
    if not command:
        return error_response(_('命令不能为空'), 400)
    reason = check_command_safety(command)
    if reason:
        return error_response(reason, 403)

    data = {
        'name': str(body.get('name') or '').strip(),
        'code': str(body.get('code') or '').strip(),
        'cron_expression': cron_expression, 'command': command,
        'timeout': _parse_int(body.get('timeout'), 30, 1, 300),
        'is_active': _parse_bool(body.get('is_active'), True),
        'description': str(body.get('description') or ''),
    }
    if not data['name'] or not data['code']:
        return error_response(_('名称与标识不能为空'), 400)
    if _code_exists(ScheduledCommand, data['code'], pk):
        return error_response(_('任务标识已存在'), 400)
    from .models import Server

    server_ids = body.get('server_ids') or []
    if not isinstance(server_ids, list):
        return error_response(_('服务器 ID 无效'), 400)
    parsed_ids = []
    for sid in server_ids:
        try:
            parsed_ids.append(int(sid))
        except (TypeError, ValueError):
            return error_response(_('服务器 ID 无效'), 400)
    servers = list(apply_scope_filter(
        Server.objects.filter(pk__in=parsed_ids, is_active=True), request.user
    ))
    if len(servers) != len(set(parsed_ids)):
        return error_response(_('服务器 ID 无效'), 400)
    with transaction.atomic():
        if pk:
            visible_ids = _visible_scheduled_commands(
                ScheduledCommand.objects.filter(pk=pk), request.user
            ).values_list('pk', flat=True)
            obj = ScheduledCommand.objects.select_for_update().filter(
                pk__in=visible_ids
            ).first()
            if not obj:
                return error_response(_('任务不存在'), 404)
            nodes = get_user_scope_nodes(request.user)
            if nodes is not None and obj.servers.exclude(
                scope_node__in=list(nodes)
            ).exists():
                return error_response(_('任务包含当前范围外的服务器，请联系管理员调整'), 403)
            expected_version = _parse_version(body.get('version'), obj.version)
            if expected_version is None:
                return error_response(_('版本号无效'), 400)
            if expected_version != obj.version:
                return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
            for k, v in data.items():
                setattr(obj, k, v)
            obj.version += 1
            obj.save()
        else:
            obj = ScheduledCommand.objects.create(**data)
        obj.servers.set(servers)
        version = obj.version
    return success_response({'id': obj.pk, 'version': version}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def scheduled_command_delete(request, pk):
    """DELETE /api/ops/scheduled-commands/<id>/delete/ - 删除定时任务。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from .models import ScheduledCommand

    task = _visible_scheduled_commands(
        ScheduledCommand.objects.filter(pk=pk), request.user
    ).first()
    if not task:
        return error_response(_('任务不存在'), 404)
    deleted_count, _deleted_objects = ScheduledCommand.objects.filter(pk=pk).delete()
    if not deleted_count:
        return error_response(_('任务不存在'), 404)
    return success_response(msg=_('删除成功'))
