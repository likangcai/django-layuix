# -*- coding: utf-8 -*-
"""运维模块安全工具：命令白名单校验、审计日志脱敏与终端输入掩码。

这些函数原先定义在 ``ops.views``，由视图、WebSocket consumer 和 ARQ worker
共用；集中到本模块避免循环导入与实现漂移。``ops.views`` 保留同名 re-export
以兼容既有调用方与测试。
"""
import os
import re
import shlex

from django.conf import settings
from django.utils.translation import gettext_lazy as _


DANGEROUS_COMMAND_PATTERNS = [
    r'rm\s+(?:-[rRfF]+\s+)+/', r'rm\s+-(?:rR|fF|rf|fr)\s+/',
    r'dd\s+if=', r'mkfs\.', r'shutdown', r'reboot', r'find\s+/\s+[^\n|;]*-delete',
    r'chmod\s+(?:-R\s+)?777\s+/', r'>\s*/etc/',
    r'(?:curl|wget)[^\n|]*\|\s*(?:bash|sh|zsh)',
    r'base64[^\n|]*\|\s*(?:bash|sh|zsh)',
    r'(?::\s*\(\s*\)\s*\{|:(){0,1}\s*\{)\s*:\s*\|\s*:',
    r'nc\s+-[el]', r'ncat\s+-[el]',
]

# 只读子命令白名单：即使 LAYUIX_OPS_ALLOWED_COMMANDS 追加了命令名，
# 这些命令的写操作子命令也一律拒绝。
READ_ONLY_SUBCOMMANDS = {
    'systemctl': {
        'status', 'list-units', 'list-unit-files', 'is-active', 'is-enabled',
        'is-failed', 'show', 'cat', 'list-sockets', 'list-timers', 'version',
    },
    'docker': {'ps', 'images', 'logs', 'inspect', 'stats', 'info', 'version'},
    'kubectl': {
        'get', 'describe', 'logs', 'top', 'explain', 'api-resources',
        'api-versions', 'cluster-info', 'version',
    },
}

DENIED_SUBCOMMANDS = {
    'systemctl': {
        'start', 'stop', 'restart', 'reload', 'enable', 'disable', 'mask',
        'unmask', 'daemon-reload', 'daemon-reexec', 'set-default', 'isolate',
        'edit', 'link', 'unlink', 'preset', 'reenable', 'kill', 'reset-failed',
    },
    'docker': {
        'run', 'exec', 'start', 'stop', 'restart', 'kill', 'rm', 'rmi',
        'build', 'commit', 'cp', 'create', 'deploy', 'prune', 'pull', 'push',
        'rename', 'save', 'load', 'service', 'stack', 'swarm', 'update',
    },
    'kubectl': {
        'exec', 'apply', 'delete', 'create', 'edit', 'patch', 'replace',
        'scale', 'rollout', 'set', 'run', 'expose', 'autoscale', 'drain',
        'cordon', 'uncordon', 'taint', 'label', 'annotate', 'wait', 'cp',
        'port-forward', 'proxy', 'auth', 'config',
    },
}

# 部分选项需要吞掉下一个参数，否则参数值会被误识别成子命令。
_SUBCOMMAND_VALUE_OPTIONS = {
    'systemctl': {'-H', '--host', '-L', '--root', '--pager'},
    'docker': {
        '-H', '--host', '--config', '--context', '--log-level', '-l',
        '--tls-ca', '--tls-cert', '--tls-key', '--tail', '-n', '--since',
        '--until', '--format', '--filter', '--max-count',
    },
    'kubectl': {
        '-n', '--namespace', '--context', '--cluster', '--user',
        '--kubeconfig', '--server', '-s', '--token', '--as', '--as-group',
        '--as-uid', '-o', '--output', '--tail', '--since', '--sort-by',
    },
}

# docker 的子命令分组写法（docker container exec 等）也要识别真实子命令。
_SUBCOMMAND_GROUPS = {'container': 'ps', 'image': 'images'}


def _subcommand_operands(parts, base):
    """跳过全局选项后取前几个非选项参数作为子命令。"""
    operands = []
    skip_next = False
    value_options = _SUBCOMMAND_VALUE_OPTIONS.get(base, ())
    for token in parts[1:]:
        if skip_next:
            skip_next = False
            continue
        if token == '--':
            continue
        if token.startswith('-'):
            name = token.split('=', 1)[0]
            if '=' not in token and name in value_options:
                skip_next = True
            continue
        operands.append(token.lower())
        if len(operands) >= 3:
            break
    return operands


def _check_subcommand_safety(base, parts):
    """对运维类命令做子命令/参数级校验；返回错误文案或 None。"""
    if base not in READ_ONLY_SUBCOMMANDS and base not in DENIED_SUBCOMMANDS:
        return None
    operands = _subcommand_operands(parts, base)
    if not operands:
        return _('命令缺少子命令：%(command)s') % {'command': base}
    denied = DENIED_SUBCOMMANDS.get(base, set())
    for operand in operands:
        if operand in denied:
            return _('禁止执行危险子命令：%(command)s %(subcommand)s') % {
                'command': base, 'subcommand': operand,
            }
    allowed = READ_ONLY_SUBCOMMANDS.get(base)
    if not allowed:
        return None
    subcommand = operands[0]
    if subcommand in _SUBCOMMAND_GROUPS and len(operands) > 1:
        subcommand = _SUBCOMMAND_GROUPS[subcommand]
    if subcommand not in allowed:
        return _('子命令不在允许列表中：%(command)s %(subcommand)s') % {
            'command': base, 'subcommand': operands[0],
        }
    if base == 'docker' and subcommand == 'stats' and '--no-stream' not in parts:
        return _('docker stats 必须使用 --no-stream')
    return None


