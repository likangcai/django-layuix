# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : 0024_repair_region_parents.py
# -----------------------------
from django.db import migrations

from django_layuix.rbac.region_tree import repair_region_parents


def backfill_region_parents(apps, schema_editor):
    Region = apps.get_model('django_layuix_rbac', 'Region')
    repair_region_parents(Region)


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0023_remove_is_tester'),
    ]

    operations = [
        migrations.RunPython(backfill_region_parents, noop_reverse),
    ]
