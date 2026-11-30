# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-30
# @FileName  : 0029_add_job_level.py
# -----------------------------
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0028_add_position_change_flow'),
    ]

    operations = [
        migrations.CreateModel(
            name='JobLevel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=150, verbose_name='职级名称')),
                ('code', models.CharField(max_length=64, unique=True, verbose_name='职级编码')),
                ('level_order', models.IntegerField(default=0, verbose_name='职级序号')),
                ('description', models.CharField(blank=True, default='', max_length=255, verbose_name='说明')),
                ('sort', models.IntegerField(default=0, verbose_name='排序')),
                ('status', models.BooleanField(default=True, verbose_name='状态')),
                ('create_time', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('update_time', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
            ],
            options={
                'verbose_name': '职级',
                'verbose_name_plural': '职级',
                'db_table': 'sys_job_level',
                'ordering': ['sort', 'id'],
                'indexes': [models.Index(fields=['status', 'sort'], name='idx_job_level_status_sort')],
            },
        ),
        migrations.AddField(
            model_name='position',
            name='job_level',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='positions', to='django_layuix_rbac.joblevel', verbose_name='职级'),
        ),
    ]
