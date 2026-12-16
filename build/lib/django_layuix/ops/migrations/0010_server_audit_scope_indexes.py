# -*- coding: utf-8 -*-
"""为服务器与审计日志补充范围索引，并快照审计范围节点。"""
from django.db import migrations, models


def backfill_audit_scope(apps, schema_editor):
    SshOperationLog = apps.get_model('django_layuix_ops', 'SshOperationLog')
    for log in SshOperationLog.objects.filter(scope_node='', server__isnull=False).iterator():
        scope_node = log.server.scope_node or ''
        if scope_node:
            SshOperationLog.objects.filter(pk=log.pk).update(scope_node=scope_node)


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0009_credential_scope_and_inline_migration'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='server',
            index=models.Index(fields=['scope_node', 'is_active'], name='idx_ops_server_scope_active'),
        ),
        migrations.AddIndex(
            model_name='server',
            index=models.Index(fields=['is_active', 'auth_type'], name='idx_ops_server_active_auth'),
        ),
        migrations.AddField(
            model_name='sshoperationlog',
            name='scope_node',
            field=models.CharField(
                blank=True, default='', max_length=100,
                verbose_name='数据范围节点快照',
                help_text='服务器删除后仍按原范围过滤审计记录',
            ),
        ),
        migrations.AddIndex(
            model_name='sshoperationlog',
            index=models.Index(fields=['scope_node', 'create_time'], name='idx_ops_ssh_scope_time'),
        ),
        migrations.RunPython(backfill_audit_scope, noop_reverse),
    ]
