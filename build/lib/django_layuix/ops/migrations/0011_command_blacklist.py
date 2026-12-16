# -*- coding: utf-8 -*-
"""新增动态命令黑名单，并迁移原代码中写死的高危规则。"""
from django.db import migrations, models


DEFAULT_RULES = (
    ('删除根目录', r'(?:^|\s)rm\s+(?:-[rRfF]+\s+)+/(?:\*|\s|$)', '阻止 rm -rf /、rm -rf /* 等根目录删除'),
    ('删除根目录（选项变体）', r'(?:^|\s)rm\s+.*--no-preserve-root\s+/', '阻止带 --no-preserve-root 的根目录删除'),
    ('磁盘覆写', r'(?:^|\s)dd\s+if=', '阻止 dd 直接写磁盘'),
    ('格式化磁盘', r'mkfs\.', '阻止 mkfs 格式化命令'),
    ('关机', r'(?:^|\s)(?:shutdown|halt|poweroff)(?:[\s;&|]|$)', '阻止关机命令'),
    ('重启', r'(?:^|\s)(?:reboot|init\s+6)(?:[\s;&|]|$)', '阻止重启命令'),
    ('递归删除根目录文件', r'find\s+/\s+.*-delete', '阻止从根目录递归删除'),
    ('根目录权限放大', r'chmod\s+(?:-R\s+)?777\s+/', '阻止根目录权限改为 777'),
    ('写入系统目录', r'>\s*/etc/', '阻止重定向写入 /etc'),
    ('远程脚本执行', r'(?:curl|wget)[^\n|]*\|\s*(?:bash|sh|zsh)', '阻止下载后直接执行脚本'),
    ('编码脚本执行', r'base64[^\n|]*\|\s*(?:bash|sh|zsh)', '阻止 base64 解码后直接执行'),
    ('Fork 炸弹', r':\s*\(\s*\)\s*\{', '阻止 fork 炸弹'),
    ('Netcat 反弹 Shell', r'\bnc(?:at)?\s+-[el]', '阻止 nc/ncat -e 反弹 Shell'),
    ('systemctl 写操作', r'\bsystemctl\s+(?:start|stop|restart|reload|enable|disable|mask|unmask|daemon-reload|daemon-reexec|set-default|isolate|edit|link|unlink|preset|reenable|kill|reset-failed)\b', '仅允许 systemctl 只读子命令'),
    ('docker 写操作', r'\bdocker\s+(?:run|exec|start|stop|restart|kill|rm|rmi|build|commit|cp|create|deploy|prune|pull|push|rename|save|load|service|stack|swarm|update)\b', '仅允许 docker 只读子命令'),
    ('kubectl 写操作', r'\bkubectl\s+(?:exec|apply|delete|create|edit|patch|replace|scale|rollout|set|run|expose|autoscale|drain|cordon|uncordon|taint|label|annotate|wait|cp|port-forward|proxy|auth|config)\b', '仅允许 kubectl 只读子命令'),
)


def seed_rules(apps, schema_editor):
    CommandBlacklist = apps.get_model('django_layuix_ops', 'CommandBlacklist')
    for name, pattern, description in DEFAULT_RULES:
        CommandBlacklist.objects.get_or_create(
            name=name,
            defaults={'pattern': pattern, 'description': description, 'is_active': True},
        )


def remove_rules(apps, schema_editor):
    CommandBlacklist = apps.get_model('django_layuix_ops', 'CommandBlacklist')
    CommandBlacklist.objects.filter(name__in=[item[0] for item in DEFAULT_RULES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_ops', '0010_server_audit_scope_indexes'),
    ]

    operations = [
        migrations.CreateModel(
            name='CommandBlacklist',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, unique=True, verbose_name='名称')),
                ('pattern', models.TextField(help_text='正则表达式，匹配命令原文时拦截', verbose_name='匹配规则')),
                ('description', models.TextField(blank=True, default='', verbose_name='说明')),
                ('is_active', models.BooleanField(default=True, verbose_name='启用')),
                ('create_time', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('update_time', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
            ],
            options={
                'db_table': 'ops_command_blacklist',
                'verbose_name': '命令黑名单',
                'verbose_name_plural': '命令黑名单',
                'ordering': ['name'],
            },
        ),
        migrations.AddIndex(
            model_name='commandblacklist',
            index=models.Index(fields=['is_active'], name='idx_ops_blacklist_active'),
        ),
        migrations.RunPython(seed_rules, remove_rules),
    ]
