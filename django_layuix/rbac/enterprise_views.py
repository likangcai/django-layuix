# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : enterprise_views.py
# -----------------------------
"""企业版 API：租户、OAuth2、插件工具链、ABAC 调试、SPA 路由与批量任务。"""
import hashlib
import secrets
import time
from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from django_layuix.templatetags.sidebar_menu import MENU_PATH_MAP

from .enterprise import (
    can_access_tenant, get_active_tenant, get_active_tenant_id,
    hash_client_secret, issue_oauth2_token_pair, multi_tenant_enabled,
    resolve_oauth2_access_token, revoke_oauth2_token, switch_tenant,
    user_tenant_ids, verify_client_secret,
)
from .models import (
    BatchTask, OAuth2AuthorizationCode, OAuth2Client,
    PluginConfig, Tenant, TenantMembership,
)
from .views import (
    api_login_required, api_permission_required, error_response,
    get_request_body, paginate_queryset, success_response,
)


def _tenant_payload(row):
    return {
        'id': row.pk, 'name': row.name, 'code': row.code,
        'description': row.description, 'status': bool(row.status),
    }


# ==================== 多租户 ====================

@csrf_exempt
@api_login_required
def tenant_list(request):
    """GET /tenants/ - 当前用户可访问租户列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    queryset = Tenant.objects.filter(
        memberships__user=request.user, memberships__status=True, status=True
    ).order_by('id').distinct()
    return success_response(paginate_queryset(queryset, request, _tenant_payload))


@csrf_exempt
@api_login_required
def tenant_current(request):
    """GET /tenants/current/ - 当前租户。"""
    tenant = get_active_tenant(request=request, user=request.user)
    return success_response({
        'enabled': multi_tenant_enabled(),
        'tenant': _tenant_payload(tenant) if tenant else None,
        'available': user_tenant_ids(request.user),
    })


@csrf_exempt
@api_login_required
def tenant_switch(request):
    """POST /tenants/switch/ - 切换当前租户。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    try:
        tenant_id = int(body.get('tenant_id') or 0)
    except (TypeError, ValueError):
        return error_response('租户 ID 无效', 400)
    if not can_access_tenant(request.user, tenant_id):
        return error_response('无权访问该租户', 403)
    tenant = switch_tenant(request, tenant_id)
    if not tenant:
        return error_response('租户不存在或已停用', 404)
    return success_response(_tenant_payload(tenant), msg='租户已切换')


