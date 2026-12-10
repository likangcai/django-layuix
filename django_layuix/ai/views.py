# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : views.py
# -----------------------------
"""AI 配置 API（从 ops 拆出）。"""
import uuid as _uuid
from django.conf import settings
from django.utils.translation import gettext as _
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.permissions import has_permission
from django_layuix.rbac.views import api_login_required, api_permission_required, get_request_body, success_response, error_response
from django_layuix.rbac.pagination import (
    get_int_setting, paginate_list, paginate_queryset,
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
    """仅将 AI 配置保存到数据库。"""
    from django_layuix.ai.models import AIModelConfig
    
    try:
        for cfg_data in configs:
            config_id = cfg_data.get('id')
            
            # 查找或创建配置
            if config_id:
                try:
                    cfg_obj = AIModelConfig.objects.get(id=config_id)
                except (AIModelConfig.DoesNotExist, ValueError):
                    cfg_obj = AIModelConfig()
            else:
                cfg_obj = AIModelConfig()
            
            # 更新字段
            cfg_obj.name = cfg_data.get('name', '')
            cfg_obj.provider = cfg_data.get('provider', 'custom')
            cfg_obj.api_key = cfg_data.get('api_key', '')
            cfg_obj.base_url = cfg_data.get('base_url', '')
            cfg_obj.model = cfg_data.get('model', '')
            cfg_obj.is_default = cfg_data.get('is_default', False)
            cfg_obj.is_active = cfg_data.get('is_active', True)
            
            # 保存（save()方法会自动处理 is_default 的唯一性）
            cfg_obj.save()
            
            # 将数据库生成的真实ID更新回configs列表（解决新建时ID不匹配的问题）
            if not config_id or config_id != str(cfg_obj.id):
                cfg_data['id'] = str(cfg_obj.id)
                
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
            }
    except Exception:
        pass
    
    # settings.py 回退逻辑
    return {
        'api_key': getattr(settings, 'LAYUI_AI_API_KEY', ''),
        'base_url': getattr(settings, 'LAYUI_AI_BASE_URL', ''),
        'model': getattr(settings, 'LAYUI_AI_MODEL', 'gpt-4o-mini'),
    }


# ---------- API 视图 ----------

@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_config_list(request):
    """分页列出 AI 模型配置（api_key 已脱敏），支持关键词搜索。"""
    # 支持搜索：keyword 参数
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
    
    configs = _load_ai_configs()
    result = []
    for c in configs:
        # 如果有搜索关键词，进行过滤
        if keyword:
            name = (c.get('name', '') or '').lower()
            provider = (c.get('provider', '') or '').lower()
            model = (c.get('model', '') or '').lower()
            
            # 支持配置名称、模型搜索
            match = keyword in name or keyword in model
            
            # 支持厂商搜索（中文/英文）
            if not match:
                # 直接匹配英文 provider
                if keyword in provider:
                    match = True
                else:
                    # 尝试中文厂商名称映射
                    for cn_name, en_provider in PROVIDER_CN_MAP.items():
                        if cn_name in keyword and en_provider == provider:
                            match = True
                            break
            
            if not match:
                continue
        
        result.append({
            'id': c.get('id', ''),
            'name': c.get('name', c.get('model', '')),
            'provider': c.get('provider', 'custom'),
            'api_key_masked': _mask_key(c.get('api_key', '')),
            'api_key_set': bool(c.get('api_key', '')),
            'base_url': c.get('base_url', ''),
            'model': c.get('model', ''),
            'is_default': c.get('is_default', False),
            'create_time': c.get('create_time', ''),
            'update_time': c.get('update_time', ''),
        })
    return success_response(paginate_list(result, request))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_config_get(request):
    """按 ID 获取单个 AI 配置。"""
    config_id = request.GET.get('id', '')
    configs = _load_ai_configs()
    if config_id:
        for c in configs:
            if c.get('id') == config_id:
                return success_response({
                    'id': c['id'],
                    'name': c.get('name', ''),
                    'provider': c.get('provider', 'custom'),
                    'api_key_masked': _mask_key(c.get('api_key', '')),
                    'api_key_set': bool(c.get('api_key', '')),
                    'base_url': c.get('base_url', ''),
                    'model': c.get('model', ''),
                    'is_default': c.get('is_default', False),
                })
        return error_response(_('配置不存在'), 404)
    return error_response(_('缺少配置 ID'), 400)


