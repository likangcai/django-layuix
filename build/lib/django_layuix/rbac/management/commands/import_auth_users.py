# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : import_auth_users.py
# -----------------------------
"""从宿主旧用户表导入用户到 django-layuix 的 UserProfile。

密码哈希原样迁移：不做 set_password，直接拷贝 password 字段，
保证旧系统的登录凭据继续可用。

用法：
    python manage.py import_auth_users --source-table auth_user --dry-run
    python manage.py import_auth_users --source-table auth_user --role admin
    python manage.py import_auth_users --source-table users_user --username-column username \
        --role-map 'admin=superadmin,staff=editor'
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from django_layuix.rbac.models import Role


class Command(BaseCommand):
    help = '从宿主旧用户表导入用户（密码哈希原样迁移，支持角色映射）'

    def add_arguments(self, parser):
        parser.add_argument('--source-table', required=True, help='旧用户表名（如 auth_user / users_user）')
        parser.add_argument('--username-column', default='username', help='用户名字段，默认 username')
        parser.add_argument('--email-column', default='email', help='邮箱字段，默认 email')
        parser.add_argument('--role', default='', help='给所有导入用户绑定一个角色 code')
        parser.add_argument(
            '--role-map', default='',
            help='按旧表字段映射角色，格式：源列=角色code,源列=角色code（如 is_staff=editor）',
        )
        parser.add_argument('--dry-run', action='store_true', help='只预览，不写库')
        parser.add_argument('--skip-existing', action='store_true', help='用户名已存在时跳过，默认覆盖')

    def handle(self, *args, **options):
        if settings.AUTH_USER_MODEL != 'django_layuix_rbac.UserProfile':
            raise CommandError(
                'AUTH_USER_MODEL 必须是 django_layuix_rbac.UserProfile 才能导入用户'
            )

        table = options['source_table']
        # 表名不能参数化，做白名单校验防止 SQL 注入
        if not self._safe_identifier(table):
            raise CommandError('源表名含非法字符：%s' % table)
        username_col = options['username_column']
        if not self._safe_identifier(username_col):
            raise CommandError('用户名字段名含非法字符：%s' % username_col)

        role_map = self._parse_role_map(options['role_map'])
        role_code = options['role']
        role = None
        if role_code:
            role = Role.objects.filter(code=role_code).first()
            if not role:
                raise CommandError('角色不存在：%s' % role_code)

        User = get_user_model()
        rows = self._read_source(table, username_col, options['email_column'], role_map)
        if not rows:
            self.stdout.write(self.style.WARNING('源表无数据'))
            return

        created = updated = skipped = 0
        for item in rows:
            username = item['username']
            # 与用户创建接口保持一致的跨库大小写不敏感判定，避免 PG 下产生重复账号。
            exists = User.objects.filter(username__iexact=username).first()
            if exists and options['skip_existing']:
                skipped += 1
                continue
            if options['dry_run']:
                self.stdout.write('[dry-run] %s -> %s' % (
                    username, role_code or (item.get('role_code') or '-')
                ))
                continue

            if exists:
                user = exists
                updated += 1
            else:
                # 只给 NOT NULL 且无默认值的列赋值；AbstractUser 其他字段走模型默认值
                user = User(username=username)
                created += 1
            user.password = item['password']  # 原样迁移哈希，不调用 set_password
            user.email = item.get('email') or ''
            if item.get('first_name'):
                user.first_name = item['first_name']
            if item.get('last_name'):
                user.last_name = item['last_name']
            user.is_active = item.get('is_active', True)
            user.is_staff = item.get('is_staff', False)
            user.is_superuser = item.get('is_superuser', False)
            user.save()

            target_role_code = role_code or item.get('role_code')
            if target_role_code:
                target_role = Role.objects.filter(code=target_role_code).first()
                if target_role:
                    user.roles.add(target_role)

        prefix = '[dry-run] ' if options['dry_run'] else ''
        self.stdout.write(self.style.SUCCESS(
            '%s导入完成：新建 %d，更新 %d，跳过 %d' % (prefix, created, updated, skipped)
        ))

    @staticmethod
    def _safe_identifier(value):
        return bool(value) and all(ch.isalnum() or ch == '_' for ch in value)

    @staticmethod
    def _parse_role_map(raw):
        """'is_staff=editor,is_superuser=admin' -> {'is_staff': 'editor', ...}"""
        result = {}
        if not raw:
            return result
        for pair in raw.split(','):
            if '=' not in pair:
                continue
            column, code = pair.split('=', 1)
            column, code = column.strip(), code.strip()
            if column and code and Command._safe_identifier(column):
                result[column] = code
        return result

    def _read_source(self, table, username_col, email_col, role_map):
        """用原始 SQL 读取源表，只取存在的列，避免源表结构差异。"""
        with connection.cursor() as cursor:
            columns = {c.name for c in connection.introspection.get_table_description(cursor, table)}
            selected = [username_col]
            optional = ['password', email_col, 'first_name', 'last_name', 'is_active', 'is_staff', 'is_superuser']
            selected += [c for c in optional if c in columns and c not in selected]
            selected += [c for c in role_map if c in columns and c not in selected]
            quote = connection.ops.quote_name
            sql = 'SELECT %s FROM %s' % (
                ', '.join(quote(column) for column in selected), quote(table)
            )
            cursor.execute(sql)
            rows = cursor.fetchall()

        result = []
        idx = {name: i for i, name in enumerate(selected)}
        for row in rows:
            item = {
                'username': row[idx[username_col]],
                'password': row[idx['password']] if 'password' in idx else '',
                'email': row[idx[email_col]] if email_col in idx else '',
                'first_name': row[idx['first_name']] if 'first_name' in idx else '',
                'last_name': row[idx['last_name']] if 'last_name' in idx else '',
                'is_active': bool(row[idx['is_active']]) if 'is_active' in idx else True,
                'is_staff': bool(row[idx['is_staff']]) if 'is_staff' in idx else False,
                'is_superuser': bool(row[idx['is_superuser']]) if 'is_superuser' in idx else False,
            }
            for column, code in role_map.items():
                if column in idx and row[idx[column]]:
                    item['role_code'] = code
                    break
            result.append(item)
        return result
