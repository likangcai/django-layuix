# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
"""为 sys_config 增加 is_default 标记，用于精确区分库默认值与后台显式配置。

存量数据探测：把 value != 库默认值的行标记为 False（后台改过），
其余保持 True（库默认值）。这样升级后配置优先级语义立即正确。
"""
from django.db import migrations, models


def mark_existing_overrides(apps, schema_editor):
    """RunPython：探测存量中被改过的配置项。"""
    SystemConfig = apps.get_model('django_layuix_rbac', 'SystemConfig')
    # 从代码里的默认值定义读取；迁移中避免依赖当前模型类
    from django_layuix.rbac.defaults import get_default_value

    # system_version 的库默认值随版本变化，存量行必然"不等"，不能据此判定被改过
    unstable_keys = {'system_version'}
    for row in SystemConfig.objects.exclude(key__in=unstable_keys):
        default = get_default_value(row.key)
        if default is not None and str(row.value) != str(default):
            SystemConfig.objects.filter(pk=row.pk).update(is_default=False)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0010_db_constraints'),
    ]

    operations = [
        migrations.AddField(
            model_name='systemconfig',
            name='is_default',
            field=models.BooleanField(default=True, verbose_name='是否为库默认值'),
        ),
        migrations.RunPython(mark_existing_overrides, noop_reverse),
    ]
