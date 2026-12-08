# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : views.py
# -----------------------------
"""运维 API 视图：服务器 CRUD、SSH 测试、日志查看和命令执行。"""
from django.utils.translation import gettext_lazy as _
import re
import shlex
import json
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils.timezone import localtime

from django_layuix.rbac.pagination import paginate_list
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required, has_permission, resolve_api_user,
)
from django_layuix.rbac.serializers import field_whitelisted



# ---- AI 配置 API 已迁移到 django_layuix.ai.views，此处 re-export 保持向后兼容 ----
from django_layuix.ai.views import (  # noqa: E402,F401
    _mask_key, _load_ai_configs, _save_ai_configs,
    _get_default_ai_config, _get_ai_settings,
    ai_config_list, ai_config_get, ai_config_save,
    ai_config_delete, ai_config_set_default, ai_config_test,
)


def fmt_time(dt, format_str='%Y-%m-%d %H:%M:%S'):
    """将 timezone-aware datetime 转为当前时区后格式化"""
    if dt is None:
        return ''
    return localtime(dt).strftime(format_str)


def get_request_body(request):
    """获取解析后的请求体。"""
    try:
        if request.content_type == 'application/json':
            return json.loads(request.body)
        return dict(request.POST)
    except (json.JSONDecodeError, ValueError):
        return {}


def success_response(data=None, msg='success'):
    return JsonResponse({'code': 200, 'msg': msg, 'data': data})


def error_response(msg='error', code=400):
    return JsonResponse({'code': code, 'msg': msg}, status=code)


# ==================== 服务器 CRUD ====================

