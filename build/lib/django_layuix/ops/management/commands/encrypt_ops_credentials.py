# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""把运维敏感字段存量明文加密，或轮换密钥后重新加密（幂等）。"""
from django.core.management.base import BaseCommand

from django_layuix.ops.crypto import decrypt, encrypt, is_encrypted


class Command(BaseCommand):
    help = '加密 Server/Credential/MonitorPlatform 的存量明文敏感字段（幂等）'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只统计，不写库')
        parser.add_argument(
            '--rotate', action='store_true',
            help='密钥轮换后重新加密：settings.LAYUIX_OPS_FERNET_OLD_KEYS 或环境变量 LAYUIX_OPS_FERNET_OLD_KEYS 必须包含旧密钥',
        )

    def handle(self, *args, **options):
        from django_layuix.ops.models import Credential, MonitorPlatform, Server

        targets = []
        for server in Server.objects.all():
            targets.append((server, [('password', server.password),
                                     ('private_key', server.private_key)]))
        for cred in Credential.objects.all():
            targets.append((cred, [('password', cred.password),
                                   ('private_key', cred.private_key)]))
        for platform in MonitorPlatform.objects.all():
            targets.append((platform, [('auth_token', platform.auth_token)]))

        changed_rows = 0
        changed_fields = 0
        dry_run = options['dry_run']
        rotate = options['rotate']

        for obj, fields in targets:
            changed = False
            update_fields = []
            for field_name, value in fields:
                if not value:
                    continue
                if rotate:
                    if not is_encrypted(value):
                        continue
                    try:
                        plaintext = decrypt(value)
                        new_value = encrypt(plaintext)
                    except Exception as exc:
                        self.stderr.write(
                            '警告：%s.%s 重加密失败：%s' % (obj.__class__.__name__, field_name, exc)
                        )
                        continue
                else:
                    if is_encrypted(value):
                        continue
                    new_value = encrypt(value)
                if not dry_run:
                    setattr(obj, field_name, new_value)
                    update_fields.append(field_name)
                changed = True
                changed_fields += 1
            if changed:
                changed_rows += 1
                if not dry_run and update_fields:
                    update_fields.append('update_time')
                    obj.save(update_fields=update_fields)

        prefix = '[dry-run] ' if dry_run else ''
        mode = '重加密（密钥轮换）' if rotate else '明文加密'
        self.stdout.write(self.style.SUCCESS(
            '%s%s完成：%d 条记录，%d 个字段' % (prefix, mode, changed_rows, changed_fields)
        ))
