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

WebSSH 集成（可选）：
- 需要安装 webssh 包：pip install webssh
- WebSSH 作为独立服务运行，也可集成到 Django 中
"""
import os

from django.urls import path, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.views import serve as staticfiles_serve
from django.http import HttpResponse
from django.shortcuts import redirect
from django_layuix.admin import layui_admin_site
from django_layuix.rbac.defaults import WEBSSH_PROXY_PATH, resolve_webssh_url


def webssh_proxy(request):
    """WebSSH 代理 - 重定向到独立的 WebSSH 服务，避免自重定向死循环。"""
    webssh_url = resolve_webssh_url()
    if webssh_url == WEBSSH_PROXY_PATH:
        return HttpResponse(
            'WebSSH 服务地址未正确配置：/webssh/ 是代理入口，不能作为目标地址。'
            '请在系统配置或 LAYUI_CONFIG.webssh_url 中配置独立 WebSSH 服务地址。',
            status=400,
        )

    query_string = request.META.get('QUERY_STRING', '')
    redirect_url = f"{webssh_url}?{query_string}" if query_string else webssh_url
    return redirect(redirect_url)

urlpatterns = [
    path('admin/', layui_admin_site.urls),
    # WebSSH 路由 - 重定向到独立的 WebSSH 服务
    path('webssh/', webssh_proxy, name='webssh'),
]

# 示例工程默认 DEBUG=0，但本地 runserver 仍需要直接访问源码目录中的静态资源。
# 正式部署请关闭该开关并执行 collectstatic，由 Web 服务器托管 STATIC_ROOT。
if settings.DEBUG or os.environ.get('LAYUIX_SERVE_STATIC', '1') == '1':
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', staticfiles_serve, {'insecure': True}),
    ]
