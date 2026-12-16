# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-02
# @FileName  : oidc.py
# -----------------------------
"""OpenID Connect 支撑能力：issuer、RSA 密钥、JWKS、RS256 id_token 签发与验签。

设计约束：
- OIDC 专用非对称密钥与 OAuth2 自有 HS256 令牌完全隔离；
- 私钥只落盘，数据库与公开 API 仅保存/返回路径或公钥；
- 轮换后旧密钥保持 retired 状态，继续出现在 JWKS，以便验证历史 id_token。
"""
import base64
import hashlib
import json
import os
import stat
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import OAuth2SigningKey

DEFAULT_ISSUER = '/admin/api/rbac/oidc'
KEY_STATUS_ACTIVE = 'active'
KEY_STATUS_RETIRED = 'retired'
OIDC_ALGORITHM = 'RS256'


def resolve_issuer(request=None):
    """解析 issuer：优先 settings 覆盖，否则按当前请求生成绝对 URL。

    OIDC 规范要求 issuer 为不含 fragment 的绝对 URL，discovery 文档与
    id_token 的 `iss` 必须完全一致。无请求时回退到配置的公网基址或
    `LAYUIX_OIDC_FALLBACK_BASE_URL`（默认 `http://localhost:8000`），仅供命令行与测试使用。
    """
    configured = str(getattr(settings, 'LAYUI_OIDC_ISSUER', '') or '').strip()
    if configured:
        return configured.rstrip('/')
    if request is not None:
        return request.build_absolute_uri(DEFAULT_ISSUER).rstrip('/')
    base_url = str(getattr(settings, 'LAYUI_PUBLIC_BASE_URL', '') or '').strip()
    if base_url:
        return '%s%s' % (base_url.rstrip('/'), DEFAULT_ISSUER)
    fallback = str(getattr(
        settings, 'LAYUIX_OIDC_FALLBACK_BASE_URL', 'http://localhost:8000'
    ) or '').strip() or 'http://localhost:8000'
    return '%s%s' % (fallback.rstrip('/'), DEFAULT_ISSUER)


def discovery_url(issuer=None):
    """返回 discovery 文档地址；issuer 可为相对路径或绝对 URL。"""
    return '%s/.well-known/openid-configuration' % (issuer or resolve_issuer())


def jwks_uri(issuer=None):
    """返回 JWKS 文档地址；issuer 可为相对路径或绝对 URL。"""
    return '%s/jwks.json' % (issuer or resolve_issuer())


