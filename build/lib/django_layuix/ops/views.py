# -*- coding: utf-8 -*-
"""运维 API 视图兼容层。

历史上本模块承载全部运维视图；现已按职责拆分到 server_views / command_views /
audit_views / credential_views / scheduled_views / monitor_views，通用 helper 位于
common_views，命令安全检查沿用 security。本文件仅做 import / re-export，
保持 urls.py、ARQ worker 与既有测试从 ``ops.views`` 导入的名称与补丁点不变。
"""
import hashlib
import json
import posixpath
import re
import shlex
import time  # noqa: F401 —— 兼容既有 mock.patch('django_layuix.ops.views.time')

from django.conf import settings  # noqa: F401
from django.core.cache import cache  # noqa: F401
from django.db import transaction  # noqa: F401
from django.db.models import Q  # noqa: F401
from django.http import JsonResponse  # noqa: F401
from django.utils.timezone import localtime  # noqa: F401
from django.utils.translation import gettext_lazy as _  # noqa: F401
from django.views.decorators.csrf import csrf_exempt  # noqa: F401
from django.views.decorators.http import require_http_methods  # noqa: F401

from django_layuix.rbac.pagination import (  # noqa: F401
    get_int_setting, paginate_list, paginate_queryset,
)
from django_layuix.rbac.permissions import (  # noqa: F401
    api_login_required, api_permission_required, has_permission, resolve_api_user,
)
from django_layuix.rbac.scopes import (  # noqa: F401
    apply_scope_filter, get_user_scope_nodes,
)
from django_layuix.rbac.serializers import field_whitelisted  # noqa: F401
from django_layuix.rbac.views import error_response, success_response  # noqa: F401

from .security import (  # noqa: F401 —— 同名 re-export，不在本模块重复定义
    DANGEROUS_COMMAND_PATTERNS, DENIED_SUBCOMMANDS, READ_ONLY_SUBCOMMANDS,
    _SUBCOMMAND_GROUPS, _SUBCOMMAND_VALUE_OPTIONS, _allowed_commands,
    _check_subcommand_safety, _redact_secrets, check_command_safety,
)

from .common_views import (
    _batch_idempotency_key, _code_exists, _ensure_server_scope_allowed,
    _parse_active_credential, _parse_bool, _parse_choice, _parse_int, _parse_pk,
    _parse_port, _parse_version, _visible_scheduled_commands,
    _visible_ssh_operation_logs, fmt_time, get_request_body,
)
from .server_views import (
    DEFAULT_LOG_ALLOWED_DIRS, _allowed_log_dirs, _validate_log_path,
    server_create, server_delete, server_detail, server_list, server_log,
    server_terminal_ticket, server_test, server_update,
)
from .command_views import batch_exec, execute_on_server, server_exec
from .audit_views import ssh_operation_log_detail, ssh_operation_log_list
from .credential_views import credential_delete, credential_list, credential_save
from .scheduled_views import (
    scheduled_command_delete, scheduled_command_list, scheduled_command_save,
)
from .monitor_views import (
    monitor_platform_check, monitor_platform_delete, monitor_platform_list,
    monitor_platform_save,
)
from .models import Credential, MonitorPlatform  # noqa: F401
from .terminal_tickets import get_ticket_ttl_seconds, issue_terminal_ticket  # noqa: F401

__all__ = [
    # 安全校验（re-export 自 ops.security）
    'DANGEROUS_COMMAND_PATTERNS', 'DENIED_SUBCOMMANDS', 'READ_ONLY_SUBCOMMANDS',
    '_SUBCOMMAND_GROUPS', '_SUBCOMMAND_VALUE_OPTIONS', '_allowed_commands',
    '_check_subcommand_safety', '_redact_secrets', 'check_command_safety',
    # 通用 helper（re-export 自 ops.common_views）
    'fmt_time', 'get_request_body', '_ensure_server_scope_allowed',
    '_visible_ssh_operation_logs', '_visible_scheduled_commands',
    '_parse_active_credential', '_parse_int', '_parse_port', '_parse_pk',
    '_parse_bool', '_parse_choice', '_code_exists', '_parse_version',
    '_batch_idempotency_key',
    # 服务器 CRUD / 测试 / 日志（re-export 自 ops.server_views）
    'server_list', 'server_create', 'server_update', 'server_detail',
    'server_delete', 'server_test', 'DEFAULT_LOG_ALLOWED_DIRS',
    '_allowed_log_dirs', '_validate_log_path', 'server_log',
    'server_terminal_ticket',
    # 命令执行与批量执行（re-export 自 ops.command_views）
    'execute_on_server', 'server_exec', 'batch_exec',
    # SSH 审计（re-export 自 ops.audit_views）
    'ssh_operation_log_list', 'ssh_operation_log_detail',
    # 凭据管理（re-export 自 ops.credential_views）
    'credential_list', 'credential_save', 'credential_delete',
    # 定时任务（re-export 自 ops.scheduled_views）
    'scheduled_command_list', 'scheduled_command_save', 'scheduled_command_delete',
    # 监控平台（re-export 自 ops.monitor_views）
    'monitor_platform_list', 'monitor_platform_save', 'monitor_platform_delete',
    'monitor_platform_check',
]
