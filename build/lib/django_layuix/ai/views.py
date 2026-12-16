# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : views.py
# -----------------------------
"""AI 配置 API（从 ops 拆出）。"""
import base64
import io
import ipaddress
import json
import mimetypes
import ntpath
import posixpath
import re
import socket
import urllib.error
import urllib.request
import zipfile
from urllib.parse import urlparse

from django.conf import settings
from django.utils.translation import gettext as _
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.permissions import has_permission
from django_layuix.rbac.views import api_login_required, api_permission_required, get_request_body, success_response, error_response
from django_layuix.rbac.pagination import (
    get_int_setting, paginate_queryset,
)

def fmt_time(dt, format_str='%Y-%m-%d %H:%M:%S'):
    from django.utils.timezone import localtime
    if dt is None:
        return ''
    return localtime(dt).strftime(format_str)


def _float_setting(name, default, minimum=0.0, maximum=2.0):
    """读取浮点型配置，非法值回落到默认值并钳制范围。"""
    try:
        value = float(getattr(settings, name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _mask_key(api_key):
    """对 API Key 脱敏后展示。"""
    if not api_key:
        return ''
    if len(api_key) > 12:
        return api_key[:8] + '****' + api_key[-4:]
    return '****'


# 云元数据常见主机与地址：即使 DNS 解析结果暂时正常也直接拒绝。
_AI_METADATA_HOSTS = frozenset({
    'metadata', 'metadata.google.internal', 'metadata.goog',
    'metadata.azure.com', 'instance-data', 'instance-data.ec2.internal',
})
_AI_METADATA_IPS = frozenset({
    '169.254.169.254', '169.254.170.2', '100.100.100.200', 'fd00:ec2::254',
})


def _validate_ai_base_url(value):
    """校验 AI Base URL，返回原值；非法时抛 ValueError。

    与 rbac.message_push._resolve_safe_ip 的 SSRF 规则保持一致：仅允许
    http/https，默认拒绝私网、回环、链路本地、保留、组播、未指定地址及
    云元数据地址。settings.LAYUIX_AI_ALLOW_PRIVATE_BASE_URL=True 时仅放开
    IP 段检查（用于本机/容器测试），协议与字符白名单仍然生效。
    保存与发起请求前均调用，避免配置后设置变更导致校验失效。
    """
    text = '' if value is None else str(value).strip()
    if not text:
        return ''
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in text):
        raise ValueError(_('Base URL 不能包含控制字符'))
    if any(ch in text for ch in ('"', "'", '`')):
        raise ValueError(_('Base URL 不能包含引号'))
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname:
        raise ValueError(_('Base URL 必须使用 http 或 https'))
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(_('Base URL 端口无效')) from exc
    if getattr(settings, 'LAYUIX_AI_ALLOW_PRIVATE_BASE_URL', False):
        return text
    hostname = parsed.hostname.lower().rstrip('.')
    if hostname in _AI_METADATA_HOSTS:
        raise ValueError(_('Base URL 不允许指向云元数据地址'))
    try:
        infos = socket.getaddrinfo(
            hostname, port or (443 if parsed.scheme == 'https' else 80)
        )
    except OSError as exc:
        raise ValueError(_('Base URL 无法解析：%(error)s') % {'error': exc}) from exc
    for info in infos:
        address_text = info[4][0]
        try:
            address = ipaddress.ip_address(address_text)
        except ValueError as exc:
            raise ValueError(_('Base URL 域名解析失败')) from exc
        candidates = [address]
        # IPv4-mapped / 6to4 地址可能把内网 IPv4 藏在 IPv6 里。
        for attr in ('ipv4_mapped', 'sixtofour'):
            mapped = getattr(address, attr, None)
            if mapped is not None:
                candidates.append(mapped)
        for candidate in candidates:
            if (address_text in _AI_METADATA_IPS or candidate.is_private
                    or candidate.is_loopback or candidate.is_link_local
                    or candidate.is_reserved or candidate.is_unspecified
                    or candidate.is_multicast):
                raise ValueError(_('Base URL 不允许指向内网或保留地址'))
    return text


def _load_ai_configs():
    """仅从数据库加载 AI 配置。"""
    from django_layuix.ai.models import AIModelConfig
    
    configs = []
    try:
        db_configs = AIModelConfig.objects.all().order_by('-is_default', '-create_time')
        for cfg in db_configs:
            configs.append({
                'id': str(cfg.id),
                'name': cfg.name,
                'provider': cfg.provider,
                'api_key': cfg.api_key,
                'base_url': cfg.base_url,
                'model': cfg.model,
                'is_default': cfg.is_default,
                'is_active': cfg.is_active,
                'create_time': fmt_time(cfg.create_time),
                'update_time': fmt_time(cfg.update_time),
            })
    except Exception:
        pass
    
    return configs


def _save_ai_configs(configs):
    """只保存传入的目标行；更新使用 update_fields，避免整表读-改-全量写。"""
    from django_layuix.ai.models import AIModelConfig

    fields = ('name', 'provider', 'api_key', 'base_url', 'model',
              'max_tokens', 'is_default', 'is_active')
    try:
        for cfg_data in configs:
            config_id = cfg_data.get('id')
            if config_id:
                cfg_obj = AIModelConfig.objects.filter(pk=config_id).first()
                if cfg_obj is None:
                    raise AIModelConfig.DoesNotExist('配置不存在：%s' % config_id)
            else:
                cfg_obj = AIModelConfig()
            update_fields = set()
            for field in fields:
                if field in cfg_data:
                    setattr(cfg_obj, field, cfg_data[field])
                    update_fields.add(field)
            if config_id:
                # 掩码回传时 cfg_data 不含 api_key，数据库真实密钥保持不变
                cfg_obj.save(update_fields=update_fields | {'update_time'})
            else:
                cfg_obj.save()
            # 将数据库生成的真实 ID 回写，解决新建时 ID 不匹配的问题
            cfg_data['id'] = str(cfg_obj.pk)
    except Exception as exc:
        # 不吞异常：DB 失败必须让调用方返回 500，不能伪装成功
        raise RuntimeError('保存 AI 配置失败：%s' % exc) from exc



def _save_or_error(configs):
    """保存配置；失败时返回 500 响应，成功返回 None。"""
    try:
        _save_ai_configs(configs)
    except Exception as exc:
        return error_response(str(exc), 500)
    return None


AI_MAX_OUTPUT_TOKENS = 128000


def _resolve_analysis_max_tokens(config):
    """日志分析输出上限：模型配置优先，异常值回退全局配置并再次钳制。"""
    try:
        configured = int(config.get('max_tokens') or 0)
    except (TypeError, ValueError):
        configured = 0
    if 1 <= configured <= AI_MAX_OUTPUT_TOKENS:
        return configured
    fallback = get_int_setting('LAYUIX_AI_ANALYSIS_MAX_TOKENS', 8000, minimum=1)
    return min(max(1, fallback), AI_MAX_OUTPUT_TOKENS)


def _get_default_ai_config():
    """Get the default (active) AI config for use in AI analysis.
    优先使用数据库中的默认配置，回退到 settings.py
    """
    from django.conf import settings
    from django_layuix.ai.models import AIModelConfig
    
    # 优先从数据库获取默认配置
    try:
        default_config = AIModelConfig.get_default_config()
        if default_config:
            return {
                'api_key': default_config.api_key,
                'base_url': default_config.base_url,
                'model': default_config.model,
                'max_tokens': default_config.max_tokens,
            }
    except Exception:
        pass
    
    # settings.py 回退逻辑
    return {
        'api_key': getattr(settings, 'LAYUI_AI_API_KEY', ''),
        'base_url': getattr(settings, 'LAYUI_AI_BASE_URL', ''),
        'model': getattr(settings, 'LAYUI_AI_MODEL', 'gpt-4o-mini'),
        'max_tokens': get_int_setting('LAYUIX_AI_ANALYSIS_MAX_TOKENS', 8000, minimum=1),
    }


# ---------- API 视图 ----------

def _ai_config_list_payload(row):
    """列表字段：api_key 仅以掩码形式返回，与旧接口保持一致。"""
    return {
        'id': str(row.pk),
        'name': row.name or row.model,
        'provider': row.provider or 'custom',
        'api_key_masked': _mask_key(row.api_key),
        'api_key_set': bool(row.api_key),
        'base_url': row.base_url or '',
        'model': row.model or '',
        'max_tokens': int(row.max_tokens or 0),
        'is_default': bool(row.is_default),
        'create_time': fmt_time(row.create_time),
        'update_time': fmt_time(row.update_time),
    }


def _ai_config_detail_payload(row):
    """详情字段：保持旧接口字段集合，不暴露原始 api_key。"""
    return {
        'id': str(row.pk),
        'name': row.name or '',
        'provider': row.provider or 'custom',
        'api_key_masked': _mask_key(row.api_key),
        'api_key_set': bool(row.api_key),
        'base_url': row.base_url or '',
        'model': row.model or '',
        'max_tokens': int(row.max_tokens or 0),
        'is_default': bool(row.is_default),
    }


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_config_list(request):
    """分页列出 AI 模型配置（api_key 已脱敏），支持关键词搜索。"""
    from django.db.models import Q
    from django_layuix.ai.models import AIModelConfig

    keyword = request.GET.get('keyword', '').strip().lower()
    # 中文厂商名称到英文的映射（用于搜索）
    PROVIDER_CN_MAP = {
        '智谱': 'zhipu',
        '通义': 'qwen',
        '千问': 'qwen',
        '阿里': 'qwen',
        'openai': 'openai',
        'deepseek': 'deepseek',
        '深度': 'deepseek',
        'kimi': 'moonshot',
        '月之': 'moonshot',
        'moonshot': 'moonshot',
        '自定义': 'custom',
    }
    queryset = AIModelConfig.objects.all().order_by('-is_default', '-create_time')
    if keyword:
        condition = (
            Q(name__icontains=keyword)
            | Q(provider__icontains=keyword)
            | Q(model__icontains=keyword)
        )
        for cn_name, en_provider in PROVIDER_CN_MAP.items():
            if cn_name in keyword:
                condition |= Q(provider__iexact=en_provider)
        queryset = queryset.filter(condition)
    # 分页在 QuerySet 上完成，仅序列化当前页，不构建含 api_key 的全表 dict
    return success_response(paginate_queryset(queryset, request, _ai_config_list_payload))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_config_get(request):
    """按 ID 获取单个 AI 配置。"""
    from django_layuix.ai.models import AIModelConfig

    config_id = request.GET.get('id', '')
    if not config_id:
        return error_response(_('缺少配置 ID'), 400)
    try:
        row = AIModelConfig.objects.filter(pk=config_id).first()
    except (TypeError, ValueError):
        row = None
    if row is None:
        return error_response(_('配置不存在'), 404)
    return success_response(_ai_config_detail_payload(row))


@csrf_exempt
@api_login_required
def ai_config_save(request):
    """创建或更新 AI 配置。POST 请求体：{id?, name, provider, api_key, base_url, model, is_default?}；传 id 表示更新，否则创建。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from django_layuix.ai.models import AIModelConfig

    body = get_request_body(request)
    config_id = str(body.get('id') or '').strip()
    required_code = 'ai_config:edit' if config_id else 'ai_config:add'
    if not has_permission(request.user, required_code, request):
        return error_response(_('无权限'), 403)
    name = str(body.get('name') or '').strip()
    provider = str(body.get('provider') or 'custom').strip()
    api_key = str(body.get('api_key') or '').strip()
    model = str(body.get('model') or '').strip()
    is_default = bool(body.get('is_default', False))
    raw_max_tokens = body.get('max_tokens')
    max_tokens = None
    if raw_max_tokens not in (None, ''):
        try:
            max_tokens = int(raw_max_tokens)
        except (TypeError, ValueError):
            return error_response(_('最大输出Token无效'), 400)
        if not 1 <= max_tokens <= AI_MAX_OUTPUT_TOKENS:
            return error_response(
                _('最大输出Token需在 1 到 %(max)s 之间') % {'max': AI_MAX_OUTPUT_TOKENS}, 400
            )

    if not model:
        return error_response(_('模型名称不能为空'), 400)
    try:
        base_url = _validate_ai_base_url(body.get('base_url'))
    except ValueError as exc:
        return error_response(str(exc), 400)

    # 只构造目标行的数据；不再读取整表后逐行回写
    entry = {
        'name': name or model,
        'provider': provider,
        'base_url': base_url,
        'model': model,
    }
    if config_id:
        if not config_id.isdigit():
            return error_response(_('配置不存在'), 404)
        existing = AIModelConfig.objects.filter(pk=config_id).first()
        if existing is None:
            return error_response(_('配置不存在'), 404)
        # 旧客户端不提交 max_tokens 时保留原值，避免更新模型名等操作意外重置上限。
        entry['max_tokens'] = max_tokens if max_tokens is not None else existing.max_tokens
        if not api_key:
            return error_response(_('API Key 不能为空'), 400)
        # api_key 为掩码时不写入该字段，数据库原密钥保持不变
        if '****' not in api_key:
            entry['api_key'] = api_key
        entry['id'] = config_id
        if is_default:
            entry['is_default'] = True
    else:
        if not api_key or '****' in api_key:
            return error_response(_('API Key 不能为空'), 400)
        entry['api_key'] = api_key
        entry['max_tokens'] = max_tokens if max_tokens is not None else 8000
        # 第一条配置自动成为默认配置
        if is_default or not AIModelConfig.objects.exists():
            entry['is_default'] = True

    err = _save_or_error([entry])
    if err:
        return err
    if config_id:
        return success_response(msg=_('配置更新成功'))
    # _save_ai_configs 已把数据库生成的真实 ID 回写到 entry
    return success_response({'id': entry['id']}, msg=_('配置添加成功'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:delete')
def ai_config_delete(request, config_id):
    """按 ID 删除 AI 配置。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from django_layuix.ai.models import AIModelConfig

    if not str(config_id or '').isdigit():
        return error_response(_('配置不存在'), 404)
    removed = AIModelConfig.objects.filter(pk=config_id).delete()[0]
    if not removed:
        return error_response(_('配置不存在'), 404)
    # 若删除的是默认配置，把剩余第一条启用配置设为默认
    if not AIModelConfig.objects.filter(is_default=True).exists():
        first = AIModelConfig.objects.filter(is_active=True).order_by('-create_time').first()
        if first:
            first.is_default = True
            first.save(update_fields=['is_default', 'update_time'])
    return success_response(msg=_('配置已删除'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:set_default')
def ai_config_set_default(request, config_id):
    """将某个配置设为 AI 分析默认（启用）配置。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from django.db import transaction
    from django.utils import timezone
    from django_layuix.ai.models import AIModelConfig

    try:
        pk = int(config_id)
    except (TypeError, ValueError):
        return error_response(_('配置不存在'), 404)
    with transaction.atomic():
        row = AIModelConfig.objects.filter(pk=pk).first()
        if row is None:
            return error_response(_('配置不存在'), 404)
        if not row.is_active:
            return error_response(_('未启用的配置不能设为默认'), 400)
        # 批量清除其他默认，避免逐行 save 与并发写全表
        AIModelConfig.objects.filter(is_default=True).exclude(pk=pk).update(
            is_default=False, update_time=timezone.now(),
        )
        row.is_default = True
        row.save(update_fields=['is_default', 'update_time'])
    return success_response(msg=_('已设为默认'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:test')
def ai_config_test(request):
    """通过简单请求测试 AI 配置。POST 请求体：{id?}；传 id 测试指定配置，否则测试默认配置。"""
    import logging
    logger = logging.getLogger(__name__)

    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    def clean_config_value(value, is_url=False):
        """清理配置值：去除首尾空格、反引号、引号等"""
        if not value:
            return ''
        cleaned = str(value).strip()
        for char in ['`', "'", '"']:
            cleaned = cleaned.strip(char)
        if is_url and cleaned:
            cleaned = cleaned.rstrip('/')
        return cleaned

    body = get_request_body(request)
    config_id = str(body.get('id') or '').strip()

    if config_id:
        from django_layuix.ai.models import AIModelConfig

        try:
            row = AIModelConfig.objects.filter(pk=config_id).first()
        except (TypeError, ValueError):
            row = None
        if row is None:
            return error_response(_('配置不存在，请刷新页面后重试'), 404)
        config = {
            'api_key': clean_config_value(row.api_key),
            'base_url': clean_config_value(row.base_url, is_url=True),
            'model': clean_config_value(row.model),
        }
    else:
        raw_config = _get_default_ai_config()
        config = {
            'api_key': clean_config_value(raw_config.get('api_key', '')),
            'base_url': clean_config_value(raw_config.get('base_url', ''), is_url=True),
            'model': clean_config_value(raw_config.get('model', '')),
        }

    logger.info(f'[AI Config Test] Config ID: {config_id or "default"}')
    logger.info(f'[AI Config Test] Base URL: "{config.get("base_url", "")}" (length: {len(config.get("base_url", ""))})')
    logger.info(f'[AI Config Test] Model: "{config.get("model", "")}" (length: {len(config.get("model", ""))})')
    logger.info(f'[AI Config Test] API Key length: {len(config.get("api_key", ""))}')

    if not config.get('api_key'):
        return error_response(_('未配置 API Key，请在配置中填写有效的 API 密钥'), 400)

    if not config.get('model'):
        return error_response(_('未配置模型名称，请填写正确的模型名称（如：gpt-4o-mini, qwen-turbo, deepseek-chat 等）'), 400)

    # 请求前再次校验：保存后 settings 开关可能变化，历史数据也可能不合规
    try:
        config['base_url'] = _validate_ai_base_url(config.get('base_url'))
    except ValueError as exc:
        return error_response(str(exc), 400)

    try:
        from openai import OpenAI
        client_kwargs = {'api_key': config['api_key']}
        if config.get('base_url'):
            client_kwargs['base_url'] = config['base_url']
        client = OpenAI(**client_kwargs)

        response = client.chat.completions.create(
            model=config['model'],
            messages=[{"role": "user", "content": "Hi, reply with just 'OK'."}],
            max_tokens=10,
            timeout=15,
        )
        reply = response.choices[0].message.content
        return success_response({'reply': reply, 'model': config['model']})
    except ImportError:
        return error_response(_('未安装 openai 库，请运行: pip install openai'), 400)
    except Exception as e:
        error_msg = str(e)
        logger.error(f'[AI Config Test] Error: {error_msg}')

        if 'model is not found' in error_msg.lower() or 'model_not_found' in error_msg.lower():
            debug_info = (
                f'模型 "{config["model"]}" 不存在或不可用。\n\n'
                f'=== 调试信息 ===\n'
                f'Base URL: "{config.get("base_url") or "(使用默认)"}"\n'
                f'Model: "{config["model"]}"\n'
                f'Model 长度: {len(config["model"])} 字符\n'
                f'API Key 长度: {len(config.get("api_key", ""))} 字符\n\n'
                f'=== 可能的原因 ===\n'
                f'1. 模型名称拼写错误（当前值：{config["model"]}）\n'
                f'2. 模型名称包含不可见字符（如空格、换行符等）\n'
                f'3. 该模型在您的 API 账户中未开通或无权访问\n'
                f'4. Base URL 与模型提供商不匹配\n'
                f'5. 使用了错误的 API 端点\n\n'
                f'=== 建议操作 ===\n'
                f'请检查 Admin 后台 AI 模型配置中的以下字段：\n'
                f'- 确认 Model 名称与您使用的 API 服务商文档一致\n'
                f'- 确认 Base URL 与该模型的正确端点匹配\n'
                f'- 确保字段值前后没有多余的空格或特殊字符\n'
                f'- 查阅您使用的 AI 服务商官方文档获取正确的模型名称'
            )
            return error_response(debug_info, 400)
        elif 'invalid_api_key' in error_msg.lower() or 'unauthorized' in error_msg.lower() or '401' in error_msg:
            return error_response(_('API Key 无效或已过期，请检查并更新您的 API 密钥'), 401)
        elif 'rate_limit' in error_msg.lower() or '429' in error_msg:
            return error_response(_('请求频率超限，请稍后重试或升级您的 API 套餐'), 429)
        elif 'timeout' in error_msg.lower() or 'timed out' in error_msg.lower():
            return error_response(_('连接超时，请检查网络或 Base URL 是否正确'), 408)
        elif 'connection' in error_msg.lower():
            return error_response(_('无法连接到 API 服务端（当前 Base URL：%(base)s）') % {
                'base': config.get('base_url') or '默认',
            }, 503)
        else:
            return error_response(_('连接测试失败: %(error)s') % {'error': error_msg}, 500)


# ==================== Skill / MCP 通用 CRUD ====================

from .models import SkillDefinition, MCPServer  # noqa: E402

# 仅允许白名单内的通用资源；未知 resource 统一返回 404。
_RESOURCE_MODELS = {
    'skills': SkillDefinition,
    'mcp-servers': MCPServer,
}


# ---------- Skill 包（SKILL.md / ZIP）辅助 ----------
_SKILL_NAME_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
_ZIP_UPLOAD_LIMIT = 10 * 1024 * 1024
_ZIP_FILE_LIMIT = 2 * 1024 * 1024
_ZIP_TOTAL_LIMIT = 20 * 1024 * 1024
_ZIP_FILE_COUNT_LIMIT = 200
_SKILL_FETCH_TIMEOUT = 15
_MCP_IMPORT_LIMIT = 200


def _is_safe_skill_path(path):
    """只接受 POSIX 风格的相对路径，拒绝绝对路径、..、反斜杠与 Zip Slip。"""
    if not isinstance(path, str) or not path or '\x00' in path:
        return False
    if '\\' in path or path.startswith('/') or posixpath.isabs(path):
        return False
    if ntpath.isabs(path) or re.match(r'^[A-Za-z]:', path):
        return False
    if any(part in ('', '.', '..') for part in path.split('/')):
        return False
    normalized = posixpath.normpath(path)
    return normalized == path and normalized not in ('.', '..') and not normalized.startswith('../')


def _encode_skill_file(content):
    """UTF-8 可解码存 text，否则存 base64；size 始终为原始字节数。"""
    try:
        return {'content': content.decode('utf-8'), 'encoding': 'text', 'size': len(content)}
    except UnicodeDecodeError:
        return {
            'content': base64.b64encode(content).decode('ascii'),
            'encoding': 'base64',
            'size': len(content),
        }


def _as_display_list(value, limit=20, label=_('字段')):
    """把逗号分隔字符串或数组归一化为字符串数组。"""
    if value in (None, ''):
        return []
    if isinstance(value, str):
        items = re.split(r'[,，\n\r]+', value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ValueError(_('%(label)s 必须是数组或逗号分隔字符串') % {'label': label})
    result = []
    for item in items:
        text = str(item).strip()
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _as_tools_list(value, limit=100):
    """工具列表允许字符串或对象，保持原结构但限制数量。"""
    if value in (None, ''):
        return []
    if not isinstance(value, (list, tuple)):
        raise ValueError(_('tools 必须是数组'))
    if len(value) > limit:
        raise ValueError(_('tools 最多包含 %(limit)s 项') % {'limit': limit})
    return list(value[:limit])


def _as_import_bool(value, label):
    """归一化导入数据中的布尔字段，拒绝模糊字符串。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ('true', '1', 'yes', 'on'):
            return True
        if normalized in ('false', '0', 'no', 'off'):
            return False
    raise ValueError(_('%(label)s 必须是布尔值') % {'label': label})


def _as_import_timeout(value):
    """归一化导入超时，限制在 1–600 秒。"""
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        raise ValueError(_('timeout 必须为正整数秒')) from None
    if not 1 <= timeout <= 600:
        raise ValueError(_('timeout 必须为正整数秒'))
    return timeout


def _check_yaml_duplicate_keys(node, visited=None):
    """yaml.safe_load 默认允许重复键，这里基于 compose 节点树显式拒绝。"""
    import yaml

    if visited is None:
        visited = set()
    if node is None or id(node) in visited:
        return
    visited.add(id(node))
    if isinstance(node, yaml.MappingNode):
        seen = []
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                raise ValueError(_('YAML 键必须为标量'))
            key = (key_node.tag, key_node.value)
            if key in seen:
                raise ValueError(_('YAML 存在重复键'))
            seen.append(key)
            _check_yaml_duplicate_keys(value_node, visited)
    elif isinstance(node, yaml.SequenceNode):
        for child in node.value:
            _check_yaml_duplicate_keys(child, visited)


def _split_skill_md(text):
    """拆出 frontmatter 与正文；正文为闭合分隔符之后的 Markdown。"""
    if text.startswith('\ufeff'):
        text = text[1:]
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != '---':
        raise ValueError(_('SKILL.md 缺少 frontmatter'))
    closing = None
    for index in range(1, len(lines)):
        if lines[index].strip() == '---':
            closing = index
            break
    if closing is None:
        raise ValueError(_('SKILL.md frontmatter 未闭合'))
    frontmatter = ''.join(lines[1:closing])
    body = ''.join(lines[closing + 1:]).lstrip('\r\n')
    return frontmatter, body


def _validate_skill_frontmatter(data):
    """校验官方 Agent Skills frontmatter，未知字段忽略。"""
    if not isinstance(data, dict):
        raise ValueError(_('SKILL.md frontmatter 必须是映射'))

    name = data.get('name')
    if (not isinstance(name, str) or not 1 <= len(name) <= 64
            or not _SKILL_NAME_RE.fullmatch(name)):
        raise ValueError(_('SKILL.md name 必须为 1-64 位小写字母、数字或连字符，且不能首尾或连续使用连字符'))

    description = data.get('description')
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 1024:
        raise ValueError(_('SKILL.md description 必须为 1-1024 字符'))

    license_value = ''
    if 'license' in data:
        license_value = data['license']
        if not isinstance(license_value, str) or len(license_value) > 200:
            raise ValueError(_('SKILL.md license 必须是不超过 200 字符的字符串'))

    compatibility = ''
    if 'compatibility' in data:
        compatibility = data['compatibility']
        if not isinstance(compatibility, str) or len(compatibility) > 500:
            raise ValueError(_('SKILL.md compatibility 必须是不超过 500 字符的字符串'))

    metadata = data.get('metadata', {})
    if not isinstance(metadata, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in metadata.items()):
        raise ValueError(_('SKILL.md metadata 必须是字符串到字符串的映射'))

    allowed_tools = ''
    if 'allowed-tools' in data:
        allowed_tools = data['allowed-tools']
        if not isinstance(allowed_tools, str) or len(allowed_tools) > 500:
            raise ValueError(_('SKILL.md allowed-tools 必须是不超过 500 字符的字符串'))

    return {
        'name': name,
        'description': description,
        'license': license_value,
        'compatibility': compatibility,
        'metadata': metadata,
        'allowed_tools': allowed_tools,
    }


def _validate_bundle_files(value):
    """校验表单提交的可选捆绑资源；SKILL.md 由表单字段统一生成。"""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(_('捆绑文件必须是 JSON 对象'))
    if len(value) > _ZIP_FILE_COUNT_LIMIT:
        raise ValueError(_('技能包最多包含 %(count)s 个文件') % {'count': _ZIP_FILE_COUNT_LIMIT})
    files = {}
    total = 0
    for path, entry in value.items():
        if path == 'SKILL.md':
            raise ValueError(_('SKILL.md 由表单字段自动生成，请勿在捆绑文件中填写'))
        if not _is_safe_skill_path(path):
            raise ValueError(_('捆绑文件路径无效：%(path)s') % {'path': path})
        if not isinstance(entry, dict):
            raise ValueError(_('捆绑文件 %(path)s 必须是对象') % {'path': path})
        encoding = str(entry.get('encoding', 'text') or 'text').lower()
        try:
            if encoding == 'base64':
                raw = base64.b64decode(str(entry.get('content', '')), validate=True)
            elif encoding == 'text':
                raw = str(entry.get('content', '')).encode('utf-8')
            else:
                raise ValueError('unsupported encoding')
        except (ValueError, TypeError) as exc:
            raise ValueError(_('捆绑文件 %(path)s 内容无效') % {'path': path}) from exc
        if len(raw) > _ZIP_FILE_LIMIT:
            raise ValueError(_('单个捆绑文件不能超过 2MB'))
        total += len(raw)
        if total > _ZIP_TOTAL_LIMIT:
            raise ValueError(_('技能包总大小不能超过 20MB'))
        files[path] = _encode_skill_file(raw)
    return files


def _build_skill_md_from_form(data):
    """用表单字段生成标准 Agent Skills 的 SKILL.md（frontmatter + 正文）。"""
    import yaml

    frontmatter = {
        'name': str(data.get('code') or data.get('name') or '').strip(),
        'description': str(data.get('description') or '').strip(),
    }
    license_value = str(data.get('license') or '').strip()
    compatibility = str(data.get('compatibility') or '').strip()
    allowed_tools = str(data.get('allowed_tools') or '').strip()
    metadata = data.get('metadata_json')
    if license_value:
        frontmatter['license'] = license_value
    if compatibility:
        frontmatter['compatibility'] = compatibility
    if isinstance(metadata, dict) and metadata:
        frontmatter['metadata'] = {str(key): str(value) for key, value in metadata.items()}
    if allowed_tools:
        frontmatter['allowed-tools'] = allowed_tools
    _validate_skill_frontmatter(frontmatter)
    body = str(data.get('prompt') or '').strip()
    frontmatter_text = yaml.safe_dump(
        frontmatter, allow_unicode=True, sort_keys=False, default_flow_style=False
    ).rstrip('\n')
    return '---\n%s\n---\n\n%s%s' % (frontmatter_text, body, '\n' if body else '')


def _parse_skill_markdown(text):
    import yaml

    frontmatter_text, body = _split_skill_md(text)
    try:
        node = yaml.compose(frontmatter_text, Loader=yaml.SafeLoader)
        _check_yaml_duplicate_keys(node)
        data = yaml.safe_load(frontmatter_text)
    except (yaml.YAMLError, ValueError) as exc:
        raise ValueError(_('SKILL.md frontmatter 无效：%(error)s') % {'error': exc}) from exc
    parsed = _validate_skill_frontmatter(data)
    parsed['body'] = body
    return parsed


def _read_skill_package(uploaded):
    """校验并读取 ZIP，返回（顶层目录名、package_files、SKILL.md 文本）。"""
    raw = uploaded.read()
    if len(raw) > _ZIP_UPLOAD_LIMIT:
        raise ValueError(_('ZIP 文件不能超过 10MB'))

    files = {}
    roots = set()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for info in archive.infolist():
                name = info.filename
                if not name:
                    raise ValueError(_('ZIP 包含空路径'))
                is_dir = name.endswith('/')
                clean_name = name[:-1] if is_dir else name
                if not _is_safe_skill_path(clean_name):
                    raise ValueError(_('ZIP 包含非法路径'))
                roots.add(clean_name.split('/')[0])
                if is_dir:
                    continue
                if '/' not in clean_name:
                    raise ValueError(_('ZIP 顶层只能包含目录，文件必须位于唯一根目录下'))
                if info.file_size > _ZIP_FILE_LIMIT:
                    raise ValueError(_('ZIP 单文件不能超过 2MB'))
                if len(files) >= _ZIP_FILE_COUNT_LIMIT:
                    raise ValueError(_('ZIP 最多包含 200 个文件'))
                with archive.open(info) as member:
                    content = member.read(_ZIP_FILE_LIMIT + 1)
                if len(content) > _ZIP_FILE_LIMIT:
                    raise ValueError(_('ZIP 单文件不能超过 2MB'))
                if sum(item['size'] for item in files.values()) + len(content) > _ZIP_TOTAL_LIMIT:
                    raise ValueError(_('ZIP 解压后总大小不能超过 20MB'))
                files[clean_name] = _encode_skill_file(content)
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise ValueError(_('无效的 ZIP 文件')) from exc

    if len(roots) != 1:
        raise ValueError(_('ZIP 顶层必须只有一个目录'))
    root = next(iter(roots))
    skill_md_path = '%s/SKILL.md' % root
    if skill_md_path not in files:
        raise ValueError(_('ZIP 缺少 <根目录>/SKILL.md'))
    if files[skill_md_path]['encoding'] != 'text':
        raise ValueError(_('SKILL.md 必须为 UTF-8 文本'))

    package_files = {
        path[len(root) + 1:]: entry for path, entry in files.items()
    }
    return root, package_files, files[skill_md_path]['content']


class _ValidatedSkillRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重定向同样执行 SSRF 校验，避免通过跳转绕过 URL 白名单。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_ai_base_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_skill_package_url(url):
    """下载远程 ZIP；沿用 AI Base URL 的 SSRF 规则并限制大小。"""
    text = _validate_ai_base_url(url)
    parsed = urlparse(text)
    if not parsed.path.lower().endswith('.zip'):
        raise ValueError(_('URL 必须指向 .zip 文件'))
    request_obj = urllib.request.Request(
        text, headers={'User-Agent': 'django-layuix-skill-import/1.0'}
    )
    opener = urllib.request.build_opener(_ValidatedSkillRedirectHandler())
    try:
        with opener.open(request_obj, timeout=_SKILL_FETCH_TIMEOUT) as response:
            final_url = response.geturl()
            raw = response.read(_ZIP_UPLOAD_LIMIT + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError(_('远程技能包下载失败：%(error)s') % {'error': exc}) from exc
    _validate_ai_base_url(final_url)
    if len(raw) > _ZIP_UPLOAD_LIMIT:
        raise ValueError(_('ZIP 文件不能超过 10MB'))
    return io.BytesIO(raw)


def _read_skill_directory(paths, uploads):
    """把浏览器文件夹选择器提交的文件组装成 ZIP 后复用同一套校验。"""
    if not uploads:
        raise ValueError(_('缺少目录文件'))
    if len(uploads) > _ZIP_FILE_COUNT_LIMIT:
        raise ValueError(_('ZIP 最多包含 200 个文件'))
    if len(paths) != len(uploads):
        raise ValueError(_('文件路径与文件数量不一致'))
    buffer = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, uploaded in zip(paths, uploads):
            if not _is_safe_skill_path(path):
                raise ValueError(_('目录包含非法路径'))
            content = uploaded.read(_ZIP_FILE_LIMIT + 1)
            if len(content) > _ZIP_FILE_LIMIT:
                raise ValueError(_('ZIP 单文件不能超过 2MB'))
            total += len(content)
            if total > _ZIP_TOTAL_LIMIT:
                raise ValueError(_('ZIP 解压后总大小不能超过 20MB'))
            archive.writestr(path, content)
    buffer.seek(0)
    return _read_skill_package(buffer)


@csrf_exempt
@api_login_required
def ai_skill_import(request):
    """POST /api/ai/skills/import/ - 导入本地 ZIP 或远程 ZIP URL。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    # 导入同时允许 add / edit 两种权限，二者有其一即可。
    if not (has_permission(request.user, 'ai_config:add', request)
            or has_permission(request.user, 'ai_config:edit', request)):
        return error_response(_('无权限'), 403)

    uploaded = request.FILES.get('file')
    source = 'zip'
    try:
        if uploaded is not None:
            if not str(uploaded.name or '').lower().endswith('.zip'):
                raise ValueError(_('仅支持 .zip 文件'))
            if uploaded.size > _ZIP_UPLOAD_LIMIT:
                raise ValueError(_('ZIP 文件不能超过 10MB'))
            package_stream = uploaded
        else:
            url = request.POST.get('url') if request.POST else ''
            if not url:
                body = get_request_body(request)
                url = body.get('url', '')
            if not url:
                raise ValueError(_('缺少 ZIP 文件字段 file 或 URL 字段 url'))
            package_stream = _fetch_skill_package_url(url)
            source = 'url'
        root, package_files, skill_md_text = _read_skill_package(package_stream)
        parsed = _parse_skill_markdown(skill_md_text)
        if root != parsed['name']:
            raise ValueError(_('ZIP 顶层目录名必须与 SKILL.md 的 name 一致'))
    except ValueError as exc:
        return error_response(str(exc), 400)

    from django.db import transaction
    from django.db.models import Q

    with transaction.atomic():
        name = parsed['name']
        existing = SkillDefinition.objects.filter(Q(code=name) | Q(name=name)).order_by('id').first()
        if existing and not has_permission(request.user, 'ai_config:edit', request):
            return error_response(_('无权限'), 403)
        obj = existing or SkillDefinition(code=name)
        created = existing is None
        obj.code = name
        obj.name = name
        obj.description = parsed['description']
        obj.prompt = parsed['body']
        obj.license = parsed['license']
        obj.compatibility = parsed['compatibility']
        obj.metadata_json = parsed['metadata']
        obj.allowed_tools = parsed['allowed_tools']
        obj.package_files = package_files
        obj.source = source
        config = dict(obj.config) if isinstance(obj.config, dict) else {}
        metadata = parsed['metadata']
        category = metadata.get('category') or config.get('category') or ''
        version = metadata.get('version') or config.get('version') or ''
        tags_raw = metadata.get('tags') or config.get('tags') or []
        obj.category = str(category)[:100]
        obj.version = str(version)[:100]
        try:
            obj.tags = _as_display_list(tags_raw, label=_('tags'))
        except ValueError as exc:
            return error_response(str(exc), 400)
        if not obj.creator:
            obj.creator = str(getattr(request.user, 'username', '') or '')[:100]
        for key in ('category', 'version', 'tags'):
            if key in metadata:
                config[key] = metadata[key]
        obj.config = config
        obj.save()

    return success_response({
        'id': obj.pk,
        'code': obj.code,
        'name': obj.name,
        'source': obj.source,
        'file_count': len(package_files),
        'created': created,
    }, msg=_('技能导入成功'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_skill_file(request, pk):
    """GET /api/ai/skills/<id>/file/?path=... - 从 package_files 读取技能包文件。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    skill = SkillDefinition.objects.filter(pk=pk).first()
    if skill is None:
        return error_response(_('技能不存在'), 404)

    path = request.GET.get('path', '')
    if not _is_safe_skill_path(path):
        return error_response(_('文件路径无效'), 404)
    files = skill.package_files if isinstance(skill.package_files, dict) else {}
    candidates = [path]
    code = str(skill.code or '')
    if code and path.startswith(code + '/'):
        candidates.append(path[len(code) + 1:])
    elif code:
        # 兼容以 code（ZIP 顶层目录名）作为前缀存储的 package_files。
        candidates.append('%s/%s' % (code, path))
    entry = None
    selected_path = None
    for candidate in candidates:
        if isinstance(files.get(candidate), dict):
            entry = files[candidate]
            selected_path = candidate
            break
    if entry is None:
        return error_response(_('文件不存在'), 404)

    size = entry.get('size', 0)
    return JsonResponse({
        'content': entry.get('content', ''),
        'encoding': entry.get('encoding', 'text'),
        'size': size if isinstance(size, int) else 0,
        'content_type': mimetypes.guess_type(selected_path)[0] or 'application/octet-stream',
    })


@csrf_exempt
@api_login_required
def ai_skill_import_directory(request):
    """POST /api/ai/skills/import-directory/ - 从浏览器文件夹选择器导入。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    if not (has_permission(request.user, 'ai_config:add', request)
            or has_permission(request.user, 'ai_config:edit', request)):
        return error_response(_('无权限'), 403)
    uploads = request.FILES.getlist('files')
    paths = request.POST.getlist('paths')
    if not uploads:
        return error_response(_('缺少目录文件'), 400)
    try:
        root, package_files, skill_md_text = _read_skill_directory(paths, uploads)
        parsed = _parse_skill_markdown(skill_md_text)
        if root != parsed['name']:
            raise ValueError(_('目录名必须与 SKILL.md 的 name 一致'))
    except ValueError as exc:
        return error_response(str(exc), 400)

    from django.db import transaction
    from django.db.models import Q

    with transaction.atomic():
        name = parsed['name']
        existing = SkillDefinition.objects.filter(Q(code=name) | Q(name=name)).order_by('id').first()
        if existing and not has_permission(request.user, 'ai_config:edit', request):
            return error_response(_('无权限'), 403)
        obj = existing or SkillDefinition(code=name)
        created = existing is None
        obj.code = name
        obj.name = name
        obj.description = parsed['description']
        obj.prompt = parsed['body']
        obj.license = parsed['license']
        obj.compatibility = parsed['compatibility']
        obj.metadata_json = parsed['metadata']
        obj.allowed_tools = parsed['allowed_tools']
        obj.package_files = package_files
        obj.source = 'directory'
        config = dict(obj.config) if isinstance(obj.config, dict) else {}
        metadata = parsed['metadata']
        obj.category = str(metadata.get('category') or config.get('category') or '')[:100]
        obj.version = str(metadata.get('version') or config.get('version') or '')[:100]
        try:
            obj.tags = _as_display_list(
                metadata.get('tags') or config.get('tags') or [], label=_('tags')
            )
        except ValueError as exc:
            return error_response(str(exc), 400)
        if not obj.creator:
            obj.creator = str(getattr(request.user, 'username', '') or '')[:100]
        obj.save()

    return success_response({
        'id': obj.pk, 'code': obj.code, 'name': obj.name,
        'source': obj.source, 'file_count': len(package_files), 'created': created,
    }, msg=_('技能目录导入成功'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_skill_bundle(request, pk):
    """GET /api/ai/skills/<id>/bundle/ - 返回不含 SKILL.md 的可编辑捆绑文件。"""
    skill = SkillDefinition.objects.filter(pk=pk).first()
    if skill is None:
        return error_response(_('技能不存在'), 404)
    files = skill.package_files if isinstance(skill.package_files, dict) else {}
    bundle = {path: entry for path, entry in files.items() if path != 'SKILL.md'}
    return success_response({'files': bundle})


@csrf_exempt
@api_login_required
def ai_skill_file_manage(request, pk):
    """POST/DELETE /api/ai/skills/<id>/file/manage/ - 新增或删除包内文件。"""
    skill = SkillDefinition.objects.filter(pk=pk).first()
    if skill is None:
        return error_response(_('技能不存在'), 404)

    if request.method == 'POST':
        if not has_permission(request.user, 'ai_config:edit', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        path = str(body.get('path', '') or '').strip()
        if not _is_safe_skill_path(path):
            return error_response(_('文件路径无效'), 400)
        content = body.get('content', '')
        encoding = str(body.get('encoding', 'text') or 'text').lower()
        try:
            if encoding == 'base64':
                raw = base64.b64decode(str(content), validate=True)
            else:
                raw = str(content).encode('utf-8')
        except (ValueError, TypeError) as exc:
            return error_response(_('文件内容无效'), 400)
        if len(raw) > _ZIP_FILE_LIMIT:
            return error_response(_('单个文件不能超过 2MB'), 400)
        files = dict(skill.package_files) if isinstance(skill.package_files, dict) else {}
        existing_size = files.get(path, {}).get('size', 0) if isinstance(files.get(path), dict) else 0
        total = sum(item.get('size', 0) for item in files.values() if isinstance(item, dict))
        if total - (existing_size if isinstance(existing_size, int) else 0) + len(raw) > _ZIP_TOTAL_LIMIT:
            return error_response(_('技能包总大小不能超过 20MB'), 400)
        files[path] = _encode_skill_file(raw)
        skill.package_files = files
        skill.save(update_fields=['package_files', 'update_time'])
        return success_response({'path': path, 'size': len(raw), 'file_count': len(files)},
                                msg=_('文件保存成功'))

    if request.method == 'DELETE':
        if not has_permission(request.user, 'ai_config:delete', request):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        path = str(body.get('path') or request.GET.get('path', '') or '').strip()
        if not _is_safe_skill_path(path):
            return error_response(_('文件路径无效'), 400)
        files = dict(skill.package_files) if isinstance(skill.package_files, dict) else {}
        if path not in files:
            return error_response(_('文件不存在'), 404)
        files.pop(path, None)
        skill.package_files = files
        skill.save(update_fields=['package_files', 'update_time'])
        return success_response({'path': path, 'file_count': len(files)}, msg=_('文件删除成功'))

    return error_response('Method not allowed', 405)


def _resource_list_response(model, request):
    """通用资源列表：支持 keyword 搜索、is_active 过滤、分页。"""
    queryset = model.objects.all()
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        from django.db.models import Q
        search = Q(name__icontains=keyword) | Q(code__icontains=keyword)
        if hasattr(model, 'description'):
            search |= Q(description__icontains=keyword)
        if hasattr(model, 'category'):
            search |= Q(category__icontains=keyword)
        # JSONField 在 SQLite 中可能以 \\uXXXX 形式保存中文，两种形式都匹配。
        escaped_keyword = keyword.encode('unicode_escape').decode('ascii')
        if model is SkillDefinition:
            search |= Q(tags__icontains=keyword) | Q(tags__icontains=escaped_keyword)
        elif model is MCPServer:
            search |= (Q(tools__icontains=keyword) | Q(tools__icontains=escaped_keyword)
                       | Q(type__icontains=keyword) | Q(type__icontains=escaped_keyword))
        queryset = queryset.filter(search)
    active = request.GET.get('is_active', '')
    if active in ('0', '1'):
        queryset = queryset.filter(is_active=(active == '1'))
    category = request.GET.get('category', '').strip()
    if category and hasattr(model, 'category'):
        queryset = queryset.filter(category=category)
    resource_type = request.GET.get('type', '').strip()
    if resource_type and hasattr(model, 'type'):
        queryset = queryset.filter(type=resource_type)
    source = request.GET.get('source', '').strip()
    if source and model is SkillDefinition:
        queryset = queryset.filter(source=source)

    def safe_text(value):
        return value if isinstance(value, str) else ''

    def serialize(row):
        item = {
            'id': row.pk, 'name': row.name, 'code': row.code,
            'is_active': row.is_active,
            'description': getattr(row, 'description', ''),
            'create_time': fmt_time(getattr(row, 'create_time', None)),
        }
        if isinstance(row, SkillDefinition):
            files = row.package_files if isinstance(row.package_files, dict) else {}
            item.update({
                'prompt': row.prompt, 'config': row.config, 'sort': row.sort,
                'license': row.license,
                'compatibility': row.compatibility,
                'metadata': row.metadata_json if isinstance(row.metadata_json, dict) else {},
                'allowed_tools': row.allowed_tools,
                'source': row.source,
                'category': safe_text(row.category),
                'version': safe_text(row.version),
                'tags': row.tags if isinstance(row.tags, list) else [],
                'creator': safe_text(row.creator),
                'files': sorted(files.keys()),
                'file_count': len(files),
            })
        elif isinstance(row, MCPServer):
            # headers/env 常含 Authorization、API Key 等凭据，只回显是否已配置。
            item.update({'transport': row.transport, 'command': row.command,
                         'url': row.url, 'timeout': row.timeout,
                         'category': safe_text(row.category),
                         'type': safe_text(row.type),
                         'cover': safe_text(row.cover),
                         'tools': row.tools if isinstance(row.tools, list) else [],
                         'tool_count': len(row.tools) if isinstance(row.tools, list) else 0,
                         'headers_set': bool(row.headers), 'env_set': bool(row.env)})
        return item
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_resource_list(request, resource):
    """GET /api/ai/<resource>/ - 技能/MCP 列表。"""
    model = _RESOURCE_MODELS.get(resource)
    if not model:
        return error_response(_('资源不存在'), 404)
    return _resource_list_response(model, request)


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:edit')
def ai_resource_save(request, resource):
    """POST /api/ai/<resource>/save/ - 新建或更新资源。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    model = _RESOURCE_MODELS.get(resource)
    if not model:
        return error_response(_('资源不存在'), 404)
    body = get_request_body(request)
    pk = body.get('id')
    # 新建需要 add 权限；装饰器只校验了 edit，不能让新建绕过
    required = 'ai_config:edit' if pk else 'ai_config:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    fields = {'name', 'code', 'description', 'is_active'}
    if model is SkillDefinition:
        fields |= {'prompt', 'config', 'sort', 'category', 'version', 'tags',
                   'license', 'compatibility', 'metadata_json', 'allowed_tools',
                   'package_files'}
    elif model is MCPServer:
        fields |= {'transport', 'category', 'type', 'cover', 'tools',
                   'command', 'url', 'headers', 'env', 'timeout'}
    data = {k: body[k] for k in fields if k in body}
    if not data.get('name') or not data.get('code'):
        return error_response(_('名称与标识不能为空'), 400)
    try:
        if model is SkillDefinition:
            if 'metadata_json' in data and not isinstance(data['metadata_json'], dict):
                return error_response(_('metadata_json 必须是对象'), 400)
            if 'tags' in data:
                data['tags'] = _as_display_list(data['tags'], label=_('tags'))
            # 表单字段是标准 SKILL.md 的唯一来源，保存时同步生成。
            skill_md_text = _build_skill_md_from_form(data)
            bundle_submitted = 'package_files' in data
            submitted_bundle = _validate_bundle_files(data.pop('package_files')) if bundle_submitted else {}
            # 仅新建标记为 manual；编辑已导入技能不得抹掉真实来源。
            if not pk:
                data['source'] = 'manual'
        elif model is MCPServer:
            if 'tools' in data:
                data['tools'] = _as_tools_list(data['tools'])
    except ValueError as exc:
        return error_response(str(exc), 400)
    if pk:
        obj = model.objects.filter(pk=pk).first()
        if not obj:
            return error_response(_('资源不存在'), 404)
        if model is SkillDefinition:
            if not (getattr(obj, 'source', '') or ''):
                obj.source = 'manual'
            existing_files = getattr(obj, 'package_files', {})
            existing_files = existing_files if isinstance(existing_files, dict) else {}
            if bundle_submitted:
                removed_paths = set(existing_files) - set(submitted_bundle) - {'SKILL.md'}
                if removed_paths and not has_permission(request.user, 'ai_config:delete', request):
                    return error_response(_('无权限'), 403)
                skill_files = dict(submitted_bundle)
            else:
                skill_files = dict(existing_files)
            skill_md_raw = skill_md_text.encode('utf-8')
            skill_files['SKILL.md'] = {
                'content': skill_md_text, 'encoding': 'text', 'size': len(skill_md_raw)
            }
            data['package_files'] = skill_files
        for k, v in data.items():
            setattr(obj, k, v)
        obj.save()
    else:
        if model is SkillDefinition:
            skill_files = dict(submitted_bundle)
            skill_md_raw = skill_md_text.encode('utf-8')
            skill_files['SKILL.md'] = {
                'content': skill_md_text, 'encoding': 'text', 'size': len(skill_md_raw)
            }
            data['package_files'] = skill_files
            if not data.get('creator'):
                data['creator'] = str(getattr(request.user, 'username', '') or '')[:100]
        obj = model.objects.create(**data)
    return success_response({'id': obj.pk}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:delete')
def ai_resource_delete(request, resource, pk):
    """DELETE /api/ai/<resource>/<id>/delete/ - 删除资源。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    model = _RESOURCE_MODELS.get(resource)
    if not model:
        return error_response(_('资源不存在'), 404)
    deleted, _deleted_objects = model.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('资源不存在'), 404)
    return success_response(msg=_('删除成功'))


_MCP_EXPORT_FIELDS = (
    'name', 'code', 'category', 'type', 'transport', 'command', 'url',
    'description', 'timeout', 'cover', 'tools', 'is_active',
)


def _serialize_mcp_export(row):
    """导出配置；凭据只保留是否已配置，避免泄露明文。"""
    data = {field: getattr(row, field) for field in _MCP_EXPORT_FIELDS}
    data['tools'] = row.tools if isinstance(row.tools, list) else []
    data['headers_set'] = bool(row.headers)
    data['env_set'] = bool(row.env)
    return data


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_mcp_export(request):
    """GET /api/ai/mcp-servers/export/ - 导出 MCP 服务列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    rows = [_serialize_mcp_export(row) for row in MCPServer.objects.all().order_by('code')]
    return success_response({'list': rows, 'total': len(rows)})


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_mcp_template(request):
    """GET /api/ai/mcp-servers/template/ - 返回 MCP 导入模板。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    template = {
        'name': '文件系统 MCP', 'code': 'filesystem-mcp',
        'category': '开发工具', 'type': '官方', 'transport': 'stdio',
        'command': 'npx -y @modelcontextprotocol/server-filesystem /data',
        'url': '', 'description': '提供文件系统读写能力',
        'timeout': 30, 'cover': '📁', 'tools': ['read_file', 'write_file'],
        'headers_set': False, 'env_set': False, 'is_active': True,
    }
    return success_response({'list': [template], 'total': 1})


@csrf_exempt
@api_login_required
def ai_mcp_import(request):
    """POST /api/ai/mcp-servers/import/ - 批量导入 MCP 服务配置。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    if not (has_permission(request.user, 'ai_config:add', request)
            or has_permission(request.user, 'ai_config:edit', request)):
        return error_response(_('无权限'), 403)

    from django.db import transaction

    uploaded = request.FILES.get('file')
    try:
        if uploaded is not None:
            if uploaded.size > 5 * 1024 * 1024:
                raise ValueError(_('导入文件不能超过 5MB'))
            payload = json.loads(uploaded.read().decode('utf-8'))
        else:
            payload = get_request_body(request)
        rows = payload if isinstance(payload, list) else (payload or {}).get('list', [])
        if not isinstance(rows, list) or not rows:
            raise ValueError(_('文件中没有可导入的服务'))
        if len(rows) > _MCP_IMPORT_LIMIT:
            raise ValueError(_('单次最多导入 %(limit)s 条') % {'limit': _MCP_IMPORT_LIMIT})
        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(_('导入项必须是对象'))
            name = str(row.get('name') or '').strip()
            code = str(row.get('code') or '').strip()
            if not code and name:
                code = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:100]
            if not name or not code:
                raise ValueError(_('名称与标识不能为空'))
            item = {key: row[key] for key in _MCP_EXPORT_FIELDS if key in row}
            item['name'] = name
            item['code'] = code
            if 'tools' in item:
                item['tools'] = _as_tools_list(item['tools'])
            if 'is_active' in item:
                item['is_active'] = _as_import_bool(item['is_active'], 'is_active')
            if 'timeout' in item:
                item['timeout'] = _as_import_timeout(item['timeout'])
            normalized.append(item)
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return error_response(str(exc) or _('导入内容无效'), 400)

    existing_codes = set(MCPServer.objects.filter(
        code__in=[item['code'] for item in normalized]
    ).values_list('code', flat=True))
    if existing_codes and not has_permission(request.user, 'ai_config:edit', request):
        return error_response(_('无权限'), 403)

    with transaction.atomic():
        for item in normalized:
            obj = MCPServer.objects.filter(code=item['code']).first() or MCPServer(code=item['code'])
            for key, value in item.items():
                setattr(obj, key, value)
            obj.save()
    return success_response({'total': len(normalized)}, msg=_('导入成功'))


# ==================== AI 日志分析 ====================
DEFAULT_LOG_ANALYSIS_PROMPT = """你是资深 SRE 与运维安全分析师。请严格基于用户提供的日志分析，不要编造日志中不存在的事件。

输出要求：
1. 用中文、Markdown 格式，结构依次为：结论摘要、关键证据、异常与风险、根因分析、修复建议、复核命令。
2. 严格区分“日志事实”和“推测判断”；推测必须写明依据与不确定性。
3. 关键证据保留原始日志片段、时间戳、主机名与进程名，必要时用 Markdown 表格呈现。
4. 修复建议按 P0/P1/P2 优先级排列，给出可直接复制执行的命令，并标明命令风险。
5. 若证据不足，明确列出需要补充的日志、命令输出或时间范围，不要给出确定结论。
6. 代码块使用围栏语法并保留原始换行；不要截断关键行。"""


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:test')
def ai_analyze_log(request):
    """使用 AI 分析服务器日志内容。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    log_content = str(body.get('content') or '').strip()
    server_name = body.get('server_name', '')
    log_path = body.get('log_path', '')
    skill_id = body.get('skill_id')
    if skill_id not in (None, ''):
        try:
            skill_id = int(skill_id)
        except (TypeError, ValueError):
            return error_response(_('分析技能ID无效'), 400)

    if not log_content:
        return error_response(_('日志内容不能为空'), 400)

    # 限制日志内容长度，可按模型上下文窗口调整
    max_chars = get_int_setting('LAYUIX_AI_LOG_MAX_CHARS', 50000, minimum=1000)
    input_truncated = len(log_content) > max_chars
    if input_truncated:
        log_content = log_content[-max_chars:]

    # 获取 AI 配置（动态 JSON 文件优先于 settings.py）
    config = _get_default_ai_config()
    if not config.get('api_key'):
        # 422 是业务码：status 仍为 200，避免前端全局拦截器把“未配置”误判为登录失效。
        return JsonResponse({'code': 422, 'msg': _('未配置 AI 模型'), 'data': {'need_config': True}}, status=200)

    # 调用前校验 SSRF：默认配置可能来自数据库或 settings，保存时的校验不足以覆盖设置变更
    try:
        config['base_url'] = _validate_ai_base_url(config.get('base_url'))
    except ValueError as exc:
        return error_response(str(exc), 400)

    try:
        from openai import OpenAI
        client_kwargs = {'api_key': config['api_key']}
        if config.get('base_url'):
            client_kwargs['base_url'] = config['base_url']
        client = OpenAI(**client_kwargs)

        system_prompt = str(
            getattr(settings, 'LAYUIX_AI_LOG_ANALYSIS_PROMPT', '') or ''
        ).strip() or DEFAULT_LOG_ANALYSIS_PROMPT

        skill_prompt = ''
        if skill_id:
            skill = SkillDefinition.objects.filter(pk=skill_id, is_active=True).first()
            if not skill:
                return error_response(_('分析技能不存在或已停用'), 400)
            skill_prompt = (skill.prompt or skill.description or '').strip()
            if skill_prompt:
                system_prompt += '\n\n用户选择的技能要求：\n' + skill_prompt

        user_prompt = f"服务器: {server_name}\n日志路径: {log_path}\n\n请分析以下日志内容：\n\n```\n{log_content}\n```"

        response = client.chat.completions.create(
            model=config['model'],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=_float_setting('LAYUIX_AI_ANALYSIS_TEMPERATURE', 0.3, maximum=1.0),
            max_tokens=_resolve_analysis_max_tokens(config),
        )
        choice = response.choices[0]
        analysis = choice.message.content
        output_truncated = getattr(choice, 'finish_reason', None) == 'length'

        return success_response({
            'analysis': analysis,
            'input_truncated': input_truncated,
            'input_chars': max_chars,
            'output_truncated': output_truncated,
        })

    except ImportError:
        return error_response(_('未安装 openai 库，请运行: pip install openai'), 400)
    except Exception as e:
        return error_response(_('AI 分析失败: %(error)s') % {'error': str(e)}, 500)
