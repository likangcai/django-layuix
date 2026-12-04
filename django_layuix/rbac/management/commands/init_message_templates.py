# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @FileName  : init_message_templates.py
# -----------------------------
"""初始化消息推送默认模板（markdown / html / text 各一个）。"""
from django.core.management.base import BaseCommand

from django_layuix.rbac.models import MessageTemplate


DEFAULT_TEMPLATES = [
    {
        'code': 'default_markdown',
        'name': '默认 Markdown 模板',
        'template_type': 'markdown',
        'subject': '{{title}}',
        'content': '### {{title}}\n\n{{content}}',
        'variables': ['title', 'content'],
        'default_values': {'title': '系统通知', 'content': ''},
    },
    {
        'code': 'default_html',
        'name': '默认 HTML 模板',
        'template_type': 'html',
        'subject': '{{title}}',
        'content': (
            '<div style="max-width:680px;margin:0 auto;padding:24px;'
            'font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif;'
            'color:#1f2937;line-height:1.6;">'
            '<div style="border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;padding:20px;">'
            '<h2 style="margin:0 0 16px;font-size:20px;">{{title}}</h2>'
            '<div>{{content}}</div></div></div>'
        ),
        'variables': ['title', 'content'],
        'default_values': {'title': '系统通知', 'content': ''},
    },
    {
        'code': 'default_text',
        'name': '默认纯文本模板',
        'template_type': 'text',
        'subject': '{{title}}',
        'content': '{{title}}\n\n{{content}}',
        'variables': ['title', 'content'],
        'default_values': {'title': '系统通知', 'content': ''},
    },
]


class Command(BaseCommand):
    help = '初始化消息推送默认模板（幂等，已存在则跳过）'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='已存在时仍更新内容')

    def handle(self, *args, **options):
        force = options.get('force')
        created = updated = 0
        for item in DEFAULT_TEMPLATES:
            row = MessageTemplate.all_objects.filter(code=item['code']).first()
            if row:
                if not force:
                    continue
                for key, value in item.items():
                    setattr(row, key, value)
                row.is_default = True
                row.enabled = True
                row.deleted_at = None
                row.save()
                updated += 1
                continue
            MessageTemplate.objects.create(is_default=True, **item)
            created += 1
        self.stdout.write(
            self.style.SUCCESS(
                '消息模板初始化完成：新建 %d 个，更新 %d 个' % (created, updated)
            )
        )
