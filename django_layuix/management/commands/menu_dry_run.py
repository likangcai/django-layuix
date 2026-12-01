# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : menu_dry_run.py
# -----------------------------
"""声明式菜单 dry-run 命令：只加载并校验文件，不写数据库。"""
import json

from django.core.management.base import BaseCommand, CommandError

from django_layuix.rbac.menu_declarative import load_declarative_menus

MENU_TYPE_LABELS = {1: '目录', 2: '菜单', 3: '按钮'}


class Command(BaseCommand):
    help = '加载并校验 JSON/YAML 菜单声明文件，输出菜单树摘要（不写数据库）'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            required=True,
            dest='file',
            help='菜单声明文件路径（.json / .yaml / .yml）',
        )
        parser.add_argument(
            '--plugin-key',
            default='',
            dest='plugin_key',
            help='插件标识，仅用于摘要展示，不执行注册',
        )
        parser.add_argument(
            '--json',
            action='store_true',
            help='以 JSON 格式输出菜单树摘要',
        )

    def handle(self, *args, **options):
        file_path = options.get('file')
        plugin_key = options.get('plugin_key') or ''
        try:
            data = load_declarative_menus(file_path)
        except (OSError, ValueError, TypeError, ImportError) as exc:
            raise CommandError('菜单文件校验失败：%s' % exc) from exc

        tree, unmatched_buttons = self._build_tree(data['menus'], data['buttons'])
        summary = {
            'file': str(file_path),
            'plugin_key': plugin_key,
            'dry_run': True,
            'menu_count': len(data['menus']),
            'button_count': len(data['buttons']),
            'tree': tree,
            'unmatched_buttons': unmatched_buttons,
        }

        if options.get('json'):
            # JSON 模式保持输出为单一可解析文档，提示信息只在文本模式输出。
            self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            self._write_summary(summary)
            self.stdout.write(self.style.WARNING('dry-run 模式：仅校验文件，未写入数据库。'))

    def _build_tree(self, menus, buttons):
        """按 parent 引用组装菜单树，并收集未匹配到父菜单的按钮。"""
        nodes = {}
        ordered = []
        for name, icon, path, menu_type, sort, parent in menus:
            node = {
                'name': name,
                'icon': icon,
                'path': path,
                'type': menu_type,
                'sort': sort,
                'parent': parent,
                'children': [],
                'buttons': [],
            }
            nodes[name] = node
            ordered.append(node)

        unmatched_buttons = []
        for name, parent, permission, sort in buttons:
            button = {
                'name': name,
                'parent': parent,
                'permission': permission,
                'sort': sort,
            }
            parent_node = nodes.get(parent)
            if parent_node is None:
                unmatched_buttons.append(button)
            else:
                parent_node['buttons'].append(button)

        roots = []
        for node in ordered:
            parent_node = nodes.get(node['parent'])
            if parent_node is None:
                roots.append(node)
            else:
                parent_node['children'].append(node)
        return roots, unmatched_buttons

    def _write_summary(self, summary):
        """以缩进文本输出菜单树摘要。"""
        plugin_key = summary['plugin_key'] or '（未指定）'
        self.stdout.write('菜单文件：%s' % summary['file'])
        self.stdout.write('插件键：%s' % plugin_key)
        self.stdout.write(
            '菜单数量：%d，按钮数量：%d' % (summary['menu_count'], summary['button_count'])
        )
        self.stdout.write('菜单树摘要：')
        for node in summary['tree']:
            self._write_node(node, 0)
        for button in summary['unmatched_buttons']:
            self.stdout.write(
                '  [按钮-父菜单未在文件中声明] %s (权限=%s, 排序=%s)'
                % (button['name'], button['permission'], button['sort'])
            )

    def _write_node(self, node, level):
        """递归输出单个菜单节点。"""
        type_label = MENU_TYPE_LABELS.get(node['type'], '未知')
        path = node['path'] or '-'
        self.stdout.write(
            '%s- %s (%s, 排序=%s, 路径=%s)'
            % ('  ' * level, node['name'], type_label, node['sort'], path)
        )
        for button in node['buttons']:
            self.stdout.write(
                '%s  [按钮] %s (权限=%s, 排序=%s)'
                % ('  ' * level, button['name'], button['permission'], button['sort'])
            )
        for child in node['children']:
            self._write_node(child, level + 1)
