# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : abac.py
# -----------------------------
"""1.4.2 无依赖 ABAC 表达式引擎。支持 and / or / not、== != > >= < <=、in / not in / contains、括号、点路径、字符串、数字和 true/false/null。表达式只能读取传入上下文中的键，不执行 eval()、属性调用、导入或任意 Python 代码；另提供表达式下推为 ORM 条件、策略模拟、内存命中日志与模板加载能力。"""
import copy
import json
import os
import re
from collections import deque
from dataclasses import dataclass
from threading import RLock
from datetime import datetime

from django.core.exceptions import FieldDoesNotExist
from django.db.models import Q
from django.utils import timezone


class AbacError(ValueError):
    pass


_TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
      | (?P<number>-?\d+(?:\.\d+)?)
      | (?P<op>==|!=|>=|<=|>|<|\bnot\s+in\b|\bin\b|\bcontains\b|\band\b|\bor\b|\bnot\b)
      | (?P<ident>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)
      | (?P<punct>[(),\[\]])
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_COMPARISONS = {'==', '!=', '>', '>=', '<', '<=', 'in', 'not in', 'contains'}
_SENSITIVE_FIELD_TOKENS = (
    'password', 'passwd', 'secret', 'credential', 'token', 'api_key',
    'private_key', 'access_key', 'signature',
)


def _tokenize(expression):
    tokens = []
    pos = 0
    while pos < len(expression):
        match = _TOKEN_RE.match(expression, pos)
        if not match:
            if expression[pos].isspace():
                pos += 1
                continue
            raise AbacError('无法解析表达式字符：%s' % expression[pos])
        pos = match.end()
        kind = match.lastgroup
        value = match.group(kind)
        if kind == 'op':
            value = re.sub(r'\s+', ' ', value).lower()
        tokens.append((kind, value))
    tokens.append(('eof', ''))
    return tokens


