# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : message_push.py
# -----------------------------
"""消息推送渠道适配器。使用 httpx 作为统一 HTTP 客户端，邮件走 Django 内置能力。"""
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import socket
import time
import urllib.parse
from base64 import b64encode

import httpx
from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)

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


def _int_setting(name, default, minimum=1, maximum=None):
    """读取消息推送整数配置，非法值回落到默认值。"""
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):
        value = default
    value = max(minimum, value)
    return min(maximum, value) if maximum is not None else value


def _resolve_safe_ip(url):
    """解析并校验 URL 的公网 IP，返回 (原始URL, host, port, 安全IP)。

    校验与连接必须使用同一个 IP，否则存在 DNS 重绑定风险：
    校验时返回公网 IP、实际连接时被解析到内网 IP，从而绕过 SSRF 防护。
    """
    parsed = urllib.parse.urlparse(str(url or ''))
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise MessagePushError('消息推送地址必须使用 http 或 https')
    hostname = parsed.hostname.lower()
    try:
        port = parsed.port
    except ValueError as exc:
        raise MessagePushError('消息推送地址端口无效：%s' % exc) from exc
    allowed = getattr(settings, 'LAYUIX_MESSAGE_ALLOWED_HOSTS', None)
    if allowed and hostname not in {str(item).lower() for item in set(allowed)}:
        raise MessagePushError('消息推送地址不在允许主机列表中')
    try:
        infos = socket.getaddrinfo(hostname, port)
    except OSError as exc:
        raise MessagePushError('消息推送地址无法解析：%s' % exc) from exc
    safe_ip = None
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise MessagePushError('消息推送地址解析失败')
        if address.is_private or address.is_loopback or address.is_link_local \
                or address.is_reserved or address.is_unspecified or address.is_multicast:
            raise MessagePushError('消息推送地址不允许指向内网或保留地址')
        if safe_ip is None:
            safe_ip = info[4][0]
    if not safe_ip:
        raise MessagePushError('消息推送地址解析失败')
    port = port or (443 if parsed.scheme == 'https' else 80)
    return str(url), hostname, port, safe_ip


def _validate_webhook_url(url):
    """校验外发 URL，拒绝内网地址，防止 SSRF（保留返回 URL 字符串的接口）。"""
    return _resolve_safe_ip(url)[0]


def validate_config(channel_type, config):
    """校验渠道必填配置，返回规范化后的配置副本。"""
    normalized = dict(config or {})
    channel_type = str(channel_type or '')
    missing = [key for key in REQUIRED_CONFIG.get(channel_type, ()) if not normalized.get(key)]
    if missing:
        raise MessagePushError('缺少必填配置：%s' % ', '.join(missing))
    return normalized


def _parse_headers(value):
    """规范化请求头配置：兼容 JSON 字符串、dict 与空值。

    前端 textarea 提交的是 JSON 字符串；直接 dict(str) 会报
    "dictionary update sequence element #0 has length 1" 错误。
    HTTP 协议要求 header 名称为 ASCII；值中的非 ASCII 字符按 RFC 3986
    自动做 URL 编码（如中文 -> %E6%B5%8B...），避免底层 UnicodeEncodeError。
    """
    if not value:
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            raise MessagePushError('请求头必须是 JSON 对象')
    if not isinstance(value, dict):
        raise MessagePushError('请求头必须是 JSON 对象')

    result = {}
    for key, item in value.items():
        name = str(key)
        val = str(item)
        if not name.isascii():
            raise MessagePushError(
                '请求头名称「%s」含中文等非 ASCII 字符，HTTP 协议不允许；'
                '请改用英文名称' % name
            )
        # 仅编码非 ASCII 字符，保留 / ? & = + 等合法 ASCII 字符语义
        result[name] = ''.join(
            ch if ord(ch) < 128 else urllib.parse.quote(ch, safe='')
            for ch in val
        )
    return result


def _parse_body_json(value):
    """解析自定义 JSON 请求体；空值返回 None，非法 JSON 抛出明确错误。"""
    if value is None or value == '':
        return None
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError) as exc:
            raise MessagePushError('JSON 正文不是合法 JSON：%s' % exc) from exc
        if not isinstance(parsed, dict):
            raise MessagePushError('JSON 正文必须是 JSON 对象')
        return parsed
    raise MessagePushError('JSON 正文必须是 JSON 对象')


