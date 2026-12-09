# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""补齐 boolean 类型的默认配置项 allow_registration。

已有库若已存在该 key 则跳过；init_menu 本身也幂等，两者不冲突。
"""
from django.db import migrations


def add_allow_registration(apps, schema_editor):
    SystemConfig = apps.get_model('django_layuix_rbac', 'SystemConfig')
    SystemConfig.objects.get_or_create(
        key='allow_registration',
        defaults={
            'value': 'false',
            'description': '是否开放用户自助注册（布尔）：true/false 或 1/0，后台可动态开启',
            'config_type': 'boolean',
            'sort': 19,
            'is_default': True,
        },
    )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0011_config_is_default'),
    ]

    operations = [
        migrations.RunPython(add_allow_registration, noop_reverse),
    ]
