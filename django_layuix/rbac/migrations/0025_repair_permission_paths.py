# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : 0025_repair_permission_paths.py
# -----------------------------
from django.db import migrations

from django_layuix.rbac.permission_registry import repair_permission_paths


def backfill_permission_paths(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    repair_permission_paths(model=Menu)


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0024_repair_region_parents'),
    ]

    operations = [
        migrations.RunPython(backfill_permission_paths, noop_reverse),
    ]