def check_command_safety(command):
    """按动态黑名单校验命令；未命中即允许执行。"""
    from .command_policy import match_blacklist, normalize_command_for_policy

    text = normalize_command_for_policy(command)
    if not text.strip():
        return _('命令不能为空')
    try:
        shlex.split(text)
    except ValueError:
        return _('命令格式无效')
    return match_blacklist(text)


def _redact_secrets(value):
    """脱敏审计日志中的常见密码/令牌，避免明文落库。"""
    text = str(value or '')
    text = re.sub(
        r'(--password(?:=|\s+)|-p)([^\s\x27\x22]+)',
        r'\1***', text, flags=re.IGNORECASE,
    )
    # redis-cli 支持 -a / --auth 两种写法，历史脱敏规则会漏掉它们。
    text = re.sub(
        r'((?<![\w-])-a(?:=|\s+))([^\s\x27\x22]+)',
        r'\1***', text, flags=re.IGNORECASE,
    )
    text = re.sub(
        r'(--auth(?:=|\s+))([^\s\x27\x22]+)',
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


def _allowed_commands():
    configured = getattr(settings, 'LAYUIX_OPS_ALLOWED_COMMANDS', ())
    if isinstance(configured, str):
        configured = [item.strip() for item in configured.split(',') if item.strip()]
    # curl/wget/mysql/psql/redis-cli 等默认移出白名单；管理员可通过
    # LAYUIX_OPS_ALLOWED_COMMANDS 追加命令名，但不能绕过子命令级规则。
    default_commands = (
        'echo', 'uptime', 'df', 'free', 'ls', 'pwd', 'whoami', 'id',
        'hostname', 'date', 'uname', 'ps', 'tail', 'head', 'cat', 'grep',
        'systemctl', 'journalctl', 'docker', 'kubectl',
    )
    commands = set(default_commands)
    commands.update(str(item).strip().lower() for item in configured if str(item).strip())
    return commands


# ---- 交互式终端显示文本清洗 ----
_TERMINAL_ANSI_RE = re.compile(
    r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[()][A-Z0-9]|[=>])'
)
_TERMINAL_CONTROL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def sanitize_terminal_text(value):
    """移除终端转义序列与不可打印控制字符，避免审计记录出现乱码/方块。"""
    text = _TERMINAL_ANSI_RE.sub('', str(value or ''))
    text = _TERMINAL_CONTROL_RE.sub('', text)
    return text.replace('\r\n', '\n').replace('\r', '\n')


# ---- 交互式终端 transcript 掩码 ----
_SECRET_NAME = r'(?:password|passwd|passphrase|口令|密码|secret|token)'
_TERMINAL_SECRET_PROMPT_RE = re.compile(
    r'(?:' + _SECRET_NAME + r')(?:\s+for\s+[^:：]+)?\s*[:：]\s*$',
    re.IGNORECASE,
)
_TERMINAL_INLINE_PROMPT_RE = re.compile(
    r'((?:' + _SECRET_NAME + r')(?:\s+for\s+[^:：]+)?\s*[:：]\s*)(\S[^\r\n]*)$',
    re.IGNORECASE,
)
_TERMINAL_SECRET_ASSIGN_RE = re.compile(
    r'(\b(?:export\s+)?(?:password|passwd|passphrase|token|secret|'
    r'api[_-]?key|access[_-]?key|private[_-]?key)\b\s*[:=]\s*)([^\s,;]+)',
    re.IGNORECASE,
)
_TERMINAL_SECRET_PHRASE_RE = re.compile(
    r'((?:password|passwd|密码|口令)\s*(?:is|为|是)\s*)([^\s,;]+)',
    re.IGNORECASE,
)
# mysql -uroot -p 这类命令会在下一段输入读取密码，命令本身没有携带密码值。
_TERMINAL_BARE_PASSWORD_OPTION_RE = re.compile(
    r'(?:^|\s)(?:-p|--password|--passphrase)\s*$',
    re.IGNORECASE,
)
_PRIVATE_KEY_BLOCK_RE = re.compile(
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----',
    re.S,
)


def ends_with_secret_prompt(value):
    """远端输出是否以密码/口令提示结尾（用于判定下一段输入需要整体掩码）。"""
    for line in reversed(str(value or '').splitlines()):
        if line.strip():
            return bool(_TERMINAL_SECRET_PROMPT_RE.search(line.strip()))
    return False


def redact_terminal_transcript(value):
    """掩码终端输入 transcript，再调用现有脱敏规则。

    覆盖：口令提示后的输入行、token/secret/password 赋值、私钥块以及
    “密码是 xxx / password is xxx” 等常见密码行。
    """
    text = _PRIVATE_KEY_BLOCK_RE.sub('***PRIVATE_KEY***', str(value or ''))
    lines = []
    pending_secret = False
    for line in text.splitlines(keepends=True):
        body = line.rstrip('\r\n')
        ending = line[len(body):]
        if pending_secret:
            # 跳过交互式密码输入前的空行，只掩码真正的输入行。
            if not body.strip():
                lines.append(line)
                continue
            lines.append('***' + ending)
            pending_secret = False
            continue
        masked = _TERMINAL_SECRET_ASSIGN_RE.sub(r'\1***', body)
        masked = _TERMINAL_INLINE_PROMPT_RE.sub(r'\1***', masked)
        masked = _TERMINAL_SECRET_PHRASE_RE.sub(r'\1***', masked)
        lines.append(masked + ending)
        if (
            _TERMINAL_SECRET_PROMPT_RE.search(masked)
            or _TERMINAL_BARE_PASSWORD_OPTION_RE.search(masked)
        ):
            pending_secret = True
    return _redact_secrets(''.join(lines))
