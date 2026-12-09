# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : admin.py
# -----------------------------
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _
from .models import (
    Menu, Role, RoleMutex, RolePrerequisite, PluginRegistry, SoDConstraint,
    AbacPolicy, ScopeNode, UserProfile, OperationLog, SystemConfig,
)


class MenuAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'parent', 'menu_type', 'sort', 'visible', 'status']
    list_filter = ['menu_type', 'status', 'visible']
    search_fields = ['name', 'permission']
    list_editable = ['sort', 'visible', 'status']
    ordering = ['sort', 'id']


class RoleAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'code', 'is_system', 'status', 'scope_node', 'scope_depth']
    list_filter = ['is_system', 'status']
    search_fields = ['name', 'code', 'scope_node']
    filter_horizontal = ['menus', 'parent_roles']
    readonly_fields = ['parent']


# BUG-30 FIX: 继承 UserAdmin 以正确处理密码字段
class UserProfileAdmin(BaseUserAdmin):
    list_display = ['id', 'username', 'nickname', 'phone', 'is_active', 'theme']
    list_filter = ['is_active', 'theme']
    search_fields = ['username', 'nickname', 'phone']
    filter_horizontal = ['roles']

    fieldsets = BaseUserAdmin.fieldsets + (
        ('扩展信息', {
            'fields': ('nickname', 'phone', 'avatar', 'theme', 'language', 'roles')
        }),
    )


class OperationLogAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'module', 'action', 'ip', 'method', 'status', 'create_time']
    list_filter = ['module', 'status', 'method']
    search_fields = ['action', 'user__username']
    readonly_fields = ['user', 'module', 'action', 'ip', 'method', 'url', 'status', 'create_time']
    date_hierarchy = 'create_time'


class SystemConfigAdmin(admin.ModelAdmin):
    list_display = ['id', 'key', 'value', 'config_type', 'sort']
    search_fields = ['key', 'value']
    list_editable = ['sort']


admin.site.register(Menu, MenuAdmin)
admin.site.register(Role, RoleAdmin)
admin.site.register(UserProfile, UserProfileAdmin)
admin.site.register(OperationLog, OperationLogAdmin)
admin.site.register(SystemConfig, SystemConfigAdmin)


class RoleMutexAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'kind', 'is_active', 'create_time']
    list_filter = ['kind', 'is_active']
    search_fields = ['name']
    filter_horizontal = ['roles', 'permissions']


class RolePrerequisiteAdmin(admin.ModelAdmin):
    list_display = ['id', 'role', 'prerequisite', 'create_time']
    search_fields = ['role__name', 'prerequisite__name']


class PluginRegistryAdmin(admin.ModelAdmin):
    list_display = ['id', 'key', 'name', 'version', 'source', 'is_active', 'desired_active', 'validation_error']
    list_filter = ['source', 'is_active']
    search_fields = ['key', 'name', 'app_label']
    readonly_fields = ['create_time', 'update_time', 'validation_error']
    exclude = ['desired_active']

    def save_model(self, request, obj, form, change):
        from .plugins import set_plugin_active

        was_active = False
        if obj.pk:
            was_active = bool(
                PluginRegistry.objects.filter(pk=obj.pk).values_list('is_active', flat=True).first()
            )
        if was_active != obj.is_active:
            if not set_plugin_active(obj.key, obj.is_active):
                obj.is_active = was_active
            else:
                obj.desired_active = PluginRegistry.objects.filter(pk=obj.pk).values_list(
                    'desired_active', flat=True
                ).first()
        super().save_model(request, obj, form, change)


admin.site.register(RoleMutex, RoleMutexAdmin)
admin.site.register(SoDConstraint, RoleMutexAdmin)


class ScopeNodeAdmin(admin.ModelAdmin):
    list_display = ['id', 'code', 'name', 'parent', 'sort', 'is_active']
    list_filter = ['is_active']
    search_fields = ['code', 'name']


class AbacPolicyForm(forms.ModelForm):
    class Meta:
        model = AbacPolicy
        fields = '__all__'

    def clean_expression(self):
        from .abac import AbacError, validate_expression

        expression = self.cleaned_data['expression']
        try:
            validate_expression(expression)
        except AbacError as exc:
            raise forms.ValidationError(_('表达式无效：%s') % exc)
        return expression


class AbacPolicyAdmin(admin.ModelAdmin):
    form = AbacPolicyForm
    list_display = ['id', 'name', 'resource', 'action', 'field', 'effect', 'priority', 'is_active']
    list_filter = ['effect', 'is_active']
    search_fields = ['name', 'resource', 'expression']


admin.site.register(ScopeNode, ScopeNodeAdmin)
admin.site.register(AbacPolicy, AbacPolicyAdmin)
admin.site.register(RolePrerequisite, RolePrerequisiteAdmin)
admin.site.register(PluginRegistry, PluginRegistryAdmin)
