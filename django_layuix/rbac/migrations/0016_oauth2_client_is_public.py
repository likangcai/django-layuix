# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""OAuth2 客户端增加显式公开标记，回填旧空密钥客户端。"""
from django.db import migrations, models


def backfill_is_public(apps, schema_editor):
    OAuth2Client = apps.get_model('django_layuix_rbac', 'OAuth2Client')
    OAuth2Client.objects.filter(client_secret_hash='').update(is_public=True)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0015_batch_task_tenant_key_normalize'),
    ]

    operations = [
        migrations.AlterField(
            model_name='oauth2client',
            name='client_secret_hash',
            field=models.CharField(
                blank=True, default='', max_length=128,
                verbose_name='Client Secret 哈希',
                help_text='机密客户端密钥 SHA-256 哈希；公开客户端为空',
            ),
        ),
        migrations.AddField(
            model_name='oauth2client',
            name='is_public',
            field=models.BooleanField(
                default=False, verbose_name='公开客户端',
                help_text='公开客户端以 PKCE 证明持有者，无需 client_secret；机密客户端必须配置 client_secret',
            ),
        ),
        migrations.RunPython(backfill_is_public, noop_reverse),
    ]
