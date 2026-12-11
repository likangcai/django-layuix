# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : urls.py
# -----------------------------
"""
URL 配置 - django-layuix example project

django_layuix.rbac 的 AppConfig.ready() 会自动将 RBAC API 路由注册到
/admin/api/rbac/ 和 /admin/api/ops/ 下，无需在此手动配置。

store 的 API 路由通过 store/urls.py 注册到 /admin/api/store/ 下。

只需保留 admin.site.urls 即可使用全部功能。
"""
import os

from django.urls import path, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.views import serve as staticfiles_serve
from django_layuix.admin import layui_admin_site

urlpatterns = [
    path('admin/', layui_admin_site.urls),
]

# 示例工程默认 DEBUG=0，但本地 runserver 仍需要直接访问源码目录中的静态资源。
# 正式部署请关闭该开关并执行 collectstatic，由 Web 服务器托管 STATIC_ROOT。
if settings.DEBUG or os.environ.get('LAYUIX_SERVE_STATIC', '1') == '1':
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', staticfiles_serve, {'insecure': True}),
    ]