@csrf_exempt
@api_login_required
@api_permission_required('server:view')
@field_whitelisted('ops.Server')
def server_list(request):
    """获取服务器列表。"""
    from .models import Server
    try:
        page = max(1, int(request.GET.get('page', 1)))
        page_size = max(1, min(100, int(request.GET.get('page_size', 20))))
    except (ValueError, TypeError):
        page = 1
        page_size = 20

    queryset = Server.objects.all()
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword)
            | Q(host__icontains=keyword)
            | Q(username__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    auth_type = request.GET.get('auth_type')
    if auth_type in ('password', 'key'):
        queryset = queryset.filter(auth_type=auth_type)
    status = request.GET.get('status')
    if status in ('1', 'true'):
        queryset = queryset.filter(is_active=True)
    elif status in ('0', 'false'):
        queryset = queryset.filter(is_active=False)
    queryset = queryset.order_by('id')
    total = queryset.count()
    servers = queryset[(page - 1) * page_size:page * page_size]

    data = [{
        'id': s.id,
        'name': s.name,
        'host': s.host,
        'port': s.port,
        'username': s.username,
        'auth_type': s.auth_type,
        'description': s.description,
        'is_active': s.is_active,
        'create_time': fmt_time(s.create_time),
        'update_time': fmt_time(s.update_time),
    } for s in servers]

    return success_response({'list': data, 'total': total, 'page': page, 'page_size': page_size})


@csrf_exempt
@api_login_required
@api_permission_required('server:add')
def server_create(request):
    """创建服务器。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    body = get_request_body(request)

    server = Server.objects.create(
        name=body.get('name', ''),
        host=body.get('host', ''),
        port=int(body.get('port', 22)),
        username=body.get('username', ''),
        auth_type=body.get('auth_type', 'password'),
        password=body.get('password', ''),
        private_key=body.get('private_key', ''),
        description=body.get('description', ''),
        is_active=body.get('is_active', True),
    )
    return success_response({'id': server.id}, '创建成功')


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def server_update(request, pk):
    """更新服务器。"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
    except Server.DoesNotExist:
        return error_response(_('服务器不存在'), 404)

    body = get_request_body(request)
    for field in ['name', 'host', 'port', 'username', 'auth_type', 'description', 'is_active']:
        if field in body:
            if field == 'port':
                setattr(server, field, int(body[field]))
            elif field == 'is_active':
                setattr(server, field, body[field] is True or body[field] == 'on')
            else:
                setattr(server, field, body[field])
    # 敏感字段：仅在显式提供且非空时更新
    for field in ['password', 'private_key']:
        if field in body and body[field]:
            setattr(server, field, body[field])
    server.save()
    return success_response(msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
@field_whitelisted('ops.Server')
def server_detail(request, pk):
    """获取服务器详情；绝不返回凭据字段。"""
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
    except Server.DoesNotExist:
        return error_response(_('服务器不存在'), 404)

    return success_response({
        'id': server.id,
        'name': server.name,
        'host': server.host,
        'port': server.port,
        'username': server.username,
        'auth_type': server.auth_type,
        # 凭据永不回显；只告知是否已设置，避免私钥/密码经 API 泄漏
        'password_set': bool(server.password),
        'private_key_set': bool(server.private_key),
        'password': '******' if server.password else '',
        'private_key': '******' if server.private_key else '',
        'description': server.description,
        'is_active': server.is_active,
    })


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def server_delete(request, pk):
    """删除服务器。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
        server.delete()
        return success_response(msg=_('删除成功'))
    except Server.DoesNotExist:
        return error_response(_('服务器不存在'), 404)


# ==================== SSH 操作 ====================

@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def server_test(request, pk):
    """测试 SSH 连接。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
    except Server.DoesNotExist:
        return error_response(_('服务器不存在，请刷新页面后重试'), 404)

    try:
        client = server.get_ssh_client()
        client.close()
        return success_response(msg=_('连接成功'))
    except Exception as e:
        error_msg = str(e)
        host_info = f'主机: {server.host}:{server.port}'

        if 'getaddrinfo failed' in error_msg or '[Errno 11001]' in error_msg:
            return error_response(
                f'DNS 解析失败：无法解析主机名 "{server.host}"\n\n'
                f'=== 服务器信息 ===\n'
                f'名称: {server.name}\n'
                f'{host_info}\n'
                f'用户: {server.username}\n\n'
                f'=== 可能的原因 ===\n'
                f'1. 主机名拼写错误（当前值: {server.host}）\n'
                f'2. 主机名无法被 DNS 解析（请检查是否为有效的域名或IP地址）\n'
                f'3. 网络连接问题（请检查本机网络）\n'
                f'4. DNS 服务器配置问题\n\n'
                f'=== 建议操作 ===\n'
                f'• 如果是域名: 请确认域名正确且可访问（可在浏览器中测试）\n'
                f'• 如果是IP: 请使用正确的IP格式（如 192.168.1.100）\n'
                f'• 请检查 /etc/hosts 或本地 DNS 配置',
                400
            )
        elif 'Connection refused' in error_msg or '[Errno 111]' in error_msg or '[Errno 10061]' in error_msg:
            return error_response(
                f'连接被拒绝: {server.host}:{server.port}\n\n'
                f'=== 可能的原因 ===\n'
                f'1. SSH 服务未启动（目标服务器的 sshd 未运行）\n'
                f'2. 端口号错误（当前端口: {server.port}，默认应为 22）\n'
                f'3. 防火墙阻止了连接（检查目标服务器防火墙规则）\n'
                f'4. 主机地址不正确\n\n'
                f'=== 建议操作 ===\n'
                f'• 在目标服务器上运行: systemctl status sshd (Linux) 或 检查SSH服务状态\n'
                f'• 确认端口号是否正确（通常为22）\n'
                f'• 检查防火墙是否允许该端口',
                403
            )
        elif 'Authentication failed' in error_msg or 'Permission denied' in error_msg:
            return error_response(
                f'认证失败: 用户 {server.username}@{server.host}\n\n'
                f'=== 可能的原因 ===\n'
                f'1. 用户名错误（当前用户: {server.username}）\n'
                f'2. 密码错误或已过期\n'
                f'3. 私钥文件格式不正确或权限不对\n'
                f'4. 账户被锁定或禁止SSH登录\n\n'
                f'=== 建议操作 ===\n'
                f'• 确认用户名和密码/私钥是否正确\n'
                f'• 使用命令行手动测试: ssh -p {server.port} {server.username}@{server.host}',
                401
            )
        elif 'timeout' in error_msg.lower() or 'timed out' in error_msg.lower():
            return error_response(
                f'连接超时: 无法在规定时间内连接到 {server.host}:{server.port}\n\n'
                f'=== 可能的原因 ===\n'
                f'1. 目标服务器不可达（网络不通）\n'
                f'2. 防火墙丢弃了连接请求\n'
                f'3. 服务器负载过高响应慢\n'
                f'4. IP地址或端口配置错误\n\n'
                f'=== 建议操作 ===\n'
                f'• ping 测试连通性: ping {server.host}\n'
                f'• telnet 测试端口: telnet {server.host} {server.port}\n'
                f'• 检查本机到目标服务器的网络路径',
                408
            )
        elif 'No such file or directory' in error_msg and 'key' in error_msg.lower():
            return error_response(
                f'私钥文件错误: 私钥内容无效或格式不支持\n\n'
                f'=== 当前配置 ===\n'
                f'认证方式: 密钥认证\n'
                f'私钥: {"已配置" if server.private_key else "未配置"}\n\n'
                f'=== 建议操作 ===\n'
                f'• 确认私钥格式正确（支持 RSA/ECDSA/Ed25519）\n'
                f'• 私钥应包含完整的 PEM 格式（包括 -----BEGIN ...----- 和 -----END ...-----）\n'
                f'• 尝试使用密码认证方式代替',
                400
            )
        else:
            return error_response(f'连接失败 ({host_info}): {error_msg}', 500)


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def server_log(request, pk):
    """查看远程服务器日志文件。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
    except Server.DoesNotExist:
        return error_response(_('服务器不存在'), 404)

    body = get_request_body(request)
    log_path = body.get('log_path', '/var/log/syslog').strip()
    lines = int(body.get('lines', 100))

    # 安全校验：验证日志路径
    if re.search(r'[;&|`$]', log_path):
        return error_response(_('日志路径包含非法字符'), 400)

    try:
        client = server.get_ssh_client()
        # 使用 tail 命令并按行数截取
        safe_path = shlex.quote(log_path)
        stdin, stdout, stderr = client.exec_command(f'tail -n {lines} {safe_path}')
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        client.close()

        if error and not output:
            return error_response(f'获取日志失败: {error}', 500)
        return success_response({'content': output})
    except Exception as e:
        return error_response(f'获取日志失败: {str(e)}', 500)


@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def server_exec(request, pk):
    """在远程服务器执行命令。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.get(pk=pk)
    except Server.DoesNotExist:
        return error_response(_('服务器不存在'), 404)

    body = get_request_body(request)
    command = body.get('command', '').strip()

    if not command:
        return error_response(_('命令不能为空'), 400)

    # 危险命令黑名单
    dangerous_patterns = [
        r'rm\s+-rf\s+/', r'dd\s+if=', r'mkfs\.', r'shutdown',
        r'reboot', r'chmod\s+777\s+/', r'>\s*/etc/', r'curl.*\|.*bash',
        r'wget.*\|.*bash', r':\(\)\{.*\};', r'nc\s+-[el]', r'ncat\s+-[el]',
    ]
    for pattern in dangerous_patterns:
        if re.search(pattern, command, re.IGNORECASE):
            return error_response(_('该命令存在安全风险，已被拦截'), 403)

    try:
        client = server.get_ssh_client()
        stdin, stdout, stderr = client.exec_command(command, timeout=30)
        exit_code = stdout.channel.recv_exit_status()
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        client.close()

        return success_response({
            'output': output,
            'error': error,
            'exit_code': exit_code,
        })
    except Exception as e:
        return error_response(f'命令执行失败: {str(e)}', 500)


# ==================== AI 配置（多模型列表） ====================

import uuid as _uuid


@csrf_exempt
@api_login_required
@api_permission_required('ai_config:test')
def ai_analyze_log(request):
    """使用 AI 分析服务器日志内容。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    log_content = body.get('content', '').strip()
    server_name = body.get('server_name', '')
    log_path = body.get('log_path', '')

    if not log_content:
        return error_response(_('日志内容不能为空'), 400)

    # 限制日志内容长度
    if len(log_content) > 50000:
        log_content = log_content[-50000:]

    # 获取 AI 配置（动态 JSON 文件优先于 settings.py）
    config = _get_ai_settings()
    if not config.get('api_key'):
        return JsonResponse({'code': 401, 'msg': '未配置 AI 模型', 'data': {'need_config': True}}, status=200)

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
            temperature=0.3,
            max_tokens=4000,
        )
        analysis = response.choices[0].message.content

        return success_response({'analysis': analysis})

    except ImportError:
        return error_response(_('未安装 openai 库，请运行: pip install openai'), 400)
    except Exception as e:
        return error_response(f'AI 分析失败: {str(e)}', 500)


# ==================== 第三方监控平台集成 ====================

from .models import MonitorPlatform  # noqa: E402


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def monitor_platform_list(request):
    """GET /api/ops/monitor/list/ - 监控平台配置列表。"""
    queryset = MonitorPlatform.objects.all()
    category = request.GET.get('category', '').strip()
    if category:
        queryset = queryset.filter(category=category)
    rows = [{
        'id': row.pk, 'name': row.name, 'code': row.code,
        'platform_type': row.platform_type, 'category': row.category,
        'url': row.url, 'icon': row.icon, 'description': row.description,
        'is_active': row.is_active, 'sort': row.sort,
        'last_check_ok': row.last_check_ok,
        'last_check_at': fmt_time(row.last_check_at),
        'has_token': bool(row.auth_token),
    } for row in queryset]
    return success_response(paginate_list(rows, request))


@csrf_exempt
@api_login_required
@api_permission_required('server:add')
def monitor_platform_save(request):
    """POST /api/ops/monitor/save/ - 新建或更新监控平台。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    pk = body.get('id')
    fields = ('name', 'code', 'platform_type', 'category', 'url', 'health_path',
              'auth_token', 'icon', 'description', 'is_active', 'sort')
    data = {k: body[k] for k in fields if k in body}
    if not data.get('name') or not data.get('url'):
        return error_response(_('平台名称与访问地址不能为空'), 400)
    if pk:
        obj = MonitorPlatform.objects.filter(pk=pk).first()
        if not obj:
            return error_response(_('平台不存在'), 404)
        for k, v in data.items():
            setattr(obj, k, v)
        obj.save()
    else:
        obj = MonitorPlatform.objects.create(**data)
    return success_response({'id': obj.pk}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def monitor_platform_delete(request, pk):
    """DELETE /api/ops/monitor/<id>/delete/ - 删除监控平台配置。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    deleted, _ = MonitorPlatform.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('平台不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:edit')
def monitor_platform_check(request, pk):
    """POST /api/ops/monitor/<id>/check/ - 连通性探测。

    只发 GET 请求到用户配置的 URL + health_path，不执行脚本、不读取响应体以外的信息。
    """
    import httpx
    from django.utils import timezone
    from urllib.parse import urljoin

    row = MonitorPlatform.objects.filter(pk=pk).first()
    if not row:
        return error_response(_('平台不存在'), 404)
    if not row.health_path:
        return error_response(_('未配置健康检查路径'), 400)
    target = urljoin(row.url.rstrip('/') + '/', row.health_path.lstrip('/'))
    headers = {}
    if row.auth_token:
        headers['Authorization'] = 'Bearer ' + row.auth_token
    ok, detail = False, ''
    try:
        with httpx.Client(timeout=10, follow_redirects=True) as client:
            resp = client.get(target, headers=headers)
            ok = 200 <= resp.status_code < 300
            detail = 'HTTP %s' % resp.status_code
    except Exception as exc:
        detail = str(exc)[:200]
    row.last_check_at = timezone.now()
    row.last_check_ok = ok
    row.save(update_fields=['last_check_at', 'last_check_ok', 'update_time'])
    return success_response({'ok': ok, 'detail': detail, 'target': target})
