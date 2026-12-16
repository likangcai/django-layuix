# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : admin.py
# -----------------------------
from django.contrib import admin
from .models import Server, AIModelConfig


class ServerAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'host', 'port', 'username', 'auth_type', 'is_active']
    list_filter = ['auth_type', 'is_active']
    search_fields = ['name', 'host', 'username']
    list_editable = ['is_active']
    exclude = ['password', 'private_key']  # 敏感字段不出现在修改页

    fieldsets = (
        ('基本信息', {
            'fields': ('name', 'host', 'port', 'username', 'description')
        }),
        ('认证信息', {
            # password/private_key 已通过 exclude 移除，不能同时出现在 fieldsets
            'fields': ('credential', 'auth_type'),
            'classes': ('wide',)
        }),
        ('状态', {
            'fields': ('is_active',)
        }),
    )


class AIModelConfigAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'provider', 'model', 'is_default', 'is_active', 'create_time']
    list_filter = ['provider', 'is_default', 'is_active']
    search_fields = ['name', 'model', 'base_url']
    list_editable = ['is_default', 'is_active']
    
    fieldsets = (
        ('基本信息', {
            'fields': ('name', 'provider', 'model', 'description')
        }),
        ('API 配置', {
            'fields': ('api_key', 'base_url'),
            'classes': ('wide',)
        }),
        ('状态', {
            'fields': ('is_default', 'is_active')
        }),
    )
    
    readonly_fields = ['create_time', 'update_time']


admin.site.register(Server, ServerAdmin)
admin.site.register(AIModelConfig, AIModelConfigAdmin)