def key_directory():
    """解析私钥目录：优先 settings.LAYUI_OIDC_KEY_DIR，默认 MEDIA_ROOT/oidc_keys。"""
    configured = getattr(settings, 'LAYUI_OIDC_KEY_DIR', None)
    if configured:
        directory = Path(configured)
    else:
        media_root = getattr(settings, 'MEDIA_ROOT', None)
        base_dir = getattr(settings, 'BASE_DIR', None)
        root = Path(media_root) if media_root else (Path(base_dir) if base_dir else Path.cwd())
        directory = root / 'oidc_keys'
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _b64url(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    return base64.urlsafe_b64encode(value).decode('ascii').rstrip('=')


def _b64url_decode(value):
    padding_length = '=' * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(str(value) + padding_length)


def _resolve_private_path(filename):
    """将数据库中的相对文件名解析为密钥目录内的绝对路径，拒绝路径穿越。"""
    name = str(filename or '')
    candidate = Path(name).name
    if not candidate or candidate != name:
        raise ValueError('非法私钥文件名')
    directory = key_directory().resolve()
    path = (directory / candidate).resolve()
    if directory != path.parent:
        raise ValueError('私钥路径越界')
    return path


def _write_private_key(filename, private_pem):
    """以 0o600 权限写入私钥 PEM，失败时清理残留文件。"""
    path = _resolve_private_path(filename)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(private_pem)
        os.chmod(str(path), stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        if path.exists():
            path.unlink()
        raise
    return path


def _generate_material():
    """生成 RSA 2048 密钥对，kid 由公钥 DER 的 SHA-256 摘要派生。"""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_der = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kid = 'oidc-' + hashlib.sha256(public_der).hexdigest()[:32]
    return kid, private_pem, public_pem.decode('ascii')


def _create_key_record(kid, private_pem, public_pem, now=None):
    """写入私钥文件并创建 active/current 密钥记录。"""
    filename = '%s.pem' % kid
    _write_private_key(filename, private_pem)
    try:
        return OAuth2SigningKey.objects.create(
            kid=kid, algorithm=OIDC_ALGORITHM, status=KEY_STATUS_ACTIVE,
            public_key_pem=public_pem, private_key_path=filename,
            is_current=True, activated_at=now or timezone.now(),
        )
    except Exception:
        path = _resolve_private_path(filename)
        if path.exists():
            path.unlink()
        raise


def ensure_active_signing_key():
    """首次签名时自动创建 active key；当前密钥文件损坏时自动轮换。"""
    with transaction.atomic():
        active = OAuth2SigningKey.objects.filter(
            status=KEY_STATUS_ACTIVE, is_current=True
        ).order_by('-create_time', '-id').first()
        if active:
            try:
                load_private_key(active)
                return active
            except Exception:
                retired_at = timezone.now()
                OAuth2SigningKey.objects.filter(pk=active.pk).update(
                    status=KEY_STATUS_RETIRED, is_current=False, retired_at=retired_at
                )
        kid, private_pem, public_pem = _generate_material()
        return _create_key_record(kid, private_pem, public_pem)


def rotate_signing_key():
    """轮换签名密钥：新 key 立即生效，旧 key 变 retired 但仍保留公钥供验签。"""
    with transaction.atomic():
        kid, private_pem, public_pem = _generate_material()
        now = timezone.now()
        new_key = _create_key_record(kid, private_pem, public_pem, now=now)
        OAuth2SigningKey.objects.exclude(pk=new_key.pk).filter(
            status=KEY_STATUS_ACTIVE
        ).update(
            status=KEY_STATUS_RETIRED, is_current=False, retired_at=now
        )
        OAuth2SigningKey.objects.exclude(pk=new_key.pk).filter(
            is_current=True
        ).update(is_current=False, retired_at=now)
        return new_key


def load_private_key(key):
    """从受保护目录读取 RSA 私钥对象，仅供服务端签名使用。"""
    path = _resolve_private_path(key.private_key_path)
    with open(str(path), 'rb') as handle:
        private_key = serialization.load_pem_private_key(
            handle.read(), password=None
        )
    if not isinstance(private_key, rsa.RSAPrivateKey):
        raise ValueError('OIDC 私钥不是 RSA 类型')
    return private_key


def load_public_key(pem):
    """从公钥 PEM 读取 RSA 公钥对象。"""
    public_key = serialization.load_pem_public_key(str(pem).encode('utf-8'))
    if not isinstance(public_key, rsa.RSAPublicKey):
        raise ValueError('OIDC 公钥不是 RSA 类型')
    return public_key


def public_jwk(key):
    """构造单条公开 JWK，字段仅包含 kty/use/alg/kid/n/e。"""
    numbers = load_public_key(key.public_key_pem).public_numbers()

    def integer_to_b64url(value):
        length = (value.bit_length() + 7) // 8 or 1
        return _b64url(value.to_bytes(length, 'big'))

    return {
        'kty': 'RSA',
        'use': 'sig',
        'alg': key.algorithm or OIDC_ALGORITHM,
        'kid': key.kid,
        'n': integer_to_b64url(numbers.n),
        'e': integer_to_b64url(numbers.e),
    }


def build_jwks():
    """返回 JWKS 文档；active 与 retired 公钥均保留，私钥永不进入响应。"""
    keys = OAuth2SigningKey.objects.all().order_by('create_time', 'id')
    return {'keys': [public_jwk(key) for key in keys]}


def access_token_hash(access_token):
    """OIDC at_hash：RS256 取 SHA-256 摘要左半部分的 base64url。"""
    digest = hashlib.sha256(str(access_token or '').encode('utf-8')).digest()
    return _b64url(digest[:len(digest) // 2])


def code_hash(code):
    """OIDC c_hash：与 at_hash 相同的截断哈希算法。"""
    return access_token_hash(code)


def sign_id_token(claims):
    """用当前 active RSA 私钥签发 RS256 id_token，JWT 头携带 kid。"""
    key = ensure_active_signing_key()
    if key.algorithm != OIDC_ALGORITHM:
        raise ValueError('不支持的 id_token 签名算法')
    header = {'alg': OIDC_ALGORITHM, 'typ': 'JWT', 'kid': key.kid}
    header_b64 = _b64url(json.dumps(header, sort_keys=True, separators=(',', ':')))
    payload_b64 = _b64url(json.dumps(claims, sort_keys=True, separators=(',', ':')))
    signing_input = ('%s.%s' % (header_b64, payload_b64)).encode('ascii')
    signature = load_private_key(key).sign(
        signing_input, padding.PKCS1v15(), hashes.SHA256()
    )
    return '%s.%s.%s' % (header_b64, payload_b64, _b64url(signature))


def verify_id_token(token, expected_audience=None, expected_nonce=None,
                    expected_issuer=None):
    """用 JWKS 中对应 kid 的公钥验证 id_token，失败返回 None。

    已 retired 的公钥同样可被查找，因此轮换前签发的 id_token 仍可验证。
    """
    parts = str(token or '').split('.')
    if len(parts) != 3:
        return None
    try:
        header = json.loads(_b64url_decode(parts[0]).decode('utf-8'))
        payload = json.loads(_b64url_decode(parts[1]).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return None
    if (header.get('alg') != OIDC_ALGORITHM or header.get('typ') != 'JWT'
            or not header.get('kid')):
        return None
    if payload.get('iss') != (expected_issuer or resolve_issuer()):
        return None
    if expected_audience and payload.get('aud') != expected_audience:
        return None
    if expected_nonce and payload.get('nonce') != expected_nonce:
        return None
    try:
        if int(payload.get('exp', 0)) <= int(time.time()):
            return None
    except (TypeError, ValueError):
        return None
    key = OAuth2SigningKey.objects.filter(kid=header['kid']).first()
    if not key:
        return None
    signing_input = ('%s.%s' % (parts[0], parts[1])).encode('ascii')
    try:
        signature = _b64url_decode(parts[2])
        load_public_key(key.public_key_pem).verify(
            signature, signing_input, padding.PKCS1v15(), hashes.SHA256()
        )
    except Exception:
        return None
    return payload


def public_key_payload(key):
    """管理 API 用的密钥摘要，绝不返回私钥或私钥路径。"""
    return {
        'kid': key.kid,
        'algorithm': key.algorithm,
        'status': key.status,
        'is_current': bool(key.is_current),
        'public_key_pem': key.public_key_pem,
        'activated_at': key.activated_at.isoformat() if key.activated_at else None,
        'retired_at': key.retired_at.isoformat() if key.retired_at else None,
        'create_time': key.create_time.isoformat() if key.create_time else None,
        'update_time': key.update_time.isoformat() if key.update_time else None,
    }
