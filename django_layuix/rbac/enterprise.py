# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : enterprise.py
# -----------------------------
"""企业版能力辅助函数：多租户上下文与 OAuth2/OIDC 令牌。"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .models import (
    OAuth2AuthorizationCode, OAuth2Client, OAuth2Token,
    Tenant, TenantMembership,
)

TENANT_SESSION_KEY = 'layuix_active_tenant_id'


def multi_tenant_enabled():
    return bool(getattr(settings, 'LAYUIX_ENABLE_MULTI_TENANT', False))


def get_active_tenant_id(request=None, user=None):
    """获取当前租户 ID：会话/令牌声明/用户默认租户依次回退。"""
    if request is not None:
        tenant_id = request.session.get(TENANT_SESSION_KEY) if hasattr(request, 'session') else None
        if tenant_id:
            return int(tenant_id)
        tenant_id = getattr(request.user, '_layui_tenant_id', None) if hasattr(request, 'user') else None
        if tenant_id:
            return int(tenant_id)
    if user is not None:
        membership = TenantMembership.objects.filter(
            user=user, status=True, is_default=True
        ).select_related('tenant').first()
        if membership:
            return membership.tenant_id
        membership = TenantMembership.objects.filter(
            user=user, status=True
        ).select_related('tenant').order_by('id').first()
        if membership:
            return membership.tenant_id
    if multi_tenant_enabled():
        tenant = Tenant.objects.filter(status=True).order_by('id').first()
        return tenant.pk if tenant else None
    return None


def get_active_tenant(request=None, user=None):
    tenant_id = get_active_tenant_id(request=request, user=user)
    if not tenant_id:
        return None
    return Tenant.objects.filter(pk=tenant_id, status=True).first()


def user_tenant_ids(user):
    if not user or not getattr(user, 'pk', None):
        return []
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
    membership = TenantMembership.objects.filter(
        tenant_id=tenant_id, user=request.user, status=True, tenant__status=True
    ).first()
    if not membership:
        return None
    if hasattr(request, 'session'):
        request.session[TENANT_SESSION_KEY] = int(tenant_id)
    return membership.tenant


def hash_client_secret(secret):
    if not secret:
        return ''
    return hashlib.sha256(str(secret).encode()).hexdigest()


def verify_client_secret(client, secret):
    if not client.client_secret_hash:
        return True
    return hmac.compare_digest(client.client_secret_hash, hash_client_secret(secret))


def _b64url(value):
    if isinstance(value, str):
        value = value.encode()
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


def _b64url_decode(value):
    padding = '=' * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(value + padding)


def issue_oauth2_jwt(payload, signing_key):
    header = {'alg': 'HS256', 'typ': 'JWT'}
    header_b64 = _b64url(json.dumps(header, sort_keys=True, separators=(',', ':')))
    payload_b64 = _b64url(json.dumps(payload, sort_keys=True, separators=(',', ':')))
    signing_input = ('%s.%s' % (header_b64, payload_b64)).encode()
    signature = hmac.new(str(signing_key).encode(), signing_input, hashlib.sha256).digest()
    return '%s.%s.%s' % (header_b64, payload_b64, _b64url(signature))


def verify_oauth2_jwt(token, signing_key, expected_use='access'):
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


def _signing_key_for_token(client, user=None):
    if user is not None:
        return '%s.%s' % (settings.SECRET_KEY, getattr(user, 'password', ''))
    return '%s.%s' % (settings.SECRET_KEY, client.client_id)


def _scopes_to_payload(scopes):
    return list(scopes or [])


def issue_oauth2_token_pair(client, user=None, scopes=None, tenant_id=None):
    """签发 OAuth2 令牌对并持久化。"""
    now = timezone.now()
    access_ttl = int(getattr(settings, 'OAUTH2_ACCESS_TOKEN_EXPIRE_SECONDS', 3600))
    refresh_ttl = int(getattr(settings, 'OAUTH2_REFRESH_TOKEN_EXPIRE_SECONDS', 30 * 24 * 3600))
    access_jti = secrets.token_hex(32)
    refresh_jti = secrets.token_hex(32)
    signing_key = _signing_key_for_token(client, user)
    base_payload = {
        'iss': getattr(settings, 'LAYUI_JWT_ISSUER', 'django-layuix'),
        'client_id': client.client_id,
        'scope': ' '.join(_scopes_to_payload(scopes)),
        'iat': int(time.time()),
    }
    if user is not None:
        base_payload['sub'] = str(user.pk)
        base_payload['user_id'] = user.pk
        base_payload['username'] = user.username
    if tenant_id:
        base_payload['tenant_id'] = int(tenant_id)

    access_payload = dict(base_payload, jti=access_jti,
                          exp=int(time.time()) + access_ttl, token_use='oauth2_access')
    refresh_payload = dict(base_payload, jti=refresh_jti,
                           exp=int(time.time()) + refresh_ttl, token_use='oauth2_refresh')
    access_token = issue_oauth2_jwt(access_payload, signing_key)
    refresh_token = issue_oauth2_jwt(refresh_payload, signing_key)

    with transaction.atomic():
        OAuth2Token.objects.create(
            access_jti=access_jti, refresh_jti=refresh_jti, client=client,
            user=user, scopes=_scopes_to_payload(scopes),
            expires_at=now + timedelta(seconds=access_ttl),
            refresh_expires_at=now + timedelta(seconds=refresh_ttl),
        )
    return {
        'access_token': access_token,
        'refresh_token': refresh_token,
        'token_type': 'Bearer',
        'expires_in': access_ttl,
        'refresh_expires_in': refresh_ttl,
        'scope': base_payload['scope'],
    }


def resolve_oauth2_access_token(token):
    """校验 OAuth2 access token，返回 (token_record, payload)。"""
    parts = str(token or '').split('.')
    if len(parts) != 3:
        return None, None
    try:
        unverified = json.loads(_b64url_decode(parts[1]).decode())
    except Exception:
        return None, None
    client_id = unverified.get('client_id')
    client = OAuth2Client.objects.filter(client_id=client_id, status=True).first()
    if not client:
        return None, None
    from django.contrib.auth import get_user_model as _get_user_model
    user = None
    if unverified.get('user_id'):
        user = _get_user_model().objects.filter(pk=unverified['user_id']).first()
    payload = verify_oauth2_jwt(
        token, _signing_key_for_token(client, user), expected_use='oauth2_access'
    )
    if not payload:
        return None, None
    record = OAuth2Token.objects.filter(
        access_jti=payload.get('jti'), revoked_at__isnull=True
    ).first()
    if not record or record.expires_at < timezone.now():
        return None, None
    return record, payload


def revoke_oauth2_token(token):
    record, _payload = resolve_oauth2_access_token(token)
    if not record:
        # 刷新令牌也允许撤销
        parts = str(token or '').split('.')
        try:
            payload = json.loads(_b64url_decode(parts[1]).decode())
        except Exception:
            return False
        record = OAuth2Token.objects.filter(refresh_jti=payload.get('jti')).first()
        if not record:
            return False
    record.revoked_at = timezone.now()
    record.save(update_fields=['revoked_at'])
    return True
