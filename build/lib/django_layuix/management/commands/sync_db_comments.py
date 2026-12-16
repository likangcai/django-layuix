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
import re
from contextlib import nullcontext
from pathlib import Path

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


VENDOR_LABELS = {
    'postgresql': 'PostgreSQL',
    'mysql': 'MySQL/MariaDB',
    'oracle': 'Oracle',
    'sqlite': 'SQLite',
}

AUTO_CREATED_TABLE_COMMENTS = {
    'sys_role_menus': '角色-菜单关联',
    'sys_role_parent_roles': '角色继承关系',
    'sys_role_mutex_roles': '角色互斥组-角色关联',
    'sys_role_mutex_permissions': '角色互斥组-权限关联',
    'sys_user_roles': '用户-角色关联',
    'sys_user_positions': '用户-岗位关联',
    'sys_user_groups': '用户-用户组关联',
    'sys_user_user_permissions': '用户-权限关联',
    'auth_group_permissions': '用户组-权限关联',
}

AUTO_CREATED_FIELD_COMMENTS = {
    'id': '主键',
    'role_id': '角色ID',
    'menu_id': '菜单ID',
    'permission_id': '权限ID',
    'userprofile_id': '用户ID',
    'position_id': '岗位ID',
    'group_id': '用户组ID',
    'from_role_id': '父角色ID',
    'to_role_id': '子角色ID',
    'rolemutex_id': '角色互斥组ID',
}


def _quote_identifier(name, vendor):
    """按数据库方言转义标识符。"""
    value = str(name)
    if vendor == 'mysql':
        return '`%s`' % value.replace('`', '``')
    if vendor == 'oracle':
        return '"%s"' % value.upper().replace('"', '""')
    return '"%s"' % value.replace('"', '""')


def _quote_literal(value, vendor='mysql'):
    """按方言转义字符串字面量；MySQL 的反斜杠本身是转义符，需要加倍。"""
    text = '' if value is None else str(value)
    text = text.replace("'", "''")
    if vendor not in ('postgresql', 'oracle'):
        text = text.replace('\\', '\\\\')
    return "'%s'" % text


def _table_comment_sql(table, comment, vendor):
    # 空注释会覆盖数据库中已有的注释，直接跳过。
    if not comment:
        return ''
    quoted = _quote_identifier(table, vendor)
    literal = _quote_literal(comment, vendor)
    if vendor in ('postgresql', 'oracle'):
        return 'COMMENT ON TABLE %s IS %s;' % (quoted, literal)
    if vendor == 'mysql':
        return 'ALTER TABLE %s COMMENT = %s;' % (quoted, literal)
    return '-- [SQLite 不支持表注释] TABLE %s: %s' % (table, comment)


def _column_comment_sql(table, column, comment, db_type, null_allowed, vendor):
    if not comment:
        return ''
    quoted_table = _quote_identifier(table, vendor)
    quoted_column = _quote_identifier(column, vendor)
    literal = _quote_literal(comment, vendor)
    if vendor in ('postgresql', 'oracle'):
        return 'COMMENT ON COLUMN %s.%s IS %s;' % (quoted_table, quoted_column, literal)
    if vendor == 'mysql':
        column_type = str(db_type or 'VARCHAR(255)')
        null_sql = ' NULL' if null_allowed else ' NOT NULL'
        return 'ALTER TABLE %s MODIFY COLUMN %s %s%s COMMENT %s;' % (
            quoted_table, quoted_column, column_type, null_sql, literal,
        )
    return '-- [SQLite 不支持字段注释] COLUMN %s.%s: %s' % (table, column, comment)


_NUMERIC_COLUMN_TYPES = (
    'tinyint', 'smallint', 'mediumint', 'int', 'integer', 'bigint',
    'decimal', 'numeric', 'float', 'double', 'real', 'bit', 'year',
)


def _mysql_column_definition(cursor, table, column):
    """从 information_schema 读取 MySQL 当前列定义，避免 MODIFY COLUMN 丢失属性。"""
    cursor.execute(
        'SELECT COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA, '
        'CHARACTER_SET_NAME, COLLATION_NAME '
        'FROM information_schema.COLUMNS '
        'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s',
        [table, column],
    )
    row = cursor.fetchone()
    if not row:
        return None
    return {
        'column_type': row[0],
        'nullable': str(row[1]).upper() == 'YES',
        'default': row[2],
        'extra': str(row[3] or ''),
        'charset': row[4],
        'collation': row[5],
    }


