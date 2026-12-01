# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-12-01
# @FileName  : sync_db_comments.py
# -----------------------------
"""生成或写入数据库表/字段中文注释，支持 PostgreSQL、MySQL/MariaDB、Oracle、SQLite。

Django 5.0+ 可在模型中原生声明 ``Meta.db_table_comment`` 与 ``Field.db_comment``。
本命令优先读取这些原生声明；未声明时回退到 ``verbose_name`` / ``help_text``，
以便兼容尚未补充 db_comment 的历史模型。
"""
from pathlib import Path

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


VENDOR_LABELS = {
    'postgresql': 'PostgreSQL',
    'mysql': 'MySQL/MariaDB',
    'oracle': 'Oracle',
    'sqlite': 'SQLite',
}


def _quote_identifier(name, vendor):
    """按数据库方言转义标识符。"""
    value = str(name)
    if vendor == 'mysql':
        return '`%s`' % value.replace('`', '``')
    if vendor == 'oracle':
        return '"%s"' % value.upper().replace('"', '""')
    return '"%s"' % value.replace('"', '""')


def _quote_literal(value):
    return "'%s'" % str(value or '').replace("'", "''")


def _table_comment_sql(table, comment, vendor):
    quoted = _quote_identifier(table, vendor)
    literal = _quote_literal(comment)
    if vendor in ('postgresql', 'oracle'):
        return 'COMMENT ON TABLE %s IS %s;' % (quoted, literal)
    if vendor == 'mysql':
        return 'ALTER TABLE %s COMMENT = %s;' % (quoted, literal)
    return '-- [SQLite 不支持表注释] TABLE %s: %s' % (table, comment)


def _column_comment_sql(table, column, comment, db_type, null_allowed, vendor):
    quoted_table = _quote_identifier(table, vendor)
    quoted_column = _quote_identifier(column, vendor)
    literal = _quote_literal(comment)
    if vendor in ('postgresql', 'oracle'):
        return 'COMMENT ON COLUMN %s.%s IS %s;' % (quoted_table, quoted_column, literal)
    if vendor == 'mysql':
        column_type = str(db_type or 'VARCHAR(255)')
        null_sql = ' NULL' if null_allowed else ' NOT NULL'
        return 'ALTER TABLE %s MODIFY COLUMN %s %s%s COMMENT %s;' % (
            quoted_table, quoted_column, column_type, null_sql, literal,
        )
    return '-- [SQLite 不支持字段注释] COLUMN %s.%s: %s' % (table, column, comment)


def collect_model_comments(app_labels=None, include_auto_created=False):
    """收集模型表与字段的中文注释，返回 (table, table_comment, columns)。"""
    selected = set(app_labels or [])
    rows = []
    for model in apps.get_models(include_auto_created=include_auto_created):
        meta = model._meta
        if meta.proxy or (selected and meta.app_label not in selected):
            continue
        table_comment = str(
            getattr(meta, 'db_table_comment', '')
            or meta.verbose_name
            or meta.verbose_name_plural
            or model.__name__
        )
        columns = []
        for field in meta.concrete_fields:
            if field.many_to_many:
                continue
            try:
                db_type = field.db_type(connection)
            except Exception:
                db_type = ''
            label = str(
                getattr(field, 'db_comment', '')
                or field.verbose_name
                or field.help_text
                or field.name
            )
            columns.append((field.column, label, db_type, bool(field.null)))
        rows.append((meta.db_table, table_comment, columns))
    rows.sort(key=lambda item: item[0])
    return rows


def build_statements(rows, vendor, include_columns=True):
    """根据注释数据生成目标数据库方言的 SQL/说明。"""
    statements = []
    for table, table_comment, columns in rows:
        statements.append(_table_comment_sql(table, table_comment, vendor))
        if not include_columns:
            continue
        for column, comment, db_type, null_allowed in columns:
            statements.append(
                _column_comment_sql(
                    table, column, comment, db_type, null_allowed, vendor
                )
            )
    return statements


def build_sqlite_document(rows):
    """SQLite 无原生 COMMENT ON，输出可审阅的 Markdown 对照表。"""
    lines = [
        '# 数据库中文注释对照表',
        '',
        '> SQLite 不支持原生表/字段注释，本文件由 `sync_db_comments` 生成，供迁移到其他数据库时参考。',
        '',
    ]
    for table, table_comment, columns in rows:
        lines.extend(['## `%s` — %s' % (table, table_comment), ''])
        lines.append('| 字段 | 注释 |')
        lines.append('|---|---|')
        for column, comment, _db_type, _null_allowed in columns:
            lines.append('| `%s` | %s |' % (column, comment.replace('|', '\\|')))
        lines.append('')
    return '\n'.join(lines)


class Command(BaseCommand):
    help = 'Generate or apply Chinese comments for database tables and columns'

    def add_arguments(self, parser):
        parser.add_argument(
            '--app-label', action='append', dest='app_labels', default=[],
            help='仅处理指定 app label，可重复传入',
        )
        parser.add_argument(
            '--output', dest='output', help='将 SQL 或 Markdown 写入指定文件',
        )
        parser.add_argument(
            '--apply', action='store_true',
            help='直接执行注释 SQL；仅 PostgreSQL/Oracle 支持',
        )
        parser.add_argument(
            '--no-columns', action='store_true', help='仅生成表注释，不生成字段注释',
        )
        parser.add_argument(
            '--include-auto-created', action='store_true',
            help='包含 Django 自动创建的中间模型',
        )

    def handle(self, *args, **options):
        vendor = connection.vendor
        rows = collect_model_comments(
            app_labels=options['app_labels'],
            include_auto_created=options['include_auto_created'],
        )
        include_columns = not options['no_columns']

        if vendor == 'sqlite':
            content = build_sqlite_document(rows)
            extension_hint = 'Markdown'
        else:
            statements = build_statements(rows, vendor, include_columns=include_columns)
            header = [
                '-- Generated by django-layuix sync_db_comments',
                '-- Target: %s' % VENDOR_LABELS.get(vendor, vendor),
            ]
            if vendor == 'mysql':
                header.append(
                    '-- WARNING: MySQL column comments require MODIFY COLUMN. Review before applying.'
                )
            content = '\n'.join(header + statements)
            extension_hint = 'SQL'

        if options['output']:
            output_path = Path(options['output'])
            output_path.write_text(content + '\n', encoding='utf-8')
            self.stdout.write(self.style.SUCCESS(
                '已写入 %s（%s，%d 个模型）' % (output_path, extension_hint, len(rows))
            ))
        else:
            self.stdout.write(content)

        if not options['apply']:
            return

        if vendor == 'sqlite':
            raise CommandError('SQLite 不支持原生注释，请使用 --output 导出 Markdown 对照表。')
        if vendor == 'mysql':
            raise CommandError(
                'MySQL/MariaDB 字段注释需要 MODIFY COLUMN，为避免改变列定义，请使用 --output 导出后人工审核执行。'
            )
        statements = build_statements(rows, vendor, include_columns=include_columns)
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
        self.stdout.write(self.style.SUCCESS(
            '已应用 %s 条注释语句（%s）' % (len(statements), VENDOR_LABELS.get(vendor, vendor))
        ))
