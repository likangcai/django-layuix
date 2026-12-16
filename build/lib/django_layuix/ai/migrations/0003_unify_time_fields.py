# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""统一 AI 模型时间字段命名为 create_time/update_time（RenameField 保留数据）。"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ai', '0002_ai_capabilities'),
    ]

    operations = [
        migrations.RenameField('aimodelconfig', 'created_at', 'create_time'),
        migrations.RenameField('aimodelconfig', 'updated_at', 'update_time'),
        migrations.RenameField('prompttemplate', 'created_at', 'create_time'),
        migrations.RenameField('prompttemplate', 'updated_at', 'update_time'),
        migrations.RenameField('skilldefinition', 'created_at', 'create_time'),
        migrations.RenameField('skilldefinition', 'updated_at', 'update_time'),
        migrations.RenameField('mcpserver', 'created_at', 'create_time'),
        migrations.RenameField('mcpserver', 'updated_at', 'update_time'),
    ]