def _is_mysql_quoted_default(value):
    """判断 information_schema 返回的默认值是否已是带引号的 SQL 字面量。"""
    text = str(value or '')
    if len(text) < 2 or text[0] != "'" or text[-1] != "'":
        return False
    index = 1
    while index < len(text) - 1:
        char = text[index]
        if char == '\\':
            index += 2
            continue
        if char == "'":
            if index + 1 < len(text) - 1 and text[index + 1] == "'":
                index += 2
                continue
            return False
        index += 1
    return True


def _mysql_modify_comment_sql(table, column, comment, definition):
    """基于现有列定义生成仅追加 COMMENT 的 MODIFY COLUMN 语句。"""
    if not comment:
        return ''
    extra = str(definition.get('extra') or '')
    extra_upper = extra.upper()
    # 生成列不能通过 MODIFY COLUMN 写注释；DEFAULT_GENERATED 只是表达式默认值，
    # 属于普通列，不能一并跳过。
    if 'VIRTUAL GENERATED' in extra_upper or 'STORED GENERATED' in extra_upper:
        return ''

    column_type = str(definition.get('column_type') or 'VARCHAR(255)')
    # MySQL 8.0.16 的 information_schema 会把 JSON 默认值写成带字符集引导符的
    # 转义字面量（如 _utf8mb4\'{}\'），MODIFY COLUMN 时原样拼接必然语法错误。
    # Django JSONField 的默认值在应用层生效，注释变更时无需保留 DB 默认值。
    is_json_column = column_type.strip().lower().startswith('json')
    parts = [column_type]
    if definition.get('charset'):
        parts.append('CHARACTER SET %s' % definition['charset'])
    if definition.get('collation'):
        parts.append('COLLATE %s' % definition['collation'])
    parts.append('NULL' if definition.get('nullable') else 'NOT NULL')

    default = definition.get('default')
    if default is not None and not is_json_column:
        normalized = str(default).strip()
        lower = normalized.lower()
        is_numeric = bool(re.match(
            r'^-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$', normalized
        ))
        is_expression = (
            lower == 'current_timestamp'
            or lower.startswith('current_timestamp(')
            or lower == 'null'
            or normalized.startswith('(')
            or bool(re.match(r"^[bx]'[0-9a-fA-F]*'$", normalized))
            or _is_mysql_quoted_default(normalized)
            or 'DEFAULT_GENERATED' in extra_upper
        )
        if is_numeric or is_expression:
            parts.append('DEFAULT %s' % normalized)
        else:
            parts.append('DEFAULT %s' % _quote_literal(normalized, 'mysql'))
    if 'on update current_timestamp' in extra.lower():
        parts.append('ON UPDATE CURRENT_TIMESTAMP')
    if 'auto_increment' in extra.lower():
        parts.append('AUTO_INCREMENT')
    parts.append('COMMENT %s' % _quote_literal(comment, 'mysql'))
    return 'ALTER TABLE %s MODIFY COLUMN %s %s;' % (
        _quote_identifier(table, 'mysql'),
        _quote_identifier(column, 'mysql'),
        ' '.join(parts),
    )


