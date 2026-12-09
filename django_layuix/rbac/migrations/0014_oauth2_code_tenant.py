# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""OAuth2 授权码记录授权时的租户，避免兑换时按用户当前默认租户重新派生。"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0013_batch_task_scope_key'),
    ]

    operations = [
        migrations.AddField(
            model_name='oauth2authorizationcode',
            name='tenant_id',
            field=models.BigIntegerField(
                blank=True, null=True, verbose_name='授权时租户',
                help_text='授权请求发生时用户选择的租户；兑换时沿用，避免租户漂移',
            ),
        ),
        migrations.AddField(
            model_name='oauth2devicecode',
            name='tenant_id',
            field=models.BigIntegerField(
                blank=True, null=True, verbose_name='授权时租户',
                help_text='用户确认设备授权时选择的租户；轮询时沿用，避免租户漂移',
            ),
        ),
    ]
