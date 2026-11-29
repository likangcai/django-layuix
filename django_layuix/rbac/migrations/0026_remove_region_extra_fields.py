# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : 0026_remove_region_extra_fields.py
# -----------------------------
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0025_repair_permission_paths'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='region',
            name='area_code',
        ),
        migrations.RemoveField(
            model_name='region',
            name='pinyin',
        ),
        migrations.RemoveField(
            model_name='region',
            name='zip_code',
        ),
    ]
