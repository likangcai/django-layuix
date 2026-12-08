# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : urls.py
# -----------------------------
from django.urls import path

from . import views

urlpatterns = [
    # 服务器 CRUD
    path('servers/', views.server_list, name='ops_server_list'),
    path('servers/create/', views.server_create, name='ops_server_create'),
    path('servers/<int:pk>/detail/', views.server_detail, name='ops_server_detail'),
    path('servers/<int:pk>/update/', views.server_update, name='ops_server_update'),
    path('servers/<int:pk>/delete/', views.server_delete, name='ops_server_delete'),

    # SSH 操作
    path('servers/<int:pk>/test/', views.server_test, name='ops_server_test'),
    path('servers/<int:pk>/log/', views.server_log, name='ops_server_log'),
    path('servers/<int:pk>/exec/', views.server_exec, name='ops_server_exec'),

    # 第三方监控平台集成
    path('monitor/list/', views.monitor_platform_list, name='ops_monitor_list'),
    path('monitor/save/', views.monitor_platform_save, name='ops_monitor_save'),
    path('monitor/<int:pk>/delete/', views.monitor_platform_delete, name='ops_monitor_delete'),
    path('monitor/<int:pk>/check/', views.monitor_platform_check, name='ops_monitor_check'),

    # AI 分析
    path('ai/analyze-log/', views.ai_analyze_log, name='ops_ai_analyze_log'),

    # AI 配置（多模型）
    path('ai/config/', views.ai_config_get, name='ops_ai_config_get'),           # GET legacy / GET?id=xxx
    path('ai/config/list/', views.ai_config_list, name='ops_ai_config_list'),    # GET all
    path('ai/config/save/', views.ai_config_save, name='ops_ai_config_save'),    # POST create/update
    path('ai/config/test/', views.ai_config_test, name='ops_ai_config_test'),    # POST test
    path('ai/config/<str:config_id>/delete/', views.ai_config_delete, name='ops_ai_config_delete'),
    path('ai/config/<str:config_id>/set-default/', views.ai_config_set_default, name='ops_ai_config_set_default'),
]
