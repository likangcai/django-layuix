# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : urls.py
# -----------------------------
"""AI 能力 API 路由。"""
from django.urls import path

from . import views

urlpatterns = [
    path('config/', views.ai_config_get, name='ai_config_get'),
    path('config/list/', views.ai_config_list, name='ai_config_list'),
    path('config/save/', views.ai_config_save, name='ai_config_save'),
    path('config/test/', views.ai_config_test, name='ai_config_test'),
    path('config/<str:config_id>/delete/', views.ai_config_delete, name='ai_config_delete'),
    path('config/<str:config_id>/set-default/', views.ai_config_set_default, name='ai_config_set_default'),

    # 固定路由必须先于 <str:resource>/，否则会被通用资源路由吞掉。
    path('analyze-log/', views.ai_analyze_log, name='ai_analyze_log'),
    path('skills/import/', views.ai_skill_import, name='ai_skill_import'),
    path('skills/import-directory/', views.ai_skill_import_directory, name='ai_skill_import_directory'),
    path('skills/<int:pk>/bundle/', views.ai_skill_bundle, name='ai_skill_bundle'),
    path('skills/<int:pk>/file/', views.ai_skill_file, name='ai_skill_file'),
    path('skills/<int:pk>/file/manage/', views.ai_skill_file_manage, name='ai_skill_file_manage'),
    path('mcp-servers/import/', views.ai_mcp_import, name='ai_mcp_import'),
    path('mcp-servers/export/', views.ai_mcp_export, name='ai_mcp_export'),
    path('mcp-servers/template/', views.ai_mcp_template, name='ai_mcp_template'),

    # 技能 / MCP 客户端（资源范围由后端白名单限制）
    path('<str:resource>/', views.ai_resource_list, name='ai_resource_list'),
    path('<str:resource>/save/', views.ai_resource_save, name='ai_resource_save'),
    path('<str:resource>/<int:pk>/delete/', views.ai_resource_delete, name='ai_resource_delete'),
]
