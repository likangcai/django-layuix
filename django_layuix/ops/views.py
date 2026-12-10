# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : views.py
# -----------------------------
"""运维 API 视图：服务器 CRUD、SSH 测试、日志查看和命令执行。"""
from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
import hashlib
import os
import re
import shlex
import json
import time
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils.timezone import localtime

from django.db import transaction

from django_layuix.rbac.pagination import (
    get_int_setting, paginate_list, paginate_queryset,
)
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required, has_permission, resolve_api_user,
)
from django_layuix.rbac.serializers import field_whitelisted
from django_layuix.rbac.views import error_response, success_response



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
        return request.POST.dict()
    except (json.JSONDecodeError, ValueError):
        return {}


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
        default_size = get_int_setting('LAYUIX_DEFAULT_PAGE_SIZE', 20)
        page_size = max(1, min(get_int_setting('LAYUIX_MAX_PAGE_SIZE', 100),
                               int(request.GET.get('page_size', default_size))))
    except (ValueError, TypeError):
        page = 1
        page_size = get_int_setting('LAYUIX_DEFAULT_PAGE_SIZE', 20)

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
        'version': s.version,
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
    name = str(body.get('name') or '').strip()
    host = str(body.get('host') or '').strip()
    username = str(body.get('username') or '').strip()
    port = _parse_port(body.get('port', 22))
    if port is None:
        return error_response(_('端口无效'), 400)
    if not name or not host or not username:
        return error_response(_('名称、主机地址和用户名不能为空'), 400)

    server = Server.objects.create(
        name=name,
        host=host,
        port=port,
        username=username,
        auth_type=_parse_choice(body.get('auth_type'), ('password', 'key'), 'password'),
        password=body.get('password', ''),
        private_key=body.get('private_key', ''),
        description=body.get('description', ''),
        is_active=_parse_bool(body.get('is_active'), True),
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

    body = get_request_body(request)
    try:
        with transaction.atomic():
            server = Server.objects.select_for_update().filter(pk=pk).first()
            if not server:
                return error_response(_('服务器不存在'), 404)
            expected_version = _parse_version(body.get('version'), server.version)
            if expected_version is None:
                return error_response(_('版本号无效'), 400)
            if expected_version != server.version:
                return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
            if 'port' in body:
                port = _parse_port(body['port'])
                if port is None:
                    return error_response(_('端口无效'), 400)
                server.port = port
            for field in ['name', 'host', 'username', 'description']:
                if field in body:
                    setattr(server, field, body[field])
            if 'auth_type' in body:
                server.auth_type = _parse_choice(
                    body['auth_type'], ('password', 'key'), server.auth_type
                )
            if 'is_active' in body:
                server.is_active = _parse_bool(body['is_active'], server.is_active)
            for field in ['password', 'private_key']:
                value = body.get(field)
                if value and value != '******':
                    setattr(server, field, value)
            server.version += 1
            server.save()
            version = server.version
    except Exception:
        return error_response(_('更新服务器失败'), 500)
    return success_response({'version': version}, msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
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
        'description': server.description,
        'is_active': server.is_active,
        'version': server.version,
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
        server = Server.objects.filter(pk=pk, is_active=True).first()
    except (ValueError, TypeError):
        server = None
    if not server:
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
            return error_response(_('连接失败 (%(host)s): %(error)s') % {
                'host': host_info, 'error': error_msg,
            }, 500)


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def server_log(request, pk):
    """查看远程服务器日志文件。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.filter(pk=pk, is_active=True).first()
    except (ValueError, TypeError):
        server = None
    if not server:
        return error_response(_('服务器不存在'), 404)

    body = get_request_body(request)
    log_path = str(body.get('log_path', '/var/log/syslog') or '').strip()
    try:
        lines = int(body.get('lines', 100))
    except (TypeError, ValueError):
        return error_response(_('行数无效'), 400)
    if not 1 <= lines <= 10000:
        return error_response(_('行数无效'), 400)

    # 安全校验：验证日志路径
    if re.search(r'[;&|`$]', log_path):
        return error_response(_('日志路径包含非法字符'), 400)

    client = None
    try:
        client = server.get_ssh_client()
        # 使用 tail 命令并按行数截取；exec_command 的 timeout 限制命令启动阶段。
        safe_path = shlex.quote(log_path)
        timeout = get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_SECONDS', 30)
        stdin, stdout, stderr = client.exec_command(
            f'tail -n {lines} {safe_path}', timeout=timeout
        )
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        if error and not output:
            return error_response(_('获取日志失败: %(error)s') % {'error': error}, 500)
        return success_response({'content': output})
    except Exception as e:
        return error_response(_('获取日志失败: %(error)s') % {'error': str(e)}, 500)
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


DANGEROUS_COMMAND_PATTERNS = [
    r'rm\s+(?:-[rRfF]+\s+)+/', r'rm\s+-(?:rR|fF|rf|fr)\s+/',
    r'dd\s+if=', r'mkfs\.', r'shutdown', r'reboot', r'find\s+/\s+[^\n|;]*-delete',
    r'chmod\s+(?:-R\s+)?777\s+/', r'>\s*/etc/',
    r'(?:curl|wget)[^\n|]*\|\s*(?:bash|sh|zsh)',
    r'base64[^\n|]*\|\s*(?:bash|sh|zsh)',
    r'(?::\s*\(\s*\)\s*\{|:(){0,1}\s*\{)\s*:\s*\|\s*:',
    r'nc\s+-[el]', r'ncat\s+-[el]',
]


def check_command_safety(command):
    """返回 None 表示安全，否则返回拦截原因。"""
    for pattern in DANGEROUS_COMMAND_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return _('该命令存在安全风险，已被拦截')
    if not getattr(settings, 'LAYUIX_OPS_COMMAND_WHITELIST', True):
        return None
    if re.search(r'[;&|`$<>\n\r]', command):
        return _('命令包含不允许的 Shell 语法')
    try:
        parts = shlex.split(command)
    except ValueError:
        return _('命令格式无效')
    if not parts:
        return _('命令不能为空')
    base = os.path.basename(parts[0]).lower()
    if base not in _allowed_commands():
        return _('命令不在允许列表中：%(command)s') % {'command': base}
    return None


def execute_on_server(server, command, user=None, batch_id='', timeout=None):
    """在单台服务器执行命令并写审计日志。返回 (result_dict, error_response_or_None)。"""
    import time
    from .models import SshOperationLog

    timeout = timeout or get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_SECONDS', 30)

    started = time.monotonic()
    exit_code, output, error, failure = -1, '', '', None
    client = None
    try:
        client = server.get_ssh_client()
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        channel = stdout.channel
        # stdout/stderr 必须并发 drain：若先读尽 stdout 而远端正在写大量 stderr，
        # 通道窗口填满后远端阻塞，客户端又等 recv_exit_status → 死锁。
        import threading

        chunks = {'out': b'', 'err': b''}

        def _drain(stream, key):
            try:
                chunks[key] = stream.read()
            except Exception:
                chunks[key] = b''

        t_out = threading.Thread(target=_drain, args=(stdout, 'out'), daemon=True)
        t_err = threading.Thread(target=_drain, args=(stderr, 'err'), daemon=True)
        t_out.start(); t_err.start()
        deadline = time.monotonic() + timeout + 5
        t_out.join(timeout=max(0, deadline - time.monotonic()))
        t_err.join(timeout=max(0, deadline - time.monotonic()))
        # recv_exit_status() 内部是无超时的 Event.wait()，channel.settimeout()
        # 只影响 read/write；这里主动轮询退出状态，避免长期运行的远端命令挂死 worker。
        while not channel.exit_status_ready() and time.monotonic() < deadline:
            time.sleep(0.05)
        output = chunks['out'].decode('utf-8', errors='replace')
        error = chunks['err'].decode('utf-8', errors='replace')
        if channel.exit_status_ready():
            exit_code = channel.recv_exit_status()
        else:
            try:
                channel.close()
            except Exception:
                pass
            raise TimeoutError(_('命令执行超时'))
    except Exception as exc:
        failure = str(exc)[:500]
    finally:
        # 异常路径也必须关闭连接，避免批量执行/定时任务泄漏 fd
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    from django.conf import settings

    duration_ms = int((time.monotonic() - started) * 1000)
    success = failure is None and exit_code == 0
    # 审计日志只保留摘要：SSH 输出可能极大（cat 大文件/日志 tail），全量入库会
    # 撑爆表并拖慢列表；摘要也降低密码/令牌回显的泄露面。
    # 0 表示不截断，由管理员按存储与合规要求自行决定。
    limit = getattr(settings, 'LAYUIX_OPS_AUDIT_OUTPUT_LIMIT', 2000)
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 2000
    def _trim(value):
        return value if limit <= 0 else value[:limit]

    SshOperationLog.objects.create(
        user=user if getattr(user, 'is_authenticated', False) else None,
        server=server,
        server_snapshot='%s:%s' % (server.host, server.port),
        command=_trim(_redact_secrets(command)),
        exit_code=exit_code,
        output_excerpt=_trim(_redact_secrets(output or error)),
        duration_ms=duration_ms,
        success=success,
        batch_id=batch_id,
    )
    if failure is not None:
        return None, error_response(_('命令执行失败: %s') % failure, 500)
    return {
        'server_id': server.pk, 'server_name': server.name,
        'output': output, 'error': error, 'exit_code': exit_code,
        'success': success, 'duration_ms': duration_ms,
    }, None


@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def server_exec(request, pk):
    """在远程服务器执行命令（带审计）。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = Server.objects.filter(pk=pk, is_active=True).first()
    except (ValueError, TypeError):
        server = None
    if not server:
        return error_response(_('服务器不存在'), 404)

    command = get_request_body(request).get('command', '').strip()
    if not command:
        return error_response(_('命令不能为空'), 400)
    reason = check_command_safety(command)
    if reason:
        return error_response(reason, 403)

    result, err = execute_on_server(server, command, user=getattr(request, 'user', None))
    if err:
        return err
    return success_response(result)


# ==================== 第三方监控平台集成 ====================

from .models import MonitorPlatform  # noqa: E402


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def monitor_platform_list(request):
    """GET /api/ops/monitor/list/ - 监控平台配置列表。"""
    from django.db.models import Q

    queryset = MonitorPlatform.objects.all()
    category = request.GET.get('category', '').strip()
    if category:
        queryset = queryset.filter(category=category)
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(platform_type__icontains=keyword)
        )
    def serialize(row):
        return {
            'id': row.pk, 'name': row.name, 'code': row.code,
            'platform_type': row.platform_type, 'category': row.category,
            'url': row.url, 'health_path': row.health_path,
            'icon': row.icon, 'description': row.description,
            'is_active': row.is_active, 'sort': row.sort,
            'last_check_ok': row.last_check_ok,
            'last_check_at': fmt_time(row.last_check_at),
            'has_token': bool(row.auth_token),
        }
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
@api_permission_required('server:add')
def monitor_platform_save(request):
    """POST /api/ops/monitor/save/ - 新建或更新监控平台。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('平台 ID 无效'), 400)
    fields = ('name', 'code', 'platform_type', 'category', 'url', 'health_path',
              'auth_token', 'icon', 'description', 'is_active', 'sort')
    data = {k: body[k] for k in fields if k in body}
    if not data.get('name') or not data.get('url'):
        return error_response(_('平台名称与访问地址不能为空'), 400)
    try:
        data['sort'] = int(data.get('sort') or 0)
    except (TypeError, ValueError):
        return error_response(_('排序值必须为整数'), 400)
    if 'is_active' in data:
        data['is_active'] = _parse_bool(data['is_active'], True)
    if 'code' in data and _code_exists(MonitorPlatform, data['code'], pk):
        return error_response(_('平台标识已存在'), 400)
    if pk:
        obj = MonitorPlatform.objects.filter(pk=pk).first()
        if not obj:
            return error_response(_('平台不存在'), 404)
        for k, v in data.items():
            # auth_token 空值/掩码表示保留原值
            if k == 'auth_token' and v in ('', '******'):
                continue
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
    ok, detail = False, ''
    try:
        headers = {}
        if row.auth_token:
            headers['Authorization'] = 'Bearer ' + row.get_auth_token()
        # 复用消息推送的 SSRF 防护：校验协议/公网 IP 并把连接锁定到同一 IP。
        # 需要探测内网监控时，管理员显式配置 LAYUIX_MESSAGE_ALLOWED_HOSTS 白名单。
        from django_layuix.rbac.message_push import (
            MessagePushError, _pinned_request_url, _resolve_safe_ip,
        )
        _resolve_safe_ip(target)
        pinned_url, host, port = _pinned_request_url(target)
        request_headers = dict(headers)
        request_headers['Host'] = host if port in (80, 443) else '%s:%s' % (host, port)
        extensions = {'sni_hostname': host} if pinned_url.startswith('https://') else None
        monitor_timeout = get_int_setting('LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS', 10)
        with httpx.Client(timeout=monitor_timeout, follow_redirects=False) as client:
            resp = client.get(pinned_url, headers=request_headers, extensions=extensions)
            ok = 200 <= resp.status_code < 300
            detail = 'HTTP %s' % resp.status_code
    except Exception as exc:
        # 不回显 Authorization 等敏感信息，只保留异常类型与简要原因
        detail = '%s: %s' % (type(exc).__name__, str(exc)[:120])
    row.last_check_at = timezone.now()
    row.last_check_ok = ok
    row.save(update_fields=['last_check_at', 'last_check_ok', 'update_time'])
    return success_response({'ok': ok, 'detail': detail, 'target': target})



def _parse_int(value, default, minimum, maximum):
    """把外部输入解析为限定范围内的整数，非法时返回默认值。"""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_port(value):
    """校验端口输入，非法时返回 None。"""
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def _parse_pk(value):
    """解析主键；空值返回 None，非法值返回 0。"""
    if value in (None, ''):
        return None
    try:
        pk = int(value)
    except (TypeError, ValueError):
        return 0
    return pk if pk > 0 else 0


def _parse_bool(value, default=True):
    """解析常见布尔输入，非法值回落到默认值。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    normalized = str(value).strip().lower()
    if normalized in ('1', 'true', 'yes', 'on', '是', '启用'):
        return True
    if normalized in ('0', 'false', 'no', 'off', '否', '停用'):
        return False
    return default


def _parse_choice(value, choices, default):
    """解析枚举输入，非法值回落到默认值。"""
    normalized = str(value or '').strip().lower()
    return normalized if normalized in choices else default


def _redact_secrets(value):
    """脱敏审计日志中的常见密码/令牌，避免明文落库。"""
    text = str(value or '')
    text = re.sub(
        r'(--password(?:=|\s+)|-p)([^\s\x27\x22]+)',
        r'\1***', text, flags=re.IGNORECASE,
    )
    text = re.sub(
        r'(Authorization\s*[:=]\s*)(?:Bearer\s+)?([A-Za-z0-9._\-+/=]+)',
        r'\1***', text, flags=re.IGNORECASE,
    )
    text = re.sub(
        r'(Bearer\s+)([A-Za-z0-9._\-+/=]+)',
        r'\1***', text, flags=re.IGNORECASE,
    )
    text = re.sub(r'((?:token|api[_-]?key|secret)\s*[:=]\s*)([^\s,;]+)',
                  r'\1***', text, flags=re.IGNORECASE)
    text = re.sub(
        r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----',
        '***PRIVATE_KEY***', text, flags=re.S,
    )
    return text


def _code_exists(model, code, exclude_pk=None):
    queryset = model.objects.filter(code=code)
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def _parse_version(value, current):
    """解析乐观锁版本；缺失表示旧客户端，非法值返回 None 让调用方拒绝。"""
    if value in (None, ''):
        return current
    try:
        version = int(value)
    except (TypeError, ValueError):
        return None
    return version if version >= 0 else None


def _batch_idempotency_key(request, body):
    """生成批量执行的幂等键：优先显式请求 ID，否则按用户+参数+10秒窗口派生。"""
    explicit = request.headers.get('X-Idempotency-Key') or body.get('request_id')
    if explicit:
        normalized = str(explicit).strip()
        if re.fullmatch(r'[A-Za-z0-9_.:-]{8,128}', normalized):
            return normalized
        return None
    user = getattr(request, 'user', None)
    raw = json.dumps({
        'user': getattr(user, 'pk', None),
        'server_ids': body.get('server_ids'),
        'command': body.get('command'),
        'timeout': body.get('timeout'),
        'bucket': int(time.time()) // 10,
    }, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _allowed_commands():
    configured = getattr(settings, 'LAYUIX_OPS_ALLOWED_COMMANDS', ())
    if isinstance(configured, str):
        configured = [item.strip() for item in configured.split(',') if item.strip()]
    default_commands = (
        'echo', 'uptime', 'df', 'free', 'ls', 'pwd', 'whoami', 'id',
        'hostname', 'date', 'uname', 'ps', 'tail', 'head', 'cat', 'grep',
        'systemctl', 'journalctl', 'docker', 'kubectl', 'redis-cli',
        'mysql', 'psql', 'curl', 'wget',
    )
    commands = set(default_commands)
    commands.update(str(item).strip().lower() for item in configured if str(item).strip())
    return commands


# ==================== SSH 凭据管理 ====================

from .models import Credential  # noqa: E402


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def credential_list(request):
    """GET /api/ops/credentials/ - 凭据列表（敏感字段不回显）。"""
    def serialize(c):
        return {
            'id': c.pk, 'name': c.name, 'code': c.code, 'cred_type': c.cred_type,
            'is_active': c.is_active, 'description': c.description, 'version': c.version,
            'password_set': bool(c.password), 'private_key_set': bool(c.private_key),
            'create_time': fmt_time(c.create_time),
        }
    return success_response(paginate_queryset(Credential.objects.all(), request, serialize))


@csrf_exempt
@api_login_required
def credential_save(request):
    """POST /api/ops/credentials/save/ - 新建或更新凭据。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('凭据 ID 无效'), 400)
    required = 'server:edit' if pk else 'server:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    data = {k: body[k] for k in ('name', 'code', 'cred_type', 'password',
                                 'private_key', 'description', 'is_active') if k in body}
    if not data.get('name') or not data.get('code'):
        return error_response(_('名称与标识不能为空'), 400)
    if 'cred_type' in data:
        data['cred_type'] = _parse_choice(data['cred_type'], ('password', 'key'), 'password')
    if 'is_active' in data:
        data['is_active'] = _parse_bool(data['is_active'], True)
    if _code_exists(Credential, data['code'], pk):
        return error_response(_('凭据标识已存在'), 400)
    try:
        with transaction.atomic():
            if pk:
                obj = Credential.objects.select_for_update().filter(pk=pk).first()
                if not obj:
                    return error_response(_('凭据不存在'), 404)
                expected_version = _parse_version(body.get('version'), obj.version)
                if expected_version is None:
                    return error_response(_('版本号无效'), 400)
                if expected_version != obj.version:
                    return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
                for k, v in data.items():
                    # 敏感字段：掩码或空值表示不修改，避免编辑其他字段时清空凭据
                    if k in ('password', 'private_key') and (v == '******' or v == ''):
                        continue
                    setattr(obj, k, v)
                obj.version += 1
                obj.save()
            else:
                obj = Credential.objects.create(**data)
            version = obj.version
    except Exception:
        return error_response(_('保存凭据失败'), 500)
    return success_response({'id': obj.pk, 'version': version}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def credential_delete(request, pk):
    """DELETE /api/ops/credentials/<id>/delete/ - 删除凭据。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    deleted, _ = Credential.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('凭据不存在'), 404)
    return success_response(msg=_('删除成功'))


# ==================== 批量命令执行 ====================

@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def batch_exec(request):
    """POST /api/ops/batch-exec/ - 多台服务器并发执行命令。

    请求体：{server_ids: [1,2], command: '...', timeout: 30}
    并发上限 10，避免对目标环境造成过大压力。
    """
    import uuid
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .models import Server

    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    server_ids = body.get('server_ids') or []
    command = str(body.get('command') or '').strip()
    if not isinstance(server_ids, list) or not server_ids:
        return error_response(_('请选择目标服务器'), 400)
    max_servers = get_int_setting('LAYUIX_OPS_BATCH_MAX_SERVERS', 100)
    if len(server_ids) > max_servers:
        return error_response(_('单次最多选择 %s 台服务器') % max_servers, 400)
    try:
        server_ids = [int(item) for item in server_ids]
    except (TypeError, ValueError):
        return error_response(_('服务器 ID 无效'), 400)
    if not command:
        return error_response(_('命令不能为空'), 400)
    reason = check_command_safety(command)
    if reason:
        return error_response(reason, 403)
    default_timeout = get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_SECONDS', 30)
    max_timeout = max(default_timeout, get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_MAX_SECONDS', 300))
    try:
        timeout = min(max(int(body.get('timeout') or default_timeout), 1), max_timeout)
    except (TypeError, ValueError):
        return error_response(_('超时时间无效'), 400)

    servers = list(Server.objects.filter(pk__in=server_ids, is_active=True))
    if not servers:
        return error_response(_('没有可用的目标服务器'), 404)

    idempotency_key = _batch_idempotency_key(request, body)
    if not idempotency_key:
        return error_response(_('幂等键格式无效'), 400)
    digest = hashlib.sha256(idempotency_key.encode('utf-8')).hexdigest()
    result_key = 'layuix:ops:batch:%s' % digest
    lock_key = '%s:lock' % result_key
    ttl = get_int_setting('LAYUIX_OPS_IDEMPOTENCY_TTL', 300, minimum=30, maximum=3600)
    cached = cache.get(result_key)
    if cached:
        return success_response({**cached, 'idempotent_replay': True})
    if not cache.add(lock_key, '1', timeout=ttl):
        for attempt in range(20):
            time.sleep(0.1)
            cached = cache.get(result_key)
            if cached:
                return success_response({**cached, 'idempotent_replay': True})
        return error_response(_('相同请求正在处理中，请稍后刷新结果'), 409)

    batch_id = 'batch-' + uuid.uuid4().hex[:16]
    results = []
    max_workers = get_int_setting('LAYUIX_OPS_BATCH_MAX_WORKERS', 10, maximum=50)
    with ThreadPoolExecutor(max_workers=min(max_workers, len(servers))) as pool:
        futures = {
            pool.submit(execute_on_server, srv, command,
                        getattr(request, 'user', None), batch_id, timeout): srv
            for srv in servers
        }
        for future in as_completed(futures):
            srv = futures[future]
            try:
                result, err = future.result()
                results.append(result or {
                    'server_id': srv.pk, 'server_name': srv.name,
                    'success': False, 'exit_code': -1,
                    'output': '', 'error': (err.content.decode() if err else '执行失败'),
                })
            except Exception as exc:
                results.append({
                    'server_id': srv.pk, 'server_name': srv.name,
                    'success': False, 'exit_code': -1,
                    'output': '', 'error': str(exc)[:200],
                })

    results.sort(key=lambda item: item.get('server_id', 0))
    success_count = sum(1 for item in results if item.get('success'))
    payload = {
        'batch_id': batch_id, 'total': len(results), 'success': success_count,
        'results': results, 'idempotency_key': idempotency_key,
    }
    try:
        cache.set(result_key, payload, timeout=ttl)
        return success_response({**payload, 'idempotent_replay': False})
    finally:
        cache.delete(lock_key)


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def ssh_operation_log_list(request):
    """GET /api/ops/ssh-logs/ - SSH 操作审计日志（分页）。"""
    from .models import SshOperationLog

    queryset = SshOperationLog.objects.select_related('user', 'server').all()
    batch_id = request.GET.get('batch_id', '').strip()
    if batch_id:
        queryset = queryset.filter(batch_id=batch_id)
    server_id = request.GET.get('server_id', '').strip()
    if server_id.isdigit():
        queryset = queryset.filter(server_id=int(server_id))
    success = request.GET.get('success', '')
    if success in ('0', '1'):
        queryset = queryset.filter(success=(success == '1'))

    def serialize(log):
        return {
            'id': log.pk,
            'operator': log.user.username if log.user else '-',
            'server': log.server.name if log.server else log.server_snapshot,
            'command': log.command[:200],
            'exit_code': log.exit_code, 'success': log.success,
            'duration_ms': log.duration_ms, 'batch_id': log.batch_id,
            'output_excerpt': log.output_excerpt[:200],
            'create_time': fmt_time(log.create_time),
        }
    return success_response(paginate_queryset(queryset, request, serialize))


# ==================== ARQ 定时任务 ====================

@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def scheduled_command_list(request):
    """GET /api/ops/scheduled-commands/ - 定时任务列表。"""
    from .models import ScheduledCommand

    def serialize(s):
        return {
            'id': s.pk, 'name': s.name, 'code': s.code,
            'cron_expression': s.cron_expression, 'command': s.command[:200],
            'server_ids': list(s.servers.values_list('pk', flat=True)),
            'timeout': s.timeout, 'is_active': s.is_active, 'version': s.version,
            'last_run_at': fmt_time(s.last_run_at), 'description': s.description,
        }
    queryset = ScheduledCommand.objects.prefetch_related('servers').all()
    return success_response(paginate_queryset(queryset, request, serialize))


@csrf_exempt
@api_login_required
def scheduled_command_save(request):
    """POST /api/ops/scheduled-commands/save/ - 新建或更新定时任务。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import ScheduledCommand

    body = get_request_body(request)
    pk = _parse_pk(body.get('id'))
    if pk == 0:
        return error_response(_('任务 ID 无效'), 400)
    required = 'server:edit' if pk else 'server:add'
    if not has_permission(request.user, required, request):
        return error_response(_('无权限'), 403)
    cron_expression = str(body.get('cron_expression') or '').strip()
    parts = cron_expression.split()
    if len(parts) != 5:
        return error_response(_('Cron 表达式必须为 5 段'), 400)
    # 用与实际调度相同的解析器校验全段，避免非法值导致 worker 启动失败
    try:
        from django_layuix.integrations.arq import parse_cron_field
        parse_cron_field(parts[0], 0, 59)
        parse_cron_field(parts[1], 0, 23)
        parse_cron_field(parts[2], 1, 31)
        parse_cron_field(parts[3], 1, 12)
        parse_cron_field(parts[4], 0, 7)
    except ValueError as exc:
        return error_response(_('Cron 表达式无效：%s') % exc, 400)
    command = str(body.get('command') or '').strip()
    if not command:
        return error_response(_('命令不能为空'), 400)
    reason = check_command_safety(command)
    if reason:
        return error_response(reason, 403)

    data = {
        'name': str(body.get('name') or '').strip(),
        'code': str(body.get('code') or '').strip(),
        'cron_expression': cron_expression, 'command': command,
        'timeout': _parse_int(body.get('timeout'), 30, 1, 300),
        'is_active': _parse_bool(body.get('is_active'), True),
        'description': str(body.get('description') or ''),
    }
    if not data['name'] or not data['code']:
        return error_response(_('名称与标识不能为空'), 400)
    if _code_exists(ScheduledCommand, data['code'], pk):
        return error_response(_('任务标识已存在'), 400)
    from .models import Server

    server_ids = body.get('server_ids') or []
    if not isinstance(server_ids, list):
        return error_response(_('服务器 ID 无效'), 400)
    parsed_ids = []
    for sid in server_ids:
        try:
            parsed_ids.append(int(sid))
        except (TypeError, ValueError):
            return error_response(_('服务器 ID 无效'), 400)
    servers = list(Server.objects.filter(pk__in=parsed_ids, is_active=True))
    if len(servers) != len(set(parsed_ids)):
        return error_response(_('服务器 ID 无效'), 400)
    with transaction.atomic():
        if pk:
            obj = ScheduledCommand.objects.select_for_update().filter(pk=pk).first()
            if not obj:
                return error_response(_('任务不存在'), 404)
            expected_version = _parse_version(body.get('version'), obj.version)
            if expected_version is None:
                return error_response(_('版本号无效'), 400)
            if expected_version != obj.version:
                return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
            for k, v in data.items():
                setattr(obj, k, v)
            obj.version += 1
            obj.save()
        else:
            obj = ScheduledCommand.objects.create(**data)
        obj.servers.set(servers)
        version = obj.version
    return success_response({'id': obj.pk, 'version': version}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:delete')
def scheduled_command_delete(request, pk):
    """DELETE /api/ops/scheduled-commands/<id>/delete/ - 删除定时任务。"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from .models import ScheduledCommand

    deleted, _ = ScheduledCommand.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('任务不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def ssh_operation_log_detail(request, pk):
    """GET /api/ops/ssh-logs/<id>/ - 审计详情（返回存储的完整摘要）。"""
    from .models import SshOperationLog

    log = SshOperationLog.objects.select_related('user', 'server').filter(pk=pk).first()
    if not log:
        return error_response(_('审计记录不存在'), 404)
    return success_response({
        'id': log.pk,
        'operator': log.user.username if log.user else '-',
        'server': log.server.name if log.server else log.server_snapshot,
        'command': log.command,
        'exit_code': log.exit_code, 'success': log.success,
        'duration_ms': log.duration_ms, 'batch_id': log.batch_id,
        'output_excerpt': log.output_excerpt,
        'create_time': fmt_time(log.create_time),
    })
