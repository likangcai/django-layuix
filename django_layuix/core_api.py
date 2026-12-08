# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : core_api.py
# -----------------------------
"""核心轻量 API：主题-only 模式下的 Dashboard 数据源。

只依赖 Django 与 psutil，不访问 rbac 模型/表，因此主题-only 安装也可使用。
"""
import platform
import socket
from datetime import datetime

from django.conf import settings
from django.http import JsonResponse


def _get_django_version():
    import django
    return django.get_version()


def _bytes_to_human(n):
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if abs(n) < 1024:
            return '%.2f %s' % (n, unit)
        n /= 1024
    return '%.2f PB' % n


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

    return data



def system_info_view(request):
    """GET /api/core/system-info/ - 系统监控信息（CPU/内存/磁盘/网络）。"""
    if not request.user.is_authenticated:
        return JsonResponse({'code': 401, 'msg': '未登录'}, status=401)
    return JsonResponse({'code': 200, 'msg': 'success', 'data': system_info(request)})


def core_mode_view(request):
    """GET /api/core/mode/ - 返回当前安装模式，供前端 Dashboard 降级。"""
    theme_only = bool(getattr(settings, 'LAYUI_CONFIG', {}).get('theme_only'))
    return JsonResponse({
        'code': 200, 'msg': 'success',
        'data': {
            'theme_only': theme_only,
            'rbac_available': not theme_only,
            'system_info_url': '/admin/api/core/system-info/',
        },
    })


def core_theme_view(request):
    """GET/POST/DELETE /api/core/theme/ - 主题-only 模式的主题编辑器。

    主题-only 没有 UserProfile.custom_theme 字段，用 session 存储当前会话的
    自定义主题；服务端只做白名单校验与 CSS 生成，数据不跨设备同步。
    """
    from django_layuix.rbac.custom_theme import (
        DEFAULT_THEME, build_theme_css, normalize_theme,
        theme_variables_for_frontend,
    )

    if not request.user.is_authenticated:
        return JsonResponse({'code': 401, 'msg': '未登录'}, status=401)

    session_key = 'layui_core_custom_theme'
    if request.method == 'GET':
        variables = normalize_theme(request.session.get(session_key))
        return JsonResponse({
            'code': 200, 'msg': 'success',
            'data': {
                'variables': variables, 'defaults': DEFAULT_THEME,
                'cssVariables': theme_variables_for_frontend(variables),
                'css': build_theme_css(variables),
            },
        })

    if request.method == 'DELETE':
        request.session.pop(session_key, None)
        variables = dict(DEFAULT_THEME)
        return JsonResponse({
            'code': 200, 'msg': 'success',
            'data': {
                'variables': variables, 'defaults': DEFAULT_THEME,
                'cssVariables': theme_variables_for_frontend(variables),
                'css': build_theme_css(variables),
            },
        })

    if request.method == 'POST':
        import json
        try:
            body = json.loads(request.body.decode('utf-8')) if request.body else {}
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'code': 400, 'msg': '请求体不是合法 JSON'}, status=400)
        payload = body.get('variables') if isinstance(body.get('variables'), dict) else body
        variables = normalize_theme(payload)
        request.session[session_key] = variables
        return JsonResponse({
            'code': 200, 'msg': 'success',
            'data': {
                'variables': variables, 'defaults': DEFAULT_THEME,
                'cssVariables': theme_variables_for_frontend(variables),
                'css': build_theme_css(variables),
            },
        })

    return JsonResponse({'code': 405, 'msg': 'Method not allowed'}, status=405)
