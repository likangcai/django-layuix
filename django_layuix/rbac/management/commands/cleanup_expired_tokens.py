# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-30
# @FileName  : cleanup_expired_tokens.py
# -----------------------------
from django.core.management.base import BaseCommand

from django_layuix.rbac.token_auth import cleanup_expired_tokens


class Command(BaseCommand):
    help = '清理过期的 AuthToken 记录与缓存'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只统计，不删除')
        parser.add_argument('--batch-size', type=int, default=0, help='单次最多清理的条数，0 表示不限制')

    def handle(self, *args, **options):
        count = cleanup_expired_tokens(
            batch_size=options['batch_size'],
            dry_run=options['dry_run'],
        )
        prefix = 'dry-run: ' if options['dry_run'] else ''
        self.stdout.write(self.style.SUCCESS(
            '{}expired tokens: {}'.format(prefix, count)
        ))
