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
import logging
import os

logger = logging.getLogger(__name__)

REDIS_URL_ENV = 'LAYUIX_ARQ_REDIS_URL'


def get_redis_url(default='redis://127.0.0.1:6379/0'):
    return os.environ.get(REDIS_URL_ENV, default)


def parse_cron_field(value, min_value=0, max_value=59):
    """解析单个 cron 字段，返回 int/list/None（None 表示任意值）。

    支持：*、5、*/5、1-5、1,3,5 及组合（如 1-5/2）。
    start/end/step 必须落在 [min_value, max_value] 内，越界直接抛 ValueError，
    不再静默裁剪（例如 99 分不能被当成 59 分）。
    """
    if not value or value == '*':
        return None

    def validate(number):
        if not min_value <= number <= max_value:
            raise ValueError(
                'cron 数值 %s 超出范围 [%s,%s]：%s'
                % (number, min_value, max_value, value)
            )
        return number

    values = set()
    for part in value.split(','):
        step = 1
        if '/' in part:
            base, step_text = part.split('/', 1)
            if not step_text.isdigit() or int(step_text) <= 0:
                raise ValueError('非法 cron 步长：%s' % value)
            step = validate(int(step_text))
        else:
            base = part
        if base == '*':
            start, end = min_value, max_value
        elif '-' in base:
            begin, finish = base.split('-', 1)
            if not begin.isdigit() or not finish.isdigit():
                raise ValueError('非法 cron 区间：%s' % value)
            start, end = int(begin), int(finish)
        elif base.isdigit():
            start = end = int(base)
        else:
            raise ValueError('非法 cron 字段：%s' % value)
        validate(start)
        validate(end)
        if start > end:
            raise ValueError('非法 cron 区间（起大于止）：%s' % value)
        values.update(range(start, end + 1, step))

    if not values:
        return None
    ordered = sorted(values)
    return ordered[0] if len(ordered) == 1 else ordered


def build_cron_jobs(rows):
    """兼容函数：返回动态轮询 job，不再按启动时 rows 快照生成静态 cron job。

    定时任务在每次触发时由 poll_scheduled_commands 从数据库读取并按五段 cron
    判断是否执行，UI 新建/修改任务后无需重启 worker 即可生效。
    rows 参数保留以兼容既有调用方与测试，但不再被使用。

    arq>=0.26 的 cron minute 字段只接受 int/set/list/tuple/None，字符串 '*'
    会在调度阶段触发 RuntimeError，因此用 list(range(60)) 表示每分钟轮询。
    """
    from arq import cron

    return [cron(poll_scheduled_commands, minute=list(range(60)))]


def _run_scheduled_command_sync(scheduled_command_id):
    """同步执行体：Django ORM 与 SSH 都是阻塞调用，必须在 worker 线程中运行。"""
    from django.utils import timezone
    from django_layuix.ops.models import ScheduledCommand
    from django_layuix.ops.security import check_command_safety
    from django_layuix.ops.views import execute_on_server

    row = ScheduledCommand.objects.filter(pk=scheduled_command_id, is_active=True).first()
    if not row:
        return {'ok': False, 'reason': '任务不存在或已停用'}
    # 与 Web 执行路径共用同一套命令安全检查，且必须在连接任何服务器之前执行。
    # 任务可能由旧版本或接口外写入，worker 不能假定保存时已校验过命令。
    reason = check_command_safety(row.command)
    if reason:
        logger.warning(
            '定时任务 %s 命令未通过安全检查，跳过全部目标服务器：%s', row.pk, reason,
        )
        return {
            'ok': False,
            'task_id': row.pk,
            'reason': reason,
            'results': [{
                'server_id': None,
                'success': False,
                'error': reason,
            }],
        }
    results = []
    for server in row.servers.filter(is_active=True):
        result, err = execute_on_server(
            server, row.command, user=None, batch_id='sched-%s' % row.pk,
            timeout=row.timeout, source='scheduled',
        )
        results.append(result or {
            'server_id': server.pk, 'success': False,
            'error': err.content.decode() if err else '执行失败',
        })
    row.last_run_at = timezone.now()
    row.save(update_fields=['last_run_at', 'update_time'])
    return {'ok': True, 'task_id': row.pk, 'results': results}


def _cron_field_matches(parsed, current):
    """解析后的 cron 字段是否匹配当前值；None 表示任意。"""
    if parsed is None:
        return True
    allowed = parsed if isinstance(parsed, (list, tuple, set)) else [parsed]
    return current in allowed


