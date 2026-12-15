# -*- coding: utf-8 -*-
"""第三方监控平台集成视图。"""
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required, has_permission,
)
from django_layuix.rbac.views import error_response, success_response

from .common_views import (
    _code_exists, _parse_bool, _parse_pk, fmt_time, get_request_body,
)
from .models import MonitorPlatform

# ==================== 第三方监控平台集成 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def monitor_platform_list(request):
    """GET /api/ops/monitor/list/ - 监控平台配置列表。"""
    from django.db.models import Q

    queryset = MonitorPlatform.objects.all()
    category = request.GET.get('category', '').strip()
    if category:
        queryset = queryset.filter(category=category)
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(platform_type__icontains=keyword)
        )
    def serialize(row):
        return {
            'id': row.pk, 'name': row.name, 'code': row.code,
            'platform_type': row.platform_type, 'category': row.category,
            'url': row.url, 'health_path': row.health_path,
            'icon': row.icon, 'description': row.description,
            'is_active': row.is_active, 'sort': row.sort,
            'last_check_ok': row.last_check_ok,
            'last_check_at': fmt_time(row.last_check_at),
            'has_token': bool(row.auth_token),
        }
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
def monitor_platform_save(request):
    """POST /api/ops/monitor/save/ - 新建或更新监控平台。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('平台 ID 无效'), 400)
    # 新建与更新分别要求 add / edit 权限，避免只具备编辑权的用户新建平台。
    required = 'server:edit' if pk else 'server:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    fields = ('name', 'code', 'platform_type', 'category', 'url', 'health_path',
              'auth_token', 'icon', 'description', 'is_active', 'sort')
    data = {k: body[k] for k in fields if k in body}
    if not data.get('name') or not data.get('url'):
        return error_response(_('平台名称与访问地址不能为空'), 400)
    try:
        data['sort'] = int(data.get('sort') or 0)
    except (TypeError, ValueError):
        return error_response(_('排序值必须为整数'), 400)
    if 'is_active' in data:
        data['is_active'] = _parse_bool(data['is_active'], True)
    if 'code' in data and _code_exists(MonitorPlatform, data['code'], pk):
        return error_response(_('平台标识已存在'), 400)
    if pk:
        obj = MonitorPlatform.objects.filter(pk=pk).first()
        if not obj:
            return error_response(_('平台不存在'), 404)
        for k, v in data.items():
            # auth_token 空值/掩码表示保留原值
            if k == 'auth_token' and v in ('', '******'):
                continue
            setattr(obj, k, v)
        obj.save()
    else:
        obj = MonitorPlatform.objects.create(**data)
    return success_response({'id': obj.pk}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def monitor_platform_delete(request, pk):
    """DELETE /api/ops/monitor/<id>/delete/ - 删除监控平台配置。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    deleted, _deleted_objects = MonitorPlatform.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('平台不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def monitor_platform_check(request, pk):
    """POST /api/ops/monitor/<id>/check/ - 连通性探测。

    只发 GET 请求到用户配置的 URL + health_path，不执行脚本、不读取响应体以外的信息。
    """
    import httpx
    from django.utils import timezone
    from urllib.parse import urljoin

    row = MonitorPlatform.objects.filter(pk=pk).first()
    if not row:
        return error_response(_('平台不存在'), 404)
    if not row.health_path:
        return error_response(_('未配置健康检查路径'), 400)
    target = urljoin(row.url.rstrip('/') + '/', row.health_path.lstrip('/'))
    ok, detail = False, ''
    try:
        headers = {}
        if row.auth_token:
            headers['Authorization'] = 'Bearer ' + row.get_auth_token()
        # 复用消息推送的 SSRF 防护：校验协议/公网 IP 并把连接锁定到同一 IP。
        # 需要探测内网监控时，管理员显式配置 LAYUIX_MESSAGE_ALLOWED_HOSTS 白名单。
        from django_layuix.rbac.message_push import (
            MessagePushError, _pinned_request_url, _resolve_safe_ip,
        )
        _resolve_safe_ip(target)
        pinned_url, host, port = _pinned_request_url(target)
        request_headers = dict(headers)
        request_headers['Host'] = host if port in (80, 443) else '%s:%s' % (host, port)
        extensions = {'sni_hostname': host} if pinned_url.startswith('https://') else None
        monitor_timeout = get_int_setting('LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS', 10)
        with httpx.Client(timeout=monitor_timeout, follow_redirects=False) as client:
            resp = client.get(pinned_url, headers=request_headers, extensions=extensions)
            ok = 200 <= resp.status_code < 300
            detail = 'HTTP %s' % resp.status_code
    except Exception as exc:
        # 不回显 Authorization 等敏感信息，只保留异常类型与简要原因
        detail = '%s: %s' % (type(exc).__name__, str(exc)[:120])
    row.last_check_at = timezone.now()
    row.last_check_ok = ok
    row.save(update_fields=['last_check_at', 'last_check_ok', 'update_time'])
    return success_response({'ok': ok, 'detail': detail, 'target': target})
