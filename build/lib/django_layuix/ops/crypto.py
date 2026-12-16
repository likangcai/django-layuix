# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : crypto.py
# -----------------------------
"""运维凭据字段级加解密，支持密钥轮换。

密钥来源（settings 优先，环境变量兜底）：
- LAYUIX_OPS_FERNET_KEY：当前主密钥，用于**加密**；
- LAYUIX_OPS_FERNET_OLD_KEYS：历史密钥（列表/元组或逗号分隔），**只用于解密**。

settings 模板会把同名环境变量读入 settings，因此部署时可任选一种方式；
密钥本身不落数据库，数据库只保存密文。

用 MultiFernet 实现平滑轮换：新密钥写、所有密钥读。轮换流程：
1. 生成新密钥，设为 LAYUIX_OPS_FERNET_KEY；
2. 把旧密钥加入 LAYUIX_OPS_FERNET_OLD_KEYS；
3. 执行 `python manage.py encrypt_ops_credentials --rotate` 把存量密文重加密；
4. 确认无遗漏后从 OLD_KEYS 移除旧密钥。

未配置任何密钥时明确报错，不做静默降级——避免"看似加密实则明文"。

存量明文兼容：Fernet 密文固定以 `gAAAAA` 开头；非该前缀的值视为历史明文，
读取时原样返回，保存时自动加密，因此旧库无需停机迁移即可平滑过渡。
"""
import os

from django.core.exceptions import ImproperlyConfigured

ENV_KEY = 'LAYUIX_OPS_FERNET_KEY'
ENV_OLD_KEYS = 'LAYUIX_OPS_FERNET_OLD_KEYS'
CIPHER_PREFIX = 'gAAAAA'


def _load_keys():
    """返回 (当前密钥, 历史密钥列表)，格式错误时抛 ImproperlyConfigured。"""
    from django.conf import settings
    from cryptography.fernet import Fernet

    current = str(getattr(settings, ENV_KEY, '') or '').strip()
    if not current:
        current = os.environ.get(ENV_KEY, '').strip()
    if not current:
        raise ImproperlyConfigured(
            '未配置 %s。请先生成密钥：python manage.py generate_ops_key，'
            '然后设为环境变量或在 settings.py 中设置同名配置。' % ENV_KEY
        )
    raw_old = getattr(settings, ENV_OLD_KEYS, None)
    if raw_old is None:
        raw_old = os.environ.get(ENV_OLD_KEYS, '')
    if isinstance(raw_old, (list, tuple, set)):
        old_keys = [str(item).strip() for item in raw_old if str(item).strip()]
    else:
        old_keys = [item.strip() for item in str(raw_old or '').split(',') if item.strip()]
    keys = [current] + [key for key in old_keys if key != current]
    for key in keys:
        try:
            Fernet(key.encode('utf-8'))
        except (ValueError, TypeError) as exc:
            raise ImproperlyConfigured('Fernet 密钥格式无效：%s' % exc) from exc
    return current, old_keys


def get_fernet():
    """获取 MultiFernet：首位密钥加密，全部密钥都可解密。"""
    from cryptography.fernet import Fernet, MultiFernet

    current, old_keys = _load_keys()
    return MultiFernet([
        Fernet(key.encode('utf-8')) for key in [current] + old_keys
    ])


def is_encrypted(value):
    """判断值是否已是 Fernet 密文。"""
    return bool(value) and str(value).startswith(CIPHER_PREFIX)


def encrypt(value):
    """加密明文；空值或已加密值原样返回。始终使用当前主密钥。"""
    if not value or is_encrypted(value):
        return value
    return get_fernet().encrypt(str(value).encode('utf-8')).decode('utf-8')


def decrypt(value):
    """解密密文；空值或历史明文原样返回。支持用历史密钥解密。"""
    from cryptography.fernet import InvalidToken

    if not value or not is_encrypted(value):
        return value
    try:
        return get_fernet().decrypt(value.encode('utf-8')).decode('utf-8')
    except InvalidToken as exc:
        raise ImproperlyConfigured(
            '凭据解密失败：所有配置的密钥都无法解密该数据，或数据已损坏。'
            '请核对 %s 与 %s。' % (ENV_KEY, ENV_OLD_KEYS)
        ) from exc


def mask(value):
    """展示用脱敏：明文/密文都不回显，仅提示是否已设置。"""
    return '******' if value else ''
