# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : enterprise.py
# -----------------------------
"""企业版能力辅助函数：多租户上下文与完整 OAuth2 服务端令牌能力。"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import oidc
from .models import (
    OAuth2AuthorizationCode, OAuth2Client, OAuth2DeviceCode, OAuth2Token,
    Tenant, TenantMembership,
)

TENANT_SESSION_KEY = 'layuix_active_tenant_id'

OAUTH2_GRANT_AUTHORIZATION_CODE = 'authorization_code'
OAUTH2_GRANT_IMPLICIT = 'implicit'
OAUTH2_GRANT_CLIENT_CREDENTIALS = 'client_credentials'
OAUTH2_GRANT_PASSWORD = 'password'
OAUTH2_GRANT_REFRESH_TOKEN = 'refresh_token'
OAUTH2_GRANT_DEVICE_CODE = 'urn:ietf:params:oauth:grant-type:device_code'
OAUTH2_SUPPORTED_GRANTS = (
    OAUTH2_GRANT_AUTHORIZATION_CODE, OAUTH2_GRANT_IMPLICIT,
    OAUTH2_GRANT_CLIENT_CREDENTIALS, OAUTH2_GRANT_PASSWORD,
    OAUTH2_GRANT_REFRESH_TOKEN, OAUTH2_GRANT_DEVICE_CODE,
)
OAUTH2_PKCE_PLAIN = 'plain'
OAUTH2_PKCE_S256 = 'S256'
OAUTH2_SUPPORTED_PKCE_METHODS = (OAUTH2_PKCE_PLAIN, OAUTH2_PKCE_S256)
# OIDC 复用 implicit 分支：id_token 单独返回，token id_token 与 access_token 一起返回。
OAUTH2_SUPPORTED_RESPONSE_TYPES = ('code', 'token', 'id_token', 'token id_token')
OIDC_SCOPE = 'openid'


def multi_tenant_enabled():
    return bool(getattr(settings, 'LAYUIX_ENABLE_MULTI_TENANT', False))


def get_active_tenant_id(request=None, user=None):
    """获取当前租户 ID：仅多租户模式返回租户，且所有候选都必须通过成员校验。"""
    active_user = user if user is not None else (
        getattr(request, 'user', None) if request is not None else None
    )
    if active_user is None or not getattr(active_user, 'is_authenticated', False):
        return None

    if multi_tenant_enabled():
        session_tenant = None
        if request is not None and hasattr(request, 'session'):
            owner = getattr(request, 'user', None)
            if owner is None or getattr(owner, 'pk', None) == getattr(active_user, 'pk', None):
                session_tenant = request.session.get(TENANT_SESSION_KEY)
        candidates = (session_tenant, getattr(active_user, '_layui_tenant_id', None))
        for candidate in candidates:
            if not candidate:
                continue
            try:
                tenant_id = int(candidate)
            except (TypeError, ValueError):
                continue
            if can_access_tenant(active_user, tenant_id):
                return tenant_id

    membership = TenantMembership.objects.filter(
        user=active_user, status=True, tenant__status=True, is_default=True
    ).select_related('tenant').first()
    if membership:
        return membership.tenant_id
    membership = TenantMembership.objects.filter(
        user=active_user, status=True, tenant__status=True
    ).select_related('tenant').order_by('id').first()
    return membership.tenant_id if membership else None


def get_active_tenant(request=None, user=None):
    tenant_id = get_active_tenant_id(request=request, user=user)
    if not tenant_id:
        return None
    return Tenant.objects.filter(pk=tenant_id, status=True).first()


def user_tenant_ids(user):
    if not user or not getattr(user, 'pk', None):
        return []
    if getattr(user, 'is_superuser', False):
        return list(Tenant.objects.filter(status=True).values_list('id', flat=True))
    return list(TenantMembership.objects.filter(
        user=user, status=True, tenant__status=True
    ).values_list('tenant_id', flat=True))


def can_access_tenant(user, tenant_id):
    if not multi_tenant_enabled():
        return True
    if not tenant_id:
        return False
    return int(tenant_id) in user_tenant_ids(user)


def switch_tenant(request, tenant_id):
    """校验并切换当前会话租户。"""
    if not can_access_tenant(request.user, tenant_id):
        return None
    tenant = Tenant.objects.filter(pk=tenant_id, status=True).first()
    if not tenant:
        return None
    if hasattr(request, 'session'):
        request.session[TENANT_SESSION_KEY] = int(tenant_id)
    return tenant


def hash_client_secret(secret):
    if not secret:
        return ''
    return hashlib.sha256(str(secret).encode()).hexdigest()


def verify_client_secret(client, secret):
    if getattr(client, 'is_public', False) or not client.client_secret_hash:
        return True
    return hmac.compare_digest(client.client_secret_hash, hash_client_secret(secret))


def is_public_oauth2_client(client):
    """公开客户端以 is_public 标识；空 client_secret_hash 为历史兼容 fallback。"""
    return bool(client is not None and (
        getattr(client, 'is_public', False) or not client.client_secret_hash
    ))


def oauth2_param(body, key, default=''):
    """读取 JSON/表单请求参数，表单解析结果可能是单元素列表。"""
    value = (body or {}).get(key, default)
    if isinstance(value, (list, tuple)):
        value = value[0] if value else default
    return '' if value is None else str(value)


def normalize_oauth2_scope(value):
    """规范化 scope：支持字符串与列表，去重且保持顺序。"""
    if isinstance(value, str):
        scopes = value.split()
    elif isinstance(value, (list, tuple, set)):
        scopes = [part for item in value for part in str(item).split()]
    else:
        scopes = []
    result = []
    for scope in scopes:
        if scope and scope not in result:
            result.append(scope)
    return result


def validate_oauth2_scope(client, scopes):
    """请求的 scope 必须是客户端已注册 scope 的子集。"""
    allowed = set(client.scopes or [])
    requested = normalize_oauth2_scope(scopes)
    return all(scope in allowed for scope in requested)


def validate_oauth2_redirect_uri(client, redirect_uri):
    """redirect_uri 必须精确命中客户端白名单。"""
    redirect_uri = oauth2_param({'redirect_uri': redirect_uri}, 'redirect_uri')
    return bool(redirect_uri and redirect_uri in (client.redirect_uris or []))


def validate_oauth2_grant(client, grant_type):
    """校验客户端是否允许使用指定 grant_type。"""
    return grant_type in (client.grant_types or [])


def normalize_oauth2_response_type(value):
    """规范化 response_type：去重并按协议常用顺序排列，便于统一校验。"""
    order = {'code': 0, 'token': 1, 'id_token': 2}
    parts = [part for part in str(value or '').split() if part]
    unique = []
    for part in parts:
        if part not in unique:
            unique.append(part)
    unique.sort(key=lambda part: (order.get(part, 99), part))
    return ' '.join(unique)


def validate_oauth2_response_type(client, response_type):
    """校验 response_type 及对应授权类型。"""
    normalized = normalize_oauth2_response_type(response_type)
    if normalized == 'code':
        grant_type = OAUTH2_GRANT_AUTHORIZATION_CODE
    elif normalized in ('token', 'id_token', 'token id_token'):
        grant_type = OAUTH2_GRANT_IMPLICIT
    else:
        return False
    return validate_oauth2_grant(client, grant_type)


def has_openid_scope(scopes):
    """判断请求是否包含 OIDC 的 openid scope。"""
    return OIDC_SCOPE in normalize_oauth2_scope(scopes)


def normalize_oauth2_pkce(challenge, method):
    """校验 PKCE 方法，空方法按 RFC 默认 plain 处理。"""
    challenge = str(challenge or '')
    method = str(method or '')
    if method and method not in OAUTH2_SUPPORTED_PKCE_METHODS:
        return None
    if challenge and not method:
        method = OAUTH2_PKCE_PLAIN
    if challenge and method not in OAUTH2_SUPPORTED_PKCE_METHODS:
        return None
    return method


def verify_oauth2_pkce(challenge, method, verifier):
    """校验 PKCE plain/S256 挑战。"""
    if not challenge:
        return True
    verifier = str(verifier or '')
    method = method or OAUTH2_PKCE_PLAIN
    if method == OAUTH2_PKCE_PLAIN:
        return hmac.compare_digest(verifier, challenge)
    if method == OAUTH2_PKCE_S256:
        digest = hashlib.sha256(verifier.encode('utf-8')).digest()
        computed = base64.urlsafe_b64encode(digest).decode().rstrip('=')
        return hmac.compare_digest(computed, challenge)
    return False


def authenticate_oauth2_client(request, body):
    """客户端认证：支持 HTTP Basic 与请求体，返回 (client, 错误描述)。"""
    client_id = oauth2_param(body, 'client_id')
    client_secret = oauth2_param(body, 'client_secret')
    auth = request.META.get('HTTP_AUTHORIZATION', '') if request is not None else ''
    if auth.lower().startswith('basic '):
        try:
            decoded = base64.b64decode(auth.split(None, 1)[1]).decode('utf-8')
            basic_id, _, basic_secret = decoded.partition(':')
            client_id = unquote(basic_id)
            client_secret = unquote(basic_secret)
        except Exception:
            return None, 'Invalid Basic authentication header'
    if not client_id:
        return None, 'Missing client_id'
    client = OAuth2Client.objects.filter(client_id=client_id, status=True).first()
    if not client or not verify_client_secret(client, client_secret):
        return None, 'Client authentication failed'
    return client, None


def _b64url(value):
    if isinstance(value, str):
        value = value.encode()
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


def _b64url_decode(value):
    padding = '=' * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(value + padding)


def issue_oauth2_jwt(payload, signing_key):
    """签发 HS256 JWT，仅用于 OAuth2 自有令牌。"""
    header = {'alg': 'HS256', 'typ': 'JWT'}
    header_b64 = _b64url(json.dumps(header, sort_keys=True, separators=(',', ':')))
    payload_b64 = _b64url(json.dumps(payload, sort_keys=True, separators=(',', ':')))
    signing_input = ('%s.%s' % (header_b64, payload_b64)).encode()
    signature = hmac.new(str(signing_key).encode(), signing_input, hashlib.sha256).digest()
    return '%s.%s.%s' % (header_b64, payload_b64, _b64url(signature))


def verify_oauth2_jwt(token, signing_key, expected_use='oauth2_access'):
    """校验 HS256 JWT；token_use 与 RBAC AuthToken 严格隔离。"""
    parts = str(token or '').split('.')
    if len(parts) != 3:
        return None
    try:
        header = json.loads(_b64url_decode(parts[0]).decode())
        payload = json.loads(_b64url_decode(parts[1]).decode())
    except Exception:
        return None
    if header.get('alg') != 'HS256' or header.get('typ') != 'JWT':
        return None
    if payload.get('iss') != getattr(settings, 'LAYUI_JWT_ISSUER', 'django-layuix'):
        return None
    if payload.get('token_use') != expected_use:
        return None
    if payload.get('exp', 0) < time.time():
        return None
    signing_input = ('%s.%s' % (parts[0], parts[1])).encode()
    expected = hmac.new(str(signing_key).encode(), signing_input, hashlib.sha256).digest()
    try:
        signature = _b64url_decode(parts[2])
    except Exception:
        return None
    if not hmac.compare_digest(signature, expected):
        return None
    return payload


def _unverified_oauth2_payload(token):
    """只读取未验签声明，用于定位客户端/用户后再验签。"""
    parts = str(token or '').split('.')
    if len(parts) != 3:
        return None
    try:
        payload = json.loads(_b64url_decode(parts[1]).decode())
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _signing_key_for_token(client, user=None):
    if user is not None:
        return '%s.%s' % (settings.SECRET_KEY, getattr(user, 'password', ''))
    return '%s.%s' % (settings.SECRET_KEY, client.client_id)


def _scopes_to_payload(scopes):
    return normalize_oauth2_scope(scopes)


def _new_jti(family_id):
    return '%s.%s' % (family_id, secrets.token_hex(16))


def _jti_family(jti):
    return str(jti or '').split('.', 1)[0]


def issue_oauth2_token_pair(client, user=None, scopes=None, tenant_id=None,
                            family_id=None, include_refresh=True, grant_type=''):
    """签发 OAuth2 令牌对并持久化；family_id 用于 refresh 同族级联撤销。"""
    now = timezone.now()
    now_ts = int(time.time())
    access_ttl = int(getattr(settings, 'OAUTH2_ACCESS_TOKEN_EXPIRE_SECONDS', 3600))
    refresh_ttl = int(getattr(settings, 'OAUTH2_REFRESH_TOKEN_EXPIRE_SECONDS', 30 * 24 * 3600))
    family_id = family_id or secrets.token_hex(8)
    access_jti = _new_jti(family_id)
    refresh_jti = _new_jti(family_id) if include_refresh else None
    signing_key = _signing_key_for_token(client, user)
    base_payload = {
        'iss': getattr(settings, 'LAYUI_JWT_ISSUER', 'django-layuix'),
        'client_id': client.client_id,
        'scope': ' '.join(_scopes_to_payload(scopes)),
        'family_id': family_id,
        'grant_type': grant_type,
        'iat': now_ts,
    }
    if user is not None:
        base_payload['sub'] = str(user.pk)
        base_payload['user_id'] = user.pk
        base_payload['username'] = user.username
    if tenant_id:
        base_payload['tenant_id'] = int(tenant_id)

    access_payload = dict(base_payload, jti=access_jti,
                          exp=now_ts + access_ttl, token_use='oauth2_access')
    access_token = issue_oauth2_jwt(access_payload, signing_key)
    result = {
        'access_token': access_token,
        'token_type': 'Bearer',
        'expires_in': access_ttl,
        'refresh_expires_in': refresh_ttl,
        'scope': base_payload['scope'],
    }
    refresh_token = None
    if include_refresh:
        refresh_payload = dict(base_payload, jti=refresh_jti,
                               exp=now_ts + refresh_ttl, token_use='oauth2_refresh')
        refresh_token = issue_oauth2_jwt(refresh_payload, signing_key)
        result.update({
            'refresh_token': refresh_token,
            'refresh_expires_in': refresh_ttl,
        })

    with transaction.atomic():
        OAuth2Token.objects.create(
            access_jti=access_jti, refresh_jti=refresh_jti, client=client,
            user=user, scopes=_scopes_to_payload(scopes),
            expires_at=now + timedelta(seconds=access_ttl),
            refresh_expires_at=now + timedelta(seconds=refresh_ttl) if include_refresh else None,
        )
    return result


def issue_oidc_id_token(client, user=None, scopes=None, nonce='', access_token='',
                        code='', auth_time=None, tenant_id=None, issuer=None):
    """签发 RS256 id_token；access/refresh token 仍由 HS256 体系独立签发。"""
    now_ts = int(time.time())
    try:
        ttl = int(getattr(settings, 'LAYUI_OIDC_ID_TOKEN_EXPIRE_SECONDS', 3600))
    except (TypeError, ValueError):
        ttl = 3600
    if getattr(auth_time, 'timestamp', None):
        auth_time_ts = int(auth_time.timestamp())
    else:
        try:
            auth_time_ts = int(auth_time) if auth_time else now_ts
        except (TypeError, ValueError):
            auth_time_ts = now_ts
    scopes = normalize_oauth2_scope(scopes)
    claims = {
        'iss': issuer or oidc.resolve_issuer(),
        'sub': str(user.pk) if user is not None else client.client_id,
        'aud': client.client_id,
        'exp': now_ts + ttl,
        'iat': now_ts,
        'auth_time': auth_time_ts,
    }
    if nonce:
        claims['nonce'] = str(nonce)
    if access_token:
        claims['at_hash'] = oidc.access_token_hash(access_token)
    if code:
        claims['c_hash'] = oidc.code_hash(code)
    if tenant_id:
        claims['tenant_id'] = int(tenant_id)
    if 'profile' in scopes and user is not None:
        claims['preferred_username'] = user.username
        nickname = getattr(user, 'nickname', '')
        if nickname:
            claims['name'] = nickname
    if 'email' in scopes and user is not None:
        email = getattr(user, 'email', '')
        if email:
            claims['email'] = email
    return oidc.sign_id_token(claims)


def resolve_oauth2_access_token(token):
    """校验 OAuth2 access token，返回 (token_record, payload)。"""
    payload = _unverified_oauth2_payload(token)
    if not payload:
        return None, None
    client = OAuth2Client.objects.filter(client_id=payload.get('client_id'), status=True).first()
    if not client:
        return None, None
    user = None
    if payload.get('user_id'):
        user = get_user_model().objects.filter(pk=payload['user_id']).first()
        if user is not None and not getattr(user, 'is_active', False):
            return None, None
    verified = verify_oauth2_jwt(
        token, _signing_key_for_token(client, user), expected_use='oauth2_access'
    )
    if not verified:
        return None, None
    record = OAuth2Token.objects.filter(
        access_jti=verified.get('jti'), client=client, revoked_at__isnull=True
    ).first()
    if not record or record.expires_at < timezone.now():
        return None, None
    return record, verified


def resolve_oauth2_refresh_token(token, client=None):
    """校验 refresh token 签名与状态，用于 refresh 与撤销流程。"""
    payload = _unverified_oauth2_payload(token)
    if not payload:
        return None, None
    if client is not None and payload.get('client_id') != client.client_id:
        return None, None
    client = client or OAuth2Client.objects.filter(
        client_id=payload.get('client_id'), status=True
    ).first()
    if not client:
        return None, None
    user = None
    if payload.get('user_id'):
        user = get_user_model().objects.filter(pk=payload['user_id']).first()
        if user is not None and not getattr(user, 'is_active', False):
            return None, None
    verified = verify_oauth2_jwt(
        token, _signing_key_for_token(client, user), expected_use='oauth2_refresh'
    )
    if not verified:
        return None, None
    record = OAuth2Token.objects.select_for_update().filter(
        refresh_jti=verified.get('jti'), client=client, revoked_at__isnull=True
    ).first()
    if not record or not record.refresh_expires_at or record.refresh_expires_at < timezone.now():
        return None, None
    return record, verified


def _resolve_oauth2_record(token, expected_use, client=None, include_revoked=False):
    """按 token_use 定位令牌记录；include_revoked 用于 introspect/revoke。"""
    payload = _unverified_oauth2_payload(token)
    if not payload:
        return None, None
    if client is not None and payload.get('client_id') != client.client_id:
        return None, None
    owner = client or OAuth2Client.objects.filter(
        client_id=payload.get('client_id'), status=True
    ).first()
    if not owner:
        return None, None
    user = None
    if payload.get('user_id'):
        user = get_user_model().objects.filter(pk=payload['user_id']).first()
        # 自省与撤销同样不应把停用用户持有的令牌当成有效令牌。
        if user is not None and not getattr(user, 'is_active', False):
            return None, None
    verified = verify_oauth2_jwt(
        token, _signing_key_for_token(owner, user), expected_use=expected_use
    )
    if not verified:
        return None, None
    lookup = {'access_jti': verified.get('jti')} if expected_use == 'oauth2_access' else {
        'refresh_jti': verified.get('jti'),
    }
    queryset = OAuth2Token.objects.filter(client=owner, **lookup)
    if not include_revoked:
        queryset = queryset.filter(revoked_at__isnull=True)
    return queryset.first(), verified


def introspect_oauth2_token(token, client=None, token_type_hint=None):
    """RFC 7662 令牌自省：未激活令牌只返回 active=false。"""
    if token_type_hint == 'access_token':
        expected_uses = ('oauth2_access',)
    elif token_type_hint == 'refresh_token':
        expected_uses = ('oauth2_refresh',)
    else:
        expected_uses = ('oauth2_access', 'oauth2_refresh')
    record = None
    payload = None
    for expected_use in expected_uses:
        record, payload = _resolve_oauth2_record(
            token, expected_use, client=client, include_revoked=True
        )
        if record:
            break
    if not record or record.revoked_at is not None:
        return {'active': False}
    now = timezone.now()
    if expected_use == 'oauth2_access':
        if not record.expires_at or record.expires_at < now:
            return {'active': False}
    elif not record.refresh_expires_at or record.refresh_expires_at < now:
        return {'active': False}
    data = {
        'active': True,
        'scope': payload.get('scope', ''),
        'client_id': payload.get('client_id', ''),
        'token_type': 'Bearer' if expected_use == 'oauth2_access' else 'refresh_token',
        'exp': payload.get('exp'),
        'iat': payload.get('iat'),
        'nbf': payload.get('iat'),
        'sub': payload.get('sub') or payload.get('client_id', ''),
        'jti': payload.get('jti'),
        'grant_type': payload.get('grant_type', ''),
        'tenant_id': payload.get('tenant_id'),
    }
    if record.user_id:
        data['user_id'] = record.user_id
        data['username'] = record.user.username
    return data


def revoke_oauth2_token(token, client=None, token_type_hint=None):
    """RFC 7009 撤销；refresh 撤销时级联同族 access/refresh。"""
    if token_type_hint == 'access_token':
        expected_uses = ('oauth2_access',)
    elif token_type_hint == 'refresh_token':
        expected_uses = ('oauth2_refresh',)
    else:
        expected_uses = ('oauth2_access', 'oauth2_refresh')
    record = None
    payload = None
    expected_use = None
    for candidate_use in expected_uses:
        record, payload = _resolve_oauth2_record(
            token, candidate_use, client=client, include_revoked=True
        )
        if record:
            expected_use = candidate_use
            break
    if not record:
        return False
    if record.revoked_at:
        return True
    now = timezone.now()
    if expected_use == 'oauth2_refresh':
        family = _jti_family(payload.get('jti'))
        if not family:
            return False
        prefix = family + '.'
        queryset = OAuth2Token.objects.filter(
            Q(access_jti__startswith=prefix) | Q(refresh_jti__startswith=prefix)
        ).filter(revoked_at__isnull=True)
        if client is not None:
            queryset = queryset.filter(client=client)
        queryset.update(revoked_at=now)
    else:
        OAuth2Token.objects.filter(pk=record.pk, revoked_at__isnull=True).update(revoked_at=now)
    return True


def create_oauth2_authorization_code(client, user, redirect_uri, scopes,
                                     code_challenge='', code_challenge_method='',
                                     nonce='', tenant_id=None):
    """创建一次性授权码，默认有效期 10 分钟；OIDC nonce 与租户随授权码持久化。"""
    code = secrets.token_urlsafe(32)
    code_challenge_method = normalize_oauth2_pkce(code_challenge, code_challenge_method) or ''
    try:
        code_ttl = max(1, int(getattr(settings, 'OAUTH2_AUTH_CODE_EXPIRE_SECONDS', 600)))
    except (TypeError, ValueError):
        code_ttl = 600
    if multi_tenant_enabled():
        if not can_access_tenant(user, tenant_id):
            raise ValueError('invalid tenant context')
        tenant_id = int(tenant_id)
    else:
        tenant_id = None
    return OAuth2AuthorizationCode.objects.create(
        code=code, client=client, user=user,
        redirect_uri=redirect_uri,
        scopes=normalize_oauth2_scope(scopes),
        code_challenge=str(code_challenge or ''),
        code_challenge_method=code_challenge_method,
        nonce=str(nonce or ''),
        tenant_id=tenant_id,
        expires_at=timezone.now() + timedelta(seconds=code_ttl),
    )


def consume_oauth2_authorization_code(code, client, redirect_uri, code_verifier=''):
    """原子消费授权码，校验重定向地址、有效期与 PKCE。"""
    with transaction.atomic():
        row = OAuth2AuthorizationCode.objects.select_for_update().filter(
            code=str(code or ''), client=client, used_at__isnull=True
        ).first()
        if not row:
            return None, 'invalid_grant'
        if row.expires_at < timezone.now():
            return None, 'invalid_grant'
        if row.redirect_uri != str(redirect_uri or ''):
            return None, 'invalid_grant'
        if is_public_oauth2_client(client) and not row.code_challenge:
            return None, 'invalid_grant'
        if not verify_oauth2_pkce(
            row.code_challenge, row.code_challenge_method, code_verifier
        ):
            return None, 'invalid_grant'
        row.used_at = timezone.now()
        row.save(update_fields=['used_at'])
        return row, None


def authenticate_oauth2_password(request, username, password):
    """使用 Django authenticate 校验 password grant 凭证。"""
    user = authenticate(request, username=username, password=password)
    if not user or not getattr(user, 'is_active', False):
        return None
    return user


def create_oauth2_device_code(client, scopes, verification_uri, interval=5, expires_in=600):
    """创建 RFC 8628 设备码与用户码。"""
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    scopes = normalize_oauth2_scope(scopes)
    verification_uri = str(verification_uri or '')
    interval = 5 if interval is None else int(interval)
    interval = max(0, min(interval, 60))
    for _attempt in range(10):
        device_code = secrets.token_urlsafe(32)
        user_code = '%s-%s' % (
            ''.join(secrets.choice(alphabet) for _index in range(4)),
            ''.join(secrets.choice(alphabet) for _index in range(4)),
        )
        if not OAuth2DeviceCode.objects.filter(
            Q(device_code=device_code) | Q(user_code=user_code)
        ).exists():
            return OAuth2DeviceCode.objects.create(
                device_code=device_code, user_code=user_code, client=client,
                scopes=scopes, verification_uri=verification_uri,
                expires_at=timezone.now() + timedelta(seconds=int(expires_in)),
                interval=interval,
            )
    raise ValueError('无法生成唯一设备码')


def confirm_oauth2_device_code(user_code, user, approved=True, tenant_id=None):
    """登录用户确认或拒绝设备授权，返回 (row, 错误描述)。"""
    with transaction.atomic():
        row = OAuth2DeviceCode.objects.select_for_update().filter(
            user_code=str(user_code or '').strip().upper()
        ).first()
        if not row or row.status != OAuth2DeviceCode.STATUS_PENDING:
            return None, 'invalid_grant'
        if row.expires_at < timezone.now():
            row.status = OAuth2DeviceCode.STATUS_EXPIRED
            row.save(update_fields=['status', 'update_time'])
            return None, 'expired_token'
        if approved and multi_tenant_enabled():
            if not can_access_tenant(user, tenant_id):
                return None, 'invalid_request'
            tenant_id = int(tenant_id)
        else:
            tenant_id = None
        row.user = user
        row.tenant_id = tenant_id
        row.status = (
            OAuth2DeviceCode.STATUS_APPROVED if approved
            else OAuth2DeviceCode.STATUS_DENIED
        )
        if not approved:
            row.used_at = timezone.now()
        row.save(update_fields=['user', 'tenant_id', 'status', 'used_at', 'update_time'])
        return row, None


def poll_oauth2_device_code(client, device_code):
    """设备码轮询状态机，返回 (row, 标准错误码)。"""
    now = timezone.now()
    with transaction.atomic():
        row = OAuth2DeviceCode.objects.select_for_update().filter(
            device_code=str(device_code or ''), client=client
        ).first()
        if not row:
            return None, 'invalid_grant'
        if row.status == OAuth2DeviceCode.STATUS_EXPIRED or row.expires_at < now:
            if row.status != OAuth2DeviceCode.STATUS_EXPIRED:
                row.status = OAuth2DeviceCode.STATUS_EXPIRED
                row.save(update_fields=['status', 'update_time'])
            return None, 'expired_token'
        if row.status == OAuth2DeviceCode.STATUS_DENIED:
            return None, 'access_denied'
        if row.status == OAuth2DeviceCode.STATUS_USED or row.used_at:
            return None, 'invalid_grant'
        if row.status == OAuth2DeviceCode.STATUS_PENDING:
            if row.last_polled_at and row.interval > 0:
                elapsed = (now - row.last_polled_at).total_seconds()
                if elapsed < row.interval:
                    row.last_polled_at = now
                    row.save(update_fields=['last_polled_at', 'update_time'])
                    return None, 'slow_down'
            row.last_polled_at = now
            row.save(update_fields=['last_polled_at', 'update_time'])
            return None, 'authorization_pending'
        row.status = OAuth2DeviceCode.STATUS_USED
        row.used_at = now
        row.save(update_fields=['status', 'used_at', 'update_time'])
        return row, None