class _Parser:
    def __init__(self, tokens, context, validate=False):
        self.tokens = tokens
        self.context = context
        self.validate = validate
        self.index = 0

    def peek(self):
        return self.tokens[self.index]

    def consume(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def parse(self, skip=False):
        value = self.parse_or(skip)
        if self.peek()[0] != 'eof':
            raise AbacError('表达式存在多余内容：%s' % self.peek()[1])
        return value

    def parse_or(self, skip=False):
        value = self.parse_and(skip)
        while self.peek() == ('op', 'or'):
            self.consume()
            right = self.parse_and(skip or bool(value))
            if not skip:
                value = value or right
        return value

    def parse_and(self, skip=False):
        value = self.parse_not(skip)
        while self.peek() == ('op', 'and'):
            self.consume()
            right = self.parse_not(skip or not value)
            if not skip:
                value = value and right
        return value

    def parse_not(self, skip=False):
        if self.peek() == ('op', 'not'):
            self.consume()
            value = self.parse_not(skip)
            return value if skip else not value
        return self.parse_comparison(skip)

    def parse_comparison(self, skip=False):
        left = self.parse_primary(skip)
        kind, value = self.peek()
        if kind == 'op' and value in _COMPARISONS:
            self.consume()
            right = self.parse_primary(skip)
            if skip:
                return False
            return _compare(left, value, right, self.context, self.validate)
        return False if skip else bool(left)

    def parse_primary(self, skip=False):
        kind, value = self.consume()
        if kind == 'punct' and value == '(':
            result = self.parse_or(skip)
            if self.consume() != ('punct', ')'):
                raise AbacError('表达式缺少右括号')
            return result
        if kind == 'string':
            quote = value[0]
            return value[1:-1].replace(quote + '\\', quote).replace('\\\\', '\\')
        if kind == 'number':
            return float(value) if '.' in value else int(value)
        if kind == 'ident':
            lowered = value.lower()
            if lowered == 'true':
                return True
            if lowered == 'false':
                return False
            if lowered == 'null':
                return None
            return ('path', value)
        raise AbacError('表达式语法错误：%s' % value)


def _resolve(node, context, validate=False):
    if not (isinstance(node, tuple) and len(node) == 2 and node[0] == 'path'):
        return node
    parts = node[1].split('.')
    if parts[0] not in context:
        if validate:
            return None
        raise AbacError('上下文缺少字段：%s' % parts[0])
    value = context[parts[0]]
    for part in parts[1:]:
        if isinstance(value, dict):
            if part not in value:
                if validate:
                    return None
                raise AbacError('上下文缺少字段：%s' % node[1])
            value = value[part]
        else:
            value = getattr(value, part, None)
    return value


def _compare(left, operator, right, context, validate=False):
    left = _resolve(left, context, validate)
    right = _resolve(right, context, validate)
    if validate:
        return True
    try:
        if operator == '==':
            return left == right
        if operator == '!=':
            return left != right
        if operator == '>':
            return left > right
        if operator == '>=':
            return left >= right
        if operator == '<':
            return left < right
        if operator == '<=':
            return left <= right
        if operator == 'in':
            if isinstance(right, str):
                return str(left) in right
            return left in right
        if operator == 'not in':
            if isinstance(right, str):
                return str(left) not in right
            return left not in right
        if operator == 'contains':
            # 语义与 `'值' in 容器` 一致：左侧是容器，右侧是待查找值。
            if hasattr(left, '__contains__'):
                return right in left
            return str(right) in str(left)
    except TypeError as exc:
        raise AbacError('表达式类型不兼容：%s' % exc)
    return False


def _mask_sensitive_expression(expression):
    """遮蔽表达式中敏感字段对应的字面量，避免命中日志泄露密钥。"""
    text = str(expression or '')
    pattern = re.compile(
        r"(?P<field>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*"
        r"(?P<op>==|!=|>=|<=|>|<|\bin\b|\bnot\s+in\b|\bcontains\b)\s*"
        r"(?P<value>\[[^\]]*\]|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')",
        re.IGNORECASE,
    )

    def replace(match):
        # 仅当字段路径包含敏感词时才替换右侧字面量
        field = match.group('field').lower()
        if not any(token in field for token in _SENSITIVE_FIELD_TOKENS):
            return match.group(0)
        value = match.group('value')
        masked = "['***']" if value.lstrip().startswith('[') else "'***'"
        return '%s %s %s' % (match.group('field'), match.group('op'), masked)

    return pattern.sub(replace, text)


def _safe_context_summary(context, max_depth=3, max_items=12):
    """生成不含敏感值的上下文摘要，并限制嵌套层级与条目数量。"""
    seen = set()

    def summarize(value, depth):
        if depth > max_depth:
            return '<已截断>'
        if value is None or isinstance(value, (bool, int, float)):
            return value
        if isinstance(value, str):
            return value if len(value) <= 120 else value[:117] + '...'
        if hasattr(value, 'isoformat'):
            try:
                return value.isoformat()
            except Exception:
                return '<%s>' % type(value).__name__
        if isinstance(value, dict):
            if id(value) in seen:
                return '<循环引用>'
            seen.add(id(value))
            result = {}
            for key, item in value.items():
                key_text = str(key)
                if any(token in key_text.lower() for token in _SENSITIVE_FIELD_TOKENS):
                    result[key_text] = '***'
                else:
                    result[key_text] = summarize(item, depth + 1)
                if len(result) >= max_items:
                    result['...'] = '<已截断>'
                    break
            seen.remove(id(value))
            return result
        if isinstance(value, (list, tuple, set)):
            if id(value) in seen:
                return '<循环引用>'
            seen.add(id(value))
            items = [summarize(item, depth + 1) for item in list(value)[:max_items]]
            if len(value) > max_items:
                items.append('<已截断>')
            seen.remove(id(value))
            return items
        # 任意对象只记录类型名，不记录可能含敏感信息的字符串表示
        return '<%s>' % type(value).__name__

    return summarize(context, 0)


class _QueryParser:
    """把简单 ABAC 表达式解析为 Q 对象，仅接受字面量与 and/or。"""
    _QUERY_OPERATORS = ('==', '!=', 'in', '>', '<')
    _LOOKUP_SUFFIX = {'==': '', '!=': '', 'in': '__in', '>': '__gt', '<': '__lt'}

    def __init__(self, tokens, model=None):
        self.tokens = tokens
        self.model = model
        self.index = 0

    def peek(self):
        return self.tokens[self.index]

    def consume(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def parse(self):
        if self.peek()[0] == 'eof':
            raise AbacError('表达式为空，无法生成 Q 对象')
        result = self.parse_or()
        if self.peek()[0] != 'eof':
            raise AbacError('表达式存在多余内容：%s' % self.peek()[1])
        return result

    def parse_or(self):
        result = self.parse_and()
        while self.peek() == ('op', 'or'):
            self.consume()
            result = result | self.parse_and()
        return result

    def parse_and(self):
        result = self.parse_group()
        while self.peek() == ('op', 'and'):
            self.consume()
            result = result & self.parse_group()
        return result

    def parse_group(self):
        if self.peek() == ('punct', '('):
            self.consume()
            result = self.parse_or()
            if self.consume() != ('punct', ')'):
                raise AbacError('表达式缺少右括号')
            return result
        return self.parse_comparison()

    def parse_comparison(self):
        kind, value = self.consume()
        if kind == 'op' and value == 'not':
            raise AbacError('暂不支持 not 运算下推为 Q 对象')
        if kind != 'ident' or value.lower() in ('true', 'false', 'null'):
            raise AbacError('下推表达式左侧必须是字段名，实际为：%s' % value)
        lookup = self._field_lookup(value)
        kind, operator = self.consume()
        if kind == 'eof':
            raise AbacError('比较表达式缺少运算符')
        if kind != 'op' or operator not in self._QUERY_OPERATORS:
            raise AbacError(
                '不支持下推的运算符：%s；仅支持 ==、!=、in、>、< 与 and/or 组合' % operator
            )
        if operator == 'in':
            right = self._parse_literal_list()
        else:
            right = self._parse_literal()
        if operator in ('>', '<') and (isinstance(right, bool) or not isinstance(right, (int, float))):
            raise AbacError('大于/小于比较右侧必须是数字')
        suffix = self._LOOKUP_SUFFIX[operator]
        condition = Q(**{'%s%s' % (lookup, suffix): right})
        return ~condition if operator == '!=' else condition

    def _field_lookup(self, path):
        parts = path.split('.')
        if parts[0].lower() == 'resource':
            parts = parts[1:]
        elif parts[0].lower() in ('user', 'action', 'time', 'field'):
            raise AbacError('上下文字段不能下推为 ORM 条件：%s' % path)
        if not parts:
            raise AbacError('字段名不能为空：%s' % path)
        if self.model is not None:
            self._validate_lookup(parts)
        return '__'.join(parts)

    def _validate_lookup(self, parts):
        model_name = getattr(self.model, '__name__', type(self.model).__name__)
        options = getattr(self.model, '_meta', None)
        if options is None:
            raise AbacError('model 参数不是 Django 模型：%s' % model_name)
        for index, part in enumerate(parts):
            try:
                field = options.get_field(part)
            except FieldDoesNotExist:
                raise AbacError('模型 %s 不存在字段：%s' % (model_name, part))
            if index < len(parts) - 1:
                related = getattr(field, 'related_model', None)
                if related is None:
                    raise AbacError('字段 %s 不是关联字段，不能继续下推路径：%s' % (part, '.'.join(parts)))
                options = related._meta

    def _parse_literal(self):
        kind, value = self.consume()
        if kind == 'string':
            quote = value[0]
            return value[1:-1].replace(quote + '\\', quote).replace('\\\\', '\\')
        if kind == 'number':
            return float(value) if '.' in value else int(value)
        if kind == 'ident':
            lowered = value.lower()
            if lowered == 'true':
                return True
            if lowered == 'false':
                return False
            if lowered == 'null':
                return None
            raise AbacError('右侧必须是字面量，不能引用上下文字段：%s' % value)
        raise AbacError('表达式语法错误：%s' % value)

    def _parse_literal_list(self):
        if self.consume() != ('punct', '['):
            raise AbacError('in 右侧必须以 [ 开始')
        values = []
        if self.peek() == ('punct', ']'):
            raise AbacError('in 右侧列表不能为空')
        while True:
            values.append(self._parse_literal())
            kind, value = self.consume()
            if kind == 'punct' and value == ']':
                break
            if kind != 'punct' or value != ',':
                raise AbacError('列表字面量格式错误，缺少逗号或右方括号')
            if self.peek() == ('punct', ']'):
                self.consume()
                break
        return values


def expression_to_q(expression, model=None):
    """把简单 ABAC 表达式下推为 Django ORM Q 对象，仅支持字面量与 and/or 组合。"""
    text = str(expression or '').strip()
    if not text:
        raise AbacError('表达式为空，无法生成 Q 对象')
    return _QueryParser(_tokenize(text), model=model).parse()


# 内存命中日志，仅用于模拟与诊断，不写数据库；最多保留最近 N 条防止无界增长
ABAC_HIT_LOG_MAXLEN = 200
ABAC_HIT_LOG = deque(maxlen=ABAC_HIT_LOG_MAXLEN)
_ABAC_HIT_LOG_LOCK = RLock()


def record_abac_hit(expression, context=None, allowed=False, reason='', decision='permit', matched_rules=None):
    """写入一条内存命中记录，敏感字段值会被遮蔽后再保存。"""
    summary = _safe_context_summary(context or {})
    record = {
        'expression': _mask_sensitive_expression(expression),
        'context': summary,
        'context_summary': summary,
        'allowed': bool(allowed),
        'result': 'permit' if allowed else 'deny',
        'decision': str(decision or ''),
        'matched_rules': [_mask_sensitive_expression(item) for item in (matched_rules or [])],
        'reason': _mask_sensitive_expression(reason),
        'time': timezone.now().isoformat(),
    }
    with _ABAC_HIT_LOG_LOCK:
        ABAC_HIT_LOG.append(record)
    return copy.deepcopy(record)


def clear_abac_hit_log():
    """清空内存命中日志，返回清除的记录条数。"""
    with _ABAC_HIT_LOG_LOCK:
        count = len(ABAC_HIT_LOG)
        ABAC_HIT_LOG.clear()
    return count


def get_abac_hit_log():
    """在锁内返回命中日志深拷贝快照，避免并发迭代与嵌套对象污染。"""
    with _ABAC_HIT_LOG_LOCK:
        return [copy.deepcopy(record) for record in ABAC_HIT_LOG]


def simulate_policy(expression, context, decision='permit'):
    """模拟单条 ABAC 策略：命中时按效果返回决策，并写入一条内存命中记录。"""
    raw_decision = str(decision or 'permit').strip().lower()
    if raw_decision in ('permit', 'allow'):
        effect = 'permit'
    elif raw_decision in ('deny', 'reject'):
        effect = 'deny'
    else:
        reason = '未知决策类型：%s；仅支持 permit/allow 或 deny/reject' % decision
        result = {'allowed': False, 'matched_rules': [], 'reason': reason}
        record_abac_hit(expression, context, False, reason, raw_decision)
        return result

    expression_text = str(expression or '').strip()
    if not expression_text:
        reason = '表达式为空，无法模拟'
        result = {'allowed': False, 'matched_rules': [], 'reason': reason}
        record_abac_hit(expression_text, context, False, reason, effect)
        return result

    try:
        hit = evaluate_expression(expression_text, context or {})
        error = ''
    except (AbacError, ValueError, TypeError) as exc:
        hit = False
        error = str(exc)

    matched = [expression_text] if hit else []
    if error:
        allowed = False
        reason = '表达式求值失败：%s' % error
    elif not hit:
        allowed = False
        reason = '表达式未命中，保持默认拒绝'
    else:
        allowed = effect == 'permit'
        reason = '表达式命中，策略效果为%s' % ('允许' if allowed else '拒绝')
    result = {'allowed': allowed, 'matched_rules': matched, 'reason': reason}
    record_abac_hit(expression_text, context, allowed, reason, effect, matched)
    return result


def validate_expression(expression):
    """仅校验语法，不要求运行时上下文。"""
    _Parser(_tokenize(str(expression or '')), {}, validate=True).parse()
    return True


def evaluate_expression(expression, context):
    """基于普通上下文字典求值安全布尔表达式。"""
    if not expression or not str(expression).strip():
        return False
    return bool(_Parser(_tokenize(str(expression)), context or {}).parse())


def user_context(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return {}
    roles = getattr(user, 'roles', None)
    role_rows = []
    if roles is not None:
        queryset = roles.all()
        # 与 engine.get_effective_permissions 保持一致：停用角色和 DSD 未激活角色
        # 不应进入 ABAC 上下文，否则会凭已失效角色放行字段或行数据。
        try:
            from .engine import get_active_role_ids
            queryset = queryset.filter(id__in=get_active_role_ids(user))
        except Exception:
            pass
        try:
            role_rows = list(queryset.filter(status=True))
        except Exception:
            role_rows = list(queryset)
    context = {
        'id': getattr(user, 'pk', None),
        'username': getattr(user, 'username', ''),
        'is_superuser': bool(getattr(user, 'is_superuser', False)),
        'roles': [role.code for role in role_rows],
        'role_names': [role.name for role in role_rows],
        'scope_nodes': [role.scope_node for role in role_rows if getattr(role, 'scope_node', '')],
        'department': getattr(user, 'department', ''),
    }
    if hasattr(user, 'permissions'):
        from .engine import get_effective_permissions
        context['permissions'] = list(get_effective_permissions(user))
    else:
        context['permissions'] = []
    return context


def resource_context(resource):
    if resource is None:
        return {}
    if isinstance(resource, dict):
        return dict(resource)
    model_meta = getattr(resource, '_meta', None)
    if model_meta is None:
        return {'value': resource}
    result = {}
    for field in model_meta.concrete_fields:
        lowered = field.name.lower()
        if any(token in lowered for token in _SENSITIVE_FIELD_TOKENS):
            continue
        result[field.name] = getattr(resource, field.attname)
    return result


def resource_codes(resource):
    if isinstance(resource, str):
        return [resource]
    model_meta = getattr(resource, '_meta', None)
    if model_meta is None:
        return [type(resource).__name__]
    return [
        '%s.%s' % (model_meta.app_label, model_meta.model_name),
        model_meta.model_name,
    ]


def build_context(user, action, resource, field=None, extra_context=None):
    context = dict(extra_context or {})
    context.setdefault('user', user_context(user))
    context.setdefault('resource', resource_context(resource))
    context.setdefault('action', action)
    context.setdefault('field', field or '')
    now = timezone.now()
    context.setdefault('time', {
        'hour': now.hour,
        'weekday': now.weekday(),
        'date': now.date().isoformat(),
    })
    return context


@dataclass
class AbacDecision:
    allowed: bool
    matched: list
    errors: list


def _policies_for(resource, action, field):
    from .models import AbacPolicy

    codes = resource_codes(resource)
    queryset = AbacPolicy.objects.filter(is_active=True, resource__in=codes)
    queryset = queryset.filter(action__in=[action, '*'])
    if field:
        queryset = queryset.filter(field=field)
    else:
        queryset = queryset.filter(field='')
    return list(queryset.order_by('priority', 'id'))


def load_field_policies(resource, action, fields):
    """为一次批量序列化请求预载字段策略。"""
    from .models import AbacPolicy

    fields = list(fields or [])
    if not fields:
        return {}
    codes = resource_codes(resource)
    rows = list(AbacPolicy.objects.filter(
        is_active=True, resource__in=codes,
        action__in=[action, '*'], field__in=fields,
    ).order_by('priority', 'id'))
    result = {}
    for row in rows:
        result.setdefault(row.field, []).append(row)
    return result


def evaluate_policies(user, action, resource, field=None, extra_context=None, policies=None):
    """返回 ABAC 决策。行级策略保持向后兼容（无策略即允许）；字段级策略默认拒绝，未注册字段会被隐藏。"""
    if getattr(user, 'is_superuser', False):
        return AbacDecision(True, [], [])
    if policies is None:
        policies = _policies_for(resource, action, field)
    if not policies:
        return AbacDecision(not bool(field), [], [])

    resource_for_context = (extra_context or {}).get('resource', resource)
    context = build_context(user, action, resource_for_context, field, extra_context)
    matched = []
    errors = []
    for policy in policies:
        try:
            hit = evaluate_expression(policy.expression, context)
        except AbacError as exc:
            errors.append({'policy_id': policy.id, 'error': str(exc)})
            continue
        if hit:
            matched.append(policy)
            if policy.effect == 'deny':
                return AbacDecision(False, [policy.id], errors)
    if errors:
        return AbacDecision(False, [policy.id for policy in matched], errors)
    return AbacDecision(True, [policy.id for policy in matched], errors)


def filter_queryset(queryset, user, action, resource, extra_context=None, chunk_size=1000):
    """Python 层行过滤，返回按主键约束的 QuerySet。"""
    from .models import AbacPolicy

    policies = list(AbacPolicy.objects.filter(
        is_active=True, resource__in=resource_codes(resource),
        action__in=[action, '*'], field='',
    ).order_by('priority', 'id'))
    if not policies:
        return queryset
    allowed_pks = []
    for obj in queryset.iterator(chunk_size=max(1, int(chunk_size or 1000))):
        context = dict(extra_context or {})
        context.setdefault('resource', resource_context(obj))
        if evaluate_policies(user, action, resource, extra_context=context, policies=policies).allowed:
            allowed_pks.append(obj.pk)
    return queryset.filter(pk__in=allowed_pks)


def has_resource_reference(expression):
    """判断表达式是否依赖逐行资源字段。"""
    return bool(re.search(r'\bresource\s*\.', str(expression or '')))


def apply_runtime_policies(queryset, request, resource, action='view'):
    """统一执行行级 ABAC 与角色数据范围。

    返回 ``(queryset, decision)``；``decision.allowed`` 为 False 表示整体拒绝，
    调用方应返回 403。queryset 本身可能为空，表示行级过滤后无可见数据。

    仅"不引用 resource 字段"的策略参与全局门禁；引用 resource 的策略交由
    ``filter_queryset`` 逐行判定，避免在没有行上下文时因缺少字段被误判为拒绝。
    """
    from .scopes import apply_scope_filter

    user = getattr(request, 'user', None)
    row_policies = _policies_for(resource, action, None)
    global_policies = [
        policy for policy in row_policies
        if not has_resource_reference(policy.expression)
    ]
    decision = AbacDecision(True, [], [])
    if global_policies:
        decision = evaluate_policies(
            user, action, resource, policies=global_policies
        )
        if not decision.allowed:
            return None, decision
    if queryset is None:
        return None, decision
    scoped = apply_scope_filter(queryset, user, resource)
    return filter_queryset(scoped, user, action, resource), decision


def allowed_runtime_pks(queryset, request, resource, action):
    """为单条/批量写操作返回允许操作的主键集合。"""
    rows, decision = apply_runtime_policies(queryset, request, resource, action)
    if rows is None:
        return set(), decision
    return set(rows.values_list('pk', flat=True)), decision


def has_field_policies(resource, action, fields):
    """判断请求字段是否存在 ABAC 字段策略。"""
    for field in fields or []:
        if _policies_for(resource, action, field):
            return True
    return False


def filter_fields(user, action, resource, fields, extra_context=None):
    """返回指定资源和动作下用户可见的字段。"""
    if getattr(user, 'is_superuser', False):
        return list(fields or [])

    visible = []
    for field in fields or []:
        field_policies = [
            policy for policy in _policies_for(resource, action, field)
            if policy.field == field
        ]
        if not field_policies:
            continue
        has_allow_whitelist = any(policy.effect == 'allow' for policy in field_policies)
        decision = evaluate_policies(
            user, action, resource, field, extra_context, policies=field_policies
        )
        if decision.allowed and has_allow_whitelist and decision.matched:
            visible.append(field)
    return visible


def load_abac_templates():
    """读取内置 ABAC 模板列表，返回结构稳定的模板字典副本。"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'abac_templates.json')
    try:
        with open(path, 'r', encoding='utf-8') as file_obj:
            payload = json.load(file_obj)
    except (OSError, ValueError) as exc:
        raise AbacError('ABAC 模板文件读取失败：%s' % exc)

    templates = payload.get('templates') if isinstance(payload, dict) else payload
    if not isinstance(templates, list):
        raise AbacError('ABAC 模板文件结构错误：顶层必须为 templates 列表')
    required = (
        'key', 'name', 'description', 'effect', 'resource', 'action', 'field',
        'expression', 'orm_expression', 'required_context', 'sample_context',
    )
    result = []
    for index, template in enumerate(templates):
        if not isinstance(template, dict):
            raise AbacError('ABAC 模板第 %s 项不是对象' % (index + 1))
        missing = [field for field in required if field not in template]
        if missing:
            raise AbacError('ABAC 模板第 %s 项缺少字段：%s' % (index + 1, '、'.join(missing)))
        result.append(dict(template))
    return result
