# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : apps.py
# -----------------------------
from django_layuix.plugins import PluginConfig


class AIConfig(PluginConfig):
    default = True
    name = 'django_layuix.ai'
    label = 'django_layuix_ai'
    verbose_name = 'Layui AI Capabilities'
    default_auto_field = 'django.db.models.BigAutoField'

    plugin_key = 'ai'
    plugin_name = 'AI 能力'
    plugin_version = '1.0.0'
    plugin_description = 'AI 模型配置、智能日志分析、Skill 与 MCP 客户端'
    plugin_api_prefix = '/admin/api/ai/'
    plugin_menu_path = '/static/layui/pages/ai-capabilities.html'
    plugin_dependencies = ('openai>=1.0',)