def _encoded_header_names(value):
    """返回被自动 URL 编码的请求头名称列表，用于结果提示。"""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return []
    if not isinstance(value, dict):
        return []
    return [str(k) for k, v in value.items() if not str(v).isascii()]


# 模块级共享连接池：复用 TCP/TLS 连接，降低多次推送的握手开销。
# httpx.Client 是线程安全的，可用于 Django 多线程请求。
# 注意：不启用 follow_redirects，重定向由 _http_post 手动逐跳校验 SSRF。
_HTTP_CLIENT = httpx.Client(
    follow_redirects=False,
    limits=httpx.Limits(
        max_connections=_int_setting('LAYUIX_MESSAGE_MAX_CONNECTIONS', 100, maximum=1000),
        max_keepalive_connections=_int_setting(
            'LAYUIX_MESSAGE_KEEPALIVE_CONNECTIONS', 20, maximum=200
        ),
        keepalive_expiry=float(_int_setting(
            'LAYUIX_MESSAGE_KEEPALIVE_EXPIRY_SECONDS', 30, minimum=1, maximum=600
        )),
    ),
)
MAX_REDIRECTS = _int_setting('LAYUIX_MESSAGE_MAX_REDIRECTS', 5, minimum=0, maximum=10)


def _pinned_request_url(url):
    """把 URL 的 host 替换为已校验 IP，返回 (请求URL, host, port)。

    HTTP 请求头 Host 与 HTTPS 的 SNI 会保留原域名，确保证书校验不受影响。
    """
    original, host, port, safe_ip = _resolve_safe_ip(url)
    parsed = urllib.parse.urlparse(original)
    netloc = '[%s]' % safe_ip if ':' in safe_ip else safe_ip
    if port and not ((parsed.scheme == 'https' and port == 443)
                     or (parsed.scheme == 'http' and port == 80)):
        netloc = '%s:%s' % (netloc, port)
    return urllib.parse.urlunparse(parsed._replace(netloc=netloc)), host, port


def _http_post(url, payload, headers=None, timeout=None):
    """发送 JSON POST，返回响应文本。

    使用共享 httpx 连接池，并把连接目标锁定到已校验的 IP，
    避免 DNS 重绑定绕过 SSRF 校验。重定向逐跳重新校验，杜绝跳转到内网。
    """
    if timeout is None:
        timeout = _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)
    custom_headers = _parse_headers(headers)
    request_headers = {
        'User-Agent': 'django-layuix-message-push/1.0',
        'Accept': 'application/json, text/plain, */*',
    }
    request_headers.update(custom_headers)

    current_url = url
    method = 'POST'
    body = payload
    # 与模型层脱敏规则保持一致：头名含这些关键词即视为凭证，跨域时剥离
    sensitive_header_keywords = (
        'authorization', 'cookie', 'token', 'secret', 'api_key', 'apikey', 'key',
    )
    for _hop in range(MAX_REDIRECTS + 1):
        pinned_url, host, port = _pinned_request_url(current_url)
        # 每跳使用独立 headers 副本，避免修改已发出请求的引用
        hop_headers = dict(request_headers)
        # Host 必须由目标域名决定，禁止用户覆盖；非标准端口需带端口号
        hop_headers['Host'] = host if port in (80, 443) else '%s:%s' % (host, port)
        extensions = {'sni_hostname': host} if pinned_url.startswith('https://') else None
        request_kwargs = {'json': body} if method == 'POST' and body is not None else {}
        try:
            response = _HTTP_CLIENT.request(
                method, pinned_url, headers=hop_headers,
                timeout=timeout, extensions=extensions, **request_kwargs,
            )
        except httpx.HTTPError as exc:
            raise MessagePushError('请求失败：%s' % exc) from exc

        if response.status_code in (301, 302, 303, 307, 308) and response.headers.get('Location'):
            if _hop >= MAX_REDIRECTS:
                raise MessagePushError('重定向次数超过 %s 次' % MAX_REDIRECTS)
            location = urllib.parse.urljoin(current_url, response.headers['Location'])
            _validate_webhook_url(location)  # 逐跳校验协议与内网 IP
            # 禁止 HTTPS → HTTP 降级，避免明文传输鉴权信息
            if urllib.parse.urlparse(current_url).scheme == 'https' \
                    and urllib.parse.urlparse(location).scheme != 'https':
                raise MessagePushError('不允许从 HTTPS 重定向到 HTTP')
            # 跨域重定向：永久剥离鉴权头，后续跳回原域名也不恢复（与 httpx 一致）
            if urllib.parse.urlparse(location).hostname.lower() != urllib.parse.urlparse(current_url).hostname.lower():
                for name in list(request_headers):
                    lowered = name.lower()
                    if any(word in lowered for word in sensitive_header_keywords):
                        request_headers.pop(name, None)
            current_url = location
            if response.status_code == 303 or (response.status_code in (301, 302) and method == 'POST'):
                method, body = 'GET', None  # 遵循标准重定向语义，避免重复投递
                request_headers.pop('Content-Type', None)  # GET 无需 Content-Type
            continue

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # 第三方响应体可能含令牌/PII，绝不进入异常、接口响应或发送日志。
            status = exc.response.status_code if exc.response is not None else 'unknown'
            host = urllib.parse.urlparse(current_url).hostname or ''
            logger.warning('Message push HTTP error: status=%s host=%s', status, host)
            raise MessagePushError('HTTP %s' % status) from exc
        return response.text
    raise MessagePushError('重定向次数超过 %s 次' % MAX_REDIRECTS)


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


