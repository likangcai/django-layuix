# -*- coding: utf-8 -*-
"""修补初始黑名单规则，覆盖 rm -rf /*、带选项变体与分号后缀。"""
from django.db import migrations

FIXES = {
    '删除根目录': r'(?:^|\s)rm\s+(?:-[rRfF]+\s+)+/(?:\*|\s|$)',
    '关机': r'(?:^|\s)(?:shutdown|halt|poweroff)(?:[\s;&|]|$)',
    '重启': r'(?:^|\s)(?:reboot|init\s+6)(?:[\s;&|]|$)',
}


def fix_patterns(apps, schema_editor):
    CommandBlacklist = apps.get_model('django_layuix_ops', 'CommandBlacklist')
    for name, pattern in FIXES.items():
        CommandBlacklist.objects.filter(name=name).update(pattern=pattern)
    CommandBlacklist.objects.get_or_create(
        name='删除根目录（选项变体）',
        defaults={
            'pattern': r'(?:^|\s)rm\s+.*--no-preserve-root\s+/',
            'description': '阻止带 --no-preserve-root 的根目录删除',
            'match_type': 'regex',
            'is_active': True,
        },
    )


def noop_reverse(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0013_blacklist_match_type'),
    ]

    operations = [
        migrations.RunPython(fix_patterns, noop_reverse),
    ]
