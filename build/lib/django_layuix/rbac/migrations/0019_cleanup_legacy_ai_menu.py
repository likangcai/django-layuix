# -*- coding: utf-8 -*-
"""兜底清理不同路径写法的旧“AI 配置”菜单。"""
from django.db import migrations

LEGACY_PATHS = ('/ops/ai-config', '/static/layui/pages/ai-config.html')
TARGET_PATH = '/static/layui/pages/ai-capabilities.html'


def cleanup_legacy_ai_menu(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    db_alias = schema_editor.connection.alias
    legacy = Menu.objects.using(db_alias).filter(
        name='AI 配置', path__in=LEGACY_PATHS
    )
    if not legacy.exists():
        return
    target = Menu.objects.using(db_alias).filter(
        name='AI 能力', path=TARGET_PATH
    ).first()
    children = Menu.objects.using(db_alias).filter(parent__in=legacy)
    if target:
        children.update(parent=target)
    else:
        children.delete()
    legacy.delete()


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0018_remove_ai_config_menu'),
    ]

    operations = [
        migrations.RunPython(cleanup_legacy_ai_menu, noop_reverse),
    ]
