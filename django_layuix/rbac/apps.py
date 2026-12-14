# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : apps.py
# -----------------------------
import logging
import os
from django.apps import AppConfig

logger = logging.getLogger(__name__)

from .defaults import get_default_configs


_REGISTERED = False
_LEGACY_MENU_CLEANED = False


class RbacConfig(AppConfig):
    name = 'django_layuix.rbac'
    label = 'django_layuix_rbac'
    verbose_name = 'Layui RBAC'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        global _REGISTERED
        if _REGISTERED:
            return
        _REGISTERED = True
        self._ensure_base_app_registered()
        self._register_template_dirs()
        self._register_api_urls()
        self._register_operation_log_middleware()
        self._register_rbac_session_middleware()
        self._register_api_origin_guard_middleware()
        self._register_ops_crypto_config_middleware()
        from django.db.models.signals import post_migrate

        post_migrate.connect(
            self._on_post_migrate,
            sender=self,
            dispatch_uid='django_layuix.rbac.ensure_default_configs',
        )
        from django.core.signals import request_started
        request_started.connect(
            self._on_request_started,
            dispatch_uid='django_layuix.rbac.cleanup_legacy_menus',
        )

    def _on_post_migrate(self, sender, **kwargs):
        self._cleanup_legacy_menus()
        self._ensure_default_configs()
        from .permission_registry import repair_permission_menu_names, repair_permission_paths

        repair_permission_menu_names()
        repair_permission_paths()
        try:
            from .plugins import recover_pending_plugins
            for result in recover_pending_plugins():
                if result.get('recovered'):
                    logger.info('Recovered pending plugin %s', result['key'])
                else:
                    logger.warning(
                        'Pending plugin %s not recovered: %s',
                        result.get('key'), result.get('reason'),
                    )
        except Exception:
            logger.exception('Failed to recover pending plugins')

    def _on_request_started(self, sender, **kwargs):
        global _LEGACY_MENU_CLEANED
        if _LEGACY_MENU_CLEANED:
            return
        _LEGACY_MENU_CLEANED = True
        self._cleanup_legacy_menus()

    def _cleanup_legacy_menus(self):
        """启动时清理旧“AI 配置”菜单，数据库不可用时静默跳过。"""
        try:
            from .models import Menu

            legacy_paths = (
                '/ops/ai-config',
                '/static/layui/pages/ai-config.html',
            )
            legacy = Menu.all_objects.filter(name='AI 配置', path__in=legacy_paths)
            if not legacy.exists():
                return
            target = Menu.all_objects.filter(
                name='AI 能力', path='/static/layui/pages/ai-capabilities.html'
            ).first()
            children = Menu.all_objects.filter(parent__in=legacy)
            if target:
                children.update(parent=target)
            else:
                children.delete()
            legacy.delete()
            logger.info('Removed legacy AI config menus')
        except Exception:
            # 迁移前数据库可能尚无 sys_menu；交给 post_migrate 再次处理。
            logger.debug('Skip legacy AI config menu cleanup', exc_info=True)

    def _ensure_base_app_registered(self):
        """确保 INSTALLED_APPS 中包含 django_layuix，以加载模板标签和静态文件。"""
        from django.conf import settings

        # 配置可能使用元组；修改前先归一化为可变列表。
        for attr in ('INSTALLED_APPS', 'MIDDLEWARE'):
            try:
                current = getattr(settings, attr)
                if not isinstance(current, list):
                    setattr(settings, attr, list(current or []))
            except Exception:
                pass

        if 'django_layuix' not in settings.INSTALLED_APPS:
            settings.INSTALLED_APPS.insert(0, 'django_layuix')

        # 兼容旧行为：未声明 LAYUIX_RESPECT_EXPLICIT_LANGUAGE 时仍把 Django 默认 en-us 改为中文。
        # 新项目/模板显式开启该开关后，settings.py 中的 LANGUAGE_CODE 一律按原样生效。
        if (not getattr(settings, 'LAYUIX_RESPECT_EXPLICIT_LANGUAGE', False)
                and getattr(settings, 'LANGUAGE_CODE', 'en-us') == 'en-us'):
            settings.LANGUAGE_CODE = 'zh-hans'
        settings.USE_I18N = True

        # Cookie SameSite：默认不修改 Django 配置（同站 iframe 用 Lax 即可正常工作）。
        # 只有跨站嵌入 iframe 时才需显式开启 LAYUIX_IFRAME_CROSS_ORIGIN=True，
        # 此时才把 Cookie 设为 SameSite=None；跨域 API 客户端应使用 Bearer Token。
        if getattr(settings, 'LAYUIX_IFRAME_CROSS_ORIGIN', False):
            settings.CSRF_COOKIE_SAMESITE = 'None'
            settings.SESSION_COOKIE_SAMESITE = 'None'
            # 浏览器会丢弃没有 Secure 的 SameSite=None Cookie，跨站 iframe 场景
            # 必须走 HTTPS；未显式配置时自动补齐，避免会话静默失效。
            if not getattr(settings, 'CSRF_COOKIE_SECURE', False):
                settings.CSRF_COOKIE_SECURE = True
            if not getattr(settings, 'SESSION_COOKIE_SECURE', False):
                settings.SESSION_COOKIE_SECURE = True

        # 确保已加载 LocaleMiddleware 以支持国际化
        locale_middleware = 'django.middleware.locale.LocaleMiddleware'
        if locale_middleware not in settings.MIDDLEWARE:
            # 插入到 SessionMiddleware 之后、CommonMiddleware 之前
            session_idx = None
            for i, m in enumerate(settings.MIDDLEWARE):
                if 'SessionMiddleware' in m:
                    session_idx = i
                    break
            if session_idx is not None:
                settings.MIDDLEWARE.insert(session_idx + 1, locale_middleware)
            else:
                settings.MIDDLEWARE.insert(0, locale_middleware)

        # 确保 CsrfViewMiddleware 位于 LocaleMiddleware 之后
        csrf_middleware = 'django.middleware.csrf.CsrfViewMiddleware'
        if csrf_middleware in settings.MIDDLEWARE:
            settings.MIDDLEWARE.remove(csrf_middleware)
            # 插入到 LocaleMiddleware 之后
            locale_idx = settings.MIDDLEWARE.index(locale_middleware) if locale_middleware in settings.MIDDLEWARE else 0
            settings.MIDDLEWARE.insert(locale_idx + 1, csrf_middleware)

        # 手动注册模板标签（已错过自动发现时机）
        self._register_templatetag_library('django_layuix.templatetags.layui_tags', 'layui_tags')

        # 手动注册静态文件查找器（已错过自动发现时机）
        self._register_static_files()

    def _register_templatetag_library(self, module_path, tag_name):
        """手动注册模板标签库。"""
        try:
            from django.template.backends.django import DjangoTemplates
            from django.template.library import import_library
            from django.template import engines as _engines
            for engine in _engines.all():
                if isinstance(engine, DjangoTemplates):
                    engine.engine.libraries[tag_name] = module_path
                    # 同时注册到 template_libraries（Django 初始化时会预加载）
                    if hasattr(engine.engine, 'template_libraries'):
                        engine.engine.template_libraries[tag_name] = import_library(module_path)
        except Exception:
            pass

    def _register_static_files(self):
        """手动注册 django_layuix 静态文件目录。"""
        try:
            import django_layuix
            base_dir = os.path.dirname(django_layuix.__file__)
            static_dir = os.path.join(base_dir, 'static')
            if not os.path.isdir(static_dir):
                return

            # 方式一：添加到 STATICFILES_DIRS
            from django.conf import settings
            staticfiles_dirs = list(getattr(settings, 'STATICFILES_DIRS', []))
            already_in_dirs = any(static_dir in d for d in staticfiles_dirs if isinstance(d, str))
            if not already_in_dirs:
                staticfiles_dirs.insert(0, static_dir)
                settings.STATICFILES_DIRS = staticfiles_dirs

            # 方式二：修补 AppDirectoriesFinder 实例
            from django.contrib.staticfiles.finders import get_finder
            finder = get_finder('django.contrib.staticfiles.finders.AppDirectoriesFinder')
            if hasattr(finder, 'storages') and 'django_layuix' not in finder.storages:
                from django.core.files.storage import FileSystemStorage
                finder.storages['django_layuix'] = FileSystemStorage(location=static_dir)
                finder.apps.append('django_layuix')
        except Exception:
            pass

    def _register_template_dirs(self):
        """确保 django_layuix 模板覆盖 Django admin 模板。"""
        from django.conf import settings

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        templates_dir = os.path.join(base_dir, 'templates')

        if not os.path.isdir(templates_dir):
            return

        # 添加到 TEMPLATES 的 DIRS 配置
        if settings.TEMPLATES:
            dirs = list(settings.TEMPLATES[0].get('DIRS', []))
            if templates_dir not in dirs:
                settings.TEMPLATES[0]['DIRS'] = dirs + [templates_dir]

        # 修补 engine.dirs，确保文件系统加载器使用本项目的模板目录
        try:
            from django.template import engines
            for engine in engines.all():
                if hasattr(engine, 'engine') and hasattr(engine.engine, 'dirs'):
                    engine_dirs = list(engine.engine.dirs)
                    if templates_dir not in engine_dirs:
                        engine.engine.dirs = [templates_dir] + engine_dirs
        except Exception:
            pass

    def _register_api_urls(self):
        """在 Django admin 下注册 RBAC 与运维 API 路由。"""
        from django.contrib.admin import site
        from django.urls import path, include
        from . import urls as rbac_urls

        original_get_urls = site.get_urls

        def patched_get_urls():
            urls = original_get_urls()
            from django.apps import apps as django_apps
            # 插件 URL 来自可变注册表：热安装/卸载后无需重启即可生效。
            from .plugins import get_plugin_urlpatterns
            custom_urls = list(get_plugin_urlpatterns())
            custom_urls.append(
                path('api/rbac/', include((rbac_urls.urlpatterns, 'rbac'))),
            )
            # 仅在 ops App 真正安装时注册；Python 包可导入不等于迁移已执行，
            # 否则 /api/ops/* 会访问不存在的 ops_* 表并返回 500。
            if django_apps.is_installed('django_layuix.ops'):
                try:
                    from django_layuix.ops import urls as ops_urls
                    custom_urls.append(
                        path('api/ops/', include((ops_urls.urlpatterns, 'ops')))
                    )
                except (ImportError, ModuleNotFoundError):
                    pass
            # AI 路由只在 ai App 真正安装时注册；否则 /api/ai/* 会访问
            # 未创建的 ai_* 表并返回 500。
            if any(
                django_apps.is_installed(app_name)
                for app_name in ('django_layuix.ai', 'django_layuix.apps.AIConfig')
            ):
                try:
                    from django_layuix.ai import urls as ai_urls
                    custom_urls.append(
                        path('api/ai/', include((ai_urls.urlpatterns, 'ai')))
                    )
                except (ImportError, ModuleNotFoundError):
                    pass
            return custom_urls + urls

        site.get_urls = patched_get_urls

    def _register_operation_log_middleware(self):
        """将 OperationLogMiddleware 注册到 Django MIDDLEWARE 列表。"""
        from django.conf import settings

        middleware_path = 'django_layuix.rbac.middleware.OperationLogMiddleware'
        if middleware_path not in settings.MIDDLEWARE:
            # 插入到最后一个中间件之后（列表末尾）
            settings.MIDDLEWARE.append(middleware_path)

    def _register_rbac_session_middleware(self):
        """在 Django 认证中间件之后注册 RBAC 会话中间件。"""
        from django.conf import settings

        middleware_path = 'django_layuix.rbac.middleware.RbacSessionMiddleware'
        if middleware_path not in settings.MIDDLEWARE:
            settings.MIDDLEWARE.append(middleware_path)

    def _register_api_origin_guard_middleware(self):
        from django.conf import settings

        middleware_path = 'django_layuix.rbac.middleware.ApiOriginGuardMiddleware'
        if middleware_path not in settings.MIDDLEWARE:
            settings.MIDDLEWARE.insert(0, middleware_path)

    def _register_ops_crypto_config_middleware(self):
        from django.conf import settings

        middleware_path = 'django_layuix.rbac.middleware.OpsCryptoConfigMiddleware'
        if middleware_path not in settings.MIDDLEWARE:
            settings.MIDDLEWARE.insert(0, middleware_path)

    def _ensure_default_configs(self):
        """确保数据库中存在默认系统配置。"""
        try:
            from .models import SystemConfig
            # 首次迁移时先检查表是否存在，避免报错
            from django.db import connection
            table_exists = 'sys_config' in connection.introspection.table_names()
            if not table_exists:
                return
            
            default_configs = get_default_configs()
            existing_keys = set(SystemConfig.objects.values_list('key', flat=True))
            for cfg in default_configs:
                if cfg['key'] not in existing_keys:
                    SystemConfig.objects.create(**cfg)
        except Exception:
            pass


