# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : crypto.py
# -----------------------------
"""运维凭据字段级加解密。

密钥来源：环境变量 LAYUIX_OPS_FERNET_KEY（Fernet base64 密钥）。
未配置时不做静默降级——明确报错并提示生成方法，避免"看似加密实则明文"。

存量明文兼容：Fernet 密文固定以 `gAAAAA` 开头；非该前缀的值视为历史明文，
读取时原样返回，保存时自动加密，因此旧库无需停机迁移即可平滑过渡。
"""
import os

from django.core.exceptions import ImproperlyConfigured

ENV_KEY = 'LAYUIX_OPS_FERNET_KEY'
CIPHER_PREFIX = 'gAAAAA'


def get_fernet():
    """获取 Fernet 实例；密钥缺失或格式错误时抛出 ImproperlyConfigured。"""
    from cryptography.fernet import Fernet, InvalidToken

    key = os.environ.get(ENV_KEY, '').strip()
    if not key:
        raise ImproperlyConfigured(
            '未配置 %s。请先生成密钥：python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"，然后将其设为环境变量。' % ENV_KEY
        )
    try:
        return Fernet(key.encode('utf-8'))
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured('%s 格式无效：%s' % (ENV_KEY, exc)) from exc


def is_encrypted(value):
    """判断值是否已是 Fernet 密文。"""
    return bool(value) and str(value).startswith(CIPHER_PREFIX)


def encrypt(value):
    """加密明文；空值或已加密值原样返回。"""
    if not value or is_encrypted(value):
        return value
    return get_fernet().encrypt(str(value).encode('utf-8')).decode('utf-8')


def decrypt(value):
    """解密密文；空值或历史明文原样返回。"""
    from cryptography.fernet import InvalidToken

    if not value or not is_encrypted(value):
        return value
    try:
        return get_fernet().decrypt(value.encode('utf-8')).decode('utf-8')
    except InvalidToken as exc:
        raise ImproperlyConfigured(
            '凭据解密失败：%s 与加密时使用的密钥不一致，或数据已损坏。请核对环境变量 %s。'
            % (CIPHER_PREFIX, ENV_KEY)
        ) from exc


def mask(value):
    """展示用脱敏：明文/密文都不回显，仅提示是否已设置。"""
    return '******' if value else ''
