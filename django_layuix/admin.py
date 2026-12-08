# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : admin.py
# -----------------------------
"""
自定义 Django Admin Site
用于传递 LAYUI_CONFIG 到模板上下文
"""
from django.contrib import admin
from django.contrib.admin import AdminSite, site
from django.conf import settings
from .rbac.themes import get_all_themes


class LayuiModelAdminMixin:
    """Mixin：让 ModelAdmin 支持 ?per_page= 参数动态修改每页条数"""
    
    def get_changelist_instance(self, request):
        """重写以支持 get_list_per_page 自定义钩子"""
        # 如果子类定义了 get_list_per_page，则调用它获取动态每页条数
        if hasattr(self, 'get_list_per_page'):
            self.list_per_page = self.get_list_per_page(request)
        return super().get_changelist_instance(request)


class LayuiAdminSite(AdminSite):
    """自定义 AdminSite，传递 Layui 配置到模板"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 共享默认 admin.site 的注册表
        self._registry = site._registry

    def register(self, model_or_iterable, admin_class=None, **options):
        """注册模型时自动设置默认 list_per_page = 10"""
        if admin_class is not None:
            # 只在 ModelAdmin 未显式设置 list_per_page 时应用默认值 10
            if 'list_per_page' not in admin_class.__dict__:
                admin_class.list_per_page = 10
        try:
            super().register(model_or_iterable, admin_class=admin_class, **options)
        except admin.sites.AlreadyRegistered:
            pass
    
    def get_urls(self):
        """每次获取 URL 时同步注册表，确保包含所有最新注册的模型"""
        # 重新同步注册表（解决菜单丢失问题）
        self._registry = site._registry
        # 核心轻量 API（主题-only 模式下 Dashboard 的数据源）
        from django.urls import include, path
        from .core_api import core_mode_view, core_theme_view, system_info_view
        from . import urls as core_urls

        core_patterns = [
            path('api/core/mode/', core_mode_view, name='layui_core_mode'),
            path('api/core/system-info/', system_info_view, name='layui_core_system_info'),
            path('api/core/theme/', core_theme_view, name='layui_core_theme'),
        ]
        if getattr(core_urls, 'urlpatterns', None):
            core_patterns.append(path('api/core/', include((core_urls.urlpatterns, 'core'))))
        return core_patterns + super().get_urls()
    
    def each_context(self, request):
        """扩展模板上下文，添加 layui 配置"""
        context = super().each_context(request)
        
        # 从 settings 获取 LAYUI_CONFIG 作为默认值
        layui_config = dict(getattr(settings, 'LAYUI_CONFIG', {}))
        
        # 从数据库读取系统配置，优先级高于 settings.py
        # 主题-only 模式没有 rbac 表，直接使用 settings 配置
        if layui_config.get('theme_only'):
            context['layui_config'] = layui_config
            context['available_themes'] = get_all_themes()
            return context
        try:
            from .rbac.models import SystemConfig
            db_configs = SystemConfig.objects.all()
            for cfg in db_configs:
                # 对于 home_quick_links 和 home_stats_cards，始终尝试解析为 JSON
                if cfg.key in ('home_quick_links', 'home_stats_cards'):
                    import json
                    try:
                        layui_config[cfg.key] = json.loads(cfg.value)
                    except (json.JSONDecodeError, TypeError):
                        # 如果解析失败，使用原始字符串值
                        layui_config[cfg.key] = cfg.value
                # 对于其他 json 类型的配置，也尝试解析
                elif cfg.config_type == 'json':
                    import json
                    try:
                        layui_config[cfg.key] = json.loads(cfg.value)
                    except (json.JSONDecodeError, TypeError):
                        layui_config[cfg.key] = cfg.value
                else:
                    layui_config[cfg.key] = cfg.value
        except Exception:
            # 数据库查询失败时忽略，使用 settings.py 中的默认值
            pass
        
        # 将配置添加到上下文
        context['layui_config'] = layui_config
        
        # 添加可用主题列表（深色/浅色双模式）
        context['available_themes'] = get_all_themes()
        
        return context


# 创建全局实例
layui_admin_site = LayuiAdminSite(name='layui_admin')
