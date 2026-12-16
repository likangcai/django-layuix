# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01 22:00
# @FileName  : install_plugin.py
# -----------------------------
"""命令行安装并热加载 django-layuix 插件。"""
from django.core.management.base import BaseCommand, CommandError

from django_layuix.rbac.plugins import install_plugin


class Command(BaseCommand):
    help = '安装并热加载插件：python manage.py install_plugin <key> <module_path> [--package ...]'

    def add_arguments(self, parser):
        parser.add_argument('key', help='插件标识（唯一 key）')
        parser.add_argument('module_path', help='Python 模块导入路径，例如 my_plugin.apps')
        parser.add_argument(
            '--package', dest='package', default=None,
            help='可选：先用当前解释器 pip 安装该包/版本约束',
        )

    def handle(self, *args, **options):
        key = options['key']
        module_path = options['module_path']
        package = options.get('package')

        self.stdout.write('正在安装插件 %s（模块：%s）...' % (key, module_path))
        data, error = install_plugin(key, module_path, package=package)
        if error:
            raise CommandError('插件安装失败：%s' % error)

        self.stdout.write(self.style.SUCCESS('插件 %s 安装完成。' % key))
        self.stdout.write('  模块路径：%s' % (data.get('module_path') or module_path))
        self.stdout.write('  已装版本：%s' % (data.get('installed_version') or '-'))
        self.stdout.write('  安装状态：%s' % (data.get('install_status') or '-'))
        self.stdout.write('  代码加载：%s' % ('是' if data.get('code_loaded') else '否'))
        self.stdout.write('  菜单注册：%s 个' % (data.get('menus_registered') or 0))
        if data.get('message'):
            self.stdout.write('  提示：%s' % data['message'])
        if data.get('requires_restart'):
            self.stdout.write(self.style.WARNING(
                '该插件包含 Django 模型或 INSTALLED_APPS 变更，'
                '请执行 python manage.py migrate 并重启服务后生效。'
            ))
        else:
            self.stdout.write(self.style.SUCCESS('纯 Python 插件已即时生效，无需重启。'))