async def poll_scheduled_commands(ctx):
    """由 arq cron 每分钟调度，动态读取启用的定时任务并按五段 cron 判断是否触发。

    配置在每次触发时从数据库读取，UI 新建/修改任务后无需重启 worker 即可生效。
    Django ORM 是阻塞调用，必须在 sync_to_async 线程中读取；命中时复用同步执行体
    _run_scheduled_command_sync（其内部仍强制执行 check_command_safety）。
    """
    from datetime import datetime
    from asgiref.sync import sync_to_async

    def _load_rows():
        from django_layuix.ops.models import ScheduledCommand
        return list(ScheduledCommand.objects.filter(is_active=True))

    rows = await sync_to_async(_load_rows)()
    now = datetime.now()

    for row in rows:
        expression = row.cron_expression or ''
        parts = expression.split()
        if len(parts) != 5:
            logger.warning(
                '跳过定时任务 %s：Cron 表达式不是 5 段：%r',
                getattr(row, 'pk', None), expression,
            )
            continue
        minute, hour, dom, month, dow = parts
        try:
            parsed_minute = parse_cron_field(minute, 0, 59)
            parsed_hour = parse_cron_field(hour, 0, 23)
            parsed_dom = parse_cron_field(dom, 1, 31)
            parsed_month = parse_cron_field(month, 1, 12)
            # 标准 cron 星期：0/7=周日，1=周一 ... 6=周六
            parsed_weekday = parse_cron_field(dow, 0, 7)
        except ValueError as exc:
            # 任一段非法（含 */0、越界值）都跳过，但必须留下带任务 id 与原始表达式
            # 的告警，不能静默吞掉。
            logger.warning(
                '跳过定时任务 %s：非法 Cron 表达式 %r（%s）',
                getattr(row, 'pk', None), expression, exc,
            )
            continue

        # 映射公式：(standard + 6) % 7 —— 0→6(周日), 1→0(周一), ..., 7→6(周日)
        # 映射到 Python datetime.weekday()：0=周一 ... 6=周日
        if isinstance(parsed_weekday, list):
            weekday = sorted({(value + 6) % 7 for value in parsed_weekday})
        elif parsed_weekday is not None:
            weekday = (parsed_weekday + 6) % 7
        else:
            weekday = None

        if not _cron_field_matches(parsed_minute, now.minute):
            continue
        if not _cron_field_matches(parsed_hour, now.hour):
            continue
        if not _cron_field_matches(parsed_dom, now.day):
            continue
        if not _cron_field_matches(parsed_month, now.month):
            continue
        if not _cron_field_matches(weekday, now.weekday()):
            continue

        try:
            await sync_to_async(_run_scheduled_command_sync)(row.pk)
        except Exception:
            # 单个任务失败不得中断同轮后续任务；保留任务 ID 便于定位。
            logger.exception('执行定时任务 %s 失败，继续本轮后续任务', getattr(row, 'pk', None))
            continue


async def run_scheduled_command(ctx, scheduled_command_id, day_of_month=None, month=None):
    """ARQ 任务入口。

    arq 的 cron 不直接支持日/月字段，这里在触发时补齐过滤，保证五段语义一致。
    arq 在 asyncio 事件循环里执行协程；Django ORM（默认）禁止在事件循环中
    同步访问，paramiko 也是阻塞调用，因此统一用 sync_to_async 包裹。
    """
    from datetime import datetime
    from asgiref.sync import sync_to_async

    now = datetime.now()
    if not _cron_field_matches(day_of_month, now.day):
        return {'ok': True, 'reason': 'day_of_month_not_matched'}
    if not _cron_field_matches(month, now.month):
        return {'ok': True, 'reason': 'month_not_matched'}
    return await sync_to_async(_run_scheduled_command_sync)(scheduled_command_id)


def build_worker_settings(rows=None):
    """构造 arq WorkerSettings 类。

    rows 参数保留以兼容既有调用方，但不再在启动时读取任务快照；定时任务由
    build_cron_jobs 返回的动态轮询 job 每分钟从数据库读取，UI 新建/修改后立即生效。
    """
    from arq.connections import RedisSettings

    return type('WorkerSettings', (), {
        'functions': [run_scheduled_command],
        'cron_jobs': build_cron_jobs(rows or []),
        'redis_settings': RedisSettings.from_dsn(get_redis_url()),
    })
