# -*- coding: utf-8 -*-
"""为运维资源增加乐观锁版本字段。"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('django_layuix_ops', '0006_scheduled_commands'),
    ]

    operations = [
        migrations.AddField(
            model_name='credential',
            name='version',
            field=models.PositiveIntegerField(default=0, verbose_name='乐观锁版本'),
        ),
        migrations.AddField(
            model_name='server',
            name='version',
            field=models.PositiveIntegerField(default=0, verbose_name='乐观锁版本'),
        ),
        migrations.AddField(
            model_name='scheduledcommand',
            name='version',
            field=models.PositiveIntegerField(default=0, verbose_name='乐观锁版本'),
        ),
    ]
