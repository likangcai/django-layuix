# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : 0023_remove_is_tester.py
# -----------------------------
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0022_permission_menu_labels'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='userprofile',
            name='is_tester',
        ),
    ]
