# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""生成 LAYUIX_OPS_FERNET_KEY 密钥。"""
from django.core.management.base import BaseCommand

from django_layuix.ops.crypto import ENV_KEY


class Command(BaseCommand):
    help = '生成运维凭据加密密钥（Fernet），输出到 stdout'

    def handle(self, *args, **options):
        from cryptography.fernet import Fernet
        key = Fernet.generate_key().decode()
        self.stdout.write(self.style.SUCCESS('请将以下内容设为环境变量 %s：' % ENV_KEY))
        self.stdout.write(key)
        self.stdout.write(self.style.WARNING('请妥善保管该密钥；丢失后已有加密凭据无法恢复。'))
