# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : message_push.py
# -----------------------------
"""消息推送渠道适配器。仅使用标准库与 Django 内置邮件能力，不新增第三方依赖。"""
import hashlib
import hmac
import ipaddress
import json
import re
import socket
import time
import urllib.parse
import urllib.request
from base64 import b64encode

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, send_mail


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


def _validate_webhook_url(url):
    """校验外发 URL，拒绝内网地址，防止 SSRF。"""
    parsed = urllib.parse.urlparse(str(url or ''))
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise MessagePushError('消息推送地址必须使用 http 或 https')
    hostname = parsed.hostname
    allowed = getattr(settings, 'LAYUIX_MESSAGE_ALLOWED_HOSTS', None)
    if allowed and hostname not in set(allowed):
        raise MessagePushError('消息推送地址不在允许主机列表中')
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or None)
    except OSError as exc:
        raise MessagePushError('消息推送地址无法解析：%s' % exc) from exc
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise MessagePushError('消息推送地址解析失败')
        if address.is_private or address.is_loopback or address.is_link_local \
                or address.is_reserved or address.is_unspecified or address.is_multicast:
            raise MessagePushError('消息推送地址不允许指向内网或保留地址')
    return str(url)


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


def render_template(text, context=None):
    """替换模板中的 {{变量}} 占位符；未提供的变量保留原样以便排查。"""
    import re
    result = str(text or '')
    context = context or {}
    for key in re.findall(r'\{\{\s*(\w+)\s*\}\}', result):
        if key in context:
            value = context[key]
            result = re.sub(r'\{\{\s*%s\s*\}\}' % re.escape(key),
                            lambda _m, v=value: '' if v is None else str(v), result)
    return result


def _html_to_text(html):
    """把 HTML 邮件正文转成纯文本兜底（简单标签剥离）。"""
    import re
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', str(html or ''))
    text = re.sub(r'(?i)<br\s*/?>|</p>|</div>|</tr>', '\n', text)
    text = re.sub(r'(?i)<a\s+[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                  lambda m: '%s: %s' % (re.sub(r'<[^>]+>', '', m.group(2)), m.group(1)), text)
    text = re.sub(r'<[^>]+>', '', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _markdown_to_html(text):
    """把 Markdown 正文包装成带样式的 HTML 邮件卡片。"""
    import html as html_lib
    import re
    body = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', str(text or ''))
    body = re.sub(r'\[([^\]]+)\]\(([^)]+)\)',
                  r'<a href="\2">\1</a>', body)
    body = html_lib.escape(body)
    # 恢复刚才生成的标签（escape 会转义尖括号），用占位符方式处理更稳妥
    body = re.sub(r'&lt;strong&gt;(.+?)&lt;/strong&gt;', r'<strong>\1</strong>', body)
    body = re.sub(r'&lt;a href=&quot;([^&]+)&quot;&gt;(.+?)&lt;/a&gt;',
                  r'<a href="\1">\2</a>', body)
    body = '<br>'.join(line for line in body.split('\n'))
    return (
        '<div style="max-width:680px;margin:0 auto;padding:20px;'
        'font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif;'
        'color:#1f2937;line-height:1.6;">'
        '<div style="border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;padding:20px;">'
        + body +
        '</div></div>'
    )


def build_payload(channel_type, subject, content, template_type='markdown'):
    """按渠道类型构建消息体，模板格式决定富文本呈现方式。"""
    subject = str(subject or '')
    content = str(content or '')
    fmt = str(template_type or 'markdown').lower()
    if fmt not in ('markdown', 'html', 'text'):
        fmt = 'markdown'
    if channel_type == 'dingtalk':
        if fmt == 'text':
            return {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}
        markdown_text = _html_to_text(content) if fmt == 'html' else content
        return {
            'msgtype': 'markdown',
            'markdown': {'title': subject[:64], 'text': '### %s\n\n%s' % (subject, markdown_text)},
        }
    if channel_type == 'wecom':
        if fmt == 'text':
            return {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}
        markdown_text = _html_to_text(content) if fmt == 'html' else content
        return {'msgtype': 'markdown', 'markdown': {'content': '### %s\n\n%s' % (subject, markdown_text)}}
    if channel_type == 'feishu':
        # 飞书卡片 lark_md 对标题支持有限，剥掉行首 # 号
        card_text = re.sub(r'^#{1,6}\s*', '', content, flags=re.MULTILINE) if fmt != 'html' else _html_to_text(content)
        if fmt == 'text':
            return {'msg_type': 'text', 'content': {'text': '%s\n%s' % (subject, content)}}
        return {
            'msg_type': 'interactive',
            'card': {
                'config': {'wide_screen_mode': True},
                'header': {'title': {'tag': 'plain_text', 'content': subject}, 'template': 'blue'},
                'elements': [{'tag': 'div', 'text': {'tag': 'lark_md', 'content': card_text}}],
            },
        }
    # 通用 webhook / api 保持结构化 JSON
    return {
        'subject': subject,
        'content': _html_to_text(content) if fmt == 'html' else content,
        'format': fmt,
        'timestamp': int(time.time()),
    }


def _dingtalk_sign(secret):
    timestamp = str(int(time.time() * 1000))
    sign_string = '%s\n%s' % (timestamp, secret)
    sign = b64encode(
        hmac.new(secret.encode(), sign_string.encode(), hashlib.sha256).digest()
    ).decode()
    return timestamp, urllib.parse.quote(sign)


def _send_wecom(config, subject, content, dry_run, template_type='markdown'):
    _validate_webhook_url(config['webhook'])
    payload = build_payload('wecom', subject, content, template_type)
    if dry_run:
        return {'preview': payload}
    response = _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or 10))
    return {'response': response[:500]}


