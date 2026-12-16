# -*- coding: utf-8 -*-
"""SSH 操作审计日志视图：列表与详情。"""
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required,
)
from django_layuix.rbac.views import error_response, success_response

from .common_views import _visible_ssh_operation_logs, fmt_time

# ==================== SSH 审计日志 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def ssh_operation_log_list(request):
    """GET /api/ops/ssh-logs/ - SSH 操作审计日志（分页）。"""
    from .models import SshOperationLog

    queryset = _visible_ssh_operation_logs(
        SshOperationLog.objects.select_related('user', 'server').all(), request.user
    )
    batch_id = request.GET.get('batch_id', '').strip()
    if batch_id:
        queryset = queryset.filter(batch_id=batch_id)
    server_id = request.GET.get('server_id', '').strip()
    if server_id.isdigit():
        queryset = queryset.filter(server_id=int(server_id))
    success = request.GET.get('success', '')
    if success in ('0', '1'):
        queryset = queryset.filter(success=(success == '1'))
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(user__username__icontains=keyword)
            | Q(server__name__icontains=keyword)
            | Q(server_snapshot__icontains=keyword)
            | Q(command__icontains=keyword)
            | Q(output_excerpt__icontains=keyword)
            | Q(batch_id__icontains=keyword)
        )

    def serialize(log):
        return {
            'id': log.pk,
            'operator': log.user.username if log.user else '-',
            'server': log.server.name if log.server else log.server_snapshot,
            'command': log.command[:200],
            'exit_code': log.exit_code, 'success': log.success,
            'duration_ms': log.duration_ms, 'batch_id': log.batch_id,
            'source': log.source,
            'source_display': dict(SshOperationLog.SOURCE_CHOICES).get(log.source, log.source),
            'output_excerpt': log.output_excerpt[:200],
            'create_time': fmt_time(log.create_time),
        }
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def ssh_operation_log_detail(request, pk):
    """GET /api/ops/ssh-logs/<id>/ - 审计详情（返回存储的完整摘要）。"""
    from .models import SshOperationLog

    log = _visible_ssh_operation_logs(
        SshOperationLog.objects.select_related('user', 'server').all(), request.user
    ).filter(pk=pk).first()
    if not log:
        return error_response(_('审计记录不存在'), 404)
    return success_response({
        'id': log.pk,
        'operator': log.user.username if log.user else '-',
        'server': log.server.name if log.server else log.server_snapshot,
        'command': log.command,
        'exit_code': log.exit_code, 'success': log.success,
        'duration_ms': log.duration_ms, 'batch_id': log.batch_id,
        'source': log.source,
        'source_display': dict(SshOperationLog.SOURCE_CHOICES).get(log.source, log.source),
        'output_excerpt': log.output_excerpt,
        'create_time': fmt_time(log.create_time),
    })
