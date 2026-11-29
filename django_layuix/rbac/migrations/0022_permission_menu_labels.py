# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-28
# @FileName  : 0022_permission_menu_labels.py
# -----------------------------
from django.db import migrations
from django.db.models import Q

from django_layuix.rbac.permission_registry import permission_label


def rename_permission_menus(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    rows = Menu.objects.exclude(permission='').filter(
        Q(name__contains=':') | Q(name__exact='')
    )
    for row in rows.iterator():
        label = permission_label(row.permission)
        if label == row.name:
            continue
        row.name = label
        row.name_zh_hans = permission_label(row.permission, 'zh-hans')
        row.name_en = permission_label(row.permission, 'en')
        row.save(update_fields=['name', 'name_zh_hans', 'name_en', 'update_time'])


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0021_menu_permission_source'),
    ]

    operations = [
        migrations.RunPython(rename_permission_menus, noop_reverse),
    ]
