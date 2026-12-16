# -*- coding: utf-8 -*-
"""自愈存量库中被写错的“服务器管理”与“AI 能力”菜单路径。

“服务器管理”曾与“监控平台”共用 monitor.html，或残留 /ops/server、
ai-config.html 等旧路径；“AI 能力”曾残留 ai-config.html。
仅修正命中已知错误值的行，不覆盖管理员自定义的其他路径。
"""
from django.db import migrations

# (菜单名称, 已知错误路径, 正确路径)
PATH_REPAIRS = (
    (
        '服务器管理',
        ('/static/layui/pages/monitor.html', '/ops/server', '/static/layui/pages/ai-config.html'),
        '/static/layui/pages/server.html',
    ),
    (
        'AI 能力',
        ('/static/layui/pages/ai-config.html',),
        '/static/layui/pages/ai-capabilities.html',
    ),
)


def repair_ops_menu_paths(apps, schema_editor):
    Menu = apps.get_model('django_layuix_rbac', 'Menu')
    db_alias = schema_editor.connection.alias
    for name, wrong_paths, correct_path in PATH_REPAIRS:
        Menu.objects.using(db_alias).filter(
            name=name, path__in=wrong_paths
        ).update(path=correct_path)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0019_cleanup_legacy_ai_menu'),
    ]

    operations = [
        migrations.RunPython(repair_ops_menu_paths, noop_reverse),
    ]
