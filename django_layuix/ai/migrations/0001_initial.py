# -*- coding: utf-8 -*-
# @Author    : 影子（Yingzi）
# -----------------------------
"""AI 能力从 ops 拆出为独立 App。

AIModelConfig 的物理表 ops_ai_model_config 已由 django_layuix.ops.0001_initial 创建；
本迁移只做状态迁移（SeparateDatabaseAndState），不执行 DDL，保证已有库与新库都能正常升级。
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('django_layuix_ops', '0002_monitor_platform'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.CreateModel(
                    name='AIModelConfig',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=100, verbose_name='配置名称')),
                        ('provider', models.CharField(choices=[('openai', 'OpenAI'), ('zhipu', '智谱清言'), ('qwen', '通义千问'), ('deepseek', 'DeepSeek'), ('moonshot', '月之暗面 (Kimi)'), ('custom', '自定义')], default='custom', max_length=50, verbose_name='服务商')),
                        ('api_key', models.CharField(blank=True, default='', help_text='服务商提供的 API 密钥', max_length=500, verbose_name='API Key')),
                        ('base_url', models.CharField(blank=True, default='', help_text='API 基础地址，留空则使用默认地址', max_length=500, verbose_name='Base URL')),
                        ('model', models.CharField(help_text='例如：gpt-4o-mini, qwen-turbo, glm-4', max_length=100, verbose_name='模型名称')),
                        ('is_default', models.BooleanField(default=False, help_text='标记为默认使用的配置', verbose_name='默认配置')),
                        ('is_active', models.BooleanField(default=True, verbose_name='启用状态')),
                        ('description', models.TextField(blank=True, default='', verbose_name='描述')),
                        ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                        ('updated_at', models.DateTimeField(auto_now=True, verbose_name='更新时间')),
                    ],
                    options={
                        'verbose_name': 'AI模型配置',
                        'verbose_name_plural': 'AI模型配置',
                        'db_table': 'ops_ai_model_config',
                        'ordering': ['-is_default', '-created_at'],
                    },
                ),
            ],
        ),
    ]
