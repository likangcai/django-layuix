# -*- coding: utf-8 -*-
"""审计日志新增数据来源，并按批次前缀回填存量记录。"""
from django.db import migrations, models


def backfill_source(apps, schema_editor):
    SshOperationLog = apps.get_model('django_layuix_ops', 'SshOperationLog')
    SshOperationLog.objects.filter(batch_id__startswith='terminal-').update(source='terminal')
    SshOperationLog.objects.filter(command__startswith='<interactive shell>').update(source='terminal')
    SshOperationLog.objects.filter(batch_id__startswith='sched-').update(source='scheduled')
    SshOperationLog.objects.filter(batch_id__startswith='batch-').update(source='batch')


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0014_fix_blacklist_seed_patterns'),
    ]

    operations = [
        migrations.AddField(
            model_name='sshoperationlog',
            name='source',
            field=models.CharField(
                choices=[
                    ('single', '单机执行'),
                    ('batch', '批量执行'),
                    ('scheduled', '定时任务'),
                    ('terminal', '终端'),
                ],
                default='single', max_length=20, verbose_name='数据来源',
            ),
        ),
        migrations.AddIndex(
            model_name='sshoperationlog',
            index=models.Index(fields=['source', 'create_time'], name='idx_ops_ssh_source_time'),
        ),
        migrations.RunPython(backfill_source, noop_reverse),
    ]
