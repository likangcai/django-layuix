# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-30
# @FileName  : 0028_add_position_change_flow.py
# -----------------------------
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('django_layuix_rbac', '0027_add_auth_token_device'),
    ]

    operations = [
        migrations.CreateModel(
            name='PositionChangeRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('target_position_name', models.CharField(max_length=150, verbose_name='目标岗位名称')),
                ('effective_date', models.DateField(default=django.utils.timezone.localdate, verbose_name='生效日期')),
                ('reason', models.CharField(blank=True, default='', max_length=500, verbose_name='调岗原因')),
                ('status', models.PositiveSmallIntegerField(choices=[(0, '待审批'), (1, '已通过'), (2, '已拒绝')], default=0, verbose_name='审批状态')),
                ('approved_at', models.DateTimeField(blank=True, null=True, verbose_name='审批时间')),
                ('reject_reason', models.CharField(blank=True, default='', max_length=255, verbose_name='拒绝原因')),
                ('create_time', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('update_time', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                ('applicant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='申请人')),
                ('approver', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='审批人')),
                ('target_position', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='change_requests', to='django_layuix_rbac.position', verbose_name='目标岗位')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='position_change_requests', to=settings.AUTH_USER_MODEL, verbose_name='用户')),
            ],
            options={
                'verbose_name': '调岗申请',
                'verbose_name_plural': '调岗申请',
                'db_table': 'sys_position_change_request',
                'ordering': ['-create_time', '-id'],
            },
        ),
        migrations.CreateModel(
            name='PositionChangeAttachment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('file', models.FileField(upload_to='position_changes/%Y/%m/', verbose_name='附件')),
                ('original_name', models.CharField(max_length=255, verbose_name='原始文件名')),
                ('create_time', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('uploaded_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='上传人')),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attachments', to='django_layuix_rbac.positionchangerequest', verbose_name='调岗申请')),
            ],
            options={
                'verbose_name': '调岗申请附件',
                'verbose_name_plural': '调岗申请附件',
                'db_table': 'sys_position_change_attachment',
                'ordering': ['-create_time', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='positionchangerequest',
            index=models.Index(fields=['user', 'status'], name='idx_pos_change_user_status'),
        ),
        migrations.AddIndex(
            model_name='positionchangerequest',
            index=models.Index(fields=['status', 'create_time'], name='idx_pos_change_status_time'),
        ),
        migrations.AddIndex(
            model_name='positionchangeattachment',
            index=models.Index(fields=['request', 'create_time'], name='idx_pos_attach_request_time'),
        ),
    ]
