# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""批量归一化 BatchTask.tenant_key，并按成功优先/最新优先去重。"""
from django.db import migrations, models
from django.db.models import Case, CharField, IntegerField, Value, When
from django.db.models.functions import Cast, Concat


def normalize_and_dedupe(apps, schema_editor):
    BatchTask = apps.get_model('django_layuix_rbac', 'BatchTask')

    BatchTask.objects.update(
        tenant_key=Case(
            When(tenant_id__isnull=False,
                 then=Concat(Value('t:'), Cast('tenant_id', CharField()))),
            default=Value(''),
            output_field=CharField(max_length=120),
        )
    )

    keep_order = [
        Case(
            When(status='success', then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        '-update_time',
        '-id',
    ]
    groups = list(BatchTask.objects.values('tenant_key', 'task_key').distinct())
    for group in groups:
        pks = list(
            BatchTask.objects.filter(**group)
            .order_by(*keep_order)
            .values_list('pk', flat=True)
        )
        if len(pks) > 1:
            BatchTask.objects.filter(pk__in=pks[1:]).delete()


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_rbac', '0014_oauth2_code_tenant'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='batchtask',
            name='uniq_batch_task_scope_key',
        ),
        migrations.RunPython(normalize_and_dedupe, noop_reverse),
        migrations.AddConstraint(
            model_name='batchtask',
            constraint=models.UniqueConstraint(
                fields=('tenant_key', 'task_key'), name='uniq_batch_task_scope_key'
            ),
        ),
    ]
