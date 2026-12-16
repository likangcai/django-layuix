# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""统一 MonitorPlatform 时间字段命名（RenameField 保留数据）。"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0002_monitor_platform'),
    ]

    operations = [
        migrations.RenameField('monitorplatform', 'created_at', 'create_time'),
        migrations.RenameField('monitorplatform', 'updated_at', 'update_time'),
    ]
