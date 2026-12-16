# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : repair_region_parents.py
# -----------------------------
from django.core.management.base import BaseCommand

from django_layuix.rbac.region_tree import repair_region_parents


class Command(BaseCommand):
    help = '按行政编码回填地区数据的父子关系'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只统计，不写入数据库')
        parser.add_argument('--batch-size', type=int, default=2000, help='批量更新大小')

    def handle(self, *args, **options):
        result = repair_region_parents(
            dry_run=options['dry_run'],
            batch_size=options['batch_size'],
        )
        prefix = 'dry-run: ' if result['dry_run'] else ''
        self.stdout.write(self.style.SUCCESS(
            '{}regions total={total} changed={changed} missing_parent={missing_parent}'.format(
                prefix, **result,
            )
        ))
