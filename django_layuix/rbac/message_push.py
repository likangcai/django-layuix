# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : message_push.py
# -----------------------------
"""消息推送渠道适配器。仅使用标准库与 Django 内置邮件能力，不新增第三方依赖。"""
import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request
from base64 import b64encode

from django.conf import settings
from django.core.mail import send_mail


CHANNEL_LABELS = {
    'wecom': '企业微信',
    'dingtalk': '钉钉',
    'feishu': '飞书',
    'email': '邮箱',
    'webhook': '通用 Webhook',
    'api': '对外 API',
}

REQUIRED_CONFIG = {
    'wecom': ('webhook',),
    'dingtalk': ('webhook',),
    'feishu': ('webhook',),
    'email': ('recipients',),
    'webhook': ('url',),
    'api': ('endpoint',),
}


class MessagePushError(Exception):
    """消息推送配置或发送失败。"""


def validate_config(channel_type, config):
    """校验渠道必填配置，返回规范化后的配置副本。"""
    normalized = dict(config or {})
    channel_type = str(channel_type or '')
    missing = [key for key in REQUIRED_CONFIG.get(channel_type, ()) if not normalized.get(key)]
    if missing:
        raise MessagePushError('缺少必填配置：%s' % ', '.join(missing))
    return normalized


def _http_post(url, payload, headers=None, timeout=10):
    """发送 JSON POST，返回响应文本。"""
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request_headers = {'Content-Type': 'application/json; charset=utf-8'}
    request_headers.update(headers or {})
    request = urllib.request.Request(url, data=data, headers=request_headers, method='POST')
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode('utf-8', errors='replace')


def _request_id(channel_type):
    return '%s-%s' % (channel_type, int(time.time() * 1000))


def _dingtalk_sign(secret):
    timestamp = str(int(time.time() * 1000))
    sign_string = '%s\n%s' % (timestamp, secret)
    sign = b64encode(
        hmac.new(secret.encode(), sign_string.encode(), hashlib.sha256).digest()
    ).decode()
    return timestamp, urllib.parse.quote(sign)


def _send_wecom(config, subject, content, dry_run):
    if dry_run:
        return {'preview': {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}}
    payload = {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}
    response = _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or 10))
    return {'response': response[:500]}


def _send_dingtalk(config, subject, content, dry_run):
    payload = {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}
    url = config['webhook']
    if config.get('secret'):
        timestamp, sign = _dingtalk_sign(str(config['secret']))
        url = '%s%s timestamp=%s&sign=%s' % (
            url, '&' if '?' in url else '?', timestamp, sign,
        )
    if dry_run:
        return {'preview': payload, 'url': url.split('&sign=')[0] + '&sign=***'}
    return {'response': _http_post(url, payload, timeout=int(config.get('timeout') or 10))[:500]}


def _send_feishu(config, subject, content, dry_run):
    payload = {
        'msg_type': 'text',
        'content': {'text': '%s\n%s' % (subject, content)},
    }
    if dry_run:
        return {'preview': payload}
    return {'response': _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or 10))[:500]}


def _send_email(config, subject, content, dry_run):
    recipients = config.get('recipients')
    if isinstance(recipients, str):
        recipients = [item.strip() for item in recipients.split(',') if item.strip()]
    if not recipients:
        raise MessagePushError('邮箱渠道缺少收件人')
    if dry_run:
        return {'preview': {'recipients': recipients, 'subject': subject, 'content': content}}
    from_email = config.get('from_email') or getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost')
    send_mail(subject, content, from_email, recipients, fail_silently=False)
    return {'recipients': ','.join(recipients)}


def _send_webhook(config, subject, content, dry_run):
    payload = {
        'channel': config.get('name') or 'webhook',
        'subject': subject,
        'content': content,
        'timestamp': int(time.time()),
    }
    headers = dict(config.get('headers') or {})
    url = config['url']
    if dry_run:
        return {'preview': payload, 'url': url}
    return {'response': _http_post(
        url, payload, headers=headers, timeout=int(config.get('timeout') or 10),
    )[:500]}


def _send_api(config, subject, content, dry_run):
    payload = {
        'subject': subject,
        'content': content,
        'source': 'django-layuix',
        'timestamp': int(time.time()),
    }
    headers = dict(config.get('headers') or {})
    if config.get('token'):
        headers['Authorization'] = 'Bearer %s' % config['token']
    endpoint = config['endpoint']
    if dry_run:
        return {'preview': payload, 'endpoint': endpoint, 'headers': list(headers)}
    return {'response': _http_post(
        endpoint, payload, headers=headers, timeout=int(config.get('timeout') or 10),
    )[:500]}


ADAPTERS = {
    'wecom': _send_wecom,
    'dingtalk': _send_dingtalk,
    'feishu': _send_feishu,
    'email': _send_email,
    'webhook': _send_webhook,
    'api': _send_api,
}


def send_message(channel, subject, content, dry_run=False):
    """向指定渠道发送消息，返回统一结果字典。"""
    started = time.time()
    try:
        config = validate_config(channel.channel_type, channel.config)
        adapter = ADAPTERS.get(channel.channel_type)
        if not adapter:
            raise MessagePushError('不支持的渠道类型：%s' % channel.channel_type)
        detail = adapter(config, subject or '', content or '', dry_run)
        return {
            'ok': True,
            'status': 'skipped' if dry_run else 'success',
            'request_id': _request_id(channel.channel_type),
            'cost_ms': int((time.time() - started) * 1000),
            'detail': detail,
        }
    except Exception as exc:
        return {
            'ok': False,
            'status': 'failed',
            'request_id': _request_id(channel.channel_type),
            'cost_ms': int((time.time() - started) * 1000),
            'error': str(exc)[:500],
        }
