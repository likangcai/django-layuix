# -*- coding: utf-8 -*-
"""Django Channels WebSocket consumer：交互式 SSH 终端。

浏览器凭短期票据连接 ``ws/ops/ssh/<server_id>/``，consumer 校验票据、用户权限
和数据范围后通过 Paramiko 打开交互式 shell。凭据只在服务端解析。
"""
import asyncio
import base64
import binascii
import codecs
import json
import logging
import time
from urllib.parse import parse_qs

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from .security import (
    _redact_secrets, check_command_safety, ends_with_secret_prompt,
    redact_terminal_transcript, sanitize_terminal_text,
)
from .terminal_tickets import is_terminal_origin_allowed, verify_terminal_ticket

logger = logging.getLogger(__name__)

WS_PATH = '/ws/ops/ssh/<server_id>/'
SHELL_TERM = 'xterm-256color'
DEFAULT_COLS = 80
DEFAULT_ROWS = 24
MAX_TERMINAL_DIMENSION = 1000

CHANNEL_READ_SIZE = 4096
AUDIT_BUFFER_BYTES = 8192
AUDIT_OUTPUT_CHARS = 2000
AUDIT_INPUT_CHARS = 4000
AUDIT_COMMAND = '<interactive shell>'

MAX_SECONDS_SETTING = 'LAYUIX_OPS_TERMINAL_MAX_SECONDS'
DEFAULT_MAX_SECONDS = 3600
MIN_MAX_SECONDS = 60
MAX_CONNECTION_SECONDS = 86400

# WebSocket 关闭码只允许 1000 或 3000-4999，1011 会导致 Daphne 抛异常。
WS_CLOSE_SSH_FAILED = 4001
WS_CLOSE_SHELL_FAILED = 4002
WS_CLOSE_TIMEOUT = 4003


def describe_ssh_error(exc):
    """把 Paramiko/网络异常转换为可诊断但不泄露凭据的中文提示。"""
    name = type(exc).__name__ if exc else ''
    text = str(exc or '')
    lower = text.lower()
    if name == 'AuthenticationException' or 'authentication' in lower:
        return 'SSH 认证失败，请检查用户名与凭据配置'
    if 'banner' in lower or 'connectionreset' in lower or '10054' in lower:
        return 'SSH 服务未响应或主动断开连接，请检查主机端口与网络策略'
    if 'timeout' in lower or 'timed out' in lower or name in ('TimeoutError', 'socket.timeout'):
        return 'SSH 连接超时，请稍后重试或检查网络'
    if name == 'NoValidConnectionsError' or 'no valid connections' in lower:
        return '无法连接到服务器，请检查主机地址与端口'
    return 'SSH 连接失败：%s' % ((text or name)[:180])


def has_permission(user, permission_code, request=None):
    """调用时才导入实现，便于按部署版本替换权限实现。"""
    from django_layuix.rbac.permissions import has_permission as impl
    return impl(user, permission_code, request)


def apply_scope_filter(queryset, user, resource=None):
    from django_layuix.rbac.scopes import apply_scope_filter as impl
    return impl(queryset, user, resource)


def get_max_seconds():
    """终端连接最长存活秒数，钳制在 60-86400 之间。"""
    raw = getattr(settings, MAX_SECONDS_SETTING, DEFAULT_MAX_SECONDS)
    try:
        seconds = int(raw)
    except (TypeError, ValueError):
        seconds = DEFAULT_MAX_SECONDS
    return max(MIN_MAX_SECONDS, min(MAX_CONNECTION_SECONDS, seconds))


def _get_active_user(user_id):
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(pk=user_id, is_active=True).first()


def _get_server(server_id, user):
    from .models import Server
    return apply_scope_filter(
        Server.objects.select_related('credential').filter(
            pk=server_id, is_active=True
        ),
        user,
    ).first()


def _close_resources(client, channel):
    if channel is not None:
        try:
            channel.close()
        except Exception:
            pass
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def _positive_int(value, default=0):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(MAX_TERMINAL_DIMENSION, number))


