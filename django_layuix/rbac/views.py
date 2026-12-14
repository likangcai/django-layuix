# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : views.py
# -----------------------------
"""RBAC API 视图：用户信息、菜单数据、系统信息和个人资料管理。"""
from django.utils.encoding import force_str
from django.utils.functional import Promise
import logging

from django.utils.translation import get_language, gettext
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)
import json
import re
import os
import platform
import socket
import uuid
from datetime import datetime
import time

import django_layuix
from django.http import JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.utils.timezone import localtime
from .enterprise import get_active_tenant_id, multi_tenant_enabled
from .menu_declarative import parse_declarative_menus_content
from .pagination import (
    get_default_page_size, get_int_setting, get_max_page_size, paginate_queryset,
)
from .permissions import (
    api_login_required, api_permission_by_method, api_permission_required,
    resolve_api_user,
)
from .serializers import field_whitelisted


def fmt_time(dt, format_str='%Y-%m-%d %H:%M:%S'):
    """将 timezone-aware datetime 转为当前时区后格式化"""
    if dt is None:
        return ''
    return localtime(dt).strftime(format_str)


def get_request_body(request):
    """获取解析后的请求体，支持所有 HTTP 方法的 JSON 和表单数据。"""
    try:
        if request.content_type == 'application/json':
            parsed = json.loads(request.body)
            # 所有调用方都按字典读取字段；非对象 JSON 会让下游 .get() 抛 AttributeError。
            return parsed if isinstance(parsed, dict) else {}
        # 表单数据（application/x-www-form-urlencoded）优先尝试 POST，再为 PUT/PATCH 解析请求体
        if request.POST:
            return dict(request.POST)
        # 尝试从 PUT/PATCH 请求体中解析表单数据
        if request.body:
            from urllib.parse import parse_qs
            data = parse_qs(request.body.decode('utf-8'))
            # parse_qs 返回列表，将单元素列表转换为标量值
            return {k: v[0] if len(v) == 1 else v for k, v in data.items()}
        return {}
    except (json.JSONDecodeError, ValueError, TypeError, UnicodeDecodeError):
        return {}


def parse_bool_value(value, default=None):
    """解析 JSON 与表单布尔值，拒绝模糊字符串。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    normalized = str(value).strip().lower()
    if normalized in ('true', '1', 'on', 'yes'):
        return True
    if normalized in ('false', '0', 'off', 'no', ''):
        return False
    return default


def _response_message(msg):
    """统一翻译响应文案：兼容直接写的中文文案与已用 _() 包裹的惰性对象。"""
    text = force_str(msg)
    if not text:
        return text
    translated = text if isinstance(msg, Promise) else gettext(text)
    language = (get_language() or '').lower()
    if (language.startswith('en') and translated == text
            and re.search(r'[\u3400-\u9fff\uff01-\uff65]', text)):
        logger.warning('Missing English translation for API message: %s', text)
    return translated


def success_response(data=None, msg='success'):
    return JsonResponse({'code': 200, 'msg': _response_message(msg), 'data': data})


def error_response(msg='error', code=400):
    return JsonResponse({'code': code, 'msg': _response_message(msg)}, status=code)


def _message_request_tenant_id(request):
    """消息类接口必须持有明确租户上下文；单租户模式仍允许全局数据。"""
    tenant_id = get_active_tenant_id(request=request, user=request.user)
    if multi_tenant_enabled() and not tenant_id:
        return None, error_response(_('当前请求没有可用租户上下文'), 403)
    return tenant_id, None


def _guard_runtime_queryset(request, queryset, resource, action='view'):
    """内置 API 列表统一接入 ABAC 行级策略与角色数据范围。"""
    from .abac import apply_runtime_policies

    rows, decision = apply_runtime_policies(queryset, request, resource, action)
    if rows is None:
        return None, error_response(_('无权限'), 403)
    return rows, None


def _get_user_model():
    """获取用户模型。"""
    from django.contrib.auth import get_user_model
    return get_user_model()


def _build_menu_tree(menus, parent_id=None, visited=None):
    """从扁平列表构建菜单树；检测到环时跳过，避免无限递归。"""
    if visited is None:
        visited = set()
    tree = []
    for menu in menus:
        menu_id = menu.get('id')
        if menu_id in visited:
            continue
        parent_val = menu.get('parent_id') or menu.get('parent')
        if parent_val == parent_id or (parent_val is None and parent_id is None):
            visited.add(menu_id)
            item = dict(menu)
            children = _build_menu_tree(menus, menu_id, visited)
            if children:
                item['children'] = children
            tree.append(item)
    return tree


def _validate_menu_parent(menu_id, parent_id):
    """拒绝菜单层级中的自我上级和环形引用。"""
    if not parent_id:
        return True
    try:
        parent_id = int(parent_id)
    except (TypeError, ValueError):
        return False
    if menu_id and int(menu_id) == parent_id:
        return False

    from .models import Menu
    seen = set()
    current = Menu.objects.filter(pk=parent_id).first()
    while current and current.pk not in seen:
        if menu_id and current.pk == int(menu_id):
            return False
        seen.add(current.pk)
        if not current.parent_id:
            break
        current = Menu.objects.filter(pk=current.parent_id).first()
    return True


@csrf_exempt
@api_login_required
def user_info(request):
    """获取当前用户信息及菜单。"""
    User = _get_user_model()
    try:
        user = User.objects.get(pk=request.user.pk)
    except Exception:
        user = request.user

    # 构建用户数据
    def get_client_ip(request):
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = request.META.get('REMOTE_ADDR', '')
        return ip

    user_data = {
        'id': user.id,
        'username': user.username,
        'nickname': getattr(user, 'nickname', '') or user.username,
        'phone': getattr(user, 'phone', ''),
        'avatar': getattr(user, 'avatar_url', ''),
        'email': getattr(user, 'email', ''),
        'is_superuser': user.is_superuser,
        'is_active': user.is_active,
        'theme': getattr(user, 'theme', '默认浅色'),
        'custom_theme': getattr(user, 'custom_theme', None) or {},
        'language': getattr(user, 'language', 'zh-hans'),
        'ip': get_client_ip(request),
    }

    # 获取角色
    roles = []
    if hasattr(user, 'roles'):
        roles = [{'id': r.id, 'name': r.name, 'code': r.code, 'description': r.description or ''} for r in user.roles.filter(status=True)]
    user_data['roles'] = roles

    # 根据权限获取菜单
    menus = _get_user_menus(user)
    user_data['menus'] = menus

    # 获取权限及该用户可见的权限目录子集
    user_data['permissions'] = _get_user_permissions(user)
    page_permissions, button_actions, catalog = _permission_catalog_payload(
        user, user_data['permissions']
    )
    user_data['page_permissions'] = page_permissions
    user_data['button_actions'] = button_actions
    user_data['permission_catalog'] = catalog or []

    return success_response(user_data)


def _get_user_menus(user):
    """Get menus available to the user (后台侧边栏使用,只返回 backend_visible=True 的菜单)"""
    from .engine import visible_menu_queryset

    # Get user's language preference
    user_lang = getattr(user, 'language', 'zh-hans') if hasattr(user, 'language') else 'zh-hans'

    menus = visible_menu_queryset(user, 'backend').order_by('sort', 'id')

    menu_list = []
    for m in menus:
        # Use localized menu name based on user's language
        menu_name = m.get_name_by_lang(user_lang)
        
        menu_list.append({
            'id': m.id,
            'parent_id': m.parent_id,
            'name': menu_name,
            'name_zh_hans': m.name_zh_hans,
            'name_en': m.name_en,
            'icon': m.icon,
            'path': m.path,
            'component': m.component,
            'menu_type': m.menu_type,
            'permission': m.permission,
            'sort': m.sort,
            'visible': m.visible,
            'backend_visible': m.backend_visible,
            'frontend_visible': m.frontend_visible,
        })

    return _build_menu_tree(menu_list)


def _get_frontend_menus(user):
    """Get menus available to the user (前台使用,只返回 frontend_visible=True 的菜单)"""
    from .engine import visible_menu_queryset

    # Get user's language preference
    user_lang = getattr(user, 'language', 'zh-hans') if hasattr(user, 'language') else 'zh-hans'

    menus = visible_menu_queryset(user, 'frontend').order_by('sort', 'id')

    menu_list = []
    for m in menus:
        # Use localized menu name based on user's language
        menu_name = m.get_name_by_lang(user_lang)
        
        menu_list.append({
            'id': m.id,
            'parent_id': m.parent_id,
            'name': menu_name,
            'name_zh_hans': m.name_zh_hans,
            'name_en': m.name_en,
            'icon': m.icon,
            'path': m.path,
            'component': m.component,
            'menu_type': m.menu_type,
            'permission': m.permission,
            'sort': m.sort,
            'visible': m.visible,
            'backend_visible': m.backend_visible,
            'frontend_visible': m.frontend_visible,
        })

    return _build_menu_tree(menu_list)


def _get_user_permissions(user):
    """获取用户权限码（包含继承和激活角色）。"""
    from .engine import get_effective_permissions
    return list(get_effective_permissions(user))


def _permission_catalog_payload(user, permissions):
    """仅暴露与当前用户相关的权限目录子集。"""
    from .permission_registry import BUTTON_ACTIONS, PAGE_PERMISSIONS, permission_catalog

    is_admin = bool(
        getattr(user, 'is_superuser', False)
        or 'menu:view' in permissions or 'menu:edit' in permissions
    )
    page_permissions = {
        path: code for path, code in PAGE_PERMISSIONS.items()
        if is_admin or code in permissions
    }
    actions = [
        {'value': key, 'zh_hans': value[0], 'en': value[1]}
        for key, value in BUTTON_ACTIONS.items()
    ] if is_admin else []
    catalog = permission_catalog() if is_admin else sorted(set(page_permissions.values()))
    return page_permissions, actions, catalog


@csrf_exempt
@api_login_required
@api_permission_required('config:view')
def system_info(request):
    """获取系统信息，包括 CPU、内存、磁盘和网络。"""
    import psutil
    data = {
        'python_version': platform.python_version(),
        'django_version': _get_django_version(),
        'system': platform.system(),
        'system_release': platform.release(),
        'system_version': platform.version(),
        'architecture': platform.machine(),
        'processor': platform.processor() or 'N/A',
        'hostname': socket.gethostname(),
        'server_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }

    # CPU 信息
    try:
        data['cpu_count'] = psutil.cpu_count(logical=True)
        data['cpu_count_physical'] = psutil.cpu_count(logical=False)
        data['cpu_percent'] = psutil.cpu_percent(interval=0.5)
        data['cpu_percent_per_core'] = psutil.cpu_percent(interval=0.5, percpu=True)
    except Exception:
        data['cpu_count'] = 0
        data['cpu_percent'] = 0

    # 内存信息
    try:
        mem = psutil.virtual_memory()
        data['memory'] = {
            'total': mem.total,
            'used': mem.used,
            'free': mem.free,
            'available': mem.available,
            'percent': mem.percent,
            'total_human': _bytes_to_human(mem.total),
            'used_human': _bytes_to_human(mem.used),
            'available_human': _bytes_to_human(mem.available),
        }
    except Exception:
        data['memory'] = {}

    # 磁盘信息——汇总所有物理分区
    try:
        total_disk = used_disk = free_disk = 0
        if platform.system() == 'Windows':
            # Windows：遍历所有物理磁盘（C:、D: 等）
            for part in psutil.disk_partitions():
                if 'cdrom' in part.opts.lower() or part.fstype == '':
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    total_disk += usage.total
                    used_disk += usage.used
                    free_disk += usage.free
                except (PermissionError, OSError):
                    continue
        else:
            # Linux/Mac：遍历所有非虚拟分区
            for part in psutil.disk_partitions():
                # 跳过虚拟/回环文件系统
                if part.fstype in ('tmpfs', 'devtmpfs', 'overlay', 'proc', 'sysfs',
                                   'cgroup', 'cgroup2', 'devpts', 'mqueue', 'hugetlbfs',
                                   'nfs', 'nfs4', 'squashfs', 'iso9660', 'fuseblk'):
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    total_disk += usage.total
                    used_disk += usage.used
                    free_disk += usage.free
                except (PermissionError, OSError):
                    continue

        if total_disk > 0:
            data['disk'] = {
                'total': total_disk,
                'used': used_disk,
                'free': free_disk,
                'percent': round(used_disk / total_disk * 100, 2),
                'total_human': _bytes_to_human(total_disk),
                'used_human': _bytes_to_human(used_disk),
                'free_human': _bytes_to_human(free_disk),
            }
        else:
            # 回退方案：直接检查根分区（Docker/容器环境）
            try:
                disk = psutil.disk_usage('/')
                data['disk'] = {
                    'total': disk.total,
                    'used': disk.used,
                    'free': disk.free,
                    'percent': round(disk.used / disk.total * 100, 2),
                    'total_human': _bytes_to_human(disk.total),
                    'used_human': _bytes_to_human(disk.used),
                    'free_human': _bytes_to_human(disk.free),
                }
            except Exception:
                data['disk'] = {}
    except Exception:
        data['disk'] = {}

    # 网络信息
    try:
        net = psutil.net_io_counters()
        data['network'] = {
            'bytes_sent': net.bytes_sent,
            'bytes_recv': net.bytes_recv,
            'packets_sent': net.packets_sent,
            'packets_recv': net.packets_recv,
            'bytes_sent_human': _bytes_to_human(net.bytes_sent),
            'bytes_recv_human': _bytes_to_human(net.bytes_recv),
        }
    except Exception:
        data['network'] = {}

    # 数据库信息
    try:
        data['database'] = _get_db_info()
    except Exception:
        data['database'] = {}

    return success_response(data)


@csrf_exempt
@api_login_required
@api_permission_required('config:view')
def system_info_stream_ticket(request):
    """为 EventSource 签发短期票据，避免将 JWT 放入 URL。"""
    from .token_auth import generate_stream_ticket

    return success_response({
        'ticket': generate_stream_ticket(request.user),
        'expires_in': 60,
    })


@csrf_exempt
def system_info_stream(request):
    """
    SSE (Server-Sent Events) 流式推送系统信息
    支持Token认证和Session认证
    
    推送频率：每3秒一次（平衡实时性和服务器性能）
    最大推送次数：300次（约15分钟，之后客户端会自动重连）
    
    注意: Django开发服务器使用WSGI，可能不支持真正的流式推送。
    在生产环境中建议使用 ASGI (Daphne/Uvicorn) 或 Nginx 代理。
    """
    import psutil
    from .token_auth import token_authenticate
    
    # Token认证或Session认证
    user = token_authenticate(request)
    if not user:
        user = request.user
    
    if not user or not user.is_authenticated:
        return error_response(_('未登录'), 401)
    from .permissions import has_permission
    if not has_permission(user, 'config:view', request):
        return error_response(_('无权限'), 403)

    def event_stream():
        """生成SSE事件流"""
        try:
            # 发送初始连接消息
            yield f": connected\n\n"
            
            count = 0
            max_iterations = 300  # 最多推送300次（约5分钟），避免长时间占用
            
            while count < max_iterations:
                # 获取系统信息
                data = {
                    'python_version': platform.python_version(),
                    'django_version': _get_django_version(),
                    'system': platform.system(),
                    'system_release': platform.release(),
                    'architecture': platform.machine(),
                    'hostname': socket.gethostname(),
                    'server_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                }
                
                # CPU 信息
                try:
                    data['cpu_count'] = psutil.cpu_count(logical=True)
                    data['cpu_percent'] = psutil.cpu_percent(interval=0.3)
                except Exception:
                    data['cpu_percent'] = 0
                
                # 内存
                try:
                    mem = psutil.virtual_memory()
                    data['memory'] = {
                        'total': mem.total,
                        'used': mem.used,
                        'free': mem.free,
                        'available': mem.available,
                        'percent': mem.percent,
                        'total_human': _bytes_to_human(mem.total),
                        'used_human': _bytes_to_human(mem.used),
                        'available_human': _bytes_to_human(mem.available),
                    }
                except Exception:
                    data['memory'] = {}
                
                # 磁盘
                try:
                    total_disk = used_disk = free_disk = 0
                    if platform.system() == 'Windows':
                        for part in psutil.disk_partitions():
                            if 'cdrom' in part.opts.lower() or part.fstype == '':
                                continue
                            try:
                                usage = psutil.disk_usage(part.mountpoint)
                                total_disk += usage.total
                                used_disk += usage.used
                                free_disk += usage.free
                            except (PermissionError, OSError):
                                continue
                    else:
                        for part in psutil.disk_partitions():
                            if part.fstype in ('tmpfs', 'devtmpfs', 'overlay', 'proc', 'sysfs',
                                               'cgroup', 'cgroup2', 'devpts', 'mqueue', 'hugetlbfs',
                                               'nfs', 'nfs4', 'squashfs', 'iso9660', 'fuseblk'):
                                continue
                            try:
                                usage = psutil.disk_usage(part.mountpoint)
                                total_disk += usage.total
                                used_disk += usage.used
                                free_disk += usage.free
                            except (PermissionError, OSError):
                                continue
                    
                    if total_disk > 0:
                        data['disk'] = {
                            'total': total_disk,
                            'used': used_disk,
                            'free': free_disk,
                            'percent': round(used_disk / total_disk * 100, 2),
                            'total_human': _bytes_to_human(total_disk),
                            'used_human': _bytes_to_human(used_disk),
                            'free_human': _bytes_to_human(free_disk),
                        }
                    else:
                        try:
                            disk = psutil.disk_usage('/')
                            data['disk'] = {
                                'total': disk.total,
                                'used': disk.used,
                                'free': disk.free,
                                'percent': round(disk.used / disk.total * 100, 2),
                                'total_human': _bytes_to_human(disk.total),
                                'used_human': _bytes_to_human(disk.used),
                                'free_human': _bytes_to_human(disk.free),
                            }
                        except Exception:
                            data['disk'] = {}
                except Exception:
                    data['disk'] = {}
                
                # 网络
                try:
                    net = psutil.net_io_counters()
                    data['network'] = {
                        'bytes_sent': net.bytes_sent,
                        'bytes_recv': net.bytes_recv,
                        'packets_sent': net.packets_sent,
                        'packets_recv': net.packets_recv,
                        'bytes_sent_human': _bytes_to_human(net.bytes_sent),
                        'bytes_recv_human': _bytes_to_human(net.bytes_recv),
                    }
                except Exception:
                    data['network'] = {}
                
                # 发送SSE事件
                try:
                    yield f"data: {json.dumps({'code': 200, 'data': data})}\n\n"
                except Exception:
                    # 客户端断开连接
                    break
                
                count += 1
                # 每3秒推送一次数据（降低服务器压力）
                time.sleep(3)
                
        except GeneratorExit:
            # 客户端断开连接
            pass
        except Exception as e:
            # 发生错误时也发送错误信息
            try:
                yield f"data: {json.dumps({'code': 500, 'msg': str(e)})}\n\n"
            except Exception:
                pass
    
    # 返回SSE响应
    response = StreamingHttpResponse(
        event_stream(),
        content_type='text/event-stream',
    )
    # 设置SSE相关的响应头
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'  # Nginx禁用缓冲
    
    return response


def _get_django_version():
    """获取 Django 版本。"""
    import django
    return django.get_version()


def _bytes_to_human(n):
    """将字节数转换为易读格式（1TB=1024GB）。"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if abs(n) < 1024.0:
            return f"{n:.2f} {unit}"
        n /= 1024.0
    return f"{n:.2f} PB"


