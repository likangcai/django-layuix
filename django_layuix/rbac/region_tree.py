# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-29
# @FileName  : region_tree.py
# -----------------------------
"""地区编码父子关系推导与回填。"""
from django.db import connection


def derive_region_parent_code(code, level, known_codes=None):
    """按行政编码推导上级编码。

    省级无上级；直辖市下辖区县没有独立的城市编码，回退挂到省级。
    """
    code = str(code or '').strip()
    level = int(level or 0)
    if level <= 1 or not code:
        return ''
    if level == 2:
        return code[:2] + '0000'
    if level == 3:
        city = code[:4] + '00'
        if known_codes is None or city in known_codes:
            return city
        return code[:2] + '0000'
    if level == 4:
        return code[:6]
    if level == 5:
        return code[:9]
    return ''


def repair_region_parents(model=None, dry_run=False, batch_size=2000):
    """按编码统一回填地区 parent_id，返回统计信息。"""
    if model is None:
        from .models import Region as model

    rows = list(model.objects.values_list('id', 'code', 'level', 'parent_id'))
    code_to_id = {code: pk for pk, code, _level, _parent_id in rows}
    updates = []
    missing_parent = 0

    for pk, code, level, parent_id in rows:
        if int(level or 0) <= 1:
            target_id = None
        else:
            parent_code = derive_region_parent_code(code, level, code_to_id)
            target_id = code_to_id.get(parent_code) if parent_code else None
            if target_id is None:
                missing_parent += 1
        if parent_id != target_id:
            updates.append((target_id, pk))

    if not dry_run and updates:
        table = connection.ops.quote_name(model._meta.db_table)
        sql = 'UPDATE %s SET parent_id = %%s WHERE id = %%s' % table
        with connection.cursor() as cursor:
            for start in range(0, len(updates), batch_size):
                cursor.executemany(sql, updates[start:start + batch_size])

    return {
        'total': len(rows),
        'changed': len(updates),
        'missing_parent': missing_parent,
        'dry_run': bool(dry_run),
    }