def _render_json_values(value, context):
    """递归渲染 JSON 对象中的字符串值，保持 JSON 结构合法。

    变量值含引号/反斜杠时通过 render_template 注入会被当作 JSON 语法，
    这里对变量值做 JSON 转义后再替换，确保结构不被破坏。
    """
    if isinstance(value, dict):
        return {k: _render_json_values(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_render_json_values(v, context) for v in value]
    if not isinstance(value, str):
        return value
    result = value
    for key in re.findall(r'\{\{\s*(\w+)\s*\}\}', result):
        if key not in context:
            continue
        raw = '' if context[key] is None else str(context[key])
        # 值已是解析后的 Python 字符串，最终由 httpx json= 统一序列化，
        # 此处直接替换即可；自动序列化会正确转义引号与反斜杠。
        result = re.sub(r'\{\{\s*%s\s*\}\}' % re.escape(key), lambda _m, v=raw: v, result)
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


def _markdown_to_html(text, subject=''):
    """把 Markdown / 纯文本正文包装成带标题的 HTML 邮件卡片。

    参考成熟项目做法，但修正了换行替换顺序并去掉硬编码业务文案。
    """
    import html as html_lib
    import uuid
    raw = str(text or '')
    # 链接与加粗先转成占位符，避免 escape 破坏标签。
    # 用随机 token 而非固定 NUL 序列，避免正文含相同字面量时被误替换。
    token = 'LNK%s' % uuid.uuid4().hex
    links = []
    def _keep_link(match):
        links.append((match.group(1), match.group(2)))
        return '\x00%s%d\x00' % (token, len(links) - 1)
    raw = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', _keep_link, raw)
    raw = html_lib.escape(raw)
    raw = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', raw)
    # 先处理双换行，再处理单换行，避免顺序错误
    paragraphs = re.split(r'\n{2,}', raw)
    body = ''.join(
        '<p style="margin:0 0 10px;">%s</p>' % '<br>'.join(p.split('\n'))
        for p in paragraphs if p.strip()
    )
    for idx, (label, url) in enumerate(links):
        body = body.replace(
            '\x00%s%d\x00' % (token, idx),
            '<a href="%s" style="color:#1890ff;">%s</a>' % (
                html_lib.escape(url, quote=True), html_lib.escape(label),
            ),
        )
    title = html_lib.escape(str(subject or '系统通知'))
    return (
        '<div style="max-width:680px;margin:0 auto;border:1px solid #e2e8f0;'
        'border-radius:8px;overflow:hidden;font-family:Arial,sans-serif;color:#333;">'
        '<div style="background:#1E9FFF;color:#fff;padding:16px 20px;font-size:18px;font-weight:bold;">'
        + title +
        '</div><div style="padding:20px;background:#f9f9f9;">'
        + body +
        '</div><div style="padding:12px 20px;background:#f0f0f0;border-top:1px solid #e0e0e0;'
        'text-align:center;color:#666;font-size:12px;">django-layuix 消息推送</div></div>'
    )


def _normalize_at(at):
    """规范化 @ 参数：手机号/userid 列表与 @所有人开关。"""
    at = at if isinstance(at, dict) else {}
    def _list(value):
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            return [item.strip() for item in re.split(r'[,;，；\s]+', value) if item.strip()]
        return []
    return {
        'mobiles': _list(at.get('mobiles') or at.get('at_mobiles')),
        'user_ids': _list(at.get('user_ids') or at.get('at_user_ids')),
        'all': at.get('all') in (True, 1, '1', 'true', 'True')
        or at.get('is_at_all') in (True, 1, '1', 'true', 'True'),
    }


def build_payload(channel_type, subject, content, template_type='markdown', at=None):
    """按渠道类型构建消息体，模板格式决定富文本呈现方式，at 控制 @人。"""
    subject = str(subject or '')
    content = str(content or '')
    fmt = str(template_type or 'markdown').lower()
    if fmt not in ('markdown', 'html', 'text'):
        fmt = 'markdown'
    mention = _normalize_at(at)
    if channel_type == 'dingtalk':
        # 官方要求：text 内容里也要出现 @手机号/@userid，配合 at 字段才生效
        at_text = ' '.join(
            ['@all' if mention['all'] else '']
            + ['@%s' % item for item in mention['mobiles']]
            + ['@%s' % item for item in mention['user_ids']]
        ).strip()
        at_field = {}
        if mention['all']:
            at_field['isAtAll'] = True
        if mention['mobiles']:
            at_field['atMobiles'] = mention['mobiles']
        if mention['user_ids']:
            at_field['atUserIds'] = mention['user_ids']
        body_text = '%s\n%s' % (subject, content)
        if at_text:
            body_text = '%s\n%s' % (body_text, at_text)
        payload = {
            'msgtype': 'text', 'text': {'content': body_text},
        }
        if fmt != 'text':
            markdown_text = _html_to_text(content) if fmt == 'html' else content
            if at_text:
                markdown_text = '%s\n\n%s' % (markdown_text, at_text)
            payload = {
                'msgtype': 'markdown',
                'markdown': {'title': subject[:64], 'text': '### %s\n\n%s' % (subject, markdown_text)},
            }
        if at_field:
            payload['at'] = at_field
        return payload
    if channel_type == 'wecom':
        body_text = '### %s\n\n%s' % (subject, content)
        if fmt != 'text':
            markdown_text = _html_to_text(content) if fmt == 'html' else content
            # 企微 markdown 用 <@userid> 扩展语法 @人，markdown_v2 才不支持
            at_text = ' '.join(
                (['<@all>'] if mention['all'] else [])
                + ['<@%s>' % item for item in (mention['user_ids'] or mention['mobiles'])]
            )
            markdown_text = '%s\n\n%s' % (markdown_text, at_text) if at_text else markdown_text
            return {'msgtype': 'markdown', 'markdown': {'content': '### %s\n\n%s' % (subject, markdown_text)}}
        payload = {'msgtype': 'text', 'text': {'content': '%s\n%s' % (subject, content)}}
        if mention['all']:
            payload['text']['mentioned_list'] = ['@all']
        elif mention['user_ids']:
            payload['text']['mentioned_list'] = mention['user_ids']
        elif mention['mobiles']:
            payload['text']['mentioned_mobile_list'] = mention['mobiles']
        return payload
    if channel_type == 'feishu':
        # 飞书卡片 lark_md 对标题支持有限，剥掉行首 # 号
        card_text = re.sub(r'^#{1,6}\s*', '', content, flags=re.MULTILINE) if fmt != 'html' else _html_to_text(content)
        # 官方 at 标签：自定义机器人只支持 open_id（ou_ 开头）或 all
        at_tags = []
        if mention['all']:
            at_tags.append('<at id=all></at>')
        for user_id in mention['user_ids']:
            at_tags.append('<at id=%s></at>' % user_id)
        if at_tags:
            card_text = '%s\n\n%s' % (card_text, ' '.join(at_tags))
        if fmt == 'text':
            text_content = '%s\n%s' % (subject, content)
            if at_tags:
                text_content = '%s\n%s' % (text_content, ' '.join(at_tags))
            return {'msg_type': 'text', 'content': {'text': text_content}}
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
    # 返回原始 base64，由 urlencode 统一编码一次；提前 quote 会导致 %25 双重编码
    return timestamp, sign


def _send_wecom(config, subject, content, template_type='markdown', at=None):
    payload = build_payload('wecom', subject, content, template_type, at=at)
    response = _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)))
    return {'response': response[:500]}