def _get_db_info():
    """获取数据库信息。"""
    from django.db import connections

    db_info = {}
    db_settings = getattr(settings, 'DATABASES', {}).get('default', {})
    engine = db_settings.get('ENGINE', '')

    if 'sqlite' in engine:
        db_info['engine'] = 'SQLite'
        db_name = db_settings.get('NAME', '')
        if db_name and os.path.exists(db_name):
            db_info['size'] = _bytes_to_human(os.path.getsize(db_name))
        # 获取数据表数量
        try:
            with connections['default'].cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'")
                db_info['table_count'] = cursor.fetchone()[0]
        except Exception:
            pass
    elif 'postgresql' in engine:
        db_info['engine'] = 'PostgreSQL'
        try:
            with connections['default'].cursor() as cursor:
                cursor.execute("SELECT version()")
                version = cursor.fetchone()[0]
                db_info['version'] = version.split(',')[0] if version else ''
                cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public'")
                db_info['table_count'] = cursor.fetchone()[0]
        except Exception:
            pass
    elif 'mysql' in engine:
        db_info['engine'] = 'MySQL'
        try:
            with connections['default'].cursor() as cursor:
                cursor.execute("SELECT VERSION()")
                db_info['version'] = cursor.fetchone()[0]
                cursor.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()")
                db_info['table_count'] = cursor.fetchone()[0]
        except Exception:
            pass
    else:
        db_info['engine'] = engine.split('.')[-1].replace('Backend', '')

    return db_info


@csrf_exempt
def public_config(request):
    """获取公开系统配置（无需认证），用于登录页等场景。"""
    from .models import SystemConfig

    db_configs = {}
    try:
        for sc in SystemConfig.objects.all():
            db_configs[sc.key] = sc.value
    except Exception:
        pass

    settings_config = getattr(settings, 'LAYUI_CONFIG', {})

    def get_config(key, default=''):
        if key in db_configs:
            return db_configs[key]
        return settings_config.get(key, default)

    def get_url_config(key, default=''):
        # 历史数据或 settings 中可能残留危险 URL，输出前再次过滤，
        # 避免前端拼接 HTML 属性/JS 字符串时注入。
        return _safe_config_url(get_config(key, default)) or ''

    return success_response({
        'system_name': get_config('system_name', 'Django Layuix Admin'),
        'system_version': get_config('system_version', django_layuix.__version__),
        'logo_icon': get_config('logo_icon', 'layui-icon-code-circle'),
        'logo_url': get_url_config('logo_url', ''),
        'favicon_url': get_url_config('favicon_url', ''),
        'copyright': get_config('copyright', ''),
        'login_bg_type': get_config('login_bg_type', 'gradient'),
        'login_bg_value': get_config('login_bg_value', 'linear-gradient(135deg, #2d3a4b 0%, #1a1a2e 100%)'),
        'login_bg_image': get_url_config('login_bg_image', ''),
    })


@csrf_exempt
@api_login_required
def system_config(request):
    """获取系统配置：优先数据库，settings 作为回退。"""
    from .models import SystemConfig

    # 从 settings 获取默认值
    settings_config = getattr(settings, 'LAYUI_CONFIG', {})

    # 从数据库获取配置，合并到默认值上（数据库优先）
    db_configs = {}
    try:
        for sc in SystemConfig.objects.all():
            db_configs[sc.key] = sc.value
    except Exception:
        pass  # 数据库表可能还不存在

    def get_config(key, default=''):
        """优先取数据库值，其次取 settings 值，最后用默认值"""
        if key in db_configs:
            return db_configs[key]
        return settings_config.get(key, default)

    def get_url_config(key, default=''):
        """URL 字段统一过滤，拒绝历史数据/settings 中的危险 URL。"""
        return _safe_config_url(get_config(key, default)) or ''

    return success_response({
        'system_name': get_config('system_name', 'Django Layuix Admin'),
        'system_version': get_config('system_version', django_layuix.__version__),
        'system_description': get_config('system_description', ''),
        'logo_icon': get_config('logo_icon', 'layui-icon-code-circle'),
        'logo_url': get_url_config('logo_url', ''),
        'favicon_url': get_url_config('favicon_url', ''),
        'frontend_url': get_url_config('frontend_url', ''),
        'copyright': get_config('copyright', ''),
    })


@csrf_exempt
@api_login_required
def profile_update(request):
    """更新用户资料。"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    User = _get_user_model()
    body = get_request_body(request)

    user = request.user
    if hasattr(user, 'nickname'):
        if 'nickname' in body:
            user.nickname = body['nickname']
    if hasattr(user, 'phone'):
        if 'phone' in body:
            user.phone = body['phone']

    user.save()
    return success_response(msg=_('保存成功'))


@csrf_exempt
@api_login_required
def profile_password(request):
    """修改用户密码。"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    old_password = body.get('old_password', '')
    new_password = body.get('new_password', '')
    confirm_password = body.get('confirm_password', '')

    if not old_password or not new_password or not confirm_password:
        return error_response(_('请填写完整密码信息'), 400)
    if len(new_password) < 6:
        return error_response(_('新密码长度不能少于6位'), 400)
    if new_password != confirm_password:
        return error_response(_('两次密码不一致'), 400)

    user = request.user
    if not user.check_password(old_password):
        return error_response(_('原密码错误'), 400)

    user.set_password(new_password)
    user.save()
    from .token_auth import revoke_user_tokens
    revoke_user_tokens(user, reason='password_change')
    # 注意：不调用 update_session_auth_hash，让 session 失效，强制重新登录
    return success_response(msg=_('密码修改成功'))


