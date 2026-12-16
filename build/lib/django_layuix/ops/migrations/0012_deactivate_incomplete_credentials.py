# -*- coding: utf-8 -*-
"""停用缺少认证材料的存量凭据，避免密钥认证静默退化。"""
from django.db import migrations


def deactivate_incomplete(apps, schema_editor):
    Credential = apps.get_model('django_layuix_ops', 'Credential')
    Credential.objects.filter(cred_type='key', is_active=True, private_key='').update(
        is_active=False
    )
    Credential.objects.filter(cred_type='password', is_active=True, password='').update(
        is_active=False
    )


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0011_command_blacklist'),
    ]

    operations = [
        migrations.RunPython(deactivate_incomplete, noop_reverse),
    ]
