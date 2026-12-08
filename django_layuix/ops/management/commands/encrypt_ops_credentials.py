# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""把存量明文 Server 凭据加密（幂等，可重复执行）。"""
from django.core.management.base import BaseCommand

from django_layuix.ops.crypto import encrypt, is_encrypted


class Command(BaseCommand):
    help = '把 ops_server 中存量明文密码/私钥加密（幂等）'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='只统计，不写库')

    def handle(self, *args, **options):
        from django_layuix.ops.models import Server

        qs = Server.objects.all()
        encrypted = 0
        for server in qs:
            changed = False
            if server.password and not is_encrypted(server.password):
                if not options['dry_run']:
                    server.password = encrypt(server.password)
                changed = True
            if server.private_key and not is_encrypted(server.private_key):
                if not options['dry_run']:
                    server.private_key = encrypt(server.private_key)
                changed = True
            if changed and not options['dry_run']:
                server.save(update_fields=['password', 'private_key', 'update_time'])
            if changed:
                encrypted += 1
        prefix = '[dry-run] ' if options['dry_run'] else ''
        self.stdout.write(self.style.SUCCESS('%s已加密 %d 台服务器的明文凭据' % (prefix, encrypted)))
