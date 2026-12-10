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
from django.utils.translation import gettext


def _get_django_version():
    import django
    return django.get_version()


def _get_db_info():
    """读取数据库连接信息；主题-only 模式不依赖 rbac 模型。"""
    from django.db import connections

    connection = connections['default']
    info = {
        'engine': connection.settings_dict.get('ENGINE', ''),
        'vendor': connection.vendor,
    }
    try:
        with connection.cursor() as cursor:
            if connection.vendor == 'sqlite':
                cursor.execute('SELECT sqlite_version()')
            elif connection.vendor == 'mysql':
                cursor.execute('SELECT VERSION()')
            else:
                cursor.execute('SELECT version()')
            row = cursor.fetchone()
            info['version'] = row[0] if row else ''
    except Exception:
        info['version'] = ''
    return info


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
        return JsonResponse({'code': 401, 'msg': gettext('未登录')}, status=401)
    return JsonResponse({'code': 200, 'msg': gettext('success'), 'data': system_info(request)})


def core_mode_view(request):
    """GET /api/core/mode/ - 返回当前安装模式，供前端 Dashboard 降级。"""
    theme_only = bool(getattr(settings, 'LAYUI_CONFIG', {}).get('theme_only'))
    return JsonResponse({
        'code': 200, 'msg': gettext('success'),
        'data': {
            'theme_only': theme_only,
            'rbac_available': not theme_only,
            'system_info_url': '/admin/api/core/system-info/',
        },
    })
