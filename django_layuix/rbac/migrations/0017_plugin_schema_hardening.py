# -*- coding: utf-8 -*-
"""插件表结构加固：修复软删清理空操作，并补齐高频查询索引与状态约束。"""
import django
from django.db import migrations, models

# Django 5.1 起 CheckConstraint 使用 condition，旧版使用 check。
_CHECK_CONSTRAINT_CONDITION_KWARG = 'condition' if django.VERSION >= (5, 1) else 'check'


def release_soft_deleted_catalog_keys(apps, schema_editor):
    """绕过 SoftDeleteManager，释放软删菜单占用的 catalog_key 唯一键。"""
    table = schema_editor.quote_name('sys_menu')
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            'UPDATE %s SET catalog_key = NULL '
            'WHERE deleted_at IS NOT NULL AND catalog_key IS NOT NULL' % table
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0016_oauth2_client_is_public'),
    ]

    operations = [
        migrations.RunPython(release_soft_deleted_catalog_keys, noop_reverse),
        migrations.AddIndex(
            model_name='menu',
            index=models.Index(
                fields=['plugin_key', 'status', 'visible', 'sort', 'id'],
                name='idx_menu_plugin_status_sort',
            ),
        ),
        migrations.AddIndex(
            model_name='pluginregistry',
            index=models.Index(
                fields=['is_active', 'key'], name='idx_plugin_registry_active_key'
            ),
        ),
        migrations.AddConstraint(
            model_name='pluginregistry',
            constraint=models.CheckConstraint(**{
                _CHECK_CONSTRAINT_CONDITION_KWARG: models.Q((
                    'install_status__in',
                    ['registered', 'installed', 'pending_restart', 'failed'],
                )),
                'name': 'ck_plugin_install_status',
            }),
        ),
        migrations.AddConstraint(
            model_name='pluginregistry',
            constraint=models.CheckConstraint(**{
                _CHECK_CONSTRAINT_CONDITION_KWARG: models.Q((
                    'source__in', ['app', 'entry_point', 'installed']
                )),
                'name': 'ck_plugin_source',
            }),
        ),
    ]
