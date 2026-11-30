# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-30
# @FileName  : 0027_add_auth_token_device.py
# -----------------------------
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0026_remove_region_extra_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='authtoken',
            name='device',
            field=models.CharField(blank=True, default='', max_length=150, verbose_name='设备'),
        ),
    ]
