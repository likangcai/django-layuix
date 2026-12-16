# -*- coding: utf-8 -*-
"""服务器视图：CRUD、SSH 连通性测试、日志查看与终端票据。"""
import logging
import posixpath
import re
import shlex

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import get_int_setting
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required,
)
from django_layuix.rbac.scopes import apply_scope_filter
from django_layuix.rbac.serializers import field_whitelisted
from django_layuix.rbac.views import error_response, success_response

from .common_views import (
    _ensure_server_scope_allowed, _parse_active_credential, _parse_bool,
    _parse_choice, _parse_int, _parse_port, _parse_version,
    credential_has_auth_material, fmt_time, get_request_body,
)
from .terminal_tickets import get_ticket_ttl_seconds, issue_terminal_ticket

logger = logging.getLogger(__name__)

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

    queryset = apply_scope_filter(Server.objects.all(), request.user)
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
        'scope_node': s.scope_node,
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
    scope_node = str(body.get('scope_node') or '').strip()
    if not _ensure_server_scope_allowed(request, scope_node):
        return error_response(_('服务器范围节点不在允许范围内'), 403)
    auth_type = _parse_choice(body.get('auth_type'), ('password', 'key'), 'password')
    valid_credential, credential = _parse_active_credential(
        body.get('credential_id'), request.user,
        expected_cred_type=auth_type, expected_scope=scope_node,
    )
    if not valid_credential:
        return error_response(_('凭据不存在、已停用或与认证方式/范围不匹配'), 400)
    inline_password = body.get('password', '')
    inline_private_key = body.get('private_key', '')
    if not credential_has_auth_material(
        credential, auth_type, inline_password, inline_private_key
    ):
        return error_response(_('认证方式与凭据材料不匹配：请提供有效的密码或私钥'), 400)

    server = Server.objects.create(
        name=name,
        host=host,
        port=port,
        username=username,
        credential=credential,
        auth_type=auth_type,
        password=body.get('password', ''),
        private_key=body.get('private_key', ''),
        description=body.get('description', ''),
        scope_node=scope_node,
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
            server = apply_scope_filter(
                Server.objects.all(), request.user
            ).select_for_update().filter(pk=pk).first()
            if not server:
                return error_response(_('服务器不存在'), 404)
            expected_version = _parse_version(body.get('version'), server.version)
            if expected_version is None:
                return error_response(_('版本号无效'), 400)
            if expected_version != server.version:
                return error_response(_('数据已被其他用户修改，请刷新后重试'), 409)
            credential = server.credential
            next_scope = server.scope_node
            if 'scope_node' in body:
                next_scope = str(body['scope_node'] or '').strip()
                if not _ensure_server_scope_allowed(request, next_scope):
                    return error_response(_('服务器范围节点不在允许范围内'), 403)
            next_auth_type = server.auth_type
            if 'auth_type' in body:
                next_auth_type = _parse_choice(
                    body['auth_type'], ('password', 'key'), server.auth_type
                )
            if 'credential_id' in body:
                valid_credential, credential = _parse_active_credential(
                    body.get('credential_id'), request.user,
                    expected_cred_type=next_auth_type, expected_scope=next_scope,
                )
                if not valid_credential:
                    return error_response(_('凭据不存在、已停用或与认证方式/范围不匹配'), 400)
            elif credential:
                # 仅改范围或认证方式时，也要验证既有凭据仍匹配最终配置。
                valid_credential, credential = _parse_active_credential(
                    credential.pk, request.user,
                    expected_cred_type=next_auth_type, expected_scope=next_scope,
                )
                if not valid_credential:
                    return error_response(_('凭据不存在、已停用或与认证方式/范围不匹配'), 400)
            if 'port' in body:
                port = _parse_port(body['port'])
                if port is None:
                    return error_response(_('端口无效'), 400)
                server.port = port
            for field in ['name', 'host', 'username', 'description']:
                if field in body:
                    setattr(server, field, body[field])
            if 'scope_node' in body:
                server.scope_node = next_scope
            if 'auth_type' in body:
                server.auth_type = next_auth_type
            if 'is_active' in body:
                server.is_active = _parse_bool(body['is_active'], server.is_active)
            for field in ['password', 'private_key']:
                value = body.get(field)
                if value and value != '******':
                    setattr(server, field, value)
            if not credential_has_auth_material(
                credential, next_auth_type, server.password, server.private_key
            ):
                return error_response(_('认证方式与凭据材料不匹配：请提供有效的密码或私钥'), 400)
            server.credential = credential
            server.version += 1
            server.save()
            version = server.version
    except Exception:
        return error_response(_('更新服务器失败'), 500)
    return success_response(
        {'id': server.pk, 'version': version}, msg=_('更新成功')
    )


@csrf_exempt
@api_login_required
@api_permission_required('server:view')
def server_detail(request, pk):
    """获取服务器详情；绝不返回凭据字段。"""
    from .models import Server
    try:
        server = apply_scope_filter(
            Server.objects.select_related('credential'), request.user
        ).filter(pk=pk).first()
    except (ValueError, TypeError):
        server = None
    if not server:
        return error_response(_('服务器不存在'), 404)

    return success_response({
        'id': server.id,
        'name': server.name,
        'host': server.host,
        'port': server.port,
        'username': server.username,
        'credential_id': server.credential_id,
        'credential_name': server.credential.name if server.credential else '',
        'auth_type': server.auth_type,
        # 凭据永不回显；只告知是否已设置，避免私钥/密码经 API 泄漏
        'password_set': bool(server.password),
        'private_key_set': bool(server.private_key),
        'description': server.description,
        'scope_node': server.scope_node,
        'create_time': fmt_time(server.create_time),
        'update_time': fmt_time(server.update_time),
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
        server = apply_scope_filter(Server.objects.all(), request.user).filter(pk=pk).first()
        if not server:
            return error_response(_('服务器不存在'), 404)
        server.delete()
        return success_response(msg=_('删除成功'))
    except (ValueError, TypeError):
        return error_response(_('服务器不存在'), 404)


# ==================== SSH 测试与日志 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def server_test(request, pk):
    """测试 SSH 连接。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = apply_scope_filter(
            Server.objects.filter(is_active=True), request.user
        ).filter(pk=pk).first()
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


DEFAULT_LOG_ALLOWED_DIRS = '/var/log,/var/logs,/data/logs,/opt/logs'


def _allowed_log_dirs():
    """读取日志目录白名单；配置项为空表示不允许任何目录。"""
    configured = getattr(settings, 'LAYUIX_OPS_LOG_ALLOWED_DIRS', DEFAULT_LOG_ALLOWED_DIRS)
    if isinstance(configured, str):
        items = configured.split(',')
    else:
        try:
            items = list(configured)
        except TypeError:
            items = []
    dirs = []
    for item in items:
        value = str(item or '').strip()
        if not value or '\x00' in value:
            continue
        normalized = posixpath.normpath(value)
        if posixpath.isabs(normalized):
            dirs.append(normalized.rstrip('/') or '/')
    return dirs


def _validate_log_path(log_path):
    """返回 (错误文案, 规范化路径)；拒绝越权目录、空字节与 .. 跳转。"""
    if '\x00' in log_path or any(ord(char) < 32 for char in log_path):
        return _('日志路径包含非法字符'), None
    if re.search(r'[;&|`$]', log_path):
        return _('日志路径包含非法字符'), None
    if '..' in re.split(r'[/\\]', log_path):
        return _('日志路径不合法'), None
    normalized = posixpath.normpath(log_path)
    if not posixpath.isabs(normalized):
        return _('日志路径必须在允许的目录内'), None
    for directory in _allowed_log_dirs():
        if normalized == directory or normalized.startswith(directory.rstrip('/') + '/'):
            return None, normalized
    return _('日志路径不在允许的目录内'), None


@csrf_exempt
@api_login_required
@api_permission_required('server:view_log')
def server_log(request, pk):
    """查看远程服务器日志文件。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import Server
    try:
        server = apply_scope_filter(
            Server.objects.filter(is_active=True), request.user
        ).filter(pk=pk).first()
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

    # 安全校验：Shell 元字符之外，还限制到管理员配置的日志目录
    reason, safe_path = _validate_log_path(log_path)
    if reason:
        return error_response(reason, 400)

    client = None
    try:
        client = server.get_ssh_client()
        # 使用 tail 命令并按行数截取；exec_command 的 timeout 限制命令启动阶段。
        quoted_path = shlex.quote(safe_path)
        timeout = get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_SECONDS', 30)
        stdin, stdout, stderr = client.exec_command(
            f'tail -n {lines} {quoted_path}', timeout=timeout
        )
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        if error and not output:
            logger.warning('获取服务器日志失败，server=%s, path=%s, stderr=%s', pk, safe_path, error)
            return error_response('请联系管理员！', 500)
        return success_response({'content': output})
    except Exception:
        logger.exception('获取服务器日志异常，server=%s, path=%s', pk, safe_path)
        return error_response('请联系管理员！', 500)
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


# ==================== 交互式终端票据 ====================
@csrf_exempt
@api_login_required
@api_permission_required('server:terminal_shell')
def server_terminal_ticket(request, pk):
    """POST /admin/api/ops/servers/<id>/terminal-ticket/ - 签发交互式终端短期票据。"""
    if request.method != 'POST':
        return error_response(_('Method not allowed'), 405)
    from .models import Server

    server = apply_scope_filter(
        Server.objects.filter(pk=pk, is_active=True), request.user
    ).first()
    if not server:
        return error_response(_('服务器不存在'), 404)

    body = get_request_body(request)
    cols = _parse_int(body.get('cols', 120), 120, 20, 300)
    rows = _parse_int(body.get('rows', 30), 30, 5, 120)
    ttl = get_ticket_ttl_seconds()
    ticket = issue_terminal_ticket(request.user, server, cols, rows, ttl)

    ws_base = str(
        getattr(settings, 'LAYUIX_OPS_TERMINAL_WS_BASE_URL', '') or ''
    ).strip().rstrip('/')
    if ws_base:
        ws_url = '%s/ws/ops/ssh/%s/?ticket=%s' % (ws_base, pk, ticket)
    else:
        scheme = 'wss' if request.is_secure() else 'ws'
        host = request.get_host()
        ws_url = '%s://%s/ws/ops/ssh/%s/?ticket=%s' % (scheme, host, pk, ticket)

    return success_response({
        'ticket': ticket,
        'ws_url': ws_url,
        'expires_in': ttl,
        'server_id': pk,
        'server_name': server.name,
    })
