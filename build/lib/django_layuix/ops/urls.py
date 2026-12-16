# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : urls.py
# -----------------------------
from django.urls import path

from . import command_blacklist_views, command_views, views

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
    path('servers/<int:pk>/terminal-ticket/', views.server_terminal_ticket,
         name='ops_server_terminal_ticket'),

    # ARQ 定时任务
    path('scheduled-commands/', views.scheduled_command_list, name='ops_scheduled_list'),
    path('scheduled-commands/save/', views.scheduled_command_save, name='ops_scheduled_save'),
    path('scheduled-commands/<int:pk>/delete/', views.scheduled_command_delete, name='ops_scheduled_delete'),

    # 批量执行与审计
    path('batch-exec/results/', command_views.batch_execution_results,
         name='ops_batch_exec_results'),
    path('batch-exec/', views.batch_exec, name='ops_batch_exec'),
    path('ssh-logs/', views.ssh_operation_log_list, name='ops_ssh_log_list'),
    path('ssh-logs/<int:pk>/', views.ssh_operation_log_detail, name='ops_ssh_log_detail'),

    # 命令黑名单
    path('command-blacklist/', command_blacklist_views.command_blacklist_list,
         name='ops_command_blacklist_list'),
    path('command-blacklist/save/', command_blacklist_views.command_blacklist_save,
         name='ops_command_blacklist_save'),
    path('command-blacklist/<int:pk>/delete/', command_blacklist_views.command_blacklist_delete,
         name='ops_command_blacklist_delete'),

    # SSH 凭据管理
    path('credentials/', views.credential_list, name='ops_credential_list'),
    path('credentials/save/', views.credential_save, name='ops_credential_save'),
    path('credentials/<int:pk>/delete/', views.credential_delete, name='ops_credential_delete'),

    # 第三方监控平台集成
    path('monitor/list/', views.monitor_platform_list, name='ops_monitor_list'),
    path('monitor/save/', views.monitor_platform_save, name='ops_monitor_save'),
    path('monitor/<int:pk>/delete/', views.monitor_platform_delete, name='ops_monitor_delete'),
    path('monitor/<int:pk>/check/', views.monitor_platform_check, name='ops_monitor_check'),

]