def _send_dingtalk(config, subject, content, dry_run, template_type='markdown'):
    payload = build_payload('dingtalk', subject, content, template_type)
    url = _validate_webhook_url(config['webhook'])
    if config.get('secret'):
        timestamp, sign = _dingtalk_sign(str(config['secret']))
        url = '%s%s timestamp=%s&sign=%s' % (
            url, '&' if '?' in url else '?', timestamp, sign,
        )
    if dry_run:
        return {'preview': payload, 'url': url.split('?')[0]}
    return {'response': _http_post(url, payload, timeout=int(config.get('timeout') or 10))[:500]}


def _send_feishu(config, subject, content, dry_run, template_type='markdown'):
    _validate_webhook_url(config['webhook'])
    payload = build_payload('feishu', subject, content, template_type)
    if dry_run:
        return {'preview': payload}
    return {'response': _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or 10))[:500]}


def _send_email(config, subject, content, dry_run, template_type='markdown'):
    recipients = config.get('recipients')
    if isinstance(recipients, str):
        recipients = [item.strip() for item in recipients.split(',') if item.strip()]
    if not recipients:
        raise MessagePushError('邮箱渠道缺少收件人')
    if dry_run:
        return {'preview': {'recipients': recipients, 'subject': subject,
                            'content': content, 'format': template_type}}
    from_email = config.get('from_email') or getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost')
    if str(template_type).lower() == 'html':
        email = EmailMultiAlternatives(subject, _html_to_text(content), from_email, recipients)
        email.attach_alternative(content, 'text/html')
        email.send(fail_silently=False)
    else:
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
    url = _validate_webhook_url(config['url'])
    if dry_run:
        return {'preview': payload, 'url': url.split('?')[0]}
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
    endpoint = _validate_webhook_url(config['endpoint'])
    if dry_run:
        return {'preview': payload, 'endpoint': endpoint.split('?')[0], 'headers': list(headers)}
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


def send_message(channel, subject, content, dry_run=False, template_type='markdown', context=None):
    """向指定渠道发送消息，返回统一结果字典。

    template_type 决定富文本格式（markdown/html/text），context 用于 {{变量}} 渲染。
    """
    started = time.time()
    try:
        config = validate_config(channel.channel_type, channel.config)
        adapter = ADAPTERS.get(channel.channel_type)
        if not adapter:
            raise MessagePushError('不支持的渠道类型：%s' % channel.channel_type)
        subject = render_template(subject, context)
        content = render_template(content, context)
        detail = adapter(config, subject or '', content or '', dry_run, template_type)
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
