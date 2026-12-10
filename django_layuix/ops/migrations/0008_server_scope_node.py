# -*- coding: utf-8 -*-
"""为服务器增加数据范围节点字段。"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_ops', '0007_optimistic_lock_versions'),
    ]

    operations = [
        migrations.AddField(
            model_name='server',
            name='scope_node',
            field=models.CharField(
                blank=True, default='', max_length=100, verbose_name='数据范围节点',
            ),
        ),
    ]
