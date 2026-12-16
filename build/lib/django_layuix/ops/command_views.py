# -*- coding: utf-8 -*-
"""命令视图：单台执行、批量执行与审计写入。

命令安全检查函数沿用 ops.security，不在本模块重复定义。
"""
import hashlib
import sys
import time

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from django.views.decorators.csrf import csrf_exempt

from django_layuix.rbac.pagination import paginate_queryset, get_int_setting
from django_layuix.rbac.permissions import (
    api_login_required, api_permission_required,
)
from django_layuix.rbac.scopes import apply_scope_filter, get_user_scope_nodes
from django_layuix.rbac.views import error_response, success_response

from .common_views import _batch_idempotency_key, fmt_time, get_request_body
from .security import _redact_secrets, check_command_safety


def _views_attr(name, default):
    """读取 ops.views 兼容层的同名属性，保留既有的补丁点。

    历史上 execute_on_server/time 定义在 ops.views，批量执行的调用方与测试
    通过 ``mock.patch('django_layuix.ops.views.<name>')`` 替换它们。拆分后仍从
    兼容层按名解析；未加载 views 或属性不存在时回落到本模块实现。
    """
    module = sys.modules.get('django_layuix.ops.views')
    return getattr(module, name, default) if module is not None else default


# ==================== 命令执行与审计 ====================
def execute_on_server(server, command, user=None, batch_id='', timeout=None, batch_created_at=None, source='single'):
    """在单台服务器执行命令并写审计日志。返回 (result_dict, error_response_or_None)。"""
    # 所有调用点（HTTP、批量、定时任务/worker）统一在这里做安全校验，
    # 防止历史危险命令绕过视图层检查被重新执行。
    reason = check_command_safety(command)
    if reason:
        return None, error_response(reason, 403)

    import time
    from .models import SshOperationLog

    timeout = timeout or get_int_setting('LAYUIX_OPS_SSH_TIMEOUT_SECONDS', 30)
    output_limit = get_int_setting(
        'LAYUIX_OPS_SSH_OUTPUT_LIMIT', 1048576, minimum=1024, maximum=10485760
    )

    started = time.monotonic()
    execute_at = now()
    exit_code, output, error, failure = -1, '', '', None
    truncated = {'out': False, 'err': False}
    client = None
    try:
        client = server.get_ssh_client()
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        channel = stdout.channel
        # stdout/stderr 必须并发 drain：若先读尽 stdout 而远端正在写大量 stderr，
        # 通道窗口填满后远端阻塞，客户端又等 recv_exit_status → 死锁。
        import threading

        chunks = {'out': bytearray(), 'err': bytearray()}

        def _drain(stream, key):
            """分块读取，超限后继续排空通道但丢弃数据，避免远端阻塞。"""
            try:
                while True:
                    try:
                        chunk = stream.read(65536)
                    except TypeError:
                        # 兼容只支持无参 read() 的测试替身
                        chunk = stream.read()
                    if not chunk:
                        break
                    if isinstance(chunk, str):
                        chunk = chunk.encode('utf-8', errors='replace')
                    remaining = output_limit - len(chunks[key])
                    if remaining > 0:
                        chunks[key].extend(chunk[:remaining])
                    if len(chunk) > max(remaining, 0):
                        truncated[key] = True
            except Exception:
                pass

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
        output = bytes(chunks['out']).decode('utf-8', errors='replace')
        error = bytes(chunks['err']).decode('utf-8', errors='replace')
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

    duration_ms = int((time.monotonic() - started) * 1000)
    success = failure is None and exit_code == 0
    # 审计日志只保留摘要：SSH 输出可能极大（cat 大文件/日志 tail），全量入库会
    # 撑爆表并拖慢列表；摘要也降低密码/令牌回显的泄露面。
    # 0 表示不截断，由管理员按存储与合规要求自行决定。
    audit_limit = getattr(settings, 'LAYUIX_OPS_AUDIT_OUTPUT_LIMIT', 2000)
    try:
        audit_limit = int(audit_limit)
    except (TypeError, ValueError):
        audit_limit = 2000
    def _trim(value):
        return value if audit_limit <= 0 else value[:audit_limit]

    SshOperationLog.objects.create(
        source=source,
        user=user if getattr(user, 'is_authenticated', False) else None,
        server=server,
        server_snapshot='%s:%s' % (server.host, server.port),
        scope_node=server.scope_node or '',
        command=_trim(_redact_secrets(command)),
        exit_code=exit_code,
        output_excerpt=_trim(_redact_secrets(output or error)),
        duration_ms=duration_ms,
        success=success,
        batch_id=batch_id,
    )
    if failure is not None:
        return None, error_response(_('命令执行失败: %s') % failure, 500)
    was_truncated = truncated['out'] or truncated['err']
    return {
        'server_id': server.pk, 'server_name': server.name,
        'output': output, 'error': error, 'exit_code': exit_code,
        'success': success, 'duration_ms': duration_ms,
        'create_time': fmt_time(batch_created_at or execute_at),
        'execute_time': fmt_time(execute_at),
        'truncated': was_truncated,
        'output_truncated': truncated['out'],
        'error_truncated': truncated['err'],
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
        server = apply_scope_filter(
            Server.objects.filter(is_active=True), request.user
        ).filter(pk=pk).first()
    except (ValueError, TypeError):
        server = None
    if not server:
        return error_response(_('服务器不存在'), 404)

    command = str(get_request_body(request).get('command') or '').strip()
    if not command:
        return error_response(_('命令不能为空'), 400)
    reason = check_command_safety(command)
    if reason:
        return error_response(reason, 403)

    result, err = execute_on_server(server, command, user=getattr(request, 'user', None))
    if err:
        return err
    return success_response(result)


# ==================== 批量执行 ====================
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

    servers = list(apply_scope_filter(
        Server.objects.filter(pk__in=server_ids, is_active=True), request.user
    ))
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
    # 锁必须比最长任务更晚过期，否则长任务期间重复请求会二次执行。
    lock_ttl = ttl + max_timeout + 60
    if not cache.add(lock_key, '1', timeout=lock_ttl):
        for attempt in range(20):
            _views_attr('time', time).sleep(0.1)
            cached = cache.get(result_key)
            if cached:
                return success_response({**cached, 'idempotent_replay': True})
        return error_response(_('相同请求正在处理中，请稍后刷新结果'), 409)

    # 锁获取之后的所有路径（含异常）都必须释放，否则幂等请求会永久 409。
    try:
        batch_id = 'batch-' + uuid.uuid4().hex[:16]
        batch_created_at = now()
        results = []
        max_workers = get_int_setting('LAYUIX_OPS_BATCH_MAX_WORKERS', 10, maximum=50)
        with ThreadPoolExecutor(max_workers=min(max_workers, len(servers))) as pool:
            runner = _views_attr('execute_on_server', execute_on_server)
            futures = {
                pool.submit(runner, srv, command,
                            getattr(request, 'user', None), batch_id, timeout,
                            batch_created_at, 'batch'): srv
                for srv in servers
            }
            for future in as_completed(futures):
                srv = futures[future]
                try:
                    result, err = future.result()
                    results.append(result or {
                        'server_id': srv.pk, 'server_name': srv.name,
                        'success': False, 'exit_code': -1,
                        'create_time': fmt_time(batch_created_at),
                        'execute_time': fmt_time(now()),
                        'output': '', 'error': (err.content.decode() if err else '执行失败'),
                    })
                except Exception as exc:
                    results.append({
                        'server_id': srv.pk, 'server_name': srv.name,
                        'success': False, 'exit_code': -1,
                        'create_time': fmt_time(batch_created_at),
                        'execute_time': fmt_time(now()),
                        'output': '', 'error': str(exc)[:200],
                    })

        results.sort(key=lambda item: item.get('server_id', 0))
        from .models import BatchExecutionResult

        actor = getattr(request, 'user', None)
        if actor is not None and not getattr(actor, 'is_authenticated', False):
            actor = None
        BatchExecutionResult.objects.bulk_create([
            BatchExecutionResult(
                batch_id=batch_id,
                server_id=item.get('server_id'),
                server_snapshot=item.get('server_name', ''),
                scope_node=next(
                    (s.scope_node for s in servers if s.pk == item.get('server_id')), ''
                ),
                user=actor,
                command=command,
                success=bool(item.get('success')),
                exit_code=item.get('exit_code', -1),
                output=_redact_secrets(item.get('output', ''))[:2000],
                error=_redact_secrets(item.get('error', ''))[:2000],
                duration_ms=item.get('duration_ms', 0),
                execute_time=now(),
            )
            for item in results
        ])
        success_count = sum(1 for item in results if item.get('success'))
        payload = {
            'batch_id': batch_id, 'total': len(results), 'success': success_count,
            'results': results, 'idempotency_key': idempotency_key,
        }
        cache.set(result_key, payload, timeout=ttl)
        return success_response({**payload, 'idempotent_replay': False})
    finally:
        cache.delete(lock_key)


@csrf_exempt
@api_login_required
@api_permission_required('server:terminal')
def batch_execution_results(request):
    """GET /api/ops/batch-exec/results/ - 从数据库读取批量执行历史。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from .models import BatchExecutionResult

    queryset = BatchExecutionResult.objects.select_related('server', 'user').all()
    nodes = get_user_scope_nodes(request.user)
    if nodes is None:
        pass
    elif not nodes:
        queryset = queryset.none()
    else:
        queryset = queryset.filter(
            Q(scope_node__in=list(nodes))
            | (Q(scope_node='') & Q(server__scope_node__in=list(nodes)))
        )
    batch_id = str(request.GET.get('batch_id') or '').strip()
    if batch_id:
        queryset = queryset.filter(batch_id=batch_id)
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(batch_id__icontains=keyword) | Q(server_snapshot__icontains=keyword)
            | Q(command__icontains=keyword)
        )

    def serialize(row):
        return {
            'id': row.pk,
            'batch_id': row.batch_id,
            'server_name': row.server.name if row.server else row.server_snapshot,
            'command': row.command,
            'success': row.success,
            'exit_code': row.exit_code,
            'duration_ms': row.duration_ms,
            'output': row.output,
            'error': row.error,
            'create_time': fmt_time(row.create_time),
            'execute_time': fmt_time(row.execute_time),
        }

    return success_response(paginate_queryset(queryset, request, serialize))
