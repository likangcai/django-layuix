# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : middleware.py
# -----------------------------
"""
OperationLogMiddleware - 自动记录 API 操作日志
支持通过 Django settings 配置需要记录的路径前缀
"""
import ipaddress
import logging
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db.utils import OperationalError, ProgrammingError
from django.http import JsonResponse

logger = logging.getLogger(__name__)

# 默认需要忽略的路径关键字（非业务接口）
DEFAULT_IGNORE_KEYWORDS = [
    'login',
    'logout',
    'register',
    'upload',
    'system/info',
    'system/config',
    'stats',
]

# 默认需要记录的路径前缀
DEFAULT_LOG_PREFIXES = [
    '/admin/api/rbac/',
    '/admin/api/ops/',
]

# 模块名称映射（路径前缀 -> 模块名）
MODULE_PREFIX_MAP = {
    '/admin/api/rbac/': 'rbac',
    '/admin/api/ops/': 'ops',
}

# 模块路径名 -> 中文显示名映射
MODULE_NAME_MAP = {
    'users': '用户',
    'roles': '角色',
    'menus': '菜单',
    'configs': '系统配置',
    'config': '系统配置',
    'servers': '服务器',
    'ai-configs': 'AI配置',
    'ai_config': 'AI配置',
    'ai': 'AI配置',
    'logs': '操作日志',
    'profile': '个人中心',
    'set-language': '语言切换',
    'set-default': '默认设置',
    'departments': '部门',
    'positions': '岗位',
    'regions': '地区',
    'member-levels': '会员等级',
    'dictionaries': '数据字典',
    'dictionary-items': '数据字典',
    'permission-catalog': '权限目录',
    'scope-nodes': '数据范围',
    'abac-policies': 'ABAC策略',
    'constraints': '约束管理',
    'sod-constraints': '约束管理',
    'plugins': '插件管理',
    'active-roles': '角色管理',
    'data-batch-delete': '批量删除',
    'data-batch-status': '批量状态',
    'position-assignments': '岗位分配',
    'token': '令牌',
    'tokens': '访问令牌',
    'theme': '主题编辑器',
    'available-themes': '主题管理',
    'monitor': '监控平台',
    'skills': '技能库',
    'mcp-servers': 'MCP客户端',
    'analyze-log': '日志分析',
    'message': '消息推送',
    'tenant': '租户管理',
    'tenants': '租户管理',
    'oauth2': 'OAuth2管理',
    'oidc': 'OIDC管理',
    'frontend': '前台配置',
    'job-levels': '职级管理',
    'position-changes': '调岗审批',
    'scope-bindings': '数据范围绑定',
    'batch-tasks': '批量任务',
    'batch-exec': '批量执行',
    'credentials': 'SSH凭据',
    'scheduled-commands': '定时任务',
    'ssh-logs': 'SSH日志',
    'data-import': '数据导入',
    'data-export': '数据导出',
    'stats': '统计',
    'system': '系统管理',
    'userinfo': '用户信息',
    'current-user': '当前用户',
    'upload': '文件上传',
    'csrf': '安全令牌',
    'abac': 'ABAC策略',
    'abac-check': 'ABAC调试',
    'abac-resources': 'ABAC资源',
}


