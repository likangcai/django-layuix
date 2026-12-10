# -*- coding: utf-8 -*-
"""将旧“AI 配置”菜单合并到“AI 能力”。"""
from django.db import migrations


def remove_ai_config_menu(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    db_alias = schema_editor.connection.alias
    legacy = Menu.objects.using(db_alias).filter(
        name='AI 配置', path='/ops/ai-config'
    ).first()
    if not legacy:
        return
    target = Menu.objects.using(db_alias).filter(
        name='AI 能力', path='/static/layui/pages/ai-capabilities.html'
    ).first()
    children = Menu.objects.using(db_alias).filter(parent=legacy)
    if target:
        children.update(parent=target)
    else:
        children.delete()
    legacy.delete()


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0017_plugin_schema_hardening'),
    ]

    operations = [
        migrations.RunPython(remove_ai_config_menu, noop_reverse),
    ]
