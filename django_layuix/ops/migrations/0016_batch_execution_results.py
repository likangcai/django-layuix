# -*- coding: utf-8 -*-
"""批量执行结果落库，避免缓存过期或服务重启后丢失。"""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('django_layuix_ops', '0015_audit_source'),
    ]

    operations = [
        migrations.CreateModel(
            name='BatchExecutionResult',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('batch_id', models.CharField(db_index=True, max_length=64, verbose_name='批次ID')),
                ('server_snapshot', models.CharField(blank=True, default='', max_length=300, verbose_name='服务器快照')),
                ('scope_node', models.CharField(blank=True, default='', max_length=100, verbose_name='数据范围节点')),
                ('command', models.TextField(verbose_name='执行命令')),
                ('success', models.BooleanField(default=False, verbose_name='成功')),
                ('exit_code', models.IntegerField(default=-1, verbose_name='退出码')),
                ('output', models.TextField(blank=True, default='', verbose_name='标准输出')),
                ('error', models.TextField(blank=True, default='', verbose_name='错误输出')),
                ('duration_ms', models.IntegerField(default=0, verbose_name='耗时(毫秒)')),
                ('create_time', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('execute_time', models.DateTimeField(default=django.utils.timezone.now, verbose_name='执行时间')),
                ('server', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='batch_results', to='django_layuix_ops.server', verbose_name='目标服务器')),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL, verbose_name='执行人')),
            ],
            options={
                'db_table': 'ops_batch_execution_result',
                'verbose_name': '批量执行结果',
                'verbose_name_plural': '批量执行结果',
                'ordering': ['-create_time'],
            },
        ),
        migrations.AddIndex(
            model_name='batchexecutionresult',
            index=models.Index(fields=['batch_id', 'create_time'], name='idx_ops_batch_result_batch'),
        ),
        migrations.AddIndex(
            model_name='batchexecutionresult',
            index=models.Index(fields=['scope_node', 'create_time'], name='idx_ops_batch_result_scope'),
        ),
    ]