def collect_model_comments(app_labels=None, include_auto_created=True):
    """收集模型表与字段的中文注释，返回 (table, table_comment, columns)。"""
    selected = set(app_labels or [])
    rows = []
    for model in apps.get_models(include_auto_created=include_auto_created):
        meta = model._meta
        if meta.proxy or (selected and meta.app_label not in selected):
            continue
        table_comment = str(
            getattr(meta, 'db_table_comment', '')
            or (AUTO_CREATED_TABLE_COMMENTS.get(meta.db_table) if meta.auto_created else '')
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
                or (AUTO_CREATED_FIELD_COMMENTS.get(field.column) if meta.auto_created else '')
                or field.help_text
                or field.verbose_name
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
        statement = _table_comment_sql(table, table_comment, vendor)
        if statement:
            statements.append(statement)
        if not include_columns:
            continue
        for column, comment, db_type, null_allowed in columns:
            statement = _column_comment_sql(
                table, column, comment, db_type, null_allowed, vendor
            )
            if statement:
                statements.append(statement)
    return statements


def _filter_existing_comment_rows(rows):
    """过滤出当前数据库中真实存在的表与字段，避免 COMMENT ON 执行失败。"""
    with connection.cursor() as cursor:
        try:
            tables = {str(name).upper() for name in connection.introspection.table_names(cursor)}
        except Exception:
            return rows, 0
        kept = []
        skipped = 0
        for table, table_comment, columns in rows:
            if str(table).upper() not in tables:
                skipped += 1
                continue
            try:
                descriptions = connection.introspection.get_table_description(cursor, table)
                existing_columns = {str(column.name).upper() for column in descriptions}
            except Exception:
                skipped += 1
                continue
            kept.append((
                table, table_comment,
                [column for column in columns if str(column[0]).upper() in existing_columns],
            ))
        return kept, skipped


def build_mysql_statements(rows, cursor, include_columns=True):
    """用 information_schema 生成安全的 MySQL 注释语句，返回 (语句列表, 跳过数)。

    与 ``--apply`` 共用同一套列定义读取逻辑；cursor 由调用方提供并复用，
    每条查询都完整消费结果集，便于随后在同一 cursor 上执行 DDL。
    """
    statements = []
    skipped = 0
    for table, table_comment, columns in rows:
        cursor.execute(
            'SELECT COUNT(*) FROM information_schema.TABLES '
            'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s',
            [table],
        )
        if not cursor.fetchone()[0]:
            skipped += 1
            continue
        statement = _table_comment_sql(table, table_comment, 'mysql')
        if statement:
            statements.append(statement)
        if not include_columns:
            continue
        for column, comment, _db_type, _null_allowed in columns:
            if not comment:
                continue
            definition = _mysql_column_definition(cursor, table, column)
            if not definition:
                skipped += 1
                continue
            statement = _mysql_modify_comment_sql(table, column, comment, definition)
            if not statement:
                skipped += 1
                continue
            statements.append(statement)
    return statements, skipped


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
            safe_comment = comment.replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')
            lines.append('| `%s` | %s |' % (column, safe_comment))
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
            help='直接写入注释；MySQL/MariaDB 使用 information_schema 保留列定义',
        )
        parser.add_argument(
            '--no-columns', action='store_true', help='仅生成表注释，不生成字段注释',
        )
        parser.add_argument(
            '--exclude-auto-created', action='store_true',
            help='排除 Django 自动创建的中间模型；默认包含',
        )
        parser.add_argument(
            '--include-auto-created', action='store_true',
            help='兼容旧参数；自动中间模型默认已包含，无需传入',
        )

    def handle(self, *args, **options):
        vendor = connection.vendor
        rows = collect_model_comments(
            app_labels=options['app_labels'],
            include_auto_created=not options['exclude_auto_created'],
        )
        include_columns = not options['no_columns']

        header = [
            '-- Generated by django-layuix sync_db_comments',
            '-- Target: %s' % VENDOR_LABELS.get(vendor, vendor),
        ]
        skipped_count = 0
        if vendor in ('postgresql', 'oracle'):
            rows, skipped_count = _filter_existing_comment_rows(rows)
            header.append('-- TIP: 已跳过 %d 个不存在的表' % skipped_count)
        statements = []

        # MySQL 的导出与写入共用 information_schema：同一个 cursor 先读完列定义，
        # 再在同一 cursor 上执行 DDL，避免用 field.db_type 拼出不安全的 MODIFY COLUMN。
        cursor_context = connection.cursor() if vendor == 'mysql' else nullcontext(None)
        with cursor_context as cursor:
            if vendor == 'mysql':
                statements, skipped_count = build_mysql_statements(
                    rows, cursor, include_columns=include_columns,
                )
                header.append(
                    '-- TIP: 已按 information_schema 保留列定义；追加 --apply 可直接写入。'
                )

            if vendor == 'sqlite':
                content = build_sqlite_document(rows)
                extension_hint = 'Markdown'
            else:
                if vendor != 'mysql':
                    statements = build_statements(
                        rows, vendor, include_columns=include_columns,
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
                self.stdout.write(self.style.WARNING(
                    '当前仅生成 SQL/文档，未写入数据库。要实际写入请追加 --apply。'
                ))
                return

            if vendor == 'sqlite':
                raise CommandError('SQLite 不支持原生注释，请使用 --output 导出 Markdown 对照表。')

            if vendor == 'mysql':
                for statement in statements:
                    cursor.execute(statement)
                self.stdout.write(self.style.SUCCESS(
                    '已应用 %s 条 MySQL 注释语句，跳过 %s 个不存在或生成列（%s）'
                    % (len(statements), skipped_count, VENDOR_LABELS.get(vendor, vendor))
                ))
                return

            with transaction.atomic():
                with connection.cursor() as apply_cursor:
                    for statement in statements:
                        apply_cursor.execute(statement)
            self.stdout.write(self.style.SUCCESS(
                '已应用 %s 条注释语句（%s）'
                % (len(statements), VENDOR_LABELS.get(vendor, vendor))
            ))
