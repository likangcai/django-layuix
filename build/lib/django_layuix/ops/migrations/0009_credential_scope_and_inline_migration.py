# -*- coding: utf-8 -*-
"""为 SSH 凭据增加数据范围，并把服务器内嵌凭据迁移为可复用凭据。

迁移是非破坏性的：Server.password / private_key 保留原值，仅新增 Credential
并回写 Server.credential_id，便于出现问题时直接解绑回滚。
"""
from django.db import migrations, models


def migrate_scope_and_inline_credentials(apps, schema_editor):
    Credential = apps.get_model('django_layuix_ops', 'Credential')
    Server = apps.get_model('django_layuix_ops', 'Server')

    # 已有 Credential：若只被同一范围的服务器使用，则继承该范围；
    # 跨范围或尚未绑定的凭据保留空范围，表示仅全局管理员可见。
    for credential in Credential.objects.all():
        scopes = set(
            Server.objects.filter(credential_id=credential.pk)
            .exclude(scope_node='')
            .values_list('scope_node', flat=True)
        )
        if len(scopes) == 1:
            credential.scope_node = next(iter(scopes))
            credential.save(update_fields=['scope_node'])

    from django_layuix.ops.crypto import encrypt, is_encrypted

    def protect(value):
        if value and not is_encrypted(value):
            return encrypt(value)
        return value

    for server in Server.objects.filter(credential_id__isnull=True).exclude(
        password='', private_key=''
    ):
        inline_password = protect(server.password or '')
        inline_private_key = protect(server.private_key or '')
        if not inline_password and not inline_private_key:
            continue

        cred_type = 'key' if server.auth_type == 'key' and inline_private_key else 'password'
        code = 'auto-server-%s' % server.pk
        credential = Credential.objects.filter(code=code).first()
        if credential is None:
            credential = Credential.objects.create(
                name=('服务器内嵌凭据 · %s' % server.name)[:100],
                code=code,
                cred_type=cred_type,
                password=inline_password if cred_type == 'password' else '',
                private_key=inline_private_key if cred_type == 'key' else '',
                description='由服务器内嵌凭据自动迁移，原字段保留用于兼容回滚。',
                scope_node=server.scope_node or '',
                is_active=True,
            )
        Server.objects.filter(pk=server.pk).update(credential_id=credential.pk)


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0008_server_scope_node'),
    ]

    operations = [
        migrations.AddField(
            model_name='credential',
            name='scope_node',
            field=models.CharField(
                blank=True, default='', max_length=100, verbose_name='数据范围节点'
            ),
        ),
        migrations.AddIndex(
            model_name='credential',
            index=models.Index(
                fields=['is_active', 'scope_node'], name='idx_ops_cred_active_scope'
            ),
        ),
        migrations.RunPython(migrate_scope_and_inline_credentials, noop_reverse),
    ]
