# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""为批量任务增加非空租户作用域键，修复 tenant=NULL 唯一约束失效。"""
from django.db import migrations, models


def backfill_and_dedupe(apps, schema_editor):
    BatchTask = apps.get_model('django_layuix_rbac', 'BatchTask')
    seen = set()
    for row in BatchTask.objects.order_by('-id').iterator():
        tenant_id = getattr(row, 'tenant_id', None)
        scope_key = ('t:%s' % tenant_id) if tenant_id else ''
        identity = (scope_key, row.task_key)
        if identity in seen:
            BatchTask.objects.filter(pk=row.pk).delete()
            continue
        seen.add(identity)
        BatchTask.objects.filter(pk=row.pk).update(tenant_key=scope_key)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0012_add_allow_registration_config'),
    ]

    operations = [
        migrations.AddField(
            model_name='batchtask',
            name='tenant_key',
            field=models.CharField(
                default='', editable=False, max_length=120, verbose_name='租户唯一键',
                help_text='单租户为空串，多租户为 t:<tenant_id>；与 task_key 组成唯一约束',
            ),
        ),
        migrations.RunPython(backfill_and_dedupe, noop_reverse),
        migrations.RemoveConstraint(
            model_name='batchtask',
            name='uniq_batch_task_tenant_key',
        ),
        migrations.AddConstraint(
            model_name='batchtask',
            constraint=models.UniqueConstraint(
                fields=('tenant_key', 'task_key'), name='uniq_batch_task_scope_key'
            ),
        ),
    ]