def _send_dingtalk(config, subject, content, template_type='markdown', at=None):
    payload = build_payload('dingtalk', subject, content, template_type, at=at)
    url = config['webhook']
    if config.get('secret'):
        timestamp, sign = _dingtalk_sign(str(config['secret']))
        url = '%s%s%s' % (
            url, '&' if '?' in url else '?', urllib.parse.urlencode(
                {'timestamp': timestamp, 'sign': sign},
            ),
        )
    return {'response': _http_post(url, payload, timeout=int(config.get('timeout') or _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)))[:500]}


def _send_feishu(config, subject, content, template_type='markdown', at=None):
    payload = build_payload('feishu', subject, content, template_type, at=at)
    return {'response': _http_post(config['webhook'], payload, timeout=int(config.get('timeout') or _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)))[:500]}


def get_mail_config():
    """读取系统配置中的邮箱设置（JSON）；DB/格式异常记录日志后返回空配置。"""
    import logging
    logger = logging.getLogger(__name__)
    try:
        from .models import SystemConfig
        row = SystemConfig.objects.filter(key='mail_config').first()
        raw = row.value if row else ''
        if not raw:
            return {}
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError) as exc:
        logger.warning('邮箱系统配置 mail_config 不是合法 JSON，将使用默认发件人：%s', exc)
        return {}
    except Exception as exc:
        # 数据库未迁移或连接故障时降级，但要留下可排查的日志
        logger.warning('读取邮箱系统配置失败，将使用默认发件人：%s', exc)
        return {}