@csrf_exempt
@api_login_required
def profile_theme(request):
    """更新用户主题偏好，同时支持新格式（'dark'/'light'）和旧版中文主题名称。"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    raw_theme = body.get('theme', 'dark')

    from .themes import normalize_theme, get_all_themes
    theme = normalize_theme(raw_theme)

    user = request.user
    if hasattr(user, 'theme'):
        user.theme = theme
        user.save(update_fields=['theme'])

    return success_response(msg=_('主题已切换'))


@csrf_exempt
@api_login_required
def available_themes(request):
    """GET /api/rbac/available-themes/ - 获取可用主题（深色/浅色/高对比度）。"""
    from .themes import get_all_themes

    themes = get_all_themes()
    data = [{'name': t['name'], 'file': t['file']} for t in themes]

    return success_response(data)


def _current_request_token_jti(request):
    """解析当前请求携带的 access token jti，用于标记当前设备。"""
    from .token_auth import verify_token

    auth_header = request.META.get('HTTP_AUTHORIZATION', '')
    token = auth_header[7:].strip() if auth_header.lower().startswith('bearer ') else ''
    token = token or request.META.get('HTTP_X_TOKEN') or ''
    if not token:
        return ''
    result = verify_token(token)
    if not result.get('valid'):
        return ''
    return str(result.get('payload', {}).get('jti') or '')


@csrf_exempt
@api_login_required
@api_permission_required('token:view')
def api_token_list(request):
    """GET /api/rbac/tokens/ - 查看当前账户的令牌及设备信息。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)

    from django.db.models import Q
    from .models import AuthToken

    queryset = AuthToken.objects.filter(user=request.user).order_by('-issued_at')
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(device__icontains=keyword)
            | Q(client_ip__icontains=keyword)
            | Q(user_agent__icontains=keyword)
            | Q(jti__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        try:
            status_value = int(status)
        except (TypeError, ValueError):
            return error_response(_('状态值无效'), 400)
        from django.utils import timezone
        now = timezone.now()
        if status_value == 1:  # 有效：未撤销且未过期
            queryset = queryset.filter(status=1, expires_at__gt=now)
        elif status_value == 2:  # 已过期：未撤销但已过有效期
            queryset = queryset.filter(status=1, expires_at__lte=now)
        elif status_value == 0:
            queryset = queryset.filter(status=0)
        else:
            return error_response(_('状态值无效'), 400)

    current_jti = _current_request_token_jti(request)

    def payload(row):
        # 数据库 status 仅表示是否撤销；实际是否有效还取决于过期时间。
        # 展示层按 (status, expires_at) 计算 display_status，避免过期仍显示"有效"。
        from django.utils import timezone
        is_expired = bool(row.status == 1 and row.expires_at and row.expires_at <= timezone.now())
        if row.status == 0:
            display_status = 0
            status_label = _('已撤销')
        elif is_expired:
            display_status = 2
            status_label = _('已过期')
        else:
            display_status = 1
            status_label = _('有效')
        return {
            'id': row.pk,
            'jti': row.jti,
            'is_current': bool(current_jti and row.jti == current_jti),
            'token_type': row.token_type,
            'status': row.status,
            'display_status': display_status,
            'is_expired': is_expired,
            'status_label': status_label,
            'device': row.device or 'Unknown',
            'client_ip': row.client_ip,
            'user_agent': row.user_agent,
            'issued_at': fmt_time(row.issued_at),
            'expires_at': fmt_time(row.expires_at),
            'last_used_at': fmt_time(row.last_used_at),
            'revoked_at': fmt_time(row.revoked_at),
        }

    return success_response(paginate_queryset(queryset, request, payload))


@csrf_exempt
@api_login_required
def api_token_revoke(request, pk):
    """POST /api/rbac/tokens/<id>/revoke/ - 撤销当前账户的指定令牌。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from django.utils import timezone
    from .models import AuthToken
    from .token_auth import _safe_cache_set, _token_cache_key

    token = AuthToken.objects.filter(pk=pk, user=request.user).first()
    if token is None:
        return error_response(_('记录不存在'), 404)
    if token.status != 1:
        return success_response(msg=_('状态已更新'))

    remaining = max(1, int((token.expires_at - timezone.now()).total_seconds()))
    refresh_jti = token.refresh_jti
    token.status = 0
    token.revoked_at = timezone.now()
    token.revoke_reason = 'user_revoke'
    token.refresh_jti = None
    token.save(update_fields=[
        'status', 'revoked_at', 'revoke_reason', 'refresh_jti', 'update_time',
    ])
    _safe_cache_set(_token_cache_key(token.jti), {
        'status': 0, 'user_id': request.user.id, 'exp': int(token.expires_at.timestamp()),
    }, remaining)
    if refresh_jti:
        _safe_cache_set(_token_cache_key(refresh_jti), {
            'status': 0, 'user_id': request.user.id,
            'exp': int(token.expires_at.timestamp()),
        }, remaining)
    return success_response(msg=_('状态已更新'))


def _merge_masked_config(old_config, new_config):
    """前端回传的脱敏占位符不覆盖数据库中已有的真实配置。"""
    if not isinstance(new_config, dict):
        return dict(old_config or {})
    if not isinstance(old_config, dict):
        old_config = {}

    def merge(old, new):
        if isinstance(new, dict) and isinstance(old, dict):
            return {key: merge(old.get(key), value) for key, value in new.items()}
        if new == '******' and old not in (None, ''):
            return old
        # headers 等字段以 JSON 字符串存储：内部敏感键被脱敏成 ******，
        # 用户仅修改其他字段时也要恢复真实值，否则密钥被覆盖丢失。
        if isinstance(new, str) and '******' in new:
            try:
                new_obj = json.loads(new)
            except (ValueError, TypeError):
                new_obj = None
            if isinstance(new_obj, dict):
                old_obj = None
                if isinstance(old, dict):
                    old_obj = old
                elif isinstance(old, str):
                    try:
                        old_obj = json.loads(old)
                    except (ValueError, TypeError):
                        old_obj = None
                if isinstance(old_obj, dict):
                    restored = {
                        k: (old_obj[k] if v == '******' and k in old_obj else v)
                        for k, v in new_obj.items()
                    }
                    return json.dumps(restored, ensure_ascii=False)
        return new

    return {key: merge(old_config.get(key), value) for key, value in new_config.items()}


def _message_channel_payload(row):
    from .models import MessageChannel
    return {
        'id': row.pk,
        'name': row.name,
        'code': row.code,
        'channel_type': row.channel_type,
        'channel_type_label': dict(MessageChannel.CHANNEL_CHOICES).get(row.channel_type, row.channel_type),
        'config': MessageChannel.mask_config(row.config),
        'template_id': row.template_id,
        'template_name': row.template.name if row.template_id else '',
        'enabled': bool(row.enabled),
        'description': row.description,
        'sort': row.sort,
        'update_time': fmt_time(row.update_time),
    }


def _message_log_payload(row):
    from .models import MessageChannel
    return {
        'id': row.pk,
        'channel_name': row.channel.name if row.channel_id else '',
        'channel_type': row.channel_type,
        'channel_type_label': dict(MessageChannel.CHANNEL_CHOICES).get(row.channel_type, row.channel_type),
        'subject': row.subject,
        'content_preview': row.content_preview,
        'recipients': row.recipients,
        'targets': row.targets,
        'template_name': row.template.name if row.template_id else '',
        'status': row.status,
        'error': row.error,
        'request_id': row.request_id,
        'cost_ms': row.cost_ms,
        'create_time': fmt_time(row.create_time),
    }


def _record_message_log(channel, subject, content, recipients, result, tenant_id=None,
                        targets='', template=None):
    from .models import MessageSendLog
    return MessageSendLog.objects.create(
        channel=channel,
        tenant_id=tenant_id,
        template=template,
        channel_type=channel.channel_type if channel else '',
        subject=str(subject or '')[:200],
        content_preview=str(content or '')[:500],
        recipients=str(recipients or '')[:500],
        targets=str(targets or '')[:500],
        status=result.get('status', 'failed'),
        error=result.get('error', ''),
        request_id=result.get('request_id', ''),
        cost_ms=int(result.get('cost_ms') or 0),
    )


@csrf_exempt
@api_login_required
@api_permission_required('message:view')
def message_channel_list(request):
    """GET /api/rbac/message/channels/ - 消息渠道列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from django.db.models import Q
    from .models import MessageChannel

    queryset = MessageChannel.objects.select_related('template').all().order_by('sort', 'id')
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    channel_type = request.GET.get('channel_type')
    if channel_type:
        queryset = queryset.filter(channel_type=channel_type)
    enabled = request.GET.get('enabled')
    if enabled in ('1', '0', 'true', 'false'):
        queryset = queryset.filter(enabled=enabled in ('1', 'true'))
    return success_response(paginate_queryset(queryset, request, _message_channel_payload))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_channel_create(request):
    """POST /api/rbac/message/channels/create/ - 新增消息渠道。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageChannel
    from .message_push import MessagePushError, validate_config

    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    channel_type = str(body.get('channel_type') or '').strip()
    valid_types = {key for key, _label in MessageChannel.CHANNEL_CHOICES}
    if not name or channel_type not in valid_types:
        return error_response(_('渠道名称或类型无效'), 400)
    code = str(body.get('code') or '').strip() or ('channel_%s' % uuid.uuid4().hex[:12])
    if MessageChannel.all_objects.filter(code=code).exists():
        return error_response(_('渠道编码已存在'), 400)
    try:
        config = validate_config(channel_type, body.get('config'))
        sort_value = int(body.get('sort') or 0)
    except MessagePushError as exc:
        return error_response(str(exc), 400)
    except (TypeError, ValueError):
        return error_response(_('排序必须是整数'), 400)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    try:
        template = _resolve_template(body.get('template_id'), tenant_id)
    except ValueError as exc:
        return error_response(str(exc), 400)
    row = MessageChannel.objects.create(
        name=name, code=code, channel_type=channel_type, config=config,
        template=template, tenant_id=tenant_id,
        enabled=body.get('enabled', True) not in (False, 0, '0', 'false'),
        description=str(body.get('description') or '')[:500],
        sort=sort_value,
    )
    return success_response(_message_channel_payload(row), msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_channel_update(request, pk):
    """POST /api/rbac/message/channels/<pk>/update/ - 更新消息渠道。"""
    if request.method not in ('POST', 'PUT', 'PATCH'):
        return error_response('Method not allowed', 405)
    from .models import MessageChannel
    from .message_push import MessagePushError, validate_config

    queryset = MessageChannel.objects.filter(pk=pk)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    row = queryset.first()
    if not row:
        return error_response(_('记录不存在'), 404)
    body = get_request_body(request)
    updated = []
    valid_types = {key for key, _label in MessageChannel.CHANNEL_CHOICES}
    old_channel_type = row.channel_type
    for field in ('name', 'description'):
        if field in body:
            setattr(row, field, str(body[field] or '')[:500])
            updated.append(field)
    if 'sort' in body:
        try:
            row.sort = int(body.get('sort') or 0)
        except (TypeError, ValueError):
            return error_response(_('排序必须是整数'), 400)
        updated.append('sort')
    if 'enabled' in body:
        row.enabled = body['enabled'] not in (False, 0, '0', 'false')
        updated.append('enabled')
    if 'template_id' in body:
        try:
            row.template = _resolve_template(body.get('template_id'), tenant_id)
        except ValueError as exc:
            return error_response(str(exc), 400)
        updated.append('template')
    if 'channel_type' in body:
        channel_type = str(body['channel_type'] or '')
        if channel_type not in valid_types:
            return error_response(_('渠道类型无效'), 400)
        row.channel_type = channel_type
        updated.append('channel_type')
    if row.channel_type != old_channel_type and 'config' not in body:
        return error_response(_('切换渠道类型时必须重新填写配置'), 400)
    if 'config' in body:
        try:
            merged = _merge_masked_config(row.config, body['config'])
            row.config = validate_config(row.channel_type, merged)
        except MessagePushError as exc:
            return error_response(str(exc), 400)
        updated.append('config')
    if updated:
        row.save(update_fields=set(updated) | {'update_time'})
    return success_response(_message_channel_payload(row), msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_channel_delete(request, pk):
    """POST /api/rbac/message/channels/<pk>/delete/ - 软删除消息渠道。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageChannel

    queryset = MessageChannel.objects.filter(pk=pk)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    row = queryset.first()
    if not row:
        return error_response(_('记录不存在'), 404)
    row.soft_delete()
    return success_response(msg=_('删除成功'))


def _message_template_payload(row):
    return {
        'id': row.pk,
        'name': row.name,
        'code': row.code,
        'template_type': row.template_type,
        'subject': row.subject,
        'content': row.content,
        'variables': row.variables or [],
        'default_values': row.default_values or {},
        'is_default': bool(row.is_default),
        'enabled': bool(row.enabled),
        'sort': row.sort,
        'update_time': fmt_time(row.update_time),
    }


def _clear_default_template(template_type, tenant_id=None, exclude_pk=None):
    """同类型同租户下只保留一个默认模板；全局模板与租户模板互不影响。"""
    from .models import MessageTemplate
    queryset = MessageTemplate.objects.filter(is_default=True, template_type=template_type)
    if tenant_id:
        # 只清本租户的默认，不动全局模板（其他租户仍依赖它兜底）
        queryset = queryset.filter(tenant_id=tenant_id)
    else:
        queryset = queryset.filter(tenant_id__isnull=True)
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    # 批量原子清除：用 update 绕过 save 的默认键维护，避免逐行递归与竞态
    from django.utils import timezone
    queryset.update(is_default=False, default_key=None, update_time=timezone.now())


def _resolve_template(template_id, tenant_id=None):
    """按 ID 解析可用模板；空 ID 返回 None（调用方决定兜底）。"""
    from .models import MessageTemplate
    if template_id in (None, '', 0, '0'):
        return None
    try:
        row = MessageTemplate.objects.filter(pk=int(template_id), enabled=True).first()
    except (TypeError, ValueError):
        raise ValueError(_('模板 ID 无效'))
    if not row:
        raise ValueError(_('模板不存在或未启用'))
    if tenant_id and row.tenant_id not in (None, tenant_id):
        raise ValueError(_('模板不存在或未启用'))
    return row


def _normalize_template_variables(body, content):
    """解析模板变量：显式 variables 优先，否则从内容 {{var}} 自动提取。"""
    import re
    raw = body.get('variables')
    if isinstance(raw, list):
        variables = [str(item).strip() for item in raw if str(item).strip()]
    elif isinstance(raw, str):
        variables = [item.strip() for item in raw.split(',') if item.strip()]
    else:
        variables = []
    if not variables:
        variables = re.findall(r'\{\{\s*(\w+)\s*\}\}', str(content or ''))
    seen = set()
    return [item for item in variables if not (item in seen or seen.add(item))]


@csrf_exempt
@api_login_required
@api_permission_required('message:view')
def message_template_list(request):
    """GET /api/rbac/message/templates/ - 消息模板列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from .models import MessageTemplate

    queryset = MessageTemplate.objects.all().order_by('sort', 'id')
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        from django.db.models import Q
        queryset = queryset.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword) | Q(subject__icontains=keyword)
        )
    return success_response(paginate_queryset(queryset, request, _message_template_payload))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_template_create(request):
    """POST /api/rbac/message/templates/create/ - 新建消息模板。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageTemplate

    body = get_request_body(request)
    name = str(body.get('name') or '').strip()
    code = str(body.get('code') or '').strip()
    subject = str(body.get('subject') or '').strip()
    content = str(body.get('content') or '').strip()
    if not name or not subject or not content:
        return error_response(_('模板名称、标题和内容均为必填'), 400)
    code = code or ('tpl_%s' % uuid.uuid4().hex[:12])
    if MessageTemplate.all_objects.filter(code=code).exists():
        return error_response(_('模板编码已存在'), 400)
    template_type = str(body.get('template_type') or 'markdown').strip()
    if template_type not in dict(MessageTemplate.TEMPLATE_TYPE_CHOICES):
        return error_response(_('模板格式无效'), 400)
    try:
        sort_value = int(body.get('sort') or 0)
    except (TypeError, ValueError):
        return error_response(_('排序必须是整数'), 400)
    raw_defaults = body.get('default_values')
    default_values = raw_defaults if isinstance(raw_defaults, dict) else {}
    is_default = body.get('is_default') in (True, 1, '1', 'true')
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    from django.db import transaction

    with transaction.atomic():
        if is_default:
            _clear_default_template(template_type, tenant_id)
        row = MessageTemplate.objects.create(
            name=name, code=code, template_type=template_type,
            subject=subject, content=content,
            variables=_normalize_template_variables(body, content),
            default_values=default_values, is_default=is_default,
            sort=sort_value,
            enabled=body.get('enabled', True) not in (False, 0, '0', 'false'),
            tenant_id=tenant_id,
        )
    return success_response(_message_template_payload(row), msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_template_update(request, pk):
    """POST /api/rbac/message/templates/<pk>/update/ - 更新消息模板。"""
    if request.method not in ('POST', 'PUT', 'PATCH'):
        return error_response('Method not allowed', 405)
    from .models import MessageTemplate

    queryset = MessageTemplate.objects.filter(pk=pk)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    row = queryset.first()
    if not row:
        return error_response(_('记录不存在'), 404)
    clear_target_type = None  # 类型切换时需清除的旧默认目标
    body = get_request_body(request)
    updated = []
    for field in ('name', 'subject', 'content'):
        if field in body:
            value = str(body[field] or '').strip()
            if not value:
                return error_response(_('模板名称、标题和内容均为必填'), 400)
            setattr(row, field, value)
            updated.append(field)
    if 'template_type' in body:
        template_type = str(body.get('template_type') or 'markdown').strip()
        if template_type not in dict(MessageTemplate.TEMPLATE_TYPE_CHOICES):
            return error_response(_('模板格式无效'), 400)
        if template_type != row.template_type and row.is_default:
            # 换类型后仍是默认：记下新类型，在最终事务内原子清除
            clear_target_type = template_type
        row.template_type = template_type
        updated.append('template_type')
    if 'variables' in body or 'content' in body:
        row.variables = _normalize_template_variables(body, row.content)
        updated.append('variables')
    if 'default_values' in body:
        raw_defaults = body.get('default_values')
        row.default_values = raw_defaults if isinstance(raw_defaults, dict) else {}
        updated.append('default_values')
    if 'is_default' in body:
        is_default = body['is_default'] in (True, 1, '1', 'true')
        row.is_default = is_default
        updated.append('is_default')
    if 'enabled' in body:
        row.enabled = body['enabled'] not in (False, 0, '0', 'false')
        updated.append('enabled')
        if not row.enabled:
            row.is_default = False
            if 'is_default' not in updated:
                updated.append('is_default')
    if 'sort' in body:
        try:
            row.sort = int(body.get('sort') or 0)
        except (TypeError, ValueError):
            return error_response(_('排序必须是整数'), 400)
        updated.append('sort')
    if updated:
        # 清除旧默认与写入新默认必须在同一事务，否则并发创建会撞 default_key 唯一键
        from django.db import transaction

        with transaction.atomic():
            if 'is_default' in updated and row.is_default:
                _clear_default_template(row.template_type, row.tenant_id, exclude_pk=row.pk)
            if clear_target_type:
                _clear_default_template(clear_target_type, row.tenant_id, exclude_pk=row.pk)
            row.save(update_fields=set(updated) | {'update_time'})
    return success_response(_message_template_payload(row), msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('message:edit')
def message_template_delete(request, pk):
    """POST /api/rbac/message/templates/<pk>/delete/ - 软删除消息模板。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageTemplate

    queryset = MessageTemplate.objects.filter(pk=pk)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    row = queryset.first()
    if not row:
        return error_response(_('记录不存在'), 404)
    row.soft_delete()
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('message:send')
def message_channel_test(request, pk):
    """POST /api/rbac/message/channels/<pk>/test/ - 渠道配置测试（真实发送）。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageChannel
    from .message_push import send_message

    queryset = MessageChannel.objects.filter(pk=pk)
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    row = queryset.first()
    if not row:
        return error_response(_('记录不存在'), 404)
    # 用渠道绑定模板的格式与内容测试，确保测试与真实发送效果一致
    template = row.template if row.template_id else None
    template_type = template.template_type if template else 'markdown'
    subject = _('消息推送测试')
    content = _('这是一条来自 django-layuix 的测试消息。')
    result = send_message(row, subject, content, template_type=template_type)
    _record_message_log(
        row, subject, content, '', result,
        tenant_id=tenant_id, targets=_('渠道测试'), template=template,
    )
    payload = _message_channel_payload(row)
    payload['test'] = result
    if not result['ok']:
        return error_response(result['error'] or _('测试失败'), 500)
    return success_response(payload, msg=_('测试完成'))


@csrf_exempt
@api_login_required
@api_permission_required('message:send')
def message_send(request):
    """POST /api/rbac/message/send/ - 向一个或多个渠道发送消息。

    channel_ids 为渠道实例列表（推送目标）；也兼容单个 channel_id / channel_code。
    """
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .models import MessageChannel, MessageTemplate
    from .message_push import send_message

    body = get_request_body(request)
    channel_id = body.get('channel_id')
    channel_code = str(body.get('channel_code') or '').strip()
    raw_ids = body.get('channel_ids')
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    queryset = MessageChannel.objects.filter(enabled=True)
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    try:
        if isinstance(raw_ids, list) and raw_ids:
            rows = list(queryset.filter(pk__in=[int(item) for item in raw_ids]))
        elif channel_id:
            rows = [queryset.filter(pk=int(channel_id)).first()]
        elif channel_code:
            rows = [queryset.filter(code=channel_code).first()]
        else:
            rows = []
    except (TypeError, ValueError):
        return error_response(_('渠道 ID 无效'), 400)
    rows = [row for row in rows if row]
    if not rows:
        return error_response(_('渠道不存在或未启用'), 404)
    if isinstance(raw_ids, list) and len(rows) != len(set(str(item) for item in raw_ids)):
        return error_response(_('部分推送目标渠道不存在或未启用'), 400)

    # 模板优先级：发送时显式指定 > 推送目标渠道绑定 > 默认模板
    explicit_template = None
    template_id = body.get('template_id')
    if template_id:
        try:
            explicit_template = _resolve_template(template_id, tenant_id)
        except ValueError as exc:
            return error_response(str(exc), 400)

    recipients = str(body.get('recipients') or '')
    targets = str(body.get('targets') or '')
    raw_context = body.get('variables')
    context = raw_context if isinstance(raw_context, dict) else {}
    raw_at = body.get('at')
    at = raw_at if isinstance(raw_at, dict) else None

    subject_input = str(body.get('subject') or '').strip()
    content_input = str(body.get('content') or '').strip()

    # 预检：请求未给内容时，至少有一个渠道模板能提供正文，否则直接报错
    if not content_input:
        has_content = explicit_template or any(
            (row.template if row.template_id else MessageTemplate.get_default_template(tenant_id=tenant_id))
            for row in rows
        )
        if not has_content:
            return error_response(_('消息内容不能为空'), 400)

    results = []
    for row in rows:
        # 每个渠道完整使用自身绑定模板的标题/正文/格式/变量默认值
        template = explicit_template or (
            row.template if row.template_id else MessageTemplate.get_default_template(tenant_id=tenant_id)
        )
        subject = subject_input or (template.subject if template else _('系统通知'))
        content = content_input or (template.content if template else '')
        if not content:
            results.append({
                'channel_id': row.pk, 'channel_name': row.name, 'ok': False,
                'status': 'failed', 'error': str(_('消息内容不能为空')),
            })
            continue
        template_type = template.template_type if template else str(body.get('template_type') or 'markdown')
        default_values = template.default_values if template else {}
        result = send_message(
            row, subject, content,
            template_type=template_type, context=context,
            at=at, default_values=default_values,
            recipients_override=recipients or None,
        )
        _record_message_log(
            row, subject, content, recipients, result,
            tenant_id=tenant_id, targets=targets or row.name, template=template,
        )
        results.append({'channel_id': row.pk, 'channel_name': row.name, **result})

    success_count = sum(1 for item in results if item.get('ok'))
    all_ok = success_count == len(results)
    payload = {'results': results, 'total': len(results), 'success': success_count}
    if success_count == 0:
        return error_response(
            _('所有渠道发送失败：%s') % (results[0].get('error') or ''), 500,
        )
    return success_response(
        payload, msg=_('发送完成') if all_ok else _('部分渠道发送失败（%s/%s）') % (success_count, len(results)),
    )


@csrf_exempt
@api_login_required
@api_permission_required('message:view')
def message_log_list(request):
    """GET /api/rbac/message/logs/ - 消息发送记录。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    from .models import MessageSendLog

    queryset = MessageSendLog.objects.select_related('channel', 'template').all().order_by('-id')
    tenant_id, denied = _message_request_tenant_id(request)
    if denied:
        return denied
    if tenant_id:
        queryset = queryset.filter(tenant_id=tenant_id)
    channel_type = request.GET.get('channel_type')
    if channel_type:
        queryset = queryset.filter(channel_type=channel_type)
    status = request.GET.get('status')
    if status:
        queryset = queryset.filter(status=status)
    return success_response(paginate_queryset(queryset, request, _message_log_payload))


@csrf_exempt
@api_login_required
def set_language(request):
    """设置用户语言偏好。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    language = body.get('language', 'zh-hans')

    if language not in ('zh-hans', 'en'):
        return error_response(_('不支持的语言'), 400)

    user = request.user
    if hasattr(user, 'language'):
        user.language = language
        user.save(update_fields=['language'])

    # Django <=5 使用 session 键；Django 6 起 LocaleMiddleware 只读取语言 Cookie
    request.session['_language'] = language
    response = success_response({'language': language}, msg=_('语言已切换'))
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        language,
        max_age=settings.LANGUAGE_COOKIE_AGE,
        path=settings.LANGUAGE_COOKIE_PATH,
        domain=getattr(settings, 'LANGUAGE_COOKIE_DOMAIN', None),
        samesite=getattr(settings, 'LANGUAGE_COOKIE_SAMESITE', None),
        secure=getattr(settings, 'LANGUAGE_COOKIE_SECURE', False),
        httponly=getattr(settings, 'LANGUAGE_COOKIE_HTTPONLY', False),
    )
    return response


@ensure_csrf_cookie
def csrf_cookie(request):
    """GET /api/rbac/csrf/ - 为静态注册页下发 CSRF 与语言 Cookie。"""
    response = success_response({
        'csrf': True,
        'csrf_cookie_name': settings.CSRF_COOKIE_NAME,
        'language_cookie_name': settings.LANGUAGE_COOKIE_NAME,
    })
    lang = request.GET.get('lang')
    if lang in ('zh-hans', 'en'):
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME, lang,
            max_age=getattr(settings, 'LANGUAGE_COOKIE_AGE', None),
            samesite=getattr(settings, 'LANGUAGE_COOKIE_SAMESITE', None),
            secure=getattr(settings, 'LANGUAGE_COOKIE_SECURE', False),
            httponly=getattr(settings, 'LANGUAGE_COOKIE_HTTPONLY', False),
        )
    return response


def register(request):
    """POST /api/rbac/register/ - 用户注册（默认关闭）"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    # 注册开关：后台「系统配置」优先，settings.LAYUI_ALLOW_REGISTRATION 兜底。
    # 值经 as_bool 解析，兼容历史数据 1/true/True/yes/on/是/启用 等写法。
    allow_registration = getattr(settings, 'LAYUI_ALLOW_REGISTRATION', False)
    try:
        from .defaults import as_bool, resolve_config_value
        from .models import SystemConfig

        row = SystemConfig.objects.filter(key='allow_registration').first()
        if row:
            allow_registration = resolve_config_value(
                allow_registration, row.value, row.is_default,
            )
        allow_registration = as_bool(allow_registration, False)
    except Exception:
        allow_registration = as_bool(allow_registration, False)
    if not allow_registration:
        return error_response(_('注册功能未开放'), 403)

    User = _get_user_model()
    body = get_request_body(request)

    username = str(body.get('username', '') or '').strip()
    password = body.get('password', '')
    email = str(body.get('email', '') or '').strip()

    if not username:
        return error_response(_('用户名不能为空'), 400)
    if len(username) < 3 or len(username) > 20:
        return error_response(_('用户名长度必须在3-20个字符之间'), 400)
    if email and not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
        return error_response(_('请输入有效的邮箱地址'), 400)
    if username.lower() in {'admin', 'root', 'superuser'}:
        return error_response(_('该用户名为系统保留名称'), 400)
    if not password:
        return error_response(_('密码不能为空'), 400)
    if len(password) < 6:
        return error_response(_('密码长度不能少于6位'), 400)
    if User.objects.filter(username=username).exists():
        return error_response(_('用户名已存在'), 400)

    user = User.objects.create_user(
        username=username,
        password=password,
        email=email,
        is_active=True,
        is_staff=False,
        is_superuser=False
    )

    # 自动绑定注册用户角色
    from .models import Role
    try:
        registered_role = Role.objects.get(code='registered')
        user.roles.add(registered_role)
    except Role.DoesNotExist:
        pass

    return success_response(msg=_('注册成功'))


@csrf_exempt
def api_login(request):
    """API login - 支持Session和Token双认证"""
    from django.contrib.auth import authenticate, login as django_login
    from .token_auth import generate_token_pair

    from django.utils.http import url_has_allowed_host_and_scheme
    from django.conf import settings as django_settings
    from django.core.cache import cache
    import hashlib

    body = get_request_body(request)
    username = str(body.get('username', '') or '').strip()
    password = body.get('password', '')
    next_url = body.get('next') or '/admin/'
    # 防止开放重定向：next 必须是本站相对路径或显式允许的主机
    allowed_hosts = {request.get_host()} | set(getattr(django_settings, 'ALLOWED_HOSTS', []))
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts=allowed_hosts, require_https=request.is_secure()
    ):
        next_url = '/admin/'

    if not username or not password:
        return error_response(_('请输入用户名和密码'), 400)

    # 登录失败限流：按 IP+用户名计数，防止在线爆破/撞库
    throttle_enabled = getattr(django_settings, 'LAYUIX_LOGIN_THROTTLE', True)
    max_attempts = int(getattr(django_settings, 'LAYUIX_LOGIN_MAX_ATTEMPTS', 5))
    lock_seconds = int(getattr(django_settings, 'LAYUIX_LOGIN_LOCK_SECONDS', 300))
    # 反代/NAT 下 REMOTE_ADDR 可能是代理 IP，所有用户共享会导致跨用户 429。
    # 显式信任 X-Forwarded-For 时才取其首段；默认只用 REMOTE_ADDR。
    if getattr(django_settings, 'LAYUIX_TRUST_X_FORWARDED_FOR', False):
        forwarded = str(request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
        client_ip = forwarded or request.META.get('REMOTE_ADDR', 'unknown')
    else:
        client_ip = request.META.get('REMOTE_ADDR', 'unknown')
    raw_key = 'login-fail:%s:%s' % (client_ip, username.lower())
    throttle_key = 'layui:' + hashlib.sha256(raw_key.encode('utf-8')).hexdigest()[:32]
    if throttle_enabled:
        try:
            attempts = cache.get(throttle_key, 0)
        except Exception:
            # 缓存后端故障时降级为不限流，避免登录整体 500
            attempts = 0
        if attempts >= max_attempts:
            return error_response(
                _('登录失败次数过多，请 %d 秒后重试') % lock_seconds, 429,
            )

    user = authenticate(request, username=username, password=password)
    if user is None:
        if throttle_enabled:
            try:
                cache.incr(throttle_key)
            except ValueError:
                try:
                    cache.set(throttle_key, 1, lock_seconds)
                except Exception:
                    pass
            except Exception:
                pass
        return error_response(_('用户名或密码错误'), 401)

    if not user.is_active:
        return error_response(_('用户已被禁用'), 403)

    if throttle_enabled:
        try:
            cache.delete(throttle_key)
        except Exception:
            pass

    # Django Session登录（保持兼容）
    django_login(request, user)
    
    # 生成标准 JWT 令牌对（用于 SSE / 前后端分离客户端）
    pair = generate_token_pair(user, request=request)

    return success_response(
        msg='登录成功',
        data={
            'next': next_url,
            'token': pair['access_token'],
            'access_token': pair['access_token'],
            'refresh_token': pair['refresh_token'],
            'token_type': pair['token_type'],
            'expires_in': pair['expires_in'],
            'refresh_expires_in': pair['refresh_expires_in'],
            'user': {
                'id': user.id,
                'username': user.username,
                'nickname': user.nickname if hasattr(user, 'nickname') else '',
            }
        }
    )


@csrf_exempt
def api_token_refresh(request):
    """POST /api/rbac/token/refresh/ - 使用 refresh token 换取新的令牌对。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    refresh_token = str(body.get('refresh_token') or '').strip()
    if not refresh_token:
        return error_response(_('刷新令牌不能为空'), 400)

    from .token_auth import rotate_refresh_token

    result = rotate_refresh_token(refresh_token, request=request)
    if not result.get('valid'):
        return error_response(_('刷新令牌无效或已过期'), 401)

    return success_response(data={
        'token': result['access_token'],
        'access_token': result['access_token'],
        'refresh_token': result['refresh_token'],
        'token_type': result['token_type'],
        'expires_in': result['expires_in'],
        'refresh_expires_in': result['refresh_expires_in'],
    })


@csrf_exempt
@api_login_required
def logout(request):
    """AJAX 登出：清除会话、撤销当前令牌并返回成功。"""
    from django.contrib.auth import logout as django_logout

    from .token_auth import revoke_token

    auth_header = request.META.get('HTTP_AUTHORIZATION', '')
    token = ''
    if auth_header.lower().startswith('bearer '):
        token = auth_header[7:].strip()
    if not token:
        token = request.META.get('HTTP_X_TOKEN') or ''
    if token:
        revoke_token(token, reason='logout', user=request.user)
    django_logout(request)
    return success_response(msg=_('已退出登录'))


@csrf_exempt
@api_login_required
def api_token_issue(request):
    """POST /api/rbac/token/issue/ - 已登录会话换取新 Token。

    用于旧版本升级后浏览器没有本地 Token，或 Token 过期但 Session 仍有效的场景。
    仍受同源 Origin/Referer 中间件保护，不对外公开。
    """
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .token_auth import generate_token_pair

    pair = generate_token_pair(request.user, request=request)
    return success_response({
        'token': pair['access_token'],
        'access_token': pair['access_token'],
        'refresh_token': pair['refresh_token'],
        'token_type': pair['token_type'],
        'expires_in': pair['expires_in'],
        'refresh_expires_in': pair['refresh_expires_in'],
    }, msg=_('Token 已刷新'))


@csrf_exempt
@api_login_required
@api_permission_required('dashboard:view')
def stats_data(request):
    """获取仪表盘统计数据。"""
    from .models import Menu, Role, OperationLog

    User = _get_user_model()

    data = {
        'user_count': User.objects.count(),
        'role_count': Role.objects.count(),
        'menu_count': Menu.objects.filter(menu_type__in=[1, 2]).count(),
        'log_count': OperationLog.objects.count(),
    }

    return success_response(data)


# ==================== 菜单 CRUD ====================


def _read_menu_import_content(request):
    """读取菜单 JSON 文本：支持 JSON body 的 content 或 multipart 的 file 字段。"""
    if request.method != 'POST':
        return None, error_response('Method not allowed', 405)

    upload = request.FILES.get('file')
    if upload is not None:
        file_name = getattr(upload, 'name', '') or ''
        if not file_name.lower().endswith('.json'):
            return None, error_response(_('仅支持 .json 文件'), 400)
        try:
            raw = upload.read()
        except (OSError, ValueError) as exc:
            return None, error_response(_('读取菜单文件失败：%s') % exc, 400)
        if isinstance(raw, bytes):
            try:
                content = raw.decode('utf-8-sig')
            except UnicodeDecodeError as exc:
                return None, error_response(_('菜单文件不是有效的 UTF-8 文本：%s') % exc, 400)
        else:
            content = str(raw)
        return content, None

    body = get_request_body(request)
    if not isinstance(body, dict):
        return None, error_response(_('请求体必须是包含 content 的 JSON 对象'), 400)
    content = body.get('content')
    if content is None:
        return None, error_response(_('缺少 content 字段'), 400)
    if not isinstance(content, (str, bytes)):
        return None, error_response(_('content 必须是 JSON 文本'), 400)
    return content, None


def _parse_menu_import_payload(request):
    """解析请求中的菜单 JSON；所有校验失败统一返回 400 中文错误。"""
    content, error = _read_menu_import_content(request)
    if error is not None:
        return None, error
    try:
        return parse_declarative_menus_content(content), None
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        return None, error_response(_('菜单 JSON 校验失败：%s') % exc, 400)


def _build_menu_import_summary(data):
    """复用 dry-run 命令的树构建逻辑，保证 API 与命令行摘要结构一致。"""
    from django_layuix.management.commands.menu_dry_run import Command as MenuDryRunCommand

    return MenuDryRunCommand()._build_tree(data['menus'], data['buttons'])


@csrf_exempt
@api_login_required
@api_permission_required('menu:edit')
def menu_import_preview(request):
    """POST /admin/api/rbac/menus/import/preview/ - 只校验并预览 JSON 声明，不写库。"""
    data, error = _parse_menu_import_payload(request)
    if error is not None:
        return error

    tree, unmatched_buttons = _build_menu_import_summary(data)
    return success_response({
        'menu_count': len(data['menus']),
        'button_count': len(data['buttons']),
        'menus': data['menus'],
        'buttons': data['buttons'],
        'tree': tree,
        'unmatched_buttons': unmatched_buttons,
    })


@csrf_exempt
@api_login_required
@api_permission_required('menu:edit')
def menu_import(request):
    """POST /admin/api/rbac/menus/import/ - 按 skip_existing 语义创建缺失的菜单与按钮。"""
    data, error = _parse_menu_import_payload(request)
    if error is not None:
        return error

    from .models import Menu
    from .menu_registry import register_menus

    before_names = set(Menu.objects.values_list('name', flat=True))
    register_menus(
        menus_data=data['menus'],
        buttons_data=data['buttons'],
        skip_existing=True,
    )
    after_names = set(Menu.objects.values_list('name', flat=True))
    created_names = after_names - before_names

    declared_menus = {menu[0] for menu in data['menus']}
    declared_buttons = {button[0] for button in data['buttons']}
    created_menus = len(declared_menus & created_names)
    created_buttons = len(declared_buttons & created_names)

    return success_response({
        'created_menus': created_menus,
        'skipped_menus': len(declared_menus) - created_menus,
        'created_buttons': created_buttons,
        'skipped_buttons': len(declared_buttons) - created_buttons,
        'menu_count': len(data['menus']),
        'button_count': len(data['buttons']),
    }, msg=_('导入成功'))


@csrf_exempt
@api_login_required
@api_permission_required('menu:view')
def menu_tree(request):
    """GET /api/rbac/menus/tree/ - 获取菜单树；权限目录默认可通过 exclude_catalog=1 隐藏"""
    from .models import Menu

    menus = Menu.objects.all().order_by('sort', 'id')
    if request.GET.get('exclude_catalog') == '1':
        button_root = Menu.objects.filter(
            name='按钮权限目录', plugin_key='permission_catalog'
        ).first()
        if button_root:
            button_ids = {button_root.pk}
            frontier = [button_root.pk]
            while frontier:
                children = list(Menu.objects.filter(parent_id__in=frontier).values_list('id', flat=True))
                children = [pk for pk in children if pk not in button_ids]
                button_ids.update(children)
                frontier = children

            business_codes = set(Menu.objects.exclude(
                pk__in=button_ids
            ).exclude(permission='').values_list('permission', flat=True))
            keep_codes = set()
            raw_keep_ids = request.GET.get('keep_ids', '')
            if raw_keep_ids:
                try:
                    keep_ids = {
                        int(item) for item in raw_keep_ids.split(',') if item.strip()
                    }
                except (TypeError, ValueError):
                    keep_ids = set()
                keep_codes = set(Menu.objects.filter(
                    pk__in=keep_ids
                ).exclude(permission='').values_list('permission', flat=True))
            button_rows = list(Menu.objects.filter(pk__in=button_ids))
            duplicate_ids = {
                row.pk for row in button_rows
                if row.permission and row.permission in business_codes
                and row.permission not in keep_codes
            }
            kept_button_ids = button_ids - duplicate_ids
            if kept_button_ids == {button_root.pk}:
                menus = menus.exclude(pk__in=button_ids)
            else:
                menus = menus.exclude(pk__in=duplicate_ids)
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        from django.db.models import Q
        matched = menus.filter(
            Q(name__icontains=keyword)
            | Q(name_en__icontains=keyword)
            | Q(name_zh_hans__icontains=keyword)
            | Q(permission__icontains=keyword)
            | Q(path__icontains=keyword)
            | Q(component__icontains=keyword)
        )
        rows = list(menus)
        by_id = {row.pk: row for row in rows}
        keep_ids = set(matched.values_list('pk', flat=True))
        for matched_id in list(keep_ids):
            current = by_id.get(matched_id)
            seen = set()
            while current and current.parent_id and current.parent_id not in seen:
                seen.add(current.parent_id)
                keep_ids.add(current.parent_id)
                current = by_id.get(current.parent_id)
        menus = [row for row in rows if row.pk in keep_ids]
    menu_list = []
    for m in menus:
        menu_list.append({
            'id': m.id,
            'parent_id': m.parent_id,
            'name': m.name,
            'name_en': m.name_en,
            'name_zh_hans': m.name_zh_hans,
            'icon': m.icon,
            'path': m.path,
            'component': m.component,
            'menu_type': m.menu_type,
            'menu_type_display': m.get_menu_type_display(),
            'permission': m.permission,
            'sort': m.sort,
            'visible': m.visible,
            'status': m.status,
            'backend_visible': m.backend_visible,
            'frontend_visible': m.frontend_visible,
            'create_time': fmt_time(m.create_time),
            'update_time': fmt_time(m.update_time),
        })

    tree = _build_menu_tree(menu_list)
    return success_response(tree)


@csrf_exempt
@api_login_required
def frontend_menu_tree(request):
    """GET /api/rbac/menus/frontend/ - 获取前台菜单树（只返回 frontend_visible=True 的菜单）"""
    menus = _get_frontend_menus(request.user)
    return success_response(menus)


@csrf_exempt
@api_login_required
@api_permission_required('menu:view')
def menu_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/menus/<id>/ - 菜单详情/更新/删除"""
    from .models import Menu

    try:
        menu = Menu.objects.get(pk=pk)
    except Menu.DoesNotExist:
        return error_response(_('菜单不存在'), 404)

    if request.method == 'GET':
        data = {
            'id': menu.id,
            'parent_id': menu.parent_id,
            'name': menu.name,
            'name_en': menu.name_en,
            'name_zh_hans': menu.name_zh_hans,
            'icon': menu.icon,
            'path': menu.path,
            'component': menu.component,
            'menu_type': menu.menu_type,
            'menu_type_display': menu.get_menu_type_display(),
            'permission': menu.permission,
            'sort': menu.sort,
            'visible': menu.visible,
            'status': menu.status,
            'backend_visible': menu.backend_visible,
            'frontend_visible': menu.frontend_visible,
            'create_time': fmt_time(menu.create_time),
            'update_time': fmt_time(menu.update_time),
        }
        return success_response(data)

    elif request.method == 'PUT':
        if not request.user.has_perm('menu:edit'):
            return error_response(_('无权限'), 403)
        body = get_request_body(request)
        if 'name' in body:
            menu.name = body['name']
        if 'name_en' in body:
            menu.name_en = body['name_en']
        if 'name_zh_hans' in body:
            menu.name_zh_hans = body['name_zh_hans']
        if 'parent_id' in body:
            parent_id = body['parent_id'] if body['parent_id'] else None
            if not _validate_menu_parent(menu.pk, parent_id):
                return error_response(_('上级菜单不能形成循环'), 400)
            menu.parent_id = parent_id
        if 'icon' in body:
            menu.icon = body['icon']
        if 'path' in body:
            menu.path = body['path']
        if 'component' in body:
            menu.component = body['component']
        if 'menu_type' in body:
            menu.menu_type = int(body['menu_type'])
        if 'permission' in body:
            menu.permission = body['permission']
        if 'sort' in body:
            menu.sort = int(body['sort'])
        if 'visible' in body:
            menu.visible = bool(body['visible'])
        if 'status' in body:
            menu.status = bool(body['status'])
        if 'backend_visible' in body:
            menu.backend_visible = bool(body['backend_visible'])
        if 'frontend_visible' in body:
            menu.frontend_visible = bool(body['frontend_visible'])
        menu.save()
        return success_response(msg=_('更新成功'))

    elif request.method == 'DELETE':
        if not request.user.has_perm('menu:delete'):
            return error_response(_('无权限'), 403)
        # 检查是否有子菜单
        if Menu.objects.filter(parent_id=pk).exists():
            return error_response(_('该菜单下有子菜单，无法删除'), 400)
        menu.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_required('menu:add')
def menu_create(request):
    """POST /api/rbac/menus/ - 创建菜单"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from .models import Menu

    body = get_request_body(request)
    name = str(body.get('name', '') or '').strip()
    if not name:
        return error_response(_('菜单名称不能为空'), 400)

    parent_id = body.get('parent_id')
    if not _validate_menu_parent(None, parent_id):
        return error_response(_('上级菜单不存在'), 400)
    menu = Menu(
        name=name,
        name_en=body.get('name_en', ''),
        name_zh_hans=body.get('name_zh_hans', ''),
        parent_id=parent_id if parent_id else None,
        icon=body.get('icon', 'layui-icon-app'),
        path=body.get('path', ''),
        component=body.get('component', ''),
        menu_type=int(body.get('menu_type', 2)),
        permission=body.get('permission', ''),
        sort=_safe_int(body.get('sort', 0), 0),
        visible=bool(body.get('visible', True)),
        status=bool(body.get('status', True)),
        backend_visible=bool(body.get('backend_visible', True)),
        frontend_visible=bool(body.get('frontend_visible', True)),
    )
    menu.save()
    return success_response({'id': menu.id}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('menu:edit')
def menu_generate_permissions(request, pk):
    """POST /api/rbac/menus/<pk>/generate-permissions/ - 自动生成按钮权限"""
    from .button_generator import generate_menu_buttons
    from .models import Menu

    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    menu = Menu.objects.filter(pk=pk).first()
    if not menu:
        return error_response(_('菜单不存在'), 404)
    if menu.menu_type not in (1, 2):
        return error_response(_('只能为目录或菜单生成按钮权限'), 400)
    body = get_request_body(request)
    result = generate_menu_buttons(
        menu,
        body.get('actions') or [],
        replace=bool(body.get('replace', True)),
        actor=request.user,
    )
    return success_response(result, msg=_('按钮权限已生成'))


# ==================== 角色 CRUD ====================

def _role_payload(role):
    parent_ids = list(role.parent_roles.values_list('id', flat=True))
    children_ids = sorted(set(
        list(role.children.values_list('id', flat=True)) +
        list(role.child_roles.values_list('id', flat=True))
    ))
    return {
        'id': role.id,
        'name': role.name,
        'code': role.code,
        'description': role.description,
        'is_system': role.is_system,
        'status': role.status,
        'menu_ids': list(role.menus.values_list('id', flat=True)),
        'parent_ids': parent_ids,
        'parent_id': role.parent_id or (parent_ids[0] if parent_ids else None),
        'children_ids': children_ids,
        'max_users': role.max_users,
        'scope_node': role.scope_node,
        'scope_depth': role.scope_depth,
        'create_time': fmt_time(role.create_time),
        'update_time': fmt_time(role.update_time),
    }


@csrf_exempt
@api_login_required
@api_permission_required('role:view')
@field_whitelisted('rbac.Role')
def role_list(request):
    """GET /api/rbac/roles/ - 角色列表"""
    from .models import Role

    from django.db.models import Q

    roles = Role.objects.prefetch_related(
        'parent_roles', 'children', 'child_roles', 'menus'
    ).order_by('id')
    roles, denied = _guard_runtime_queryset(request, roles, 'rbac.Role', 'view')
    if denied:
        return denied
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        roles = roles.filter(
            Q(name__icontains=keyword) | Q(code__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    page_raw = request.GET.get('page')
    if page_raw is None:
        return success_response([_role_payload(role) for role in roles])
    try:
        page = int(page_raw)
        page_size = int(request.GET.get('page_size') or get_int_setting(
            'LAYUIX_ROLE_PAGE_SIZE_DEFAULT', 20
        ))
    except (TypeError, ValueError):
        return error_response(_('分页参数必须是整数'), 400)
    if (page < 1
            or page_size < get_int_setting('LAYUIX_ROLE_PAGE_SIZE_MIN', 10)
            or page_size > get_int_setting('LAYUIX_ROLE_PAGE_SIZE_MAX', 200)):
        return error_response(_('分页参数超出范围'), 400)
    total = roles.count()
    start = (page - 1) * page_size
    payload = [_role_payload(role) for role in roles[start:start + page_size]]
    return success_response({
        'list': payload,
        'total': total,
        'page': page,
        'page_size': page_size,
    })


@csrf_exempt
@api_login_required
@api_permission_required('role:view')
def role_effective_permissions(request, pk):
    """GET /api/rbac/roles/<id>/effective_permissions/ - 自有与继承权限来源"""
    from .engine import effective_permissions_for_role
    data = effective_permissions_for_role(pk)
    if data is None:
        return error_response(_('角色不存在'), 404)
    return success_response(data)


@csrf_exempt
@api_login_required
@api_permission_required('role:view')
@field_whitelisted('rbac.Role')
def role_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/roles/<id>/ - 角色详情/更新/删除"""
    from .models import Role

    try:
        role = Role.objects.get(pk=pk)
    except Role.DoesNotExist:
        return error_response(_('角色不存在'), 404)

    if request.method == 'GET':
        return success_response(_role_payload(role))

    elif request.method == 'PUT':
        if not request.user.has_perm('role:edit'):
            return error_response(_('无权限'), 403)
        from django.db import IntegrityError, transaction

        from .engine import (
            RbacConstraintError, validate_assignable_menus, validate_role_parents,
        )
        body = get_request_body(request)
        if 'name' in body:
            role.name = body['name']
        if 'code' in body:
            role.code = body['code']
        if 'description' in body:
            role.description = body['description']
        if 'status' in body:
            parsed_status = parse_bool_value(body['status'])
            if parsed_status is None:
                return error_response(_('状态值无效'), 400)
            role.status = parsed_status
        if 'max_users' in body:
            try:
                role.max_users = int(body['max_users']) or None
            except (TypeError, ValueError):
                return error_response(_('人数上限必须是整数'), 400)
        if 'scope_node' in body:
            from .models import ScopeNode

            scope_code = str(body['scope_node'] or '').strip()[:100]
            if scope_code and not ScopeNode.objects.filter(
                code=scope_code, is_active=True
            ).exists():
                return error_response(_('数据作用域节点不存在或已停用'), 400)
            role.scope_node = scope_code
        if 'scope_depth' in body:
            try:
                role.scope_depth = max(0, int(body['scope_depth'] or 0))
            except (TypeError, ValueError):
                return error_response(_('作用域层数必须是非负整数'), 400)

        parent_ids_payload = body.get('parent_ids')
        if 'parent_id' in body:
            raw_parent = body['parent_id']
            try:
                parent_id = int(raw_parent) if raw_parent else None
            except (TypeError, ValueError):
                return error_response(_('上级角色必须是整数'), 400)
            if parent_id == role.pk:
                return error_response(_('上级角色不能是自身'), 400)
            try:
                parent_ids_payload = validate_role_parents(
                    role.id, [parent_id] if parent_id else []
                )
            except RbacConstraintError as e:
                return error_response(e.message, 400)
            role.parent_id = parent_id

        assignable = None
        if 'menu_ids' in body:
            try:
                assignable = validate_assignable_menus(body['menu_ids'])
            except RbacConstraintError as e:
                return error_response(e.message, 400)

        try:
            with transaction.atomic():
                role.save()
                if assignable is not None:
                    role.menus.set(assignable)
                if parent_ids_payload is not None:
                    parents = validate_role_parents(role.id, parent_ids_payload)
                    role.parent_roles.set(parents)
                    if 'parent_id' not in body:
                        role.parent = Role.objects.filter(id__in=parents).order_by('id').first()
                        role.save(update_fields=['parent'])
        except IntegrityError:
            return error_response(_('角色编码已存在'), 400)
        except RbacConstraintError as e:
            return error_response(e.message, 400)
        return success_response(msg=_('更新成功'))

    elif request.method == 'DELETE':
        if not request.user.has_perm('role:delete'):
            return error_response(_('无权限'), 403)
        if role.is_system:
            return error_response(_('系统内置角色无法删除'), 400)
        role.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def role_toggle_status(request, pk):
    """POST /api/rbac/roles/<pk>/status/ - 启用或停用角色。"""
    from .models import Role

    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    role = Role.objects.filter(pk=pk).first()
    if role is None:
        return error_response(_('角色不存在'), 404)
    if role.is_system:
        return error_response(_('系统内置角色不能修改状态'), 400)
    body = get_request_body(request)
    if 'status' not in body:
        return error_response(_('缺少目标状态'), 400)
    desired = parse_bool_value(body.get('status'))
    if desired is None:
        return error_response(_('状态值无效'), 400)
    role.status = desired
    role.save(update_fields=['status'])
    return success_response(
        {'id': role.pk, 'status': role.status},
        msg='角色已启用' if role.status else '角色已停用',
    )


@csrf_exempt
@api_login_required
@api_permission_required('role:delete')
def role_batch_delete(request):
    """POST /api/rbac/roles/batch-delete/ - 批量删除角色。"""
    from django.db import transaction

    from .models import Role

    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    ids = body.get('ids') or []
    if isinstance(ids, str):
        ids = [item for item in ids.split(',') if item]
    if not isinstance(ids, list) or not ids:
        return error_response(_('请选择要删除的角色'), 400)
    try:
        role_ids = sorted(set(int(item) for item in ids))
    except (TypeError, ValueError):
        return error_response(_('角色 ID 格式错误'), 400)
    with transaction.atomic():
        roles = list(Role.objects.filter(id__in=role_ids))
        if len(roles) != len(role_ids):
            return error_response(_('部分角色不存在'), 404)
        system_names = [role.name for role in roles if role.is_system]
        if system_names:
            return error_response(_('系统内置角色不能删除：%s') % '、'.join(system_names), 400)
        deleted = Role.objects.filter(id__in=role_ids).delete()[0]
    return success_response({
        'requested': len(ids),
        'deleted': len(role_ids),
        'cascade_objects': deleted,
    }, msg='角色已删除')


@csrf_exempt
@api_login_required
@api_permission_required('role:add')
def role_create(request):
    """POST /api/rbac/roles/create/ - 创建角色"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from .models import Role, Menu

    body = get_request_body(request)
    name = str(body.get('name', '') or '').strip()
    code = str(body.get('code', '') or '').strip()
    if not name:
        return error_response(_('角色名称不能为空'), 400)
    if not code:
        return error_response(_('角色编码不能为空'), 400)
    if Role.objects.filter(code=code).exists():
        return error_response(_('角色编码已存在'), 400)

    from .engine import RbacConstraintError, validate_role_parents
    try:
        max_users = int(body.get('max_users') or 0) or None
        scope_depth = max(0, int(body.get('scope_depth') or 0))
    except (TypeError, ValueError):
        return error_response(_('人数上限/作用域层数必须是整数'), 400)

    parent_ids_payload = body.get('parent_ids')
    parent_id = None
    if 'parent_id' in body:
        raw_parent = body['parent_id']
        try:
            parent_id = int(raw_parent) if raw_parent else None
        except (TypeError, ValueError):
            return error_response(_('上级角色必须是整数'), 400)
        parent_ids_payload = [parent_id] if parent_id else []

    role = Role(
        name=name,
        code=code,
        description=body.get('description', ''),
        status=bool(body.get('status', True)),
        max_users=max_users,
        scope_node=str(body.get('scope_node') or '')[:100],
        scope_depth=scope_depth,
        parent_id=parent_id,
    )

    from django.db import IntegrityError, transaction

    from .engine import validate_assignable_menus

    try:
        with transaction.atomic():
            role.save()
            if parent_ids_payload is not None:
                parents = validate_role_parents(role.id, parent_ids_payload)
                role.parent_roles.set(parents)
                if 'parent_id' not in body:
                    role.parent = Role.objects.filter(id__in=parents).order_by('id').first()
                    role.save(update_fields=['parent'])

            if 'menu_ids' in body and body['menu_ids']:
                role.menus.set(validate_assignable_menus(body['menu_ids']))
            else:
                from .models import Menu
                default_menus = Menu.objects.filter(
                    permission__in=['profile:view', 'profile:edit']
                ) | Menu.objects.filter(
                    path__icontains='/profile'
                )
                if default_menus.exists():
                    role.menus.set(default_menus)
                else:
                    profile_menu = Menu.objects.filter(
                        menu_type=2,
                        path__icontains='profile'
                    ).first()
                    if profile_menu:
                        role.menus.set([profile_menu.id])
    except IntegrityError:
        return error_response(_('角色编码已存在'), 400)
    except RbacConstraintError as e:
        return error_response(e.message, 400)

    return success_response({'id': role.id}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('role:copy')
def role_copy(request, pk):
    """POST /api/rbac/roles/<id>/copy/ - 复制角色"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from django.db import IntegrityError, transaction

    from .engine import (
        RbacConstraintError, is_full_access, validate_assignable_menus,
        validate_role_parents, visible_menu_queryset,
    )
    from .models import Role

    try:
        role = Role.objects.get(pk=pk)
    except Role.DoesNotExist:
        return error_response(_('角色不存在'), 404)
    if role.is_system:
        return error_response(_('系统内置角色不能复制'), 400)

    body = get_request_body(request)
    new_name = str(body.get('name') or f'{role.name}_copy').strip()
    new_code = str(body.get('code') or f'{role.code}_copy').strip()
    if not new_name or not new_code:
        return error_response(_('角色名称和编码不能为空'), 400)
    if Role.objects.filter(code=new_code).exists() or Role.objects.filter(name=new_name).exists():
        return error_response(_('角色名称或编码已存在'), 400)

    full_access = is_full_access(request.user)
    try:
        menu_ids = validate_assignable_menus(list(role.menus.values_list('id', flat=True)))
        if not full_access:
            allowed_menu_ids = set(visible_menu_queryset(request.user).values_list('id', flat=True))
            menu_ids = [item for item in menu_ids if item in allowed_menu_ids]
        parent_ids = list(role.parent_roles.values_list('id', flat=True)) if full_access else []
        validate_role_parents(0, parent_ids)
    except RbacConstraintError as error:
        return error_response(error.message, 400)

    try:
        with transaction.atomic():
            new_role = Role.objects.create(
                name=new_name,
                code=new_code,
                description=role.description,
                status=role.status,
                max_users=role.max_users,
                parent=role.parent if full_access else None,
                scope_node=role.scope_node,
                scope_depth=role.scope_depth,
            )
            new_role.menus.set(menu_ids)
            new_role.parent_roles.set(parent_ids)
    except IntegrityError:
        return error_response(_('角色名称或编码已存在'), 400)
    except RbacConstraintError as error:
        return error_response(error.message, 400)
    return success_response({'id': new_role.id}, msg=_('复制成功'))


# ==================== 用户 CRUD ====================

@csrf_exempt
@api_login_required
@api_permission_required('user:view')
@field_whitelisted('rbac.User')
def user_list(request):
    """GET /api/rbac/users/ - 用户列表"""
    from django.db.models import Q

    User = _get_user_model()

    users = User.objects.all()
    if hasattr(User, 'department'):
        users = users.select_related('department', 'position')
    if hasattr(User, 'positions'):
        users = users.prefetch_related('positions')
    users = users.order_by('-id')
    users, denied = _guard_runtime_queryset(request, users, 'rbac.User', 'view')
    if denied:
        return denied

    # keyword 过滤（username/nickname/email/phone 模糊搜索）
    keyword = request.GET.get('keyword', '').strip()
    if keyword:
        q = Q(username__icontains=keyword)
        if hasattr(User, 'nickname'):
            q |= Q(nickname__icontains=keyword)
        if hasattr(User, 'phone'):
            q |= Q(phone__icontains=keyword)
        q |= Q(email__icontains=keyword)
        users = users.filter(q)

    # is_active 过滤
    is_active = request.GET.get('is_active', '').strip()
    if is_active.lower() in ('true', 'false'):
        users = users.filter(is_active=(is_active.lower() == 'true'))

    total = users.count()

    # 分页支持
    try:
        page = int(request.GET.get('page', 1))
    except (ValueError, TypeError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size', get_default_page_size()))
    except (ValueError, TypeError):
        page_size = get_default_page_size()

    page_size = max(1, min(page_size, get_max_page_size()))
    offset = (page - 1) * page_size
    users = users[offset:offset + page_size]

    from .models import PositionAssignment
    start_dates = {}
    for row in PositionAssignment.objects.filter(
        user_id__in=[u.pk for u in users], end_date__isnull=True
    ).order_by('user_id', '-start_date').values('user_id', 'start_date'):
        start_dates.setdefault(
            row['user_id'], row['start_date'].isoformat() if row['start_date'] else ''
        )

    data = []
    for u in users:
        roles = []
        if hasattr(u, 'roles'):
            roles = [{'id': r.id, 'name': r.name, 'code': r.code} for r in u.roles.all()]
        user_positions = list(u.positions.all()) if hasattr(u, 'positions') else []
        primary_position = getattr(u, 'position', None)
        if primary_position and all(item.pk != primary_position.pk for item in user_positions):
            user_positions.insert(0, primary_position)
        own_start_date = getattr(u, 'position_start_date', None)
        start_date = (
            own_start_date.isoformat() if own_start_date
            else start_dates.get(u.pk, '')
        )
        data.append({
            'id': u.id,
            'username': u.username,
            'nickname': getattr(u, 'nickname', '') or '',
            'phone': getattr(u, 'phone', ''),
            'email': getattr(u, 'email', ''),
            'avatar': getattr(u, 'avatar_url', ''),
            'is_active': u.is_active,
            'is_superuser': u.is_superuser,
            'is_staff': u.is_staff,
            'roles': roles,
            'department_id': getattr(u, 'department_id', None),
            'department_name': getattr(getattr(u, 'department', None), 'name', ''),
            'position_id': getattr(u, 'position_id', None),
            'position_name': getattr(getattr(u, 'position', None), 'name', ''),
            'position_ids': [item.pk for item in user_positions],
            'position_names': [item.name for item in user_positions],
            'position_start_date': start_date,
            'last_login': fmt_time(u.last_login),
            'date_joined': fmt_time(u.date_joined),
        })
    return success_response({'list': data, 'total': total})


@csrf_exempt
@api_login_required
@api_permission_required('user:delete')
def user_batch_delete(request):
    """POST /api/rbac/users/batch-delete/ - 批量删除用户"""
    if request.method not in ('POST', 'DELETE'):
        return error_response('Method not allowed', 405)

    from django.db import transaction
    from .engine import is_full_access

    User = _get_user_model()
    body = get_request_body(request)
    raw_ids = body.get('ids')
    if isinstance(raw_ids, str):
        raw_ids = [item for item in raw_ids.split(',') if item.strip()]
    if not isinstance(raw_ids, list):
        return error_response(_('用户 ID 列表无效'), 400)

    try:
        ids = list({int(item) for item in raw_ids if str(item).strip()})
    except (TypeError, ValueError):
        return error_response(_('用户 ID 必须是整数'), 400)
    if not ids:
        return error_response(_('请选择要删除的用户'), 400)

    users = list(User.objects.filter(id__in=ids))
    deletable = []
    skipped = []
    for user in users:
        if user.pk == request.user.pk or is_full_access(user):
            skipped.append({'id': user.pk, 'username': user.username, 'reason': 'protected'})
        else:
            deletable.append(user)

    deleted_ids = []
    with transaction.atomic():
        from .token_auth import revoke_user_tokens

        for user in deletable:
            revoke_user_tokens(user, reason='user_deleted')
            deleted_ids.append(user.pk)
            user.delete()

    return success_response({
        'deleted': len(deleted_ids),
        'deleted_ids': deleted_ids,
        'skipped': skipped,
    }, msg='批量删除完成')


def _apply_user_organization(user, body):
    from .models import Department, Position

    if 'department_id' in body and hasattr(user, 'department_id'):
        raw = body.get('department_id')
        if raw in (None, ''):
            user.department = None
        else:
            try:
                department_id = int(raw)
            except (TypeError, ValueError):
                raise ValueError('部门 ID 必须是整数')
            department = Department.objects.filter(pk=department_id, status=True).first()
            if department is None:
                raise ValueError('部门不存在或已停用')
            user.department = department
    if 'position_id' in body and hasattr(user, 'position_id'):
        raw = body.get('position_id')
        if raw in (None, ''):
            user.position = None
        else:
            try:
                position_id = int(raw)
            except (TypeError, ValueError):
                raise ValueError('岗位 ID 必须是整数')
            position = Position.objects.filter(pk=position_id, status=True).first()
            if position is None:
                raise ValueError('岗位不存在或已停用')
            user.position = position
        if hasattr(user.__class__, 'positions'):
            user._pending_position_ids = [user.position_id] if user.position_id else []

    if 'position_ids' in body and hasattr(user.__class__, 'positions'):
        raw_ids = body.get('position_ids')
        if raw_ids is None:
            raw_ids = []
        if not isinstance(raw_ids, (list, tuple)):
            raise ValueError('岗位列表格式不正确')
        try:
            position_ids = [int(item) for item in raw_ids if item not in (None, '')]
        except (TypeError, ValueError):
            raise ValueError('岗位 ID 必须是整数')
        if len(position_ids) != len(set(position_ids)):
            raise ValueError('岗位不能重复选择')
        by_id = {
            position.pk: position
            for position in Position.objects.filter(pk__in=position_ids, status=True)
        }
        if len(by_id) != len(position_ids):
            raise ValueError('岗位不存在或已停用')
        positions = [by_id[pk] for pk in position_ids]

        primary_from_body = 'position_id' in body
        if positions:
            if user.position_id and (
                primary_from_body or user.position_id in position_ids
            ):
                if all(item.pk != user.position_id for item in positions):
                    positions.insert(0, user.position)
            else:
                user.position = positions[0]
        elif primary_from_body and user.position_id:
            positions = [user.position]
        else:
            user.position = None
        user._pending_positions = positions

    if 'position_start_date' in body:
        raw_start = body.get('position_start_date')
        if hasattr(user, 'position_start_date'):
            if raw_start:
                from datetime import date

                try:
                    start_date = date.fromisoformat(str(raw_start))
                except ValueError:
                    raise ValueError('任职生效日期格式必须为 YYYY-MM-DD')
                user.position_start_date = start_date
                user._pending_position_start_date = start_date
            else:
                user.position_start_date = None
        elif raw_start:
            from datetime import date

            try:
                user._pending_position_start_date = date.fromisoformat(str(raw_start))
            except ValueError:
                raise ValueError('任职生效日期格式必须为 YYYY-MM-DD')


def _record_position_history(user, positions, actor=None, start_date=None):
    from django.utils import timezone

    from .models import PositionAssignment

    today = start_date or timezone.localdate()
    active = {
        item.position_id: item
        for item in user.position_assignments.filter(end_date__isnull=True)
    }
    desired = {position.pk: position for position in positions}
    primary_id = user.position_id

    for position_id, assignment in active.items():
        if position_id not in desired:
            assignment.end_date = today
            assignment.save(update_fields=['end_date', 'update_time'])
        elif assignment.is_primary and position_id != primary_id:
            assignment.end_date = today
            assignment.is_primary = False
            assignment.save(update_fields=['end_date', 'is_primary', 'update_time'])

    for position_id, position in desired.items():
        current = active.get(position_id)
        desired_primary = position_id == primary_id
        if current and current.end_date is None and current.is_primary == desired_primary:
            continue
        if current and current.end_date is None:
            current.end_date = today
            current.save(update_fields=['end_date', 'update_time'])
        PositionAssignment.objects.create(
            user=user,
            position=position,
            position_name=position.name,
            is_primary=desired_primary,
            start_date=today,
            changed_by=actor,
            change_reason='用户岗位调整',
        )


def _sync_user_positions(user, actor=None, start_date=None):
    if not hasattr(user, 'positions'):
        return
    pending = getattr(user, '_pending_positions', None)
    if pending is None:
        pending_ids = getattr(user, '_pending_position_ids', None)
        if pending_ids is None:
            return
        from .models import Position
        pending = list(Position.objects.filter(pk__in=pending_ids))
    user.positions.set(pending)
    _record_position_history(user, pending, actor=actor, start_date=start_date)


def _position_assignment_payload(item):
    return {
        'id': item.pk,
        'position_id': item.position_id,
        'position_name': item.position_name or getattr(item.position, 'name', ''),
        'is_primary': item.is_primary,
        'start_date': item.start_date.isoformat() if item.start_date else '',
        'end_date': item.end_date.isoformat() if item.end_date else '',
        'change_reason': item.change_reason,
        'changed_by_name': getattr(item.changed_by, 'username', ''),
        'create_time': fmt_time(item.create_time),
    }


@csrf_exempt
@api_login_required
@api_permission_required('user:view')
def user_position_assignments(request, pk):
    """GET /api/rbac/users/<id>/position-assignments/ - 获取用户任职记录。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)
    User = _get_user_model()
    user = User.objects.filter(pk=pk).first()
    if user is None:
        return error_response(_('用户不存在'), 404)
    rows = user.position_assignments.select_related('position', 'changed_by').all()
    return success_response({
        'list': [_position_assignment_payload(item) for item in rows],
        'primary_position_id': user.position_id,
    })


@csrf_exempt
@api_login_required
@api_permission_required('user:edit')
def end_position_assignment(request, pk):
    """POST /api/rbac/position-assignments/<id>/end/ - 结束一条任职记录。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from django.utils import timezone

    from .models import PositionAssignment

    assignment = PositionAssignment.objects.select_related(
        'user', 'position'
    ).filter(pk=pk).first()
    if assignment is None:
        return error_response(_('任职记录不存在'), 404)
    if assignment.end_date is not None:
        return error_response(_('该任职记录已结束'), 400)
    assignment.end_date = timezone.localdate()
    assignment.save(update_fields=['end_date', 'update_time'])
    user = assignment.user
    if assignment.position_id:
        user.positions.remove(assignment.position_id)
    if user.position_id == assignment.position_id:
        next_item = user.position_assignments.filter(
            end_date__isnull=True,
        ).exclude(pk=assignment.pk).order_by('-is_primary', 'start_date', 'id').first()
        user.position = next_item.position if next_item else None
        user.save(update_fields=['position'])
        if next_item:
            next_item.is_primary = True
            next_item.save(update_fields=['is_primary', 'update_time'])
    return success_response(msg=_('任职已结束'))


def _position_change_payload(item, request=None):
    return {
        'id': item.pk,
        'user_id': item.user_id,
        'user_name': getattr(item.user, 'username', ''),
        'target_position_id': item.target_position_id,
        'target_position_name': item.target_position_name,
        'effective_date': item.effective_date.isoformat() if item.effective_date else '',
        'reason': item.reason,
        'status': item.status,
        'status_label': dict(item.STATUS_CHOICES).get(item.status, ''),
        'applicant_name': getattr(item.applicant, 'username', ''),
        'creator_name': getattr(item.applicant, 'username', ''),
        'approver_name': getattr(item.approver, 'username', ''),
        'approver_username': getattr(item.approver, 'username', ''),
        'approver_display': (
            getattr(item.approver, 'nickname', '')
            or getattr(item.approver, 'username', '')
        ),
        'approved_at': fmt_time(item.approved_at),
        'reject_reason': item.reject_reason,
        'attachments': [{
            'id': attachment.pk,
            'name': attachment.original_name,
            'url': request.build_absolute_uri(attachment.file.url) if request and attachment.file else '',
        } for attachment in item.attachments.all()],
        'create_time': fmt_time(item.create_time),
    }


@csrf_exempt
@api_login_required
@api_permission_required('position_change:add')
def position_change_create(request):
    """POST /api/rbac/position-changes/ - 创建调岗申请。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from datetime import date
    from .models import Position, PositionChangeRequest

    body = get_request_body(request)
    try:
        user_id = int(body.get('user_id'))
    except (TypeError, ValueError):
        return error_response(_('用户 ID 必须是整数'), 400)
    target = Position.objects.filter(pk=body.get('target_position_id')).first()
    if target is None:
        return error_response(_('岗位不存在'), 404)
    user = _get_user_model().objects.filter(pk=user_id).first()
    if user is None:
        return error_response(_('用户不存在'), 404)
    try:
        effective_date = date.fromisoformat(str(body.get('effective_date') or ''))
    except ValueError:
        return error_response(_('任职生效日期格式必须为 YYYY-MM-DD'), 400)

    item = PositionChangeRequest.objects.create(
        user=user,
        target_position=target,
        target_position_name=target.name,
        effective_date=effective_date,
        reason=str(body.get('reason') or '')[:500],
        applicant=request.user,
    )
    return success_response({'id': item.pk}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('position_change:view')
def position_change_list(request):
    """GET /api/rbac/position-changes/ - 获取调岗申请列表。"""
    if request.method != 'GET':
        return error_response('Method not allowed', 405)

    from .models import PositionChangeRequest

    queryset = PositionChangeRequest.objects.select_related(
        'user', 'target_position', 'applicant', 'approver'
    ).prefetch_related('attachments').order_by('-create_time', '-id')
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        from django.db.models import Q
        queryset = queryset.filter(
            Q(user__username__icontains=keyword)
            | Q(user__nickname__icontains=keyword)
            | Q(target_position__name__icontains=keyword)
            | Q(target_position_name__icontains=keyword)
            | Q(reason__icontains=keyword)
        )
    status = request.GET.get('status')
    if status not in (None, ''):
        try:
            queryset = queryset.filter(status=int(status))
        except (TypeError, ValueError):
            return error_response(_('状态值无效'), 400)
    try:
        page = max(1, int(request.GET.get('page', 1)))
        page_size = max(1, min(get_max_page_size(), int(request.GET.get(
            'page_size', get_int_setting('LAYUIX_DEFAULT_PAGE_SIZE', 20)
        ))))
    except (TypeError, ValueError):
        page = 1
        page_size = get_int_setting('LAYUIX_DEFAULT_PAGE_SIZE', 20)
    total = queryset.count()
    rows = [
        _position_change_payload(item, request)
        for item in queryset[(page - 1) * page_size:page * page_size]
    ]
    return success_response({
        'list': rows,
        'total': total,
        'page': page,
        'page_size': page_size,
    })


@csrf_exempt
@api_login_required
@api_permission_required('position_change:approve')
def position_change_decide(request, pk, decision):
    """POST /api/rbac/position-changes/<id>/approve|reject/ - 审批调岗申请。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from django.utils import timezone
    from .models import PositionChangeRequest

    item = PositionChangeRequest.objects.select_related(
        'user', 'target_position'
    ).filter(pk=pk).first()
    if item is None:
        return error_response(_('记录不存在'), 404)
    if item.status != PositionChangeRequest.STATUS_PENDING:
        return error_response(_('状态值无效'), 400)

    body = get_request_body(request)
    now = timezone.now()
    item.approver = request.user
    item.approved_at = now
    if decision == 'approve':
        if item.target_position_id is None:
            return error_response(_('岗位不存在'), 404)
        user = item.user
        user.position = item.target_position
        user.save(update_fields=['position'])
        if hasattr(user, 'positions'):
            user.positions.add(item.target_position)
        _record_position_history(
            user, [item.target_position], actor=request.user,
            start_date=item.effective_date,
        )
        item.status = PositionChangeRequest.STATUS_APPROVED
    else:
        item.status = PositionChangeRequest.STATUS_REJECTED
        item.reject_reason = str(body.get('reason') or '')[:255]
    item.save(update_fields=[
        'status', 'approver', 'approved_at', 'reject_reason', 'update_time'
    ])
    return success_response(msg=_('状态已更新'))


@csrf_exempt
@api_login_required
@api_permission_required('position_change:add')
def position_change_attachment(request, pk):
    """POST /api/rbac/position-changes/<id>/attachments/ - 上传调岗附件。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from .models import PositionChangeAttachment, PositionChangeRequest

    item = PositionChangeRequest.objects.filter(pk=pk).first()
    if item is None:
        return error_response(_('记录不存在'), 404)
    upload = request.FILES.get('file')
    if upload is None:
        return error_response(_('请选择数据'), 400)
    attachment = PositionChangeAttachment.objects.create(
        request=item,
        file=upload,
        original_name=upload.name[:255],
        uploaded_by=request.user,
    )
    return success_response({'id': attachment.pk}, msg=_('上传成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:view')
def user_org_options(request):
    """GET /api/rbac/users/org-options/ - 获取启用的部门和岗位选项。"""
    from .models import Department, Position

    return success_response({
        'departments': list(Department.objects.filter(status=True).order_by('sort', 'id').values(
            'id', 'name', 'code', 'parent_id'
        )),
        'positions': list(Position.objects.filter(status=True).order_by('sort', 'id').values(
            'id', 'name', 'code'
        )),
    })


@csrf_exempt
@api_login_required
@api_permission_required('user:add')
def user_create(request):
    """POST /api/rbac/users/create/ - 创建用户"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    User = _get_user_model()
    body = get_request_body(request)

    username = str(body.get('username', '') or '').strip()
    password = body.get('password', '')
    if not username:
        return error_response(_('用户名不能为空'), 400)
    if not password:
        return error_response(_('密码不能为空'), 400)
    if len(password) < 6:
        return error_response(_('密码长度不能少于6位'), 400)
    from django.db import IntegrityError, transaction
    from django.db.models import Q
    if User.objects.filter(Q(username__iexact=username)).exists():
        return error_response(_('用户名已存在'), 400)

    from .engine import RbacConstraintError, is_full_access, validate_assignment
    if body.get('is_superuser') and not is_full_access(request.user):
        return error_response(_('无权限设置超级管理员'), 403)

    user = User(
        username=username,
        email=body.get('email', ''),
        is_active=bool(body.get('is_active', True)),
        is_staff=bool(body.get('is_staff', False)),
        is_superuser=bool(body.get('is_superuser', False)),
    )
    if hasattr(user, 'nickname'):
        user.nickname = body.get('nickname', '')
    if hasattr(user, 'phone'):
        user.phone = body.get('phone', '')
    try:
        _apply_user_organization(user, body)
    except ValueError as exc:
        return error_response(str(exc), 400)

    final_role_ids = None
    if 'role_ids' in body and hasattr(User, 'roles'):
        try:
            final_role_ids = validate_assignment(user, body['role_ids'])
        except RbacConstraintError as e:
            return error_response(e.message, 400)

    user.set_password(password)
    try:
        with transaction.atomic():
            user.save()
            _sync_user_positions(
                user, actor=request.user,
                start_date=getattr(user, '_pending_position_start_date', None),
            )
            if final_role_ids is not None:
                from .models import Role
                user.roles.set(Role.objects.filter(id__in=final_role_ids))
    except IntegrityError:
        return error_response(_('用户名已存在'), 400)

    return success_response({'id': user.id}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:edit')
def user_update(request, pk):
    """PUT /api/rbac/users/<id>/update/ - 更新用户"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    User = _get_user_model()

    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return error_response(_('用户不存在'), 404)

    body = get_request_body(request)
    from django.db import transaction
    from .engine import RbacConstraintError, is_full_access, validate_assignment
    if 'is_superuser' in body and body['is_superuser'] and not is_full_access(request.user):
        return error_response(_('无权限设置超级管理员'), 403)
    if 'email' in body:
        user.email = body['email']
    if 'is_active' in body:
        user.is_active = bool(body['is_active'])
    if 'is_staff' in body:
        user.is_staff = bool(body['is_staff'])
    if 'is_superuser' in body:
        user.is_superuser = bool(body['is_superuser'])
    if hasattr(user, 'nickname') and 'nickname' in body:
        user.nickname = body['nickname']
    if hasattr(user, 'phone') and 'phone' in body:
        user.phone = body['phone']
    try:
        _apply_user_organization(user, body)
    except ValueError as exc:
        return error_response(str(exc), 400)

    final_role_ids = None
    if 'role_ids' in body and hasattr(user, 'roles'):
        try:
            final_role_ids = validate_assignment(user, body['role_ids'], exclude_user_pk=user.pk)
        except RbacConstraintError as e:
            return error_response(e.message, 400)

    with transaction.atomic():
        user.save()
        _sync_user_positions(
            user, actor=request.user,
            start_date=getattr(user, '_pending_position_start_date', None),
        )
        if final_role_ids is not None:
            from .models import Role
            user.roles.set(Role.objects.filter(id__in=final_role_ids))

    if final_role_ids is not None:
        from .engine import clear_active_roles
        clear_active_roles(request)

    return success_response(msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:edit')
def user_avatar_upload(request, pk):
    """POST /api/rbac/users/<pk>/avatar/ - 管理员上传指定用户头像。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from io import BytesIO
    import secrets

    from django.core.files.storage import default_storage
    from django.utils import timezone
    from PIL import Image, UnidentifiedImageError

    User = _get_user_model()
    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return error_response(_('用户不存在'), 404)
    if not hasattr(user, 'avatar'):
        return error_response(_('当前用户模型不支持头像'), 400)

    avatar_file = request.FILES.get('avatar')
    if not avatar_file:
        return error_response(_('请选择头像文件'), 400)
    if avatar_file.size > 2 * 1024 * 1024:
        return error_response(_('头像文件不能超过 2MB'), 400)

    format_map = {'JPEG': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp'}
    try:
        avatar_file.seek(0)
        with Image.open(BytesIO(avatar_file.read())) as image:
            image_format = (image.format or '').upper()
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        return error_response(_('头像文件不是有效图片'), 400)
    ext = format_map.get(image_format)
    if not ext:
        return error_response(_('仅支持 JPG、PNG、GIF、WebP 格式'), 400)

    avatar_file.seek(0)
    filename = 'avatar/%s_%s%s' % (
        timezone.now().strftime('%Y%m%d%H%M%S'), secrets.token_hex(8), ext
    )
    if user.avatar:
        user.avatar.delete(save=False)
    user.avatar = default_storage.save(filename, avatar_file)
    user.save(update_fields=['avatar'])
    return success_response({'avatar': user.avatar_url}, msg=_('头像上传成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:delete')
def user_delete(request, pk):
    """DELETE /api/rbac/users/<id>/delete/ - 删除用户"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)

    User = _get_user_model()

    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return error_response(_('用户不存在'), 404)

    if user.pk == request.user.pk:
        return error_response(_('不能删除当前登录用户'), 400)
    from .engine import is_full_access
    if is_full_access(user):
        return error_response(_('不能删除超级管理员或内置管理员'), 403)

    from .token_auth import revoke_user_tokens
    revoke_user_tokens(user, reason='user_deleted')
    user.delete()
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:reset_password')
def user_reset_password(request, pk):
    """PUT /api/rbac/users/<id>/reset-password/ - 重置用户密码"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    User = _get_user_model()

    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return error_response(_('用户不存在'), 404)

    from .engine import is_full_access
    if is_full_access(user):
        return error_response(_('不能重置超级管理员或内置管理员密码'), 403)

    body = get_request_body(request)
    new_password = body.get('new_password', '')
    if not new_password:
        return error_response(_('新密码不能为空'), 400)
    if len(new_password) < 6:
        return error_response(_('密码长度不能少于6位'), 400)

    user.set_password(new_password)
    user.save()
    from .token_auth import revoke_user_tokens
    revoke_user_tokens(user, reason='admin_reset')
    return success_response(msg=_('密码重置成功'))


@csrf_exempt
@api_login_required
@api_permission_required('user:toggle_status')
def user_toggle_status(request, pk):
    """PUT /api/rbac/users/<id>/status/ - 切换用户状态"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    User = _get_user_model()

    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return error_response(_('用户不存在'), 404)

    if user.pk == request.user.pk:
        return error_response(_('不能禁用当前登录用户'), 400)

    body = get_request_body(request)
    if 'is_active' not in body:
        return error_response(_('缺少目标状态'), 400)
    desired_active = bool(body['is_active'])

    from django.db import transaction

    from .engine import is_full_access
    with transaction.atomic():
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        if locked_user.pk == request.user.pk:
            return error_response(_('不能禁用当前登录用户'), 400)
        if is_full_access(locked_user):
            return error_response(_('不能禁用超级管理员或内置管理员'), 403)
        locked_user.is_active = desired_active
        locked_user.save(update_fields=['is_active'])

    if not locked_user.is_active:
        from .token_auth import revoke_user_tokens
        revoke_user_tokens(locked_user, reason='user_disabled')
    return success_response({'is_active': locked_user.is_active}, msg=_('状态已更新'))


# ==================== 操作日志 ====================

@csrf_exempt
@api_login_required
@api_permission_required('log:view')
@field_whitelisted('rbac.OperationLog')
def log_list(request):
    """GET /api/rbac/logs/ - 操作日志列表（支持搜索和分页）"""
    from .middleware import MODULE_NAME_MAP
    from .models import OperationLog

    logs = OperationLog.objects.select_related('user').all()

    # 搜索参数
    username = request.GET.get('username', '').strip()
    if username:
        logs = logs.filter(user__username__icontains=username)

    module = request.GET.get('module', '').strip()
    if module:
        logs = logs.filter(module__icontains=module)

    status = request.GET.get('status', '').strip()
    if status in ('0', '1'):
        logs = logs.filter(status=int(status))

    start_time = request.GET.get('start_time', '').strip()
    if start_time:
        logs = logs.filter(create_time__gte=start_time)

    end_time = request.GET.get('end_time', '').strip()
    if end_time:
        logs = logs.filter(create_time__lte=end_time)

    # 排序
    ordering = request.GET.get('ordering', '-create_time')
    logs = logs.order_by(ordering)
    logs, denied = _guard_runtime_queryset(request, logs, 'rbac.OperationLog', 'view')
    if denied:
        return denied

    # 分页
    total = logs.count()
    page = int(request.GET.get('page', 1))
    page_size = int(request.GET.get('page_size', get_default_page_size()))
    page_size = max(1, min(page_size, get_max_page_size()))
    start = (page - 1) * page_size
    end = start + page_size
    logs = logs[start:end]

    data = []
    for log in logs:
        data.append({
            'id': log.id,
            'user': log.user.username if log.user else '',
            'user_id': log.user_id,
            'module': log.module,
            'module_display': MODULE_NAME_MAP.get(log.module, log.module),
            'action': log.action,
            'ip': log.ip or '',
            'method': log.method,
            'url': log.url,
            'status': log.status,
            'status_display': '成功' if log.status == 1 else '失败',
            'create_time': fmt_time(log.create_time),
        })
    return success_response({'list': data, 'total': total})


@csrf_exempt
@api_login_required
@api_permission_required('log:view')
def log_modules(request):
    """GET /api/rbac/logs/modules/ - 操作日志中已出现的模块，用于搜索下拉框自动更新。"""
    from .middleware import MODULE_NAME_MAP
    from .models import OperationLog

    modules = OperationLog.objects.exclude(module='').order_by().values_list(
        'module', flat=True
    ).distinct().order_by('module')
    rows = [
        {'value': module, 'label': MODULE_NAME_MAP.get(module, module)}
        for module in modules
    ]
    return success_response({'list': rows, 'total': len(rows)})


# ==================== 系统配置 CRUD ====================

@csrf_exempt
@api_login_required
@api_permission_required('config:view')
@field_whitelisted('rbac.SystemConfig')
def config_list(request):
    """GET /api/rbac/configs/ - 系统配置列表"""
    from .models import SystemConfig

    from django.db.models import Q

    configs = SystemConfig.objects.all().order_by('sort', 'id')
    configs, denied = _guard_runtime_queryset(request, configs, 'rbac.SystemConfig', 'view')
    if denied:
        return denied
    keyword = str(request.GET.get('keyword') or '').strip()
    if keyword:
        configs = configs.filter(
            Q(key__icontains=keyword) | Q(value__icontains=keyword)
            | Q(description__icontains=keyword)
        )

    def payload(config):
        return {
            'id': config.id,
            'key': config.key,
            'value': config.value,
            'description': config.description,
            'config_type': config.config_type,
            'sort': config.sort,
            'create_time': fmt_time(config.create_time),
            'update_time': fmt_time(config.update_time),
        }

    return success_response(paginate_queryset(configs, request, payload))


def _safe_int(value, default=0):
    """把外部输入安全转成整数，失败返回默认值。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_config_url(value):
    """规范化可安全嵌入 HTML 属性的外部 URL。

    仅接受 http/https 或空字符串；引号、控制字符、javascript:/data: 等
    危险协议一律返回 None，避免 index.html 拼接属性时注入任意属性/脚本。
    """
    from urllib.parse import urlparse

    if value is None:
        return ''
    text = str(value).strip()
    if not text:
        return ''
    # 控制字符（含换行、NUL、DEL）与引号/反引号会破坏 HTML 属性与 JS 字符串
    if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in text):
        return None
    if any(ch in text for ch in ('"', "'", '`')):
        return None
    lowered = text.lower()
    if not (lowered.startswith('http://') or lowered.startswith('https://')):
        return None
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:
        return None
    return text


def _validate_config_value(config_type, value):
    """按配置类型校验值，返回错误文本或 None。

    value 统一以字符串存储（SystemConfig.value 是 TextField），
    这里只做格式校验，转换由消费方按需进行。
    """
    import json as _json

    text = '' if value is None else str(value)
    if config_type == 'json':
        if text.strip() == '':
            return None  # 允许清空 JSON 配置
        try:
            _json.loads(text)
        except (ValueError, TypeError) as exc:
            return 'JSON 格式错误: %s' % exc
    elif config_type == 'integer':
        try:
            int(text)
        except (ValueError, TypeError):
            return '整数类型配置值必须是数字'
    elif config_type == 'boolean':
        # 与 defaults.as_bool / 前端 isConfigTruthy 保持同一真值集合
        if text.strip().lower() not in (
            '0', '1', 'true', 'false', 'yes', 'no', 'on', 'off',
            'active', '是', '否', '启用', '禁用',
        ):
            return '布尔类型配置值必须是 true/false、0/1 或 是/否'
    elif config_type in ('url', 'image'):
        if _safe_config_url(text) is None:
            return 'URL 类型配置值必须是完整的 http/https 地址，且不能包含引号或控制字符'
    elif config_type == 'color':
        if text and not re.match(r'^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$', text):
            return '颜色类型配置值必须是 #RGB 或 #RRGGBB 格式'
    return None


@csrf_exempt
@api_login_required
@api_permission_required('config:add')
def config_create(request):
    """POST /api/rbac/configs/create/ - 创建系统配置"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    from .models import SystemConfig

    body = get_request_body(request)
    key = str(body.get('key', '') or '').strip()
    if not key:
        return error_response(_('配置键不能为空'), 400)
    if SystemConfig.objects.filter(key=key).exists():
        return error_response(_('配置键已存在'), 400)

    # 验证 config_type
    config_type = body.get('config_type', 'string')
    valid_types = [choice[0] for choice in SystemConfig.CONFIG_TYPE_CHOICES]
    if config_type not in valid_types:
        return error_response(_('无效的配置类型: %(type)s，支持的类型: %(types)s') % {
            'type': config_type, 'types': ', '.join(valid_types),
        }, 400)

    # 按配置类型校验值
    error = _validate_config_value(config_type, body.get('value', ''))
    if error:
        return error_response(error, 400)

    config = SystemConfig(
        key=key,
        value=body.get('value', ''),
        description=body.get('description', ''),
        config_type=config_type,
        sort=_safe_int(body.get('sort', 0), 0),
        is_default=False,  # 后台创建即显式配置
    )
    config.save()
    return success_response({'id': config.id}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('config:edit')
def config_update(request, pk):
    """PUT /api/rbac/configs/<id>/update/ - 更新系统配置"""
    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    from .models import SystemConfig

    try:
        config = SystemConfig.objects.get(pk=pk)
    except SystemConfig.DoesNotExist:
        return error_response(_('配置不存在'), 404)

    body = get_request_body(request)
    
    # 验证 config_type
    if 'config_type' in body:
        config_type = body['config_type']
        valid_types = [choice[0] for choice in SystemConfig.CONFIG_TYPE_CHOICES]
        if config_type not in valid_types:
            return error_response(_('无效的配置类型: %(type)s，支持的类型: %(types)s') % {
            'type': config_type, 'types': ', '.join(valid_types),
        }, 400)
        
        error = _validate_config_value(config_type, body.get('value', config.value))
        if error:
            return error_response(error, 400)

        config.config_type = config_type
    
    if 'value' in body:
        error = _validate_config_value(config.config_type, body['value'])
        if error:
            return error_response(error, 400)
        config.value = body['value']
    if 'description' in body:
        config.description = body['description']
    if 'sort' in body:
        config.sort = _safe_int(body['sort'], 0)
    if 'value' in body:
        config.is_default = False  # 仅显式改值时清除库默认标记
    config.save()
    return success_response(msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('config:delete')
def config_delete(request, pk):
    """DELETE /api/rbac/configs/<id>/delete/ - 删除系统配置"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)

    from .defaults import PROTECTED_INTERNAL_CONFIG_KEYS, get_default_configs
    from .models import SystemConfig

    try:
        config = SystemConfig.objects.get(pk=pk)
    except SystemConfig.DoesNotExist:
        return error_response(_('配置不存在'), 404)

    protected = {row['key'] for row in get_default_configs()} | PROTECTED_INTERNAL_CONFIG_KEYS
    if config.key in protected:
        return error_response(_('内置系统配置不能删除'), 403)

    config.delete()
    return success_response(msg=_('删除成功'))


# ==================== 个人头像 ====================

@csrf_exempt
@api_login_required
def profile_avatar(request):
    """POST /api/rbac/profile/avatar/ - 上传头像"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    user = request.user
    if not hasattr(user, 'avatar'):
        return error_response(_('当前用户模型不支持头像'), 400)

    avatar_file = request.FILES.get('avatar')
    if not avatar_file:
        return error_response(_('请选择头像文件'), 400)

    # 验证文件类型
    allowed_types = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
    if avatar_file.content_type not in allowed_types:
        return error_response(_('仅支持 JPG、PNG、GIF、WebP 格式'), 400)

    # 验证文件大小（最大 2MB）
    if avatar_file.size > 2 * 1024 * 1024:
        return error_response(_('头像文件不能超过 2MB'), 400)

    # 删除旧头像
    if user.avatar:
        user.avatar.delete(save=False)

    user.avatar = avatar_file
    user.save(update_fields=['avatar'])

    return success_response({'avatar': user.avatar_url}, msg=_('头像上传成功'))


# ==================== 通用图片上传 ====================

@csrf_exempt
@api_login_required
@api_permission_required('config:edit')
def upload_image(request):
    """POST /api/rbac/upload/image/ - 通用图片上传（用于 Logo、Favicon 等配置）"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)

    image_file = request.FILES.get('image')
    if not image_file:
        return error_response(_('请选择图片文件'), 400)

    # 验证文件大小（最大 2MB）
    if image_file.size > 2 * 1024 * 1024:
        return error_response(_('图片文件不能超过 2MB'), 400)

    # 按文件真实字节识别格式，拒绝 SVG 与伪造 Content-Type
    import secrets
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError
    from django.core.files.storage import default_storage
    from django.utils import timezone

    format_map = {'JPEG': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp', 'ICO': '.ico'}
    try:
        image_file.seek(0)
        raw = image_file.read()
        with Image.open(BytesIO(raw)) as image:
            image_format = (image.format or '').upper()
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        return error_response(_('文件内容不是有效图片'), 400)
    ext = format_map.get(image_format)
    if not ext:
        return error_response(_('仅支持 JPG、PNG、GIF、WebP、ICO 格式'), 400)

    image_file.seek(0)
    filename = f'config/{timezone.now().strftime("%Y%m%d%H%M%S")}_{secrets.token_hex(8)}{ext}'
    saved_path = default_storage.save(filename, image_file)

    url = default_storage.url(saved_path)
    return success_response({'url': url, 'filename': filename}, msg=_('上传成功'))


# ==================== 插件注册 ====================

@csrf_exempt
@api_login_required
@api_permission_required('plugin:view')
def plugin_list(request):
    """GET /api/rbac/plugins/ - 已安装插件列表"""
    from .plugins import list_plugins
    return success_response(list_plugins())


@csrf_exempt
@api_login_required
@api_permission_required('plugin:view')
def plugin_manifest(request):
    """GET /api/rbac/plugins/manifest/ - 分离前端插件清单"""
    from .models import Menu
    from .plugins import list_plugins

    from collections import defaultdict

    result = []
    plugins = list_plugins()
    grouped_menus = defaultdict(list)
    for menu in Menu.objects.filter(
        plugin_key__in=[plugin['key'] for plugin in plugins],
        status=True, visible=True,
    ).order_by('plugin_key', 'sort', 'id'):
        grouped_menus[menu.plugin_key].append(menu)
    for plugin in plugins:
        key = plugin['key']
        rows = grouped_menus.get(key, [])
        items = [{
            'id': menu.id,
            'parent_id': menu.parent_id,
            'name': menu.name,
            'icon': menu.icon,
            'path': menu.path,
            'component': menu.component,
            'menu_type': menu.menu_type,
            'permission': menu.permission,
            'sort': menu.sort,
        } for menu in rows]
        result.append({
            **plugin,
            'menus': _build_menu_tree(items),
            'permissions': sorted({
                item['permission'] for item in items if item['permission']
            }),
        })
    return success_response(result)


@csrf_exempt
@api_login_required
@api_permission_required('plugin:view')
def plugin_dependencies(request):
    """GET /api/rbac/plugins/dependencies/ - 插件依赖可视化数据。"""
    from .plugins import list_plugins

    return success_response({'plugins': list_plugins()})


# ==================== RBAC3 约束与激活角色 ====================

@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'constraint:view', 'POST': 'constraint:add', 'PUT': 'constraint:edit', 'PATCH': 'constraint:edit', 'DELETE': 'constraint:delete'})
def constraint_list(request):
    """GET /api/rbac/constraints/ - 互斥组、前置角色与全局上限"""
    from .engine import _get_config, DSD_STRATEGY_KEY, PREREQ_STRATEGY_KEY, get_max_roles_per_user
    from .models import RoleMutex, RolePrerequisite

    mutex = []
    for group in RoleMutex.objects.all().prefetch_related('roles', 'permissions'):
        mutex.append({
            'id': group.id,
            'name': group.name,
            'kind': group.kind,
            'role_ids': list(group.roles.values_list('id', flat=True)),
            'permission_ids': list(group.permissions.values_list('id', flat=True)),
            'permission_names': list(group.permissions.values_list('permission', flat=True)),
            'description': group.description,
            'is_active': group.is_active,
        })

    prerequisites = []
    for item in RolePrerequisite.objects.select_related('role', 'prerequisite'):
        prerequisites.append({
            'id': item.id,
            'role_id': item.role_id,
            'role_name': item.role.name,
            'prerequisite_id': item.prerequisite_id,
            'prerequisite_name': item.prerequisite.name,
        })

    from .models import Role

    role_quotas = []
    for role in Role.objects.filter(status=True).order_by('id'):
        holders = role.users.filter(is_active=True).count()
        limit = int(role.max_users or 0)
        role_quotas.append({
            'id': role.id,
            'name': role.name,
            'code': role.code,
            'max_users': limit,
            'holders': holders,
            'usage': round(holders * 100 / limit, 1) if limit else None,
            'scope_node': role.scope_node,
            'scope_depth': role.scope_depth,
        })

    return success_response({
        'mutex': mutex,
        'prerequisites': prerequisites,
        'role_quotas': role_quotas,
        'limits': {
            'max_roles_per_user': get_max_roles_per_user(),
            'prerequisite_strategy': _get_config(PREREQ_STRATEGY_KEY, 'auto_grant'),
            'dsd_strategy': _get_config(DSD_STRATEGY_KEY, 'greedy'),
        },
        'summary': {
            'ssd_groups': sum(1 for group in mutex if group['kind'] == 'ssd'),
            'dsd_groups': sum(1 for group in mutex if group['kind'] == 'dsd'),
            'permission_mutex_groups': sum(1 for group in mutex if group['permission_ids']),
            'prerequisites': len(prerequisites),
            'quota_roles': sum(1 for role in role_quotas if role['max_users'] > 0),
        },
    })


@csrf_exempt
@api_login_required
@api_permission_required('constraint:edit')
def constraint_limits_update(request):
    """POST /api/rbac/constraints/limits/ - 更新全局约束策略。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .engine import DSD_STRATEGY_KEY, MAX_ROLES_CONFIG_KEY, PREREQ_STRATEGY_KEY
    from .models import SystemConfig

    body = get_request_body(request)
    updates = {}
    if 'max_roles_per_user' in body:
        try:
            updates[MAX_ROLES_CONFIG_KEY] = str(max(0, int(body['max_roles_per_user'] or 0)))
        except (TypeError, ValueError):
            return error_response(_('每用户角色数必须是整数'), 400)
    if 'prerequisite_strategy' in body:
        strategy = str(body['prerequisite_strategy'] or 'auto_grant')
        if strategy not in ('auto_grant', 'reject'):
            return error_response(_('前置策略必须是 auto_grant 或 reject'), 400)
        updates[PREREQ_STRATEGY_KEY] = strategy
    if 'dsd_strategy' in body:
        strategy = str(body['dsd_strategy'] or 'greedy')
        if strategy not in ('greedy', 'explicit'):
            return error_response(_('DSD 策略必须是 greedy 或 explicit'), 400)
        updates[DSD_STRATEGY_KEY] = strategy
    for key, value in updates.items():
        SystemConfig.objects.update_or_create(
            key=key, defaults={'value': value, 'config_type': 'string'},
        )
    return success_response({'updated': list(updates.keys())}, msg=_('保存成功'))


@csrf_exempt
@api_login_required
@api_permission_required('constraint:view')
def constraint_preview(request):
    """POST /api/rbac/constraints/preview/ - 统一预演角色分配的约束结果。"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from django.contrib.auth import get_user_model
    from .engine import check_sod_conflict

    body = get_request_body(request)
    user = None
    if body.get('user_id'):
        user = get_user_model().objects.filter(pk=body['user_id']).first()
        if user is None:
            return error_response(_('目标用户不存在'), 404)
    result = check_sod_conflict(user, body.get('role_ids') or [], audit=False)
    return success_response(result)


def _sod_payload(group):
    return {
        'id': group.id,
        'name': group.name,
        'mutually_exclusive_roles': [
            {'id': role.id, 'name': role.name}
            for role in group.roles.all().order_by('id')
        ],
        'role_ids': list(group.roles.values_list('id', flat=True)),
        'description': group.description,
        'is_active': group.is_active,
    }


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'constraint:view', 'POST': 'constraint:add', 'PUT': 'constraint:edit', 'PATCH': 'constraint:edit', 'DELETE': 'constraint:delete'})
def sod_constraint_list(request):
    """GET/POST /api/rbac/sod-constraints/ - 1.4.2 SSD 兼容端点"""
    from .engine import RbacConstraintError, require_roles
    from .models import SoDConstraint

    if request.method == 'GET':
        groups = SoDConstraint.objects.filter(kind='ssd').order_by('id').prefetch_related('roles')
        return success_response([_sod_payload(group) for group in groups])

    if request.method == 'POST':
        body = get_request_body(request)
        name = str(body.get('name', '')).strip()
        if not name:
            return error_response(_('约束名称不能为空'), 400)
        if SoDConstraint.objects.filter(name=name).exists():
            return error_response(_('约束名称已存在'), 400)
        try:
            role_ids = require_roles(body.get('mutually_exclusive_role_ids') or body.get('role_ids') or [])
        except RbacConstraintError as e:
            return error_response(e.message, 400)
        if len(role_ids) < 2:
            return error_response(_('互斥约束至少包含两个角色'), 400)
        group = SoDConstraint.objects.create(
            name=name, kind='ssd',
            description=body.get('description', ''),
            is_active=bool(body.get('is_active', True)),
        )
        group.roles.set(role_ids)
        return success_response({'id': group.id}, msg=_('创建成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'constraint:view', 'POST': 'constraint:add', 'PUT': 'constraint:edit', 'PATCH': 'constraint:edit', 'DELETE': 'constraint:delete'})
def sod_constraint_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/sod-constraints/<id>/ - 1.4.2 SSD 兼容端点"""
    from .engine import RbacConstraintError, require_roles
    from .models import SoDConstraint

    group = SoDConstraint.objects.filter(pk=pk, kind='ssd').first()
    if not group:
        return error_response(_('约束不存在'), 404)

    if request.method == 'GET':
        return success_response(_sod_payload(group))

    if request.method == 'PUT':
        body = get_request_body(request)
        if 'name' in body:
            name = str(body['name']).strip()
            if not name:
                return error_response(_('约束名称不能为空'), 400)
            if SoDConstraint.objects.filter(name=name).exclude(pk=pk).exists():
                return error_response(_('约束名称已存在'), 400)
            group.name = name
        if 'description' in body:
            group.description = body['description']
        if 'is_active' in body:
            group.is_active = bool(body['is_active'])
        group.save()
        role_key = 'mutually_exclusive_role_ids' if 'mutually_exclusive_role_ids' in body else 'role_ids'
        if role_key in body:
            try:
                role_ids = require_roles(body[role_key] or [])
            except RbacConstraintError as e:
                return error_response(e.message, 400)
            if len(role_ids) < 2:
                return error_response(_('互斥约束至少包含两个角色'), 400)
            group.roles.set(role_ids)
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        group.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_required('constraint:view')
def sod_constraint_check(request):
    """POST /api/rbac/sod-constraints/check/ - 实时 SSD 预校验"""
    from .engine import check_sod_conflict
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    target_user = None
    user_id = body.get('user_id')
    if user_id:
        from django.contrib.auth import get_user_model
        target_user = get_user_model().objects.filter(pk=user_id).first()
    result = check_sod_conflict(target_user, body.get('role_ids') or [], audit=False)
    if result['exempt']:
        result['message'] = '已豁免，操作将记录审计'
    return success_response(result)


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def mutex_create(request):
    """POST /api/rbac/constraints/mutex/ - 创建互斥组"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .engine import RbacConstraintError, require_roles
    from .models import Menu, RoleMutex

    body = get_request_body(request)
    name = str(body.get('name', '')).strip()
    kind = body.get('kind', 'ssd')
    if not name:
        return error_response(_('互斥组名称不能为空'), 400)
    if kind not in ('ssd', 'dsd'):
        return error_response(_('互斥类型必须是 ssd 或 dsd'), 400)
    if RoleMutex.objects.filter(name=name).exists():
        return error_response(_('互斥组名称已存在'), 400)
    try:
        role_ids = require_roles(body.get('role_ids', []))
    except RbacConstraintError as e:
        return error_response(e.message, 400)

    permission_ids = []
    for value in body.get('permission_ids', []) or []:
        try:
            permission_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    found_permission_ids = set(Menu.objects.filter(
        id__in=permission_ids, permission__gt=''
    ).values_list('id', flat=True))
    if found_permission_ids != set(permission_ids):
        return error_response(_('互斥权限不存在或未配置权限标识'), 400)

    if len(role_ids) + len(found_permission_ids) < 2:
        return error_response(_('互斥组至少需要两个角色或权限'), 400)

    group = RoleMutex.objects.create(
        name=name,
        kind=kind,
        description=body.get('description', ''),
        is_active=bool(body.get('is_active', True)),
    )
    group.roles.set(role_ids)
    group.permissions.set(found_permission_ids)
    return success_response({'id': group.id}, msg=_('创建成功'))


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def mutex_detail(request, pk):
    """PUT/DELETE /api/rbac/constraints/mutex/<id>/ - 编辑或删除互斥组。"""
    from .models import Menu, RoleMutex
    from .engine import RbacConstraintError, require_roles

    group = RoleMutex.objects.filter(pk=pk).first()
    if group is None:
        return error_response(_('互斥组不存在'), 404)

    if request.method == 'DELETE':
        group.delete()
        return success_response(msg=_('删除成功'))

    if request.method != 'PUT':
        return error_response('Method not allowed', 405)

    body = get_request_body(request)
    if 'name' in body:
        name = str(body['name'] or '').strip()
        if not name:
            return error_response(_('互斥组名称不能为空'), 400)
        if RoleMutex.objects.filter(name=name).exclude(pk=pk).exists():
            return error_response(_('互斥组名称已存在'), 400)
        group.name = name
    if 'kind' in body:
        if body['kind'] not in ('ssd', 'dsd'):
            return error_response(_('互斥类型必须是 ssd 或 dsd'), 400)
        group.kind = body['kind']
    if 'description' in body:
        group.description = str(body['description'] or '')
    if 'is_active' in body:
        group.is_active = bool(body['is_active'])
    if 'role_ids' in body:
        try:
            group.roles.set(require_roles(body['role_ids'] or []))
        except RbacConstraintError as exc:
            return error_response(exc.message, 400)
    if 'permission_ids' in body:
        permission_ids = set()
        for value in body['permission_ids'] or []:
            try:
                permission_ids.add(int(value))
            except (TypeError, ValueError):
                continue
        found = set(Menu.objects.filter(
            id__in=permission_ids, permission__gt=''
        ).values_list('id', flat=True))
        if found != permission_ids:
            return error_response(_('互斥权限不存在或未配置权限标识'), 400)
        group.permissions.set(found)
    if group.roles.count() + group.permissions.count() < 2:
        return error_response(_('互斥组至少需要两个角色或权限'), 400)
    group.save()
    return success_response(msg=_('更新成功'))


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def mutex_delete(request, pk):
    """DELETE /api/rbac/constraints/mutex/<id>/ - 删除互斥组"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from .models import RoleMutex
    deleted, _ = RoleMutex.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('互斥组不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def prerequisite_create(request):
    """POST /api/rbac/constraints/prerequisite/ - 创建前置角色"""
    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    from .engine import RbacConstraintError, validate_prerequisite
    from .models import RolePrerequisite

    body = get_request_body(request)
    try:
        role_id, prerequisite_id = validate_prerequisite(
            body.get('role_id'), body.get('prerequisite_id')
        )
    except (RbacConstraintError, TypeError, ValueError) as e:
        return error_response(getattr(e, 'message', str(e)), 400)

    item, created = RolePrerequisite.objects.get_or_create(
        role_id=role_id, prerequisite_id=prerequisite_id
    )
    return success_response({'id': item.id}, msg=_('创建成功') if created else '已存在')


@csrf_exempt
@api_login_required
@api_permission_required('role:edit')
def prerequisite_delete(request, pk):
    """DELETE /api/rbac/constraints/prerequisite/<id>/ - 删除前置角色"""
    if request.method != 'DELETE':
        return error_response('Method not allowed', 405)
    from .models import RolePrerequisite
    deleted, _ = RolePrerequisite.objects.filter(pk=pk).delete()
    if not deleted:
        return error_response(_('前置角色不存在'), 404)
    return success_response(msg=_('删除成功'))


@csrf_exempt
@api_login_required
def active_roles(request):
    """GET/POST /api/rbac/active-roles/ - 查询或切换当前会话激活角色"""
    from .engine import (
        RbacConstraintError, clear_active_roles, get_active_role_ids,
        get_assigned_role_ids, store_active_roles, validate_active_roles,
    )
    from .models import Role
    from .token_auth import generate_token

    assigned_ids = get_assigned_role_ids(request.user)
    assigned = list(Role.objects.filter(id__in=assigned_ids).values('id', 'name', 'code'))

    if request.method == 'GET':
        active_ids = get_active_role_ids(request.user)
        return success_response({
            'assigned': assigned,
            'active_ids': sorted(active_ids),
        })

    if request.method == 'POST':
        body = get_request_body(request)
        selected = None
        if 'role_ids' in body and body['role_ids'] is not None:
            try:
                selected = validate_active_roles(request.user, body['role_ids'])
            except RbacConstraintError as e:
                return error_response(e.message, 400)
            store_active_roles(request, selected)
        else:
            clear_active_roles(request)
        active_ids = get_active_role_ids(request.user)
        return success_response({
            'assigned': assigned,
            'active_ids': sorted(active_ids),
            'token': generate_token(request.user, active_roles=selected, request=request),
        }, msg='切换成功')

    return error_response('Method not allowed', 405)


# ==================== 1.4.2 数据范围节点 ====================

def _scope_node_payload(node):
    return {
        'id': node.id,
        'code': node.code,
        'name': node.name,
        'parent_id': node.parent_id,
        'sort': node.sort,
        'is_active': node.is_active,
    }


def _build_scope_tree(nodes, parent_id=None):
    tree = []
    for node in nodes:
        if node['parent_id'] == parent_id:
            item = dict(node)
            children = _build_scope_tree(nodes, node['id'])
            if children:
                item['children'] = children
            tree.append(item)
    return tree


def _scope_descendant_ids(node_id):
    from .models import ScopeNode

    result = set()
    queue = [node_id]
    while queue:
        current = queue.pop()
        for child in ScopeNode.objects.filter(parent_id=current).values_list('id', flat=True):
            if child not in result:
                result.add(child)
                queue.append(child)
    return result


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'scope:view', 'POST': 'scope:add', 'PUT': 'scope:edit', 'PATCH': 'scope:edit', 'DELETE': 'scope:delete'})
def scope_node_list(request):
    """GET/POST /api/rbac/scope-nodes/ - 组织节点树与创建入口"""
    from .models import ScopeNode

    if request.method == 'GET':
        rows = ScopeNode.objects.all().order_by('sort', 'id')
        return success_response(_build_scope_tree([_scope_node_payload(row) for row in rows]))

    if request.method == 'POST':
        body = get_request_body(request)
        code = str(body.get('code', '')).strip()
        name = str(body.get('name', '')).strip()
        if not code or not name:
            return error_response(_('节点编码和名称不能为空'), 400)
        if ScopeNode.objects.filter(code=code).exists():
            return error_response(_('节点编码已存在'), 400)
        try:
            parent_id = int(body['parent_id']) if body.get('parent_id') else None
            sort = int(body.get('sort') or 0)
        except (TypeError, ValueError):
            return error_response(_('上级节点或排序参数无效'), 400)
        node = ScopeNode.objects.create(
            code=code, name=name, parent_id=parent_id,
            sort=sort,
            is_active=bool(body.get('is_active', True)),
        )
        return success_response({'id': node.id}, msg=_('创建成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'scope:view', 'POST': 'scope:add', 'PUT': 'scope:edit', 'PATCH': 'scope:edit', 'DELETE': 'scope:delete'})
def scope_node_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/scope-nodes/<id>/ - 查询、更新或删除数据范围节点。"""
    from .models import Role, ScopeNode

    node = ScopeNode.objects.filter(pk=pk).first()
    if not node:
        return error_response(_('节点不存在'), 404)

    if request.method == 'GET':
        return success_response(_scope_node_payload(node))

    if request.method == 'PUT':
        body = get_request_body(request)
        if 'code' in body:
            code = str(body['code']).strip()
            if ScopeNode.objects.filter(code=code).exclude(pk=pk).exists():
                return error_response(_('节点编码已存在'), 400)
            node.code = code
        if 'name' in body:
            node.name = str(body['name']).strip()
        if 'parent_id' in body:
            try:
                parent_id = int(body['parent_id']) if body['parent_id'] else None
            except (TypeError, ValueError):
                return error_response(_('上级节点参数无效'), 400)
            if parent_id == pk or parent_id in _scope_descendant_ids(pk):
                return error_response(_('上级节点不能是自身或后代'), 400)
            node.parent_id = parent_id
        if 'sort' in body:
            try:
                node.sort = int(body['sort'] or 0)
            except (TypeError, ValueError):
                return error_response(_('排序参数无效'), 400)
        if 'is_active' in body:
            node.is_active = bool(body['is_active'])
        node.save()
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        if Role.objects.filter(scope_node=node.code).exists():
            return error_response(_('该节点已被角色数据范围引用，不能删除'), 409)
        from django.db import transaction
        with transaction.atomic():
            ScopeNode.objects.filter(parent_id=pk).update(parent=node.parent)
            node.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


# ==================== 1.4.2 ABAC 策略 ====================

@csrf_exempt
@api_login_required
@api_permission_required('abac:view')
def abac_resources(request):
    """GET /api/rbac/abac-resources/ - 可配置 ABAC 策略的 API 资源与字段。"""
    from .serializers import API_FIELD_REGISTRY

    rows = [
        {'resource': resource, 'fields': list(fields)}
        for resource, fields in sorted(API_FIELD_REGISTRY.items())
    ]
    return success_response(rows)


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'scope:view', 'POST': 'scope:edit', 'PUT': 'scope:edit'})
def scope_bindings(request):
    """GET/POST /api/rbac/scope-bindings/ - 查看或配置资源的数据范围字段。"""
    from .models import SystemConfig
    from .serializers import API_FIELD_REGISTRY

    key = 'rbac_scope_fields'
    if request.method in ('POST', 'PUT'):
        body = get_request_body(request)
        bindings = body.get('bindings') if isinstance(body.get('bindings'), dict) else body
        value = {}
        for resource, field in (bindings or {}).items():
            resource = str(resource or '').strip()
            field = str(field or '').strip()
            if resource and field:
                value[resource] = field
        SystemConfig.objects.update_or_create(
            key=key,
            defaults={
                'value': json.dumps(value, ensure_ascii=False),
                'description': '数据范围资源字段映射（JSON）',
                'config_type': 'json',
                'sort': 18,
            },
        )
        return success_response({'bindings': value}, msg=_('保存成功'))

    configured = {}
    row = SystemConfig.objects.filter(key=key).first()
    if row:
        try:
            loaded = json.loads(row.value or '{}')
            if isinstance(loaded, dict):
                configured = loaded
        except (TypeError, ValueError):
            configured = {}
    defaults = {'rbac.User': 'department__code'}
    fields = dict(defaults)
    fields.update(configured)
    rows = []
    for resource, resource_fields in sorted(API_FIELD_REGISTRY.items()):
        rows.append({
            'resource': resource,
            'fields': list(resource_fields),
            'scope_field': fields.get(resource, ''),
        })
    return success_response({'bindings': fields, 'resources': rows})


def _abac_payload(policy, include_expression=True):
    data = {
        'id': policy.id,
        'name': policy.name,
        'resource': policy.resource,
        'action': policy.action,
        'field': policy.field,
        'effect': policy.effect,
        'priority': policy.priority,
        'is_active': policy.is_active,
    }
    if include_expression:
        data['expression'] = policy.expression
    return data


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'abac:view', 'POST': 'abac:add', 'PUT': 'abac:edit', 'PATCH': 'abac:edit', 'DELETE': 'abac:delete'})
def abac_policy_list(request):
    """GET/POST /api/rbac/abac-policies/ - 获取或创建 ABAC 策略。"""
    from .abac import AbacError, validate_expression
    from .models import AbacPolicy

    if request.method == 'GET':
        rows = AbacPolicy.objects.all().order_by('priority', 'id')
        return success_response([_abac_payload(row) for row in rows])

    if request.method == 'POST':
        body = get_request_body(request)
        expression = str(body.get('expression', '')).strip()
        try:
            validate_expression(expression)
        except AbacError as exc:
            return error_response(_('表达式无效：%s') % exc, 400)
        if not str(body.get('name', '')).strip() or not str(body.get('resource', '')).strip():
            return error_response(_('策略名称和资源不能为空'), 400)
        policy = AbacPolicy.objects.create(
            name=str(body['name']).strip(),
            resource=str(body['resource']).strip(),
            action=str(body.get('action') or 'view').strip(),
            field=str(body.get('field') or '').strip(),
            effect=str(body.get('effect') or 'allow'),
            expression=expression,
            priority=int(body.get('priority') or 100),
            is_active=bool(body.get('is_active', True)),
        )
        return success_response({'id': policy.id}, msg=_('创建成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_by_method({'GET': 'abac:view', 'POST': 'abac:add', 'PUT': 'abac:edit', 'PATCH': 'abac:edit', 'DELETE': 'abac:delete'})
def abac_policy_detail(request, pk):
    """GET/PUT/DELETE /api/rbac/abac-policies/<id>/ - 查询、更新或删除 ABAC 策略。"""
    from .abac import AbacError, validate_expression
    from .models import AbacPolicy

    policy = AbacPolicy.objects.filter(pk=pk).first()
    if not policy:
        return error_response(_('策略不存在'), 404)

    if request.method == 'GET':
        return success_response(_abac_payload(policy))

    if request.method == 'PUT':
        body = get_request_body(request)
        simple_fields = ('name', 'resource', 'action', 'field', 'effect')
        for key in simple_fields:
            if key in body:
                setattr(policy, key, str(body[key] or '').strip())
        if 'priority' in body:
            policy.priority = int(body['priority'] or 100)
        if 'is_active' in body:
            policy.is_active = bool(body['is_active'])
        if 'expression' in body:
            expression = str(body['expression'] or '').strip()
            try:
                validate_expression(expression)
            except AbacError as exc:
                return error_response(_('表达式无效：%s') % exc, 400)
            policy.expression = expression
        policy.save()
        return success_response(msg=_('更新成功'))

    if request.method == 'DELETE':
        policy.delete()
        return success_response(msg=_('删除成功'))

    return error_response('Method not allowed', 405)


@csrf_exempt
@api_login_required
@api_permission_required('abac:view')
def abac_check(request):
    """POST /api/rbac/abac-check/ - 策略调试与前端字段/行级控制"""
    from .abac import evaluate_policies

    if request.method != 'POST':
        return error_response('Method not allowed', 405)
    body = get_request_body(request)
    target_user = request.user
    user_id = body.get('user_id')
    if user_id:
        target_user = _get_user_model().objects.filter(pk=user_id).first()
        if target_user is None:
            return error_response(_('目标用户不存在'), 404)
    if (
        target_user != request.user
        and getattr(target_user, 'is_superuser', False)
        and not getattr(request.user, 'is_superuser', False)
    ):
        return error_response(_('无权以超级管理员上下文调试策略'), 403)
    decision = evaluate_policies(
        target_user,
        str(body.get('action') or 'view'),
        body.get('resource') or '',
        field=str(body.get('field') or ''),
        extra_context=body.get('context') if isinstance(body.get('context'), dict) else None,
    )
    return success_response({
        'allowed': decision.allowed,
        'matched': decision.matched,
        'errors': decision.errors,
    })


@csrf_exempt
@api_login_required
def frontend_permissions(request):
    """GET /api/rbac/frontend/permissions/ - Vue/React SDK 的统一权限数据入口"""
    from .engine import visible_menu_queryset
    from .models import AbacPolicy, ScopeNode
    from .permissions import has_permission
    from .plugins import list_plugins

    if request.method != 'GET':
        return error_response('Method not allowed', 405)

    menus = visible_menu_queryset(request.user, 'frontend').order_by('sort', 'id')
    language = getattr(request.user, 'language', 'zh-hans')
    menu_rows = [{
        'id': menu.id, 'parent_id': menu.parent_id, 'name': menu.get_name_by_lang(language),
        'path': menu.path, 'component': menu.component, 'menu_type': menu.menu_type,
        'permission': menu.permission, 'icon': menu.icon, 'sort': menu.sort,
    } for menu in menus]
    scope_nodes = list(ScopeNode.objects.filter(is_active=True).order_by('sort', 'id').values(
        'id', 'code', 'name', 'parent_id', 'sort'
    ))
    can_view_policies = (
        bool(getattr(request.user, 'is_superuser', False))
        or has_permission(request.user, 'abac:view', request)
    )
    policies = [
        _abac_payload(row, include_expression=False)
        for row in AbacPolicy.objects.filter(is_active=True)
    ] if can_view_policies else []
    permissions = _get_user_permissions(request.user)
    page_permissions, button_actions, catalog = _permission_catalog_payload(
        request.user, permissions
    )
    return success_response({
        'user': {
            'id': request.user.pk,
            'username': getattr(request.user, 'username', ''),
            'language': language,
            'is_superuser': bool(getattr(request.user, 'is_superuser', False)),
        },
        'permissions': permissions,
        'roles': list(request.user.roles.values('id', 'code', 'name')) if hasattr(request.user, 'roles') else [],
        'menus': _build_menu_tree(menu_rows),
        'plugins': list_plugins(),
        'scope_nodes': _build_scope_tree(scope_nodes),
        'abac_policies': policies,
        'page_permissions': page_permissions,
        'button_actions': button_actions,
        'permission_catalog': catalog,
    })