class SshTerminalConsumer(AsyncWebsocketConsumer):
    """单个 SSH 交互式终端的 WebSocket 端点。"""

    def _ensure_state(self):
        defaults = {
            '_terminal_state_ready': True,
            '_started': time.monotonic(),
            '_ticket': '',
            '_user': None,
            '_server': None,
            '_client': None,
            '_channel': None,
            '_reader_task': None,
            '_timeout_task': None,
            '_audit_output': bytearray(),
            '_audit_output_text': '',
            '_audit_output_decoder': codecs.getincrementaldecoder('utf-8')('replace'),
            '_audit_input_decoder': codecs.getincrementaldecoder('utf-8')('replace'),
            '_audit_input': '',
            '_input_buffer': '',
            '_awaiting_secret': False,
            '_closed': False,
            '_cleanup_done': False,
            '_audit_written': False,
            '_success': True,
            '_status_message': '',
            '_cols': DEFAULT_COLS,
            '_rows': DEFAULT_ROWS,
        }
        for name, value in defaults.items():
            if not hasattr(self, name):
                setattr(self, name, value)

    @staticmethod
    def _origin_from_scope(scope):
        for key, value in (scope.get('headers') or ()):
            if isinstance(key, bytes) and key.lower() == b'origin':
                if isinstance(value, bytes):
                    return value.decode('latin-1')
                return str(value)
            if str(key).lower() == 'origin':
                if isinstance(value, bytes):
                    return value.decode('latin-1')
                return str(value)
        return str(scope.get('origin') or '')

    @staticmethod
    def _ticket_from_scope(scope):
        query_string = scope.get('query_string') or b''
        if isinstance(query_string, bytes):
            query_string = query_string.decode('utf-8', 'replace')
        values = parse_qs(query_string).get('ticket') or ()
        if values:
            return values[0]
        params = scope.get('query_params') or {}
        value = params.get('ticket', '')
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ''
        return str(value or '')

    # -------------------- 握手与鉴权 --------------------
    async def connect(self):
        self._ensure_state()
        scope = getattr(self, 'scope', None) or {}
        if not is_terminal_origin_allowed(self._origin_from_scope(scope), scope):
            await self.close(code=1008)
            return False

        self._ticket = self._ticket_from_scope(scope)
        data = await sync_to_async(verify_terminal_ticket)(self._ticket)
        if not isinstance(data, dict):
            await self.close(code=1008)
            return False

        route_kwargs = (scope.get('url_route') or {}).get('kwargs') or {}
        server_id = route_kwargs.get('server_id', scope.get('server_id'))
        try:
            expected_id = int(server_id)
            ticket_server_id = int(data.get('server_id'))
            user_id = int(data.get('user_id'))
        except (TypeError, ValueError):
            await self.close(code=1008)
            return False
        if ticket_server_id != expected_id:
            await self.close(code=1008)
            return False

        user = await sync_to_async(_get_active_user)(user_id)
        if user is None:
            await self.close(code=1008)
            return False
        # 恢复签发票据时的角色快照，避免 DSD explicit 模式在连接时重新判定漂移。
        if 'active_role_ids' in data:
            snapshot = data.get('active_role_ids')
            if not isinstance(snapshot, (list, tuple)):
                await self.close(code=1008)
                return False
            role_ids = []
            for value in snapshot:
                try:
                    role_id = int(value)
                except (TypeError, ValueError):
                    continue
                if role_id not in role_ids:
                    role_ids.append(role_id)
            user._layui_active_role_ids = role_ids
        self._user = user
        allowed = await sync_to_async(has_permission)(user, 'server:terminal_shell')
        if not allowed:
            await self.close(code=1008)
            return False

        server = await sync_to_async(_get_server)(expected_id, user)
        if server is None:
            await self.close(code=1008)
            return False
        self._server = server
        self._cols = _positive_int(data.get('cols'), DEFAULT_COLS)
        self._rows = _positive_int(data.get('rows'), DEFAULT_ROWS)

        await self.accept()

        client = None
        try:
            client = await sync_to_async(
                server.get_ssh_client, thread_sensitive=False
            )()
            if client is None:
                raise RuntimeError('ssh client unavailable')
            channel = await sync_to_async(
                self._open_shell, thread_sensitive=False
            )(client, self._cols, self._rows)
        except Exception as exc:
            logger.warning('SSH terminal connect failed: %s', exc, exc_info=True)
            if client is not None:
                await sync_to_async(_close_resources, thread_sensitive=False)(client, None)
            message = describe_ssh_error(exc)
            self._success = False
            self._status_message = message
            await self._send_status('error', message)
            await self.close(code=WS_CLOSE_SSH_FAILED)
            return False

        self._client = client
        self._channel = channel
        self._started = time.monotonic()
        await self._send_status('connected')
        self._reader_task = asyncio.create_task(self._read_shell(channel))
        self._timeout_task = asyncio.create_task(
            self._enforce_timeout(get_max_seconds())
        )
        return True

    @staticmethod
    def _open_shell(client, cols, rows):
        """打开交互式 shell；凭据由 Server 自身解析。"""
        try:
            return client.invoke_shell(term=SHELL_TERM, width=cols, height=rows)
        except Exception:
            try:
                client.close()
            except Exception:
                pass
            raise

    # -------------------- 双向数据通道 --------------------
    async def _read_shell(self, channel):
        loop = asyncio.get_running_loop()
        try:
            while not self._closed:
                try:
                    data = await loop.run_in_executor(
                        None, channel.recv, CHANNEL_READ_SIZE
                    )
                except Exception:
                    break
                if not data:
                    break
                decoded = self._append_audit_output(data)
                # 远端输出以密码/口令提示结尾时，下一段输入整体视为敏感信息。
                if ends_with_secret_prompt(decoded):
                    self._awaiting_secret = True
                await self.send(text_data=json.dumps({
                    'type': 'output',
                    'data': base64.b64encode(data).decode('ascii'),
                }))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug('Failed to send terminal output', exc_info=True)
        if not self._closed:
            await self._finish('closed', 'remote closed', success=True, code=1000)

    async def receive(self, text_data=None, bytes_data=None):
        self._ensure_state()
        if self._closed:
            return
        try:
            payload = json.loads(text_data)
        except (TypeError, ValueError):
            await self._send_status('error', 'invalid message')
            return
        if not isinstance(payload, dict):
            await self._send_status('error', 'invalid message')
            return

        message_type = payload.get('type')
        if message_type == 'input':
            encoded = payload.get('data')
            if not isinstance(encoded, str):
                await self._send_status('error', 'invalid input')
                return
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError):
                await self._send_status('error', 'invalid input')
                return
            text = self._audit_input_decoder.decode(raw, final=False)
            text = sanitize_terminal_text(text)
            # 交互式终端按行校验：收到回车/换行时检查完整命令，命中黑名单则拒绝下发。
            self._input_buffer += text
            if '\r' in text or '\n' in text:
                lines, current = [], ''
                for char in self._input_buffer:
                    if char in '\r\n':
                        lines.append(current)
                        current = ''
                    else:
                        current += char
                self._input_buffer = current
                for line in lines:
                    if not line.strip():
                        continue
                    try:
                        reason = await sync_to_async(check_command_safety)(line)
                    except Exception:
                        logger.exception('Terminal command policy check failed')
                        await self._send_status('policy_error', '命令策略检查失败，请稍后重试')
                        return
                    if reason:
                        # 字符已逐帧发给远端 shell；拦截时必须先清掉半行输入，
                        # 否则下一次回车会让 shell 执行残留命令，形成绕过。
                        try:
                            await sync_to_async(
                                self._channel.send, thread_sensitive=False
                            )(b'\x15')
                        except Exception:
                            logger.debug('Failed to clear blocked terminal line', exc_info=True)
                        await self._send_status('blocked', reason)
                        return
            # 审计只记录脱敏后的输入；提示后输入整段替换，避免明文口令落库。
            if self._awaiting_secret:
                text = ''.join(char if char in '\r\n' else '*' for char in text)
                self._awaiting_secret = False
            masked = redact_terminal_transcript(text)
            self._audit_input = (self._audit_input + masked)[-AUDIT_INPUT_CHARS:]
            if not raw or self._channel is None:
                return
            try:
                await sync_to_async(
                    self._channel.send, thread_sensitive=False
                )(raw)
            except Exception:
                self._success = False
                await self._finish('error', 'shell write failed', success=False, code=WS_CLOSE_SHELL_FAILED)
            return

        if message_type == 'resize':
            raw_cols = payload.get('cols')
            raw_rows = payload.get('rows')
            if isinstance(raw_cols, bool) or isinstance(raw_rows, bool):
                await self._send_status('error', 'invalid resize')
                return
            try:
                cols = int(raw_cols)
                rows = int(raw_rows)
            except (TypeError, ValueError):
                await self._send_status('error', 'invalid resize')
                return
            if cols < 1 or rows < 1 or self._channel is None:
                await self._send_status('error', 'invalid resize')
                return
            try:
                await sync_to_async(
                    self._channel.resize_pty, thread_sensitive=False
                )(width=cols, height=rows)
            except Exception:
                # resize 失败不应终止会话，仅放弃本次调整。
                logger.debug('Failed to resize terminal PTY', exc_info=True)
            return

        await self._send_status('error', 'unknown message type')

    # -------------------- 关闭、超时与审计 --------------------
    async def _enforce_timeout(self, seconds):
        try:
            await asyncio.sleep(seconds)
        except asyncio.CancelledError:
            return
        if not self._closed:
            self._success = False
            await self._finish('error', 'session timeout', success=False, code=WS_CLOSE_TIMEOUT)

    async def _send_status(self, status, message=''):
        if self._closed:
            return
        try:
            await self.send(text_data=json.dumps({
                'type': 'status',
                'status': status,
                'message': message or '',
            }))
        except Exception:
            logger.debug('Failed to send terminal status frame', exc_info=True)

    async def _finish(self, status, message='', success=True, code=1000):
        if self._closed:
            return
        self._success = bool(success)
        self._status_message = message or ''
        await self._send_status(status, message)
        self._closed = True
        try:
            await self.close(code=code, reason=(message or status)[:100])
        except Exception:
            logger.debug('Failed to close terminal WebSocket', exc_info=True)

    @staticmethod
    async def _cancel_task(task):
        if task is None:
            return
        if not task.done():
            task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    async def disconnect(self, code=None):
        self._ensure_state()
        if self._cleanup_done:
            return
        self._cleanup_done = True
        self._closed = True

        await self._cancel_task(getattr(self, '_timeout_task', None))
        await self._cancel_task(getattr(self, '_reader_task', None))

        client, channel = self._client, self._channel
        self._client = None
        self._channel = None
        if client is not None or channel is not None:
            try:
                await sync_to_async(
                    _close_resources, thread_sensitive=False
                )(client, channel)
            except Exception:
                logger.debug('Failed to close SSH terminal resources', exc_info=True)
        await self._write_audit_log()

    def _append_audit_output(self, data):
        buffer = self._audit_output
        buffer.extend(data)
        if len(buffer) > AUDIT_BUFFER_BYTES:
            del buffer[:-AUDIT_BUFFER_BYTES]
        # 增量解码，避免 UTF-8 多字节字符被 WebSocket/SSH 分片截断后变成乱码。
        decoded = self._audit_output_decoder.decode(data, final=False)
        self._audit_output_text = (
            self._audit_output_text + sanitize_terminal_text(decoded)
        )[-AUDIT_OUTPUT_CHARS:]
        return decoded

    async def _write_audit_log(self):
        if self._audit_written:
            return
        self._audit_written = True
        user, server = self._user, self._server
        if user is None or server is None:
            return
        try:
            output_tail = sanitize_terminal_text(
                self._audit_output_decoder.decode(b'', final=True)
            )
            text = (self._audit_output_text + output_tail)[-AUDIT_OUTPUT_CHARS:]
            excerpt = _redact_secrets(text)[-AUDIT_OUTPUT_CHARS:]
            input_tail = sanitize_terminal_text(
                self._audit_input_decoder.decode(b'', final=True)
            )
            transcript = redact_terminal_transcript(
                self._audit_input + input_tail
            )[-AUDIT_INPUT_CHARS:]
            command = '%s | input: %s' % (AUDIT_COMMAND, transcript)
            duration_ms = max(0, int((time.monotonic() - self._started) * 1000))
            from .models import SshOperationLog

            await sync_to_async(SshOperationLog.objects.create)(
                source='terminal',
                user=user,
                server=server,
                server_snapshot='%s:%s' % (server.host, server.port),
                scope_node=server.scope_node or '',
                command=command,
                exit_code=0 if self._success else 1,
                output_excerpt=excerpt,
                duration_ms=duration_ms,
                success=bool(self._success),
                # 只保留票据前缀用于聚合；完整 ticket 不进入任何日志。
                batch_id='terminal-' + str(self._ticket or '')[:8],
            )
        except Exception:
            logger.warning('Failed to write SSH terminal audit log', exc_info=True)