@csrf_exempt
@api_login_required
def ai_config_save(request):
    """创建或更新 AI 配置。POST 请求体：{id?, name, provider, api_key, base_url, model, is_default?}；传 id 表示更新，否则创建。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    config_id = str(body.get('id') or '').strip()
    required_code = 'ai_config:edit' if config_id else 'ai_config:add'
    if not has_permission(request.user, required_code, request):
        return error_response(_('无权限'), 403)
    name = str(body.get('name') or '').strip()
    provider = str(body.get('provider') or 'custom').strip()
    api_key = str(body.get('api_key') or '').strip()
    base_url = str(body.get('base_url') or '').strip()
    model = str(body.get('model') or '').strip()
    is_default = bool(body.get('is_default', False))

    if not model:
        return error_response(_('模型名称不能为空'), 400)

    configs = _load_ai_configs()

    if config_id:
        # 更新已有记录
        found = False
        for c in configs:
            if c.get('id') == config_id:
                c['name'] = name or model
                c['provider'] = provider
                c['base_url'] = base_url
                c['model'] = model
                # 如果 api_key 没变（仍是掩码），保留原来的
                if api_key and '****' not in api_key:
                    c['api_key'] = api_key
                elif not api_key:
                    return error_response(_('API Key 不能为空'), 400)
                if is_default:
                    c['is_default'] = True
                found = True
            else:
                if is_default:
                    c['is_default'] = False
        if not found:
            return error_response(_('配置不存在'), 404)
        err = _save_or_error(configs)
        if err:
            return err
        return success_response(msg=_('配置更新成功'))
    else:
        # 创建新记录
        if not api_key or '****' in api_key:
            return error_response(_('API Key 不能为空'), 400)
        new_id = str(_uuid.uuid4())[:8]
        # 若是第一条，默认设为 default
        if not configs or is_default:
            is_default = True
            for c in configs:
                c['is_default'] = False
        new_entry = {
            'id': new_id,
            'name': name or model,
            'provider': provider,
            'api_key': api_key,
            'base_url': base_url,
            'model': model,
            'is_default': is_default,
        }
        configs.append(new_entry)
        err = _save_or_error(configs)
        if err:
            return err
        # 返回数据库生成的真实ID（_save_ai_configs已更新new_entry的id）
        return success_response({'id': new_entry.get('id', new_id)}, msg=_('配置添加成功'))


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
    configs = _load_ai_configs()
    found = False
    for c in configs:
        if c.get('id') == config_id:
            c['is_default'] = True
            found = True
        else:
            c['is_default'] = False
    if not found:
        return error_response(_('配置不存在'), 404)
    err = _save_or_error(configs)
    if err:
        return err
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
        configs = _load_ai_configs()
        config = None
        for c in configs:
            if c.get('id') == config_id:
                config = {
                    'api_key': clean_config_value(c.get('api_key', '')),
                    'base_url': clean_config_value(c.get('base_url', ''), is_url=True),
                    'model': clean_config_value(c.get('model', '')),
                }
                break
        if not config:
            return error_response(_('配置不存在，请刷新页面后重试'), 404)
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


# ==================== 提示词 / Skill / MCP 通用 CRUD ====================

from .models import PromptTemplate, SkillDefinition, MCPServer  # noqa: E402

_RESOURCE_MODELS = {
    'prompts': PromptTemplate,
    'skills': SkillDefinition,
    'mcp-servers': MCPServer,
}


def _resource_list_response(model, request):
    """通用资源列表：支持 keyword 搜索、is_active 过滤、分页。"""
    queryset = model.objects.all()
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        from django.db.models import Q
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
        )
    active = request.GET.get('is_active', '')
    if active in ('0', '1'):
        queryset = queryset.filter(is_active=(active == '1'))
    def serialize(row):
        item = {
            'id': row.pk, 'name': row.name, 'code': row.code,
            'is_active': row.is_active,
            'description': getattr(row, 'description', ''),
            'create_time': fmt_time(getattr(row, 'create_time', None)),
        }
        if isinstance(row, PromptTemplate):
            item.update({'category': row.category, 'content': row.content,
                         'variables': row.variables})
        elif isinstance(row, SkillDefinition):
            item.update({'prompt': row.prompt, 'config': row.config, 'sort': row.sort})
        elif isinstance(row, MCPServer):
            # headers/env 常含 Authorization、API Key 等凭据，只回显是否已配置。
            item.update({'transport': row.transport, 'command': row.command,
                         'url': row.url, 'timeout': row.timeout,
                         'headers_set': bool(row.headers), 'env_set': bool(row.env)})
        return item
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_resource_list(request, resource):
    """GET /api/ai/<resource>/ - 提示词/技能/MCP 列表。"""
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
    if model is PromptTemplate:
        fields |= {'category', 'content', 'variables'}
    elif model is SkillDefinition:
        fields |= {'prompt', 'config', 'sort'}
    elif model is MCPServer:
        fields |= {'transport', 'command', 'url', 'headers', 'env', 'timeout'}
    data = {k: body[k] for k in fields if k in body}
    if not data.get('name') or not data.get('code'):
        return error_response(_('名称与标识不能为空'), 400)
    if pk:
        obj = model.objects.filter(pk=pk).first()
        if not obj:
            return error_response(_('资源不存在'), 404)
        for k, v in data.items():
            setattr(obj, k, v)
        obj.save()
    else:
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
    deleted, _ = model.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('资源不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:view')
def ai_prompt_render(request, pk):
    """POST /api/ai/prompts/<id>/render/ - 按变量渲染提示词。"""
    prompt = PromptTemplate.objects.filter(pk=pk).first()
    if not prompt:
        return error_response(_('提示词不存在'), 404)
    body = get_request_body(request) if request.method == 'POST' else {}
    return success_response({'content': prompt.render(body.get('variables') or {})})


# ==================== AI 日志分析 ====================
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

    if not log_content:
        return error_response(_('日志内容不能为空'), 400)

    # 限制日志内容长度，可按模型上下文窗口调整
    max_chars = get_int_setting('LAYUIX_AI_LOG_MAX_CHARS', 50000, minimum=1000)
    if len(log_content) > max_chars:
        log_content = log_content[-max_chars:]

    # 获取 AI 配置（动态 JSON 文件优先于 settings.py）
    config = _get_default_ai_config()
    if not config.get('api_key'):
        # 422 是业务码：status 仍为 200，避免前端全局拦截器把“未配置”误判为登录失效。
        return JsonResponse({'code': 422, 'msg': _('未配置 AI 模型'), 'data': {'need_config': True}}, status=200)

    try:
        from openai import OpenAI
        client_kwargs = {'api_key': config['api_key']}
        if config.get('base_url'):
            client_kwargs['base_url'] = config['base_url']
        client = OpenAI(**client_kwargs)

        system_prompt = """你是一个专业的运维工程师，擅长分析服务器日志。
请对用户提供的日志进行分析，包括：
1. **日志概览**：日志类型、时间范围、总体状态
2. **异常检测**：识别错误、警告、异常模式
3. **根因分析**：分析可能的原因
4. **修复建议**：给出具体的修复建议和命令

请用中文回复，使用 Markdown 格式，结构清晰。"""

        user_prompt = f"服务器: {server_name}\n日志路径: {log_path}\n\n请分析以下日志内容：\n\n```\n{log_content}\n```"

        response = client.chat.completions.create(
            model=config['model'],
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=_float_setting('LAYUIX_AI_ANALYSIS_TEMPERATURE', 0.3, maximum=1.0),
            max_tokens=get_int_setting('LAYUIX_AI_ANALYSIS_MAX_TOKENS', 4000, minimum=1),
        )
        analysis = response.choices[0].message.content

        return success_response({'analysis': analysis})

    except ImportError:
        return error_response(_('未安装 openai 库，请运行: pip install openai'), 400)
    except Exception as e:
        return error_response(_('AI 分析失败: %(error)s') % {'error': str(e)}, 500)