@csrf_exempt
@api_login_required
@api_permission_required('tenant:manage')
def tenant_manage(request):
    """POST /tenants/manage/ - 创建或更新租户。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    tenant_id = body.get('id')
    code = str(body.get('code') or '').strip()
    name = str(body.get('name') or '').strip()
    if not code or not name:
        return error_response('租户编码和名称不能为空', 400)
    if tenant_id:
        tenant = Tenant.objects.filter(pk=tenant_id).first()
        if not tenant:
            return error_response('记录不存在', 404)
        tenant.code = code
        tenant.name = name
        tenant.description = str(body.get('description') or '')[:500]
        tenant.status = body.get('status', True) not in (False, 0, '0', 'false')
        tenant.save(update_fields=['code', 'name', 'description', 'status', 'update_time'])
    else:
        tenant, created = Tenant.objects.get_or_create(
            code=code, defaults={
                'name': name,
                'description': str(body.get('description') or '')[:500],
            },
        )
        if not created:
            return error_response('租户编码已存在', 400)
    return success_response(_tenant_payload(tenant))


# ==================== OAuth2 最小服务端 ====================

@csrf_exempt
@api_login_required
def oauth2_authorize(request):
    """POST /oauth2/authorize/ - 签发授权码（支持 PKCE S256）。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    client_id = str(body.get('client_id') or '').strip()
    client = OAuth2Client.objects.filter(client_id=client_id, status=True).first()
    if not client:
        return error_response('客户端不存在', 404)
    redirect_uri = str(body.get('redirect_uri') or '').strip()
    allowed_uris = client.redirect_uris or []
    if allowed_uris and redirect_uri not in allowed_uris:
        return error_response('回调地址未注册', 400)
    code = secrets.token_urlsafe(32)
    OAuth2AuthorizationCode.objects.create(
        code=code, client=client, user=request.user,
        redirect_uri=redirect_uri,
        scopes=[s for s in str(body.get('scope') or '').split() if s],
        code_challenge=str(body.get('code_challenge') or ''),
        code_challenge_method=str(body.get('code_challenge_method') or ''),
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    return success_response({
        'code': code,
        'state': body.get('state') or '',
        'redirect_uri': redirect_uri,
    })


@csrf_exempt
def oauth2_token(request):
    """POST /oauth2/token/ - authorization_code / client_credentials / refresh_token。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    grant_type = str(body.get('grant_type') or '').strip()
    client_id = str(body.get('client_id') or '').strip()
    client_secret = str(body.get('client_secret') or '').strip()
    client = OAuth2Client.objects.filter(client_id=client_id, status=True).first()
    if not client or not verify_client_secret(client, client_secret):
        return error_response('客户端认证失败', 401)

    if grant_type == 'authorization_code':
        code_row = OAuth2AuthorizationCode.objects.filter(
            code=str(body.get('code') or ''), client=client, used_at__isnull=True
        ).first()
        if not code_row or code_row.expires_at < timezone.now():
            return error_response('授权码无效或已过期', 400)
        if code_row.code_challenge:
            verifier = str(body.get('code_verifier') or '')
            digest = hashlib.sha256(verifier.encode()).digest()
            challenge = __import__('base64').urlsafe_b64encode(digest).decode().rstrip('=')
            if challenge != code_row.code_challenge:
                return error_response('PKCE 校验失败', 400)
        code_row.used_at = timezone.now()
        code_row.save(update_fields=['used_at'])
        result = issue_oauth2_token_pair(
            client, user=code_row.user, scopes=code_row.scopes,
            tenant_id=get_active_tenant_id(user=code_row.user),
        )
        return success_response(result)

    if grant_type == 'client_credentials':
        result = issue_oauth2_token_pair(
            client, user=None,
            scopes=[s for s in str(body.get('scope') or '').split() if s],
        )
        return success_response(result)

    if grant_type == 'refresh_token':
        parts = str(body.get('refresh_token') or '').split('.')
        try:
            import base64
            payload = __import__('json').loads(base64.urlsafe_b64decode(parts[1] + '===').decode())
        except Exception:
            return error_response('刷新令牌无效', 400)
        record = OAuth2Token.objects.filter(
            refresh_jti=payload.get('jti'), client=client, revoked_at__isnull=True
        ).first()
        if not record or record.refresh_expires_at < timezone.now():
            return error_response('刷新令牌无效或已过期', 400)
        record.revoked_at = timezone.now()
        record.save(update_fields=['revoked_at'])
        result = issue_oauth2_token_pair(
            client, user=record.user, scopes=record.scopes,
            tenant_id=get_active_tenant_id(user=record.user),
        )
        return success_response(result)

    return error_response('不支持的 grant_type', 400)


@csrf_exempt
def oauth2_userinfo(request):
    """GET|POST /oauth2/userinfo/ - OAuth2 令牌用户信息。"""
    if request.method not in ('GET', 'POST'):
        return error_response('Method not allowed', 405)
    auth = request.META.get('HTTP_AUTHORIZATION', '')
    token = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
    token = token or request.GET.get('access_token') or get_request_body(request).get('access_token', '')
    record, payload = resolve_oauth2_access_token(token)
    if not record:
        return error_response('令牌无效', 401)
    user = record.user
    data = {
        'sub': payload.get('sub') or payload.get('client_id'),
        'client_id': payload.get('client_id'),
        'scope': payload.get('scope', ''),
        'tenant_id': payload.get('tenant_id'),
    }
    if user:
        data.update({
            'user_id': user.pk, 'username': user.username,
            'nickname': getattr(user, 'nickname', ''),
        })
    return success_response(data)


@csrf_exempt
def oauth2_revoke(request):
    """POST /oauth2/revoke/ - 撤销 OAuth2 令牌。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    ok = revoke_oauth2_token(body.get('token'))
    return success_response({'revoked': ok})


# ==================== 任意颜色主题 ====================

@csrf_exempt
@api_login_required
@api_permission_required('theme:view')
def custom_theme(request):
    """GET|POST /theme/custom/ - 读取、保存或重置当前用户自定义主题。"""
    from .custom_theme import (
        DEFAULT_THEME, build_theme_css, normalize_theme,
        theme_variables_for_frontend,
    )

    user = request.user
    if request.method == 'GET':
        variables = normalize_theme(getattr(user, 'custom_theme', None))
        return success_response({
            'variables': variables,
            'defaults': DEFAULT_THEME,
            'cssVariables': theme_variables_for_frontend(variables),
            'css': build_theme_css(variables),
        })
    if request.method == 'POST':
        body = get_request_body(request)
        if body.get('action') == 'reset':
            variables = dict(DEFAULT_THEME)
        else:
            payload = body.get('variables')
            if not isinstance(payload, dict):
                payload = body
            variables = normalize_theme(payload)
        user.custom_theme = variables
        user.save(update_fields=['custom_theme'])
        return success_response({
            'variables': variables,
            'cssVariables': theme_variables_for_frontend(variables),
            'css': build_theme_css(variables),
        }, msg='主题已保存')
    return error_response('Method not allowed', 405)


# ==================== 插件工具链 ====================

@csrf_exempt
@api_login_required
@api_permission_required('plugin:view')
def plugin_config_get(request, plugin_key):
    """GET /plugins/<key>/config/ - 读取插件配置（敏感值脱敏）。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    row = PluginConfig.objects.filter(plugin_key=plugin_key).first()
    if not row:
        return success_response({'plugin_key': plugin_key, 'config': {}, 'enabled': True})
    from .views import _merge_masked_config
    return success_response({
        'plugin_key': row.plugin_key,
        'config': _merge_masked_config(row.config, {'token': '******'} if row.config.get('token') else {}),
        'enabled': row.enabled,
    })


@csrf_exempt
@api_login_required
@api_permission_required('plugin:edit')
def plugin_config_save(request, plugin_key):
    """GET|POST /plugins/<key>/config/ - 读取或保存插件配置。"""
    if request.method == 'GET':
        return plugin_config_get(request, plugin_key)
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    config = body.get('config')
    if not isinstance(config, dict):
        return error_response('配置必须是 JSON 对象', 400)
    row, _created = PluginConfig.objects.update_or_create(
        plugin_key=plugin_key,
        defaults={
            'config': config,
            'enabled': body.get('enabled', True) not in (False, 0, '0', 'false'),
        },
    )
    return success_response({
        'plugin_key': row.plugin_key, 'config': row.config, 'enabled': row.enabled,
    })


@csrf_exempt
@api_login_required
@api_permission_required('plugin:edit')
def plugin_reload(request, plugin_key):
    """POST /plugins/<key>/reload/ - 注册表级重载插件（禁用后启用，不替换模块代码）。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .plugins import set_plugin_active

    set_plugin_active(plugin_key, False)
    ok = set_plugin_active(plugin_key, True)
    if not ok:
        return error_response('插件重载失败', 400)
    return success_response({'plugin_key': plugin_key, 'reloaded': True})


@csrf_exempt
@api_login_required
@api_permission_required('plugin:edit')
def plugin_unload(request, plugin_key):
    """POST /plugins/<key>/unload/ - 注册表级卸载插件（不替换 Python 模块代码）。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .plugins import set_plugin_active, unregister_plugin

    set_plugin_active(plugin_key, False)
    ok = unregister_plugin(plugin_key)
    if not ok:
        return error_response('插件卸载失败', 400)
    return success_response({'plugin_key': plugin_key, 'unloaded': True})


# ==================== ABAC / SPA / 批量任务 ====================

@csrf_exempt
@api_login_required
@api_permission_required('abac:view')
def abac_debug(request):
    """POST /abac/debug/ - 策略模拟与命中日志。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .abac import get_abac_hit_log, simulate_policy

    body = get_request_body(request)
    result = simulate_policy(
        body.get('expression'), body.get('context') or {},
        decision=body.get('decision', 'permit'),
    )
    return success_response({'result': result, 'hits': get_abac_hit_log()[-20:]})


@csrf_exempt
@api_login_required
def current_user_routes(request):
    """GET /current-user/routes/ - 生成 Vue Router 可用动态路由。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from .engine import visible_menu_queryset

    rows = visible_menu_queryset(request.user, scope='frontend').order_by('sort', 'id')
    routes = []
    for row in rows:
        if row.menu_type == 3:
            continue
        path = MENU_PATH_MAP.get(row.path, row.path) or '/blank'
        routes.append({
            'path': path,
            'name': row.name_en or row.name,
            'component': row.component or 'Layout',
            'meta': {
                'title': row.get_name_by_lang(),
                'icon': row.icon,
                'permission': row.permission,
            },
        })
    return success_response({'routes': routes})


@csrf_exempt
@api_login_required
@api_permission_required('batch:view')
def batch_task_list(request):
    """GET /batch-tasks/ - 批量任务进度列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    queryset = BatchTask.objects.all()
    status = request.GET.get('status')
    if status:
        queryset = queryset.filter(status=status)
    return success_response(paginate_queryset(queryset, request, lambda row: {
        'task_key': row.task_key, 'name': row.name, 'status': row.status,
        'total': row.total, 'completed': row.completed, 'percent': row.percent,
        'message': row.message, 'update_time': row.update_time.isoformat(),
    }))


@csrf_exempt
@api_login_required
@api_permission_required('batch:edit')
def batch_task_update(request):
    """POST /batch-tasks/update/ - 创建或更新批量任务进度。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    task_key = str(body.get('task_key') or '').strip()
    if not task_key:
        return error_response('任务标识不能为空', 400)
    defaults = {
        'name': str(body.get('name') or task_key)[:200],
        'status': str(body.get('status') or 'running')[:20],
        'total': int(body.get('total') or 0),
        'completed': int(body.get('completed') or 0),
        'message': str(body.get('message') or '')[:500],
        'owner': request.user,
    }
    total = defaults['total']
    defaults['percent'] = int(body.get('percent') or ((defaults['completed'] * 100 // total) if total else 0))
    row, _created = BatchTask.objects.update_or_create(task_key=task_key, defaults=defaults)
    return success_response({
        'task_key': row.task_key, 'status': row.status,
        'percent': row.percent, 'message': row.message,
    })