def resolve_email_recipients(recipients):
    """解析邮件收件人，兼容对象数组与历史逗号分隔字符串。

    对象数组格式：[{'type': 'user', 'id': 1}, {'type': 'email', 'email': 'a@b.c'}]
    用户类型会实时查库取 email（用户改邮箱后无需改配置），最终去重。
    """
    import re
    result = []
    items = recipients if isinstance(recipients, (list, tuple)) else (
        [item.strip() for item in str(recipients or '').split(',') if item.strip()]
    )
    for item in items:
        if isinstance(item, dict):
            if item.get('type') == 'user' and item.get('id'):
                from django.contrib.auth import get_user_model
                try:
                    user_id = int(item['id'])
                except (TypeError, ValueError):
                    raise MessagePushError('邮件收件人用户 ID 无效：%s' % item['id'])
                User = get_user_model()
                user = User.objects.filter(pk=user_id).first()
                if user and getattr(user, 'email', ''):
                    result.append(user.email)
            elif item.get('type') == 'email' and item.get('email'):
                result.append(str(item['email']).strip())
        elif isinstance(item, str) and item.strip():
            value = item.strip()
            # 兼容 "用户名 (邮箱)" 历史格式
            match = re.search(r'\(([^()]+@[^()]+\.[^()]+)\)', value)
            result.append(match.group(1) if match else value)
    return list(dict.fromkeys([item for item in result if item]))


def _send_email(config, subject, content, template_type='markdown', at=None):
    # _recipients_override 由 send_message 临时注入，仅本次发送生效，不落库
    recipients = resolve_email_recipients(config.get('_recipients_override') or config.get('recipients'))
    if not recipients:
        raise MessagePushError('邮箱渠道缺少收件人')
    mail_config = get_mail_config()
    from_email = (config.get('from_email') or mail_config.get('default_from_email')
                  or mail_config.get('from_email') or mail_config.get('username')
                  or getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost'))
    fmt = str(template_type or 'markdown').lower()
    if fmt == 'html':
        html_body = content
    elif fmt == 'text':
        html_body = _markdown_to_html(content, subject)
    else:
        html_body = _markdown_to_html(content, subject)
    email = EmailMultiAlternatives(subject, _html_to_text(html_body), from_email, recipients)
    email.attach_alternative(html_body, 'text/html')
    email.send(fail_silently=False)
    return {'recipients': ','.join(recipients), 'format': fmt}


def _send_webhook(config, subject, content, template_type='markdown', at=None):
    payload = _parse_body_json(config.get('body_json'))
    if payload is None:
        payload = {
            'channel': config.get('name') or 'webhook',
            'subject': subject,
            'content': content,
            'timestamp': int(time.time()),
        }
    headers = _parse_headers(config.get('headers'))
    url = config['url']
    result = {'response': _http_post(
        url, payload, headers=headers, timeout=int(config.get('timeout') or _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)),
    )[:500]}
    encoded = _encoded_header_names(config.get('headers'))
    if encoded:
        result['notice'] = '以下请求头含非 ASCII 值，已按 RFC 3986 自动 URL 编码：%s' % ', '.join(encoded)
    return result


