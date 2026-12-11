# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
# -----------------------------
"""移除 AI 提示词模板（PromptTemplate）。

与 ai.0001_initial / ops.0002_monitor_platform 保持一致：仅做状态迁移，不执行 DDL。
物理表 ai_prompt_template 保留但不再由 ORM 映射，正向与反向均不触碰数据库结构，
因此不会破坏其它表，也不会因反向重建已存在的表而失败。
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ai', '0004_fix_ordering'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.DeleteModel(name='PromptTemplate'),
            ],
        ),
    ]
