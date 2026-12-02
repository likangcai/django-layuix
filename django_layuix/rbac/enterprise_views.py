# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : enterprise_views.py
# -----------------------------
"""企业版 API：租户、OAuth2、插件工具链、ABAC 调试、SPA 路由与批量任务。"""
import hashlib
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from django_layuix.templatetags.sidebar_menu import MENU_PATH_MAP

from .enterprise import (
    OAUTH2_GRANT_AUTHORIZATION_CODE, OAUTH2_GRANT_CLIENT_CREDENTIALS,
    OAUTH2_GRANT_DEVICE_CODE, OAUTH2_GRANT_IMPLICIT, OAUTH2_GRANT_PASSWORD,
    OAUTH2_GRANT_REFRESH_TOKEN, OAUTH2_SUPPORTED_RESPONSE_TYPES,
    authenticate_oauth2_client, authenticate_oauth2_password,
    can_access_tenant, confirm_oauth2_device_code,
    consume_oauth2_authorization_code, create_oauth2_authorization_code,
    create_oauth2_device_code, get_active_tenant, get_active_tenant_id,
    hash_client_secret,
    introspect_oauth2_token, issue_oauth2_token_pair, multi_tenant_enabled,
    has_openid_scope, issue_oidc_id_token,
    normalize_oauth2_pkce, normalize_oauth2_response_type,
    normalize_oauth2_scope, oauth2_param,
    poll_oauth2_device_code, resolve_oauth2_access_token,
    resolve_oauth2_refresh_token, revoke_oauth2_token, switch_tenant,
    user_tenant_ids, validate_oauth2_grant, validate_oauth2_redirect_uri,
    validate_oauth2_response_type, validate_oauth2_scope,
)
from . import oidc
from .models import (
    BatchTask, OAuth2Client, PluginConfig, Tenant, TenantMembership,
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


# ==================== 完整 OAuth2 服务端 ====================

def _oauth2_json(data, status=200, headers=None):
    """OAuth2 专用端点标准 JSON 响应，统一附带防缓存头。"""
    response = JsonResponse(data, status=status, json_dumps_params={'ensure_ascii': False})
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'
    for key, value in (headers or {}).items():
        response[key] = value
    return response


def _oauth2_redirect(uri, params, fragment=False):
    """构造带 query/fragment 参数的 302 回调地址。"""
    parsed = urlparse(uri)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if fragment:
        extra = dict(parse_qsl(parsed.fragment, keep_blank_values=True))
        extra.update(params)
        new_query = urlencode(query)
        new_fragment = urlencode(extra)
    else:
        query.update(params)
        new_query = urlencode(query)
        new_fragment = parsed.fragment
    location = urlunparse((
        parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, new_fragment
    ))
    response = HttpResponseRedirect(location)
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'
    return response


def _oauth2_error(error, description=None, status=400, headers=None,
                  redirect_uri=None, state=None, fragment=False):
    """OAuth2 RFC 标准错误响应；有可信 redirect_uri 时按回调约定返回。"""
    headers = dict(headers or {})
    if error == 'invalid_client':
        headers.setdefault('WWW-Authenticate', 'Basic realm="oauth2"')
    if redirect_uri:
        params = {'error': error}
        if description:
            params['error_description'] = description
        if state:
            params['state'] = state
        return _oauth2_redirect(redirect_uri, params, fragment=fragment)
    data = {'error': error}
    if description:
        data['error_description'] = description
    return _oauth2_json(data, status=status, headers=headers)


@csrf_exempt
@api_login_required
def oauth2_authorize(request):
    """GET|POST /oauth2/authorize/ - 授权端点；GET 302 回调，POST JSON 兼容旧调用。"""
    if request.method not in ('GET', 'POST'):
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    params = request.GET if request.method == 'GET' else get_request_body(request)
    response_type = normalize_oauth2_response_type(
        oauth2_param(params, 'response_type') or 'code'
    )
    client_id = oauth2_param(params, 'client_id')
    redirect_uri = oauth2_param(params, 'redirect_uri')
    state = oauth2_param(params, 'state')
    client = OAuth2Client.objects.filter(client_id=client_id, status=True).first()
    if not client:
        return _oauth2_error('invalid_client', 'Client not found', status=401)
    if not validate_oauth2_redirect_uri(client, redirect_uri):
        return _oauth2_error('invalid_request', 'Invalid redirect_uri')
    scopes = normalize_oauth2_scope(oauth2_param(params, 'scope'))
    response_parts = response_type.split()
    wants_id_token = 'id_token' in response_parts
    wants_access_token = 'token' in response_parts
    openid_requested = has_openid_scope(scopes)
    use_fragment = wants_access_token or wants_id_token
    # 非 openid 的 id_token 响应类型按旧约定拒绝，错误仍走 query，避免回归。
    if wants_id_token and not openid_requested:
        return _oauth2_error(
            'unsupported_response_type', 'id_token requires openid scope',
            redirect_uri=redirect_uri, state=state,
        )
    if (response_type not in OAUTH2_SUPPORTED_RESPONSE_TYPES
            or not validate_oauth2_response_type(client, response_type)):
        return _oauth2_error(
            'unsupported_response_type', 'Unsupported response_type',
            redirect_uri=redirect_uri, state=state, fragment=use_fragment,
        )
    if not validate_oauth2_scope(client, scopes):
        return _oauth2_error(
            'invalid_scope', 'Requested scope exceeds client scope',
            redirect_uri=redirect_uri, state=state, fragment=use_fragment,
        )
    challenge = oauth2_param(params, 'code_challenge')
    method = normalize_oauth2_pkce(
        challenge, oauth2_param(params, 'code_challenge_method')
    )
    if method is None:
        return _oauth2_error(
            'invalid_request', 'Unsupported PKCE method',
            redirect_uri=redirect_uri, state=state, fragment=use_fragment,
        )

    nonce = oauth2_param(params, 'nonce')
    if response_type == 'code':
        row = create_oauth2_authorization_code(
            client, request.user, redirect_uri, scopes, challenge, method, nonce=nonce
        )
        payload = {'code': row.code, 'redirect_uri': redirect_uri}
        if state:
            payload['state'] = state
        if request.method == 'GET':
            return _oauth2_redirect(redirect_uri, payload)
        return _oauth2_json(payload)

    tenant_id = get_active_tenant_id(request=request, user=request.user)
    if response_type == 'id_token':
        callback_params = {
            'id_token': issue_oidc_id_token(
                client, user=request.user, scopes=scopes, nonce=nonce,
                auth_time=timezone.now(), tenant_id=tenant_id,
                issuer=oidc.resolve_issuer(request),
            ),
        }
    else:
        result = issue_oauth2_token_pair(
            client, user=request.user, scopes=scopes, tenant_id=tenant_id,
            include_refresh=False, grant_type=OAUTH2_GRANT_IMPLICIT,
        )
        callback_params = dict(result)
        if wants_id_token:
            callback_params['id_token'] = issue_oidc_id_token(
                client, user=request.user, scopes=scopes, nonce=nonce,
                access_token=result.get('access_token', ''),
                auth_time=timezone.now(), tenant_id=tenant_id,
                issuer=oidc.resolve_issuer(request),
            )
    if state:
        callback_params['state'] = state
    if request.method == 'GET':
        return _oauth2_redirect(redirect_uri, callback_params, fragment=True)
    return _oauth2_json(callback_params)


@csrf_exempt
def oauth2_token(request):
    """POST /oauth2/token/ - 支持全部已启用 grant_type。"""
    if request.method != 'POST':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    body = get_request_body(request)
    grant_type = oauth2_param(body, 'grant_type')
    client, error_description = authenticate_oauth2_client(request, body)
    if not client:
        return _oauth2_error('invalid_client', error_description, status=401)
    if not validate_oauth2_grant(client, grant_type):
        return _oauth2_error('unauthorized_client', 'Grant type not allowed for client')

    if grant_type == OAUTH2_GRANT_AUTHORIZATION_CODE:
        row, error_description = consume_oauth2_authorization_code(
            oauth2_param(body, 'code'), client,
            oauth2_param(body, 'redirect_uri'), oauth2_param(body, 'code_verifier'),
        )
        if not row:
            return _oauth2_error('invalid_grant', error_description)
        result = issue_oauth2_token_pair(
            client, user=row.user, scopes=row.scopes,
            tenant_id=get_active_tenant_id(user=row.user),
            grant_type=grant_type,
        )
        if has_openid_scope(row.scopes):
            code_value = oauth2_param(body, 'code')
            result['id_token'] = issue_oidc_id_token(
                client, user=row.user, scopes=row.scopes, nonce=row.nonce,
                access_token=result['access_token'], code=code_value,
                auth_time=row.create_time or timezone.now(),
                tenant_id=get_active_tenant_id(user=row.user),
                issuer=oidc.resolve_issuer(request),
            )
        return _oauth2_json(result)

    if grant_type == OAUTH2_GRANT_CLIENT_CREDENTIALS:
        scopes = normalize_oauth2_scope(oauth2_param(body, 'scope'))
        if not validate_oauth2_scope(client, scopes):
            return _oauth2_error('invalid_scope', 'Requested scope exceeds client scope')
        result = issue_oauth2_token_pair(
            client, user=None, scopes=scopes, grant_type=grant_type,
        )
        return _oauth2_json(result)

    if grant_type == OAUTH2_GRANT_PASSWORD:
        user = authenticate_oauth2_password(
            request, oauth2_param(body, 'username'), oauth2_param(body, 'password')
        )
        if not user:
            return _oauth2_error('invalid_grant', 'Invalid resource owner credentials')
        scopes = normalize_oauth2_scope(oauth2_param(body, 'scope'))
        if not validate_oauth2_scope(client, scopes):
            return _oauth2_error('invalid_scope', 'Requested scope exceeds client scope')
        result = issue_oauth2_token_pair(
            client, user=user, scopes=scopes,
            tenant_id=get_active_tenant_id(user=user), grant_type=grant_type,
        )
        return _oauth2_json(result)

    if grant_type == OAUTH2_GRANT_REFRESH_TOKEN:
        record, payload = resolve_oauth2_refresh_token(
            oauth2_param(body, 'refresh_token'), client=client
        )
        if not record:
            return _oauth2_error('invalid_grant', 'Invalid refresh token')
        scopes = normalize_oauth2_scope(
            oauth2_param(body, 'scope') or ' '.join(record.scopes or [])
        )
        if not validate_oauth2_scope(client, scopes) or not all(
            scope in (record.scopes or []) for scope in scopes
        ):
            return _oauth2_error('invalid_scope', 'Requested scope exceeds original grant')
        result = issue_oauth2_token_pair(
            client, user=record.user, scopes=scopes,
            tenant_id=get_active_tenant_id(user=record.user),
            family_id=payload.get('family_id'), grant_type=grant_type,
        )
        record.revoked_at = timezone.now()
        record.save(update_fields=['revoked_at'])
        return _oauth2_json(result)

    if grant_type == OAUTH2_GRANT_DEVICE_CODE:
        row, error_description = poll_oauth2_device_code(
            client, oauth2_param(body, 'device_code')
        )
        if not row:
            return _oauth2_error(error_description, error_description)
        result = issue_oauth2_token_pair(
            client, user=row.user, scopes=row.scopes,
            tenant_id=get_active_tenant_id(user=row.user), grant_type=grant_type,
        )
        return _oauth2_json(result)

    return _oauth2_error('unsupported_grant_type', 'Unsupported grant_type')


@csrf_exempt
def oauth2_userinfo(request):
    """GET|POST /oauth2/userinfo/ - OAuth2 令牌用户信息。"""
    if request.method not in ('GET', 'POST'):
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    auth = request.META.get('HTTP_AUTHORIZATION', '')
    token = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
    token = token or oauth2_param(request.GET, 'access_token')
    token = token or oauth2_param(get_request_body(request), 'access_token')
    record, payload = resolve_oauth2_access_token(token)
    if not record:
        return _oauth2_error(
            'invalid_token', 'Invalid access token', status=401,
            headers={'WWW-Authenticate': 'Bearer realm="oauth2", error="invalid_token"'},
        )
    data = {
        'sub': payload.get('sub') or payload.get('client_id'),
        'client_id': payload.get('client_id'),
        'scope': payload.get('scope', ''),
        'tenant_id': payload.get('tenant_id'),
    }
    user = record.user
    if user:
        data.update({
            'user_id': user.pk, 'username': user.username,
            'nickname': getattr(user, 'nickname', ''),
        })
    return _oauth2_json(data)


@csrf_exempt
def oauth2_introspect(request):
    """POST /oauth2/introspect/ - RFC 7662 令牌自省。"""
    if request.method != 'POST':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    body = get_request_body(request)
    client, error_description = authenticate_oauth2_client(request, body)
    if not client:
        return _oauth2_error('invalid_client', error_description, status=401)
    token = oauth2_param(body, 'token')
    hint = oauth2_param(body, 'token_type_hint')
    return _oauth2_json(introspect_oauth2_token(token, client=client, token_type_hint=hint))


@csrf_exempt
def oauth2_revoke(request):
    """POST /oauth2/revoke/ - RFC 7009 撤销，成功返回 200 空响应体。"""
    if request.method != 'POST':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    body = get_request_body(request)
    client, error_description = authenticate_oauth2_client(request, body)
    if not client:
        return _oauth2_error('invalid_client', error_description, status=401)
    revoke_oauth2_token(
        oauth2_param(body, 'token'), client=client,
        token_type_hint=oauth2_param(body, 'token_type_hint'),
    )
    response = HttpResponse(status=200)
    response['Cache-Control'] = 'no-store'
    response['Pragma'] = 'no-cache'
    return response


@csrf_exempt
def oauth2_device_authorize(request):
    """POST /oauth2/device_authorize/ - RFC 8628 设备授权请求。"""
    if request.method != 'POST':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    body = get_request_body(request)
    client, error_description = authenticate_oauth2_client(request, body)
    if not client:
        return _oauth2_error('invalid_client', error_description, status=401)
    if not validate_oauth2_grant(client, OAUTH2_GRANT_DEVICE_CODE):
        return _oauth2_error('unauthorized_client', 'Grant type not allowed for client')
    scopes = normalize_oauth2_scope(oauth2_param(body, 'scope'))
    if not validate_oauth2_scope(client, scopes):
        return _oauth2_error('invalid_scope', 'Requested scope exceeds client scope')
    verification_uri = oauth2_param(body, 'verification_uri') or request.build_absolute_uri(
        '/admin/api/rbac/oauth2/device/confirm/'
    )
    try:
        interval = int(oauth2_param(body, 'interval') or 5)
    except (TypeError, ValueError):
        return _oauth2_error('invalid_request', 'Invalid interval')
    row = create_oauth2_device_code(
        client, scopes, verification_uri, interval=interval,
    )
    separator = '&' if '?' in verification_uri else '?'
    return _oauth2_json({
        'device_code': row.device_code,
        'user_code': row.user_code,
        'verification_uri': row.verification_uri,
        'verification_uri_complete': '%s%suser_code=%s' % (
            row.verification_uri, separator, row.user_code,
        ),
        'expires_in': max(0, int((row.expires_at - timezone.now()).total_seconds())),
        'interval': row.interval,
    })


@csrf_exempt
@api_login_required
def oauth2_device_confirm(request):
    """POST /oauth2/device/confirm/ - 登录用户确认或拒绝设备授权。"""
    if request.method != 'POST':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    body = get_request_body(request)
    action = oauth2_param(body, 'action') or 'approve'
    approved = action.lower() not in ('deny', 'denied', 'reject', 'rejects')
    row, error_description = confirm_oauth2_device_code(
        oauth2_param(body, 'user_code'), request.user, approved=approved
    )
    if not row:
        return _oauth2_error(error_description, error_description)
    return _oauth2_json({
        'status': row.status,
        'user_code': row.user_code,
        'client_id': row.client_id,
        'scope': ' '.join(row.scopes or []),
    })


# ==================== OpenID Connect ====================

def oidc_discovery(request):
    """GET /oidc/.well-known/openid-configuration - 公开 OIDC discovery 文档。"""
    if request.method != 'GET':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    issuer = oidc.resolve_issuer(request)
    metadata = {
        'issuer': issuer,
        'authorization_endpoint': request.build_absolute_uri(
            '/admin/api/rbac/oauth2/authorize/'
        ),
        'token_endpoint': request.build_absolute_uri('/admin/api/rbac/oauth2/token/'),
        'userinfo_endpoint': request.build_absolute_uri('/admin/api/rbac/oauth2/userinfo/'),
        'jwks_uri': request.build_absolute_uri(oidc.jwks_uri(issuer)),
        'revocation_endpoint': request.build_absolute_uri('/admin/api/rbac/oauth2/revoke/'),
        'introspection_endpoint': request.build_absolute_uri(
            '/admin/api/rbac/oauth2/introspect/'
        ),
        'device_authorization_endpoint': request.build_absolute_uri(
            '/admin/api/rbac/oauth2/device_authorize/'
        ),
        'response_types_supported': list(OAUTH2_SUPPORTED_RESPONSE_TYPES),
        'grant_types_supported': [
            'authorization_code', 'implicit', 'client_credentials', 'password',
            'refresh_token', 'urn:ietf:params:oauth:grant-type:device_code',
        ],
        'subject_types_supported': ['public'],
        'id_token_signing_alg_values_supported': ['RS256'],
        'scopes_supported': ['openid', 'profile', 'email', 'read', 'write'],
        'token_endpoint_auth_methods_supported': [
            'client_secret_basic', 'client_secret_post', 'none',
        ],
        'claims_supported': [
            'iss', 'sub', 'aud', 'exp', 'iat', 'auth_time', 'nonce',
            'at_hash', 'c_hash', 'preferred_username', 'name', 'email', 'tenant_id',
        ],
        'code_challenge_methods_supported': ['plain', 'S256'],
    }
    return _oauth2_json(metadata)


def oidc_jwks(request):
    """GET /oidc/jwks.json - 公开 JWKS，仅包含公钥字段。"""
    if request.method != 'GET':
        return _oauth2_error('invalid_request', 'Method not allowed', status=405)
    return _oauth2_json(oidc.build_jwks())


@csrf_exempt
@api_login_required
@api_permission_required('oidc:manage')
def oidc_settings(request):
    """GET /oidc/settings/ - OIDC 配置与密钥摘要，需要 oidc:manage。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    issuer = oidc.resolve_issuer(request)
    key = oidc.ensure_active_signing_key()
    keys = [
        oidc.public_key_payload(row)
        for row in oidc.OAuth2SigningKey.objects.all().order_by('-create_time', '-id')
    ]
    return success_response({
        'issuer': issuer,
        'discovery_url': oidc.discovery_url(issuer),
        'jwks_uri': oidc.jwks_uri(issuer),
        'active_kid': key.kid,
        'active_algorithm': key.algorithm,
        'keys': keys,
    })


@csrf_exempt
@api_login_required
@api_permission_required('oidc:manage')
def oidc_rotate_key(request):
    """POST /oidc/keys/rotate/ - 轮换 RS256 签名密钥，需要 oidc:manage。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    key = oidc.rotate_signing_key()
    return success_response(oidc.public_key_payload(key), msg='OIDC 签名密钥已轮换')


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
    """POST /plugins/<key>/reload/ - 代码级重载；旧插件回退到启停重载。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .plugin_loader import is_code_loaded, reload_plugin_code
    from .plugins import set_plugin_active

    if is_code_loaded(plugin_key):
        try:
            reload_plugin_code(plugin_key)
        except Exception as exc:
            return error_response('插件代码重载失败：%s' % exc, 400)
        return success_response({
            'plugin_key': plugin_key, 'reloaded': True,
            'code_reloaded': True, 'requires_restart': False,
        })

    set_plugin_active(plugin_key, False)
    ok = set_plugin_active(plugin_key, True)
    if not ok:
        return error_response('插件重载失败', 400)
    return success_response({
        'plugin_key': plugin_key, 'reloaded': True,
        'code_reloaded': False, 'requires_restart': False,
    })


@csrf_exempt
@api_login_required
@api_permission_required('plugin:edit')
def plugin_unload(request, plugin_key):
    """POST /plugins/<key>/unload/ - 完整卸载代码、URL、菜单与注册行。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .plugins import full_unload_plugin

    result, error = full_unload_plugin(plugin_key)
    if error:
        if result and result.get('dependents'):
            return JsonResponse({'code': 400, 'msg': error, 'data': result}, status=400)
        return error_response(error, 400)
    return success_response(result)


@csrf_exempt
@api_login_required
@api_permission_required('plugin:edit')
def plugin_install(request):
    """POST /plugins/install/ - 安装并热加载插件，可选通过 pip 安装包。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .plugins import install_plugin

    body = get_request_body(request)
    key = str(body.get('key') or '').strip()
    module_path = str(body.get('module_path') or '').strip()
    package = body.get('package')
    package = str(package).strip() if package else None
    data, error = install_plugin(key, module_path, package=package)
    if error:
        return error_response(error, 400)
    return success_response(data, msg='插件安装完成')


@csrf_exempt
@api_login_required
@api_permission_required('plugin:view')
def plugin_install_status(request):
    """GET /plugins/install-status/ - 全部插件的安装/热插拔状态（含停用项）。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from .plugins import list_all_plugins

    plugins = list_all_plugins()
    return success_response({
        'plugins': plugins,
        'requires_restart': [
            item['key'] for item in plugins if item.get('requires_restart')
        ],
    })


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
