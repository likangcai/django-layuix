# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-30
# @FileName  : celery.py
# -----------------------------
"""可选的 Celery Beat 任务示例；不引入 Celery 核心依赖。"""

try:
    from celery import shared_task
except ImportError:  # pragma: no cover - 未安装 celery 时仍可直接调用函数
    shared_task = None


def cleanup_expired_tokens_task():
    """清理过期令牌，可被 Celery Beat 或手动调度。"""
    from django_layuix.rbac.token_auth import cleanup_expired_tokens

    return cleanup_expired_tokens()


if shared_task is not None:
    cleanup_expired_tokens_task = shared_task(
        name='django_layuix.cleanup_expired_tokens'
    )(cleanup_expired_tokens_task)


CLEANUP_TOKEN_BEAT_SCHEDULE = {
    'django-layuix-cleanup-expired-tokens': {
        'task': 'django_layuix.cleanup_expired_tokens',
        'schedule': 86400.0,
    },
}
