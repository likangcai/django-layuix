# -*- coding: utf-8 -*-
"""SSH 凭据视图：列表、新建/更新与删除。"""
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required, has_permission,
)
from django_layuix.rbac.views import error_response, success_response

from .common_views import (
    _code_exists, _ensure_scope_allowed, _parse_bool, _parse_choice,
    _parse_pk, _parse_version, _visible_credentials, fmt_time, get_request_body,
)
from .models import Credential

# ==================== SSH 凭据管理 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def credential_list(request):
    """GET /api/ops/credentials/ - 凭据列表（敏感字段不回显）。"""
    def serialize(c):
        return {
            'id': c.pk, 'name': c.name, 'code': c.code, 'cred_type': c.cred_type,
            'scope_node': c.scope_node,
            'server_count': c.servers.count(),
            'is_active': c.is_active, 'description': c.description, 'version': c.version,
            'password_set': bool(c.password), 'private_key_set': bool(c.private_key),
            'create_time': fmt_time(c.create_time), 'update_time': fmt_time(c.update_time),
        }
    queryset = _visible_credentials(Credential.objects.all(), request.user)
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    cred_type = request.GET.get('cred_type', '').strip()
    if cred_type in dict(Credential.TYPE_CHOICES):
        queryset = queryset.filter(cred_type=cred_type)
    is_active = request.GET.get('is_active', '')
    if is_active in ('0', '1'):
        queryset = queryset.filter(is_active=(is_active == '1'))
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
def credential_save(request):
    """POST /api/ops/credentials/save/ - 新建或更新凭据。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('凭据 ID 无效'), 400)
    required = 'server:edit' if pk else 'server:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    if 'scope_node' in body and not _ensure_scope_allowed(request, body['scope_node']):
        return error_response(_('凭据范围节点不在允许范围内'), 403)
    if not pk and 'scope_node' not in body and not _ensure_scope_allowed(request, ''):
        return error_response(_('凭据范围节点不在允许范围内'), 403)
    data = {k: body[k] for k in ('name', 'code', 'cred_type', 'password',
                                 'private_key', 'description', 'scope_node',
                                 'is_active') if k in body}
    if not data.get('name') or not data.get('code'):
        return error_response(_('名称与标识不能为空'), 400)
    if 'cred_type' in data:
        data['cred_type'] = _parse_choice(data['cred_type'], ('password', 'key'), 'password')
    if 'is_active' in data:
        data['is_active'] = _parse_bool(data['is_active'], True)
    if _code_exists(Credential, data['code'], pk):
        return error_response(_('凭据标识已存在'), 400)

    def has_required_material(obj=None):
        cred_type = data.get('cred_type', obj.cred_type if obj else 'password')
        password = data.get('password')
        private_key = data.get('private_key')
        if password in (None, '', '******'):
            password = obj.password if obj else ''
        if private_key in (None, '', '******'):
            private_key = obj.private_key if obj else ''
        if cred_type == 'key':
            return bool(private_key)
        return True

    try:
        with transaction.atomic():
            if pk:
                obj = _visible_credentials(
                    Credential.objects.select_for_update(), request.user
                ).filter(pk=pk).first()
                if not obj:
                    return error_response(_('凭据不存在'), 404)
                expected_version = _parse_version(body.get('version'), obj.version)
                if expected_version is None:
                    return error_response(_('版本号无效'), 400)
                if expected_version != obj.version:
                    return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
                if not has_required_material(obj):
                    return error_response(_('密钥认证必须提供私钥'), 400)
                for k, v in data.items():
                    # 敏感字段：掩码或空值表示不修改，避免编辑其他字段时清空凭据
                    if k in ('password', 'private_key') and (v == '******' or v == ''):
                        continue
                    setattr(obj, k, v)
                obj.version += 1
                obj.save()
            else:
                if not has_required_material():
                    return error_response(_('密钥认证必须提供私钥'), 400)
                obj = Credential.objects.create(**data)
            version = obj.version
    except Exception:
        return error_response(_('保存凭据失败'), 500)
    return success_response({'id': obj.pk, 'version': version}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def credential_delete(request, pk):
    """DELETE /api/ops/credentials/<id>/delete/ - 删除凭据。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    deleted, _deleted_objects = _visible_credentials(
        Credential.objects.filter(pk=pk), request.user
    ).delete()
    if not deleted:
        return error_response(_('凭据不存在'), 404)
    return success_response(msg=_('删除成功'))
