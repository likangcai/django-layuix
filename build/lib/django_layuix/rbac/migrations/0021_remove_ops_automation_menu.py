# -*- coding: utf-8 -*-
"""把运维自动化入口收敛到统一的服务器运维工作台。

仅按 name + path 精确删除内置“运维自动化”菜单，同时让“服务器管理”
菜单以“运维管理”展示并保留 server:view 权限码；重复执行不会重复修改。
"""
from django.db import migrations

SERVER_NAME = '服务器管理'
SERVER_PATH = '/static/layui/pages/server.html'
LEGACY_NAME = '运维自动化'
LEGACY_PATH = '/static/layui/pages/ops-automation.html'
WORKBENCH_FIELDS = {
    'name_en': 'Ops Workbench',
    'name_zh_hans': '运维管理',
    'permission': 'server:view',
}


def consolidate_ops_workbench(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    db_alias = schema_editor.connection.alias
    menus = Menu.objects.using(db_alias)

    target = menus.filter(name=SERVER_NAME, path=SERVER_PATH).order_by('id').first()
    legacy = menus.filter(name=LEGACY_NAME, path=LEGACY_PATH)
    if target:
        # 有管理员挂过子菜单时改挂到统一入口，避免遗留悬空父级。
        menus.filter(parent__in=legacy).update(parent=target)

        updates = {}
        for field, value in WORKBENCH_FIELDS.items():
            if getattr(target, field) != value:
                updates[field] = value
        if updates:
            Menu.objects.using(db_alias).filter(pk=target.pk).update(**updates)

    legacy.delete()


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0020_repair_ops_menu_paths'),
    ]

    operations = [
        migrations.RunPython(consolidate_ops_workbench, noop_reverse),
    ]
