# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : arq.py
# -----------------------------
"""可选 ARQ 异步任务集成（不强制安装 arq）。

用法（项目 worker 配置 myproject/arq_worker.py）：
    from django_layuix.integrations.arq import WorkerSettings
    # 启动：arq myproject.arq_worker.WorkerSettings

Redis 地址：环境变量 LAYUIX_ARQ_REDIS_URL，默认 redis://127.0.0.1:6379/0。
"""
import os

REDIS_URL_ENV = 'LAYUIX_ARQ_REDIS_URL'


def get_redis_url(default='redis://127.0.0.1:6379/0'):
    return os.environ.get(REDIS_URL_ENV, default)


def build_cron_jobs(rows):
    """把 ScheduledCommand 行列表转成 arq cron_jobs 列表。

    仅支持 5 段 cron 中的分钟/小时/星期数字或 *；复杂表达式请用 arq 原生 cron 配置。
    """
    from arq import cron

    jobs = []
    for row in rows:
        parts = (row.cron_expression or '').split()
        if len(parts) != 5:
            continue
        minute, hour, dom, month, dow = parts

        def parse(value):
            if value == '*' or not value.isdigit():
                return None
            return int(value)

        jobs.append(cron(
            run_scheduled_command,
            minute=parse(minute), hour=parse(hour), weekday=parse(dow),
            args=(row.pk,), unique=True,
        ))
    return jobs


async def run_scheduled_command(ctx, scheduled_command_id):
    """ARQ 任务入口：执行一条 ScheduledCommand。"""
    from django.utils import timezone
    from django_layuix.ops.models import ScheduledCommand
    from django_layuix.ops.views import execute_on_server

    row = ScheduledCommand.objects.filter(pk=scheduled_command_id, is_active=True).first()
    if not row:
        return {'ok': False, 'reason': '任务不存在或已停用'}
    results = []
    for server in row.servers.filter(is_active=True):
        result, err = execute_on_server(
            server, row.command, user=None, batch_id='sched-%s' % row.pk,
            timeout=row.timeout,
        )
        results.append(result or {
            'server_id': server.pk, 'success': False,
            'error': err.content.decode() if err else '执行失败',
        })
    row.last_run_at = timezone.now()
    row.save(update_fields=['last_run_at', 'update_time'])
    return {'ok': True, 'task_id': row.pk, 'results': results}


def build_worker_settings(rows=None):
    """构造 arq WorkerSettings 类。rows 为启用的 ScheduledCommand 列表。"""
    from arq.connections import RedisSettings

    rows = rows if rows is not None else []
    try:
        from django_layuix.ops.models import ScheduledCommand
        rows = list(rows) + list(ScheduledCommand.objects.filter(is_active=True))
    except Exception:
        pass

    return type('WorkerSettings', (), {
        'functions': [run_scheduled_command],
        'cron_jobs': build_cron_jobs(rows),
        'redis_settings': RedisSettings.from_dsn(get_redis_url()),
    })
