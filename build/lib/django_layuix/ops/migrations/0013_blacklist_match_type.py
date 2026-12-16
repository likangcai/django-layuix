# -*- coding: utf-8 -*-
"""命令黑名单支持字符串匹配，并按创建时间倒序展示。"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0012_deactivate_incomplete_credentials'),
    ]

    operations = [
        migrations.AddField(
            model_name='commandblacklist',
            name='match_type',
            field=models.CharField(
                choices=[('regex', '正则表达式'), ('contains', '字符串包含')],
                default='regex', max_length=20, verbose_name='匹配类型',
            ),
        ),
        migrations.AlterField(
            model_name='commandblacklist',
            name='pattern',
            field=models.TextField(help_text='按匹配类型解析；命中命令原文时拦截', verbose_name='匹配规则'),
        ),
        migrations.AlterModelOptions(
            name='commandblacklist',
            options={
                'db_table': 'ops_command_blacklist',
                'verbose_name': '命令黑名单',
                'verbose_name_plural': '命令黑名单',
                'ordering': ['-create_time'],
            },
        ),
    ]