class ForceUtf8Middleware:
    """强制所有响应使用 UTF-8 编码
    解决静态 HTML 文件在中文 Windows 浏览器中因默认 GBK 编码显示乱码的问题
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        content_type = response.get('Content-Type', '')
        # 只处理 text/* 类型的响应，添加 charset=utf-8
        if content_type.startswith('text/') and 'charset' not in content_type:
            response['Content-Type'] = content_type + '; charset=utf-8'
        return response


class OperationLogMiddleware:
    """自动记录操作日志的中间件

    通过 settings.OPERATION_LOG 配置：
    - PREFIXES: 需要记录的路径前缀列表（默认包含 rbac 和 ops）
    - IGNORE_KEYWORDS: 需要忽略的路径关键字列表
    - EXCLUDE_PREFIXES: 需要排除的路径前缀列表（优先级高于 PREFIXES）

    示例 settings.py:
        OPERATION_LOG = {
            'PREFIXES': ['/admin/api/rbac/', '/admin/api/ops/', '/api/'],
            'IGNORE_KEYWORDS': ['login', 'logout', 'upload'],
            'EXCLUDE_PREFIXES': ['/api/public/'],
        }
    """

    def __init__(self, get_response):
        self.get_response = get_response
        config = getattr(settings, 'OPERATION_LOG', {})
        self.prefixes = config.get('PREFIXES', DEFAULT_LOG_PREFIXES)
        self.ignore_keywords = config.get('IGNORE_KEYWORDS', DEFAULT_IGNORE_KEYWORDS)
        self.exclude_prefixes = config.get('EXCLUDE_PREFIXES', [])

    def __call__(self, request):
        response = self.get_response(request)
        self._record_log(request, response)
        return response

    def _should_record(self, request):
        """判断是否需要记录日志"""
        path = request.path

        # 只记录 POST/PUT/DELETE 请求
        if request.method not in ('POST', 'PUT', 'DELETE'):
            return False

        # 排除指定前缀
        for prefix in self.exclude_prefixes:
            if path.startswith(prefix):
                return False

        # 检查是否匹配需要记录的前缀
        matched = False
        for prefix in self.prefixes:
            if path.startswith(prefix):
                matched = True
                break
        if not matched:
            return False

        # 忽略非业务接口
        for keyword in self.ignore_keywords:
            if keyword in path:
                return False

        return True

    def _get_client_ip(self, request):
        """获取客户端 IP：仅信任来自白名单代理且格式合法的 XFF 首段。"""
        remote_addr = str(request.META.get('REMOTE_ADDR', '') or '').strip()
        if getattr(settings, 'LAYUIX_TRUST_X_FORWARDED_FOR', False):
            trusted = getattr(settings, 'LAYUIX_TRUSTED_PROXY_IPS', ()) or ()
            if isinstance(trusted, str):
                trusted = [item.strip() for item in trusted.split(',') if item.strip()]
            if remote_addr in {str(item).strip() for item in trusted}:
                forwarded = str(
                    request.META.get('HTTP_X_FORWARDED_FOR') or ''
                ).split(',')[0].strip()
                try:
                    ipaddress.ip_address(forwarded)
                except ValueError:
                    forwarded = ''
                if forwarded:
                    return forwarded
        return remote_addr

    def _get_api_prefix(self, path):
        """获取匹配的 API 前缀"""
        for prefix in self.prefixes:
            if path.startswith(prefix):
                return prefix
        return ''

    def _get_module(self, path):
        """从请求路径中提取操作模块（中文友好名）"""
        prefix = self._get_api_prefix(path)
        if not prefix:
            return ''

        # 去掉前缀后取第一段作为模块名
        relative = path.replace(prefix, '').strip('/')
        parts = relative.split('/')
        if parts:
            raw_module = parts[0]
            # 优先使用中文映射，fallback 到原始路径名
            return MODULE_NAME_MAP.get(raw_module, raw_module)
        return ''

    def _get_action(self, request, path, response):
        """生成操作描述"""
        module = self._get_module(path)
        method = request.method

        action_map = {
            'POST': '新增',
            'PUT': '编辑',
            'DELETE': '删除',
        }
        action_prefix = action_map.get(method, method)

        # 尝试从路径中提取操作对象
        prefix = self._get_api_prefix(path)
        relative = path.replace(prefix, '').strip('/').split('/')
        if len(relative) >= 2:
            if relative[-1] in ('create',):
                return f'{action_prefix}{module}'
            elif relative[-1] in ('update',):
                return f'{action_prefix}{module} (ID:{relative[-2]})'
            elif relative[-1] in ('delete',):
                return f'{action_prefix}{module} (ID:{relative[-2]})'
            elif relative[-1] == 'copy':
                return f'复制{module} (ID:{relative[-2]})'
            elif relative[-1] == 'reset-password':
                return f'重置{module}密码 (ID:{relative[-2]})'
            elif relative[-1] == 'status':
                return f'切换{module}状态 (ID:{relative[-2]})'
            elif relative[-1] == 'test':
                return f'测试{module} (ID:{relative[-2]})'
            elif relative[-1] == 'save':
                return f'保存{module}配置'
            elif relative[-1] == 'log':
                return f'查看{module}日志 (ID:{relative[-2]})'

        return f'{action_prefix}{module}'

    def _record_log(self, request, response):
        """记录操作日志"""
        if not self._should_record(request):
            return

        try:
            from .models import OperationLog

            path = request.path
            status_code = getattr(response, 'status_code', 0)

            # 状态码 2xx 视为成功
            log_status = 1 if 200 <= status_code < 300 else 0

            OperationLog.objects.create(
                user=request.user if request.user.is_authenticated else None,
                module=self._get_module(path),
                action=self._get_action(request, path, response),
                ip=self._get_client_ip(request),
                method=request.method,
                url=path,
                status=log_status,
            )
        except Exception as e:
            logger.warning(f'Failed to record operation log: {e}')


class ApiOriginGuardMiddleware:
    """拒绝使用会话 Cookie 的跨源浏览器写请求访问后台 API。许多 API 为 Bearer Token 客户端设置了 ``csrf_exempt``；本中间件通过检查 Origin/Referer 补齐会话认证下的不安全请求防护，令牌认证请求不受影响。"""

    SAFE_METHODS = ('GET', 'HEAD', 'OPTIONS', 'TRACE')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.method in self.SAFE_METHODS
            or not self._is_api_path(request.path)
            or getattr(settings, 'LAYUIX_DISABLE_API_ORIGIN_GUARD', False)
        ):
            return self.get_response(request)

        public_write = self._is_public_api_path(request.path)
        session_recovery = self._is_session_recovery_path(request.path)
        if getattr(settings, 'LAYUIX_REQUIRE_TOKEN_FOR_WRITES', True) and not public_write and not session_recovery:
            if not self._has_header_token(request):
                return JsonResponse({'code': 401, 'msg': 'Token required for write operations'}, status=401)
            if not self._is_valid_token_request(request):
                return JsonResponse({'code': 401, 'msg': 'Invalid token'}, status=401)

        if self._is_valid_token_request(request):
            return self.get_response(request)

        source = request.META.get('HTTP_ORIGIN') or request.META.get('HTTP_REFERER')
        if not source:
            # 默认拒绝无来源的写请求；仅显式开启时才放行公共写路径
            # （如非浏览器客户端的登录/注册），避免 CSRF 绕过。
            if (
                self._is_public_api_path(request.path)
                and getattr(settings, 'LAYUIX_ALLOW_ORIGINLESS_PUBLIC_WRITES', False)
            ):
                return self.get_response(request)
            return JsonResponse({'code': 403, 'msg': 'Origin or Referer is required'}, status=403)

        try:
            source_host = (urlsplit(source).netloc or '').lower()
        except ValueError:
            source_host = ''
        if not source_host or not self._host_allowed(source_host, request):
            return JsonResponse({'code': 403, 'msg': 'Cross-origin request blocked'}, status=403)
        return self.get_response(request)

    def _is_api_path(self, path):
        prefixes = getattr(settings, 'LAYUIX_API_PREFIXES', ['/admin/api/'])
        return any(str(prefix) and path.startswith(str(prefix)) for prefix in prefixes or [])

    def _is_public_api_path(self, path):
        public_paths = getattr(settings, 'LAYUIX_PUBLIC_API_PATHS', None)
        if public_paths is None:
            prefixes = getattr(settings, 'LAYUIX_API_PREFIXES', ['/admin/api/'])
            public_paths = [
                str(prefix).rstrip('/') + '/rbac/login/'
                for prefix in prefixes
            ] + [
                str(prefix).rstrip('/') + '/rbac/register/'
                for prefix in prefixes
            ]
        return any(str(item) and path == str(item) for item in public_paths or [])

    def _is_session_recovery_path(self, path):
        """会话恢复相关写接口：允许无 Token，但仍受同源 Origin/Referer 校验。"""
        prefixes = getattr(settings, 'LAYUIX_API_PREFIXES', ['/admin/api/'])
        suffixes = ('/rbac/token/issue/', '/rbac/logout/')
        return any(
            any(str(prefix).rstrip('/') + suffix == path for suffix in suffixes)
            for prefix in prefixes or []
        )

    def _has_header_token(self, request):
        authorization = str(request.META.get('HTTP_AUTHORIZATION') or '').strip()
        if authorization[:7].lower() == 'bearer ' and authorization[7:].strip():
            return True
        return bool(str(request.META.get('HTTP_X_TOKEN') or '').strip())

    def _is_valid_token_request(self, request):
        try:
            from .token_auth import token_authenticate

            user = token_authenticate(request)
            return bool(user and getattr(user, 'is_authenticated', False))
        except Exception:
            return False

    def _normalize_host(self, value):
        host = str(value or '').strip().lower()
        if '://' in host:
            host = urlsplit(host).netloc
        return host.split('/')[0]

    def _host_allowed(self, source_host, request):
        hosts = {self._normalize_host(request.get_host())}
        configured = getattr(settings, 'LAYUIX_API_ALLOWED_ORIGINS', None)
        if configured is None:
            configured = [
                host for host in getattr(settings, 'ALLOWED_HOSTS', [])
                if host and host != '*'
            ]
        for host in configured or []:
            normalized = self._normalize_host(host)
            if normalized:
                hosts.add(normalized)
        for host in hosts:
            if source_host == host:
                return True
            if host.startswith('*.') and source_host.endswith(host[1:]):
                return True
        return False


class RbacSessionMiddleware:
    """把会话中的激活角色挂到 user 上，供权限引擎读取（RBAC2 DSD）。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        try:
            authenticated = user is not None and bool(getattr(user, 'is_authenticated', False))
        except (OperationalError, ProgrammingError):
            # 数据库尚未迁移时会话表可能不存在；降级为匿名用户，避免静态资源也返回 500。
            authenticated = False
        if authenticated:
            from .engine import ACTIVE_ROLES_SESSION_KEY
            try:
                active_ids = request.session.get(ACTIVE_ROLES_SESSION_KEY)
            except (OperationalError, ProgrammingError):
                active_ids = None
            if active_ids is not None:
                user._layui_active_role_ids = active_ids
        return self.get_response(request)


class ApiExceptionResponseMiddleware:
    """API 未处理异常统一返回 JSON，避免空白 500 页面。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        path = str(request.path)
        if not path.startswith('/admin/api/'):
            return None
        if isinstance(exception, ImproperlyConfigured):
            message = str(exception)
            if path.startswith('/admin/api/ops/') and (
                'FERNET' in message or 'Fernet' in message
            ):
                return JsonResponse(
                    {'code': 500, 'msg': '请联系管理员更新配置！'}, status=500
                )
        logger.error('API 未处理异常：%s', path, exc_info=exception)
        return JsonResponse({'code': 500, 'msg': '请联系管理员！'}, status=500)


# 旧名称保留，避免已有引用失效。
OpsCryptoConfigMiddleware = ApiExceptionResponseMiddleware
