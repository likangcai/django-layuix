# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""AI 模型配置增加最大输出 Token。"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ai', '0007_skill_mcp_market_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='aimodelconfig',
            name='max_tokens',
            field=models.PositiveIntegerField(
                default=8000,
                help_text='AI 单次回复的最大 token 数；需低于模型上下文窗口',
                verbose_name='最大输出Token',
            ),
        ),
    ]
