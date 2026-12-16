# -*- coding: utf-8 -*-
"""彻底删除批量任务模型与菜单权限记录。"""
from django.db import migrations


def remove_batch_task_menus(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    Menu.objects.filter(
        path='/static/layui/pages/batch-task.html'
    ).delete()
    Menu.objects.filter(
        permission__in=('batch:view', 'batch:edit')
    ).delete()


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0021_remove_ops_automation_menu'),
    ]

    operations = [
        migrations.RunPython(remove_batch_task_menus, noop_reverse),
        migrations.DeleteModel(name='BatchTask'),
    ]