def _send_api(config, subject, content, template_type='markdown', at=None):
    payload = _parse_body_json(config.get('body_json'))
    if payload is None:
        payload = {
            'subject': subject,
            'content': content,
            'source': 'django-layuix',
            'timestamp': int(time.time()),
        }
    headers = _parse_headers(config.get('headers'))
    if config.get('token'):
        headers['Authorization'] = 'Bearer %s' % config['token']
    endpoint = config['endpoint']
    result = {'response': _http_post(
        endpoint, payload, headers=headers, timeout=int(config.get('timeout') or _int_setting('LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS', 10, maximum=300)),
    )[:500]}
    encoded = _encoded_header_names(config.get('headers'))
    if encoded:
        result['notice'] = '以下请求头含非 ASCII 值，已按 RFC 3986 自动 URL 编码：%s' % ', '.join(encoded)
    return result


ADAPTERS = {
    'wecom': _send_wecom,
    'dingtalk': _send_dingtalk,
    'feishu': _send_feishu,
    'email': _send_email,
    'webhook': _send_webhook,
    'api': _send_api,
}


def send_message(channel, subject, content, template_type='markdown',
                 context=None, at=None, default_values=None, recipients_override=None):
    """向指定渠道发送消息，返回统一结果字典。

    template_type 决定富文本格式（markdown/html/text），context 用于 {{变量}} 渲染，
    default_values 为变量兜底（显式 context 优先），at 为各渠道 @人配置。
    recipients_override 仅对邮箱渠道生效，临时覆盖渠道默认收件人（不落库）。
    本函数始终真实投递，不提供预览模式。
    """
    started = time.time()
    request_id = _request_id(channel.channel_type)
    try:
        config = validate_config(channel.channel_type, channel.config)
        if recipients_override and channel.channel_type == 'email':
            config['_recipients_override'] = recipients_override
        adapter = ADAPTERS.get(channel.channel_type)
        if not adapter:
            raise MessagePushError('不支持的渠道类型：%s' % channel.channel_type)
        merged = dict(default_values or {})
        merged.update(context or {})
        subject = render_template(subject, merged)
        content = render_template(content, merged)
        # 自定义 JSON 正文：先解析为对象再渲染值，避免变量含引号/反斜杠破坏 JSON 结构
        if config.get('body_json') and isinstance(config['body_json'], str):
            parsed_body = _parse_body_json(config['body_json'])
            config['body_json'] = _render_json_values(parsed_body, merged)
        detail = adapter(config, subject or '', content or '', template_type, at=at)
        return {
            'ok': True,
            'status': 'success',
            'request_id': request_id,
            'cost_ms': int((time.time() - started) * 1000),
            'detail': detail,
        }
    except Exception as exc:
        if isinstance(exc, MessagePushError):
            error = str(exc)[:200]
            logger.warning(
                'Message push failed: channel=%s request_id=%s error=%s',
                channel.channel_type, request_id, error,
            )
        else:
            # 未知异常可能携带 URL/凭据等敏感细节，只回显类型并把堆栈留在服务端日志。
            logger.exception(
                'Message push failed: channel=%s request_id=%s',
                channel.channel_type, request_id,
            )
            error = '%s（详情见服务端日志）' % type(exc).__name__
        return {
            'ok': False,
            'status': 'failed',
            'request_id': request_id,
            'cost_ms': int((time.time() - started) * 1000),
            'error': error,
        }
