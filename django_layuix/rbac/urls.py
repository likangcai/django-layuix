# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : urls.py
# -----------------------------
from django.conf import settings
from django.urls import path
from . import (
    data_admin_views, dictionary_views, enterprise_views,
    permission_catalog_views, views,
)

# OAuth2 协议端点自带客户端认证，不依赖后台 AuthToken 写保护。
# 仅把这些路径加入公开写接口白名单，避免外部客户端的 Basic/body 认证被通用中间件拦截。
_OAUTH2_PUBLIC_PATHS = [
    '/admin/api/rbac/oauth2/authorize/',
    '/admin/api/rbac/oauth2/token/',
    '/admin/api/rbac/oauth2/introspect/',
    '/admin/api/rbac/oauth2/revoke/',
    '/admin/api/rbac/oauth2/device_authorize/',
    '/admin/api/rbac/oauth2/device/confirm/',
    '/admin/api/rbac/oidc/.well-known/openid-configuration',
    '/admin/api/rbac/oidc/jwks.json',
]
_configured_public_paths = getattr(settings, 'LAYUIX_PUBLIC_API_PATHS', None)
if _configured_public_paths is None:
    _api_prefixes = getattr(settings, 'LAYUIX_API_PREFIXES', ['/admin/api/']) or ['/admin/api/']
    _configured_public_paths = (
        [str(prefix).rstrip('/') + '/rbac/login/' for prefix in _api_prefixes]
        + [str(prefix).rstrip('/') + '/rbac/register/' for prefix in _api_prefixes]
    )
settings.LAYUIX_PUBLIC_API_PATHS = list(dict.fromkeys(
    list(_configured_public_paths) + _OAUTH2_PUBLIC_PATHS
))

urlpatterns = [
    # 用户信息与菜单
    path('userinfo/', views.user_info, name='rbac_user_info'),

    # 系统信息
    path('system/info/', views.system_info, name='rbac_system_info'),
    path('system/info/stream/', views.system_info_stream, name='rbac_system_info_stream'),  # SSE流式推送
    path('system/info/stream-ticket/', views.system_info_stream_ticket, name='rbac_system_info_stream_ticket'),
    path('system/public-config/', views.public_config, name='rbac_public_config'),         # 公开配置(无需登录)
    path('system/config/', views.system_config, name='rbac_system_config'),                # 需要登录

    # 个人中心
    path('profile/', views.profile_update, name='rbac_profile_update'),
    path('profile/password/', views.profile_password, name='rbac_profile_password'),
    path('profile/theme/', views.profile_theme, name='rbac_profile_theme'),
    path('profile/avatar/', views.profile_avatar, name='rbac_profile_avatar'),
    path('available-themes/', views.available_themes, name='rbac_available_themes'),

    # 文件上传
    path('upload/image/', views.upload_image, name='rbac_upload_image'),

    # 语言
    path('set-language/', views.set_language, name='rbac_set_language'),

    # 注册
    path('csrf/', views.csrf_cookie, name='rbac_csrf_cookie'),
    path('register/', views.register, name='rbac_register'),

    # 登录（CSRF 豁免回退）
    path('login/', views.api_login, name='rbac_api_login'),
    path('token/refresh/', views.api_token_refresh, name='rbac_token_refresh'),

    # 登出
    path('logout/', views.logout, name='rbac_logout'),

    # 会话换取 Token（同源写请求 Token 自动恢复）
    path('token/issue/', views.api_token_issue, name='rbac_token_issue'),
    path('tokens/', views.api_token_list, name='rbac_token_list'),
    path('tokens/<int:pk>/revoke/', views.api_token_revoke, name='rbac_token_revoke'),
    path('plugins/dependencies/', views.plugin_dependencies, name='rbac_plugin_dependencies'),

    # 多租户
    path('tenants/', enterprise_views.tenant_list, name='rbac_tenant_list'),
    path('tenants/current/', enterprise_views.tenant_current, name='rbac_tenant_current'),
    path('tenants/switch/', enterprise_views.tenant_switch, name='rbac_tenant_switch'),
    path('tenants/manage/', enterprise_views.tenant_manage, name='rbac_tenant_manage'),

    # 任意颜色主题
    path('theme/custom/', enterprise_views.custom_theme, name='rbac_custom_theme'),

    # 完整 OAuth2 服务端
    path('oauth2/authorize/', enterprise_views.oauth2_authorize, name='rbac_oauth2_authorize'),
    path('oauth2/token/', enterprise_views.oauth2_token, name='rbac_oauth2_token'),
    path('oauth2/userinfo/', enterprise_views.oauth2_userinfo, name='rbac_oauth2_userinfo'),
    path('oauth2/introspect/', enterprise_views.oauth2_introspect, name='rbac_oauth2_introspect'),
    path('oauth2/revoke/', enterprise_views.oauth2_revoke, name='rbac_oauth2_revoke'),
    path('oauth2/device_authorize/', enterprise_views.oauth2_device_authorize, name='rbac_oauth2_device_authorize'),
    path('oauth2/device/confirm/', enterprise_views.oauth2_device_confirm, name='rbac_oauth2_device_confirm'),

    # OAuth2 管理 API：仍受后台 Token/Origin 写保护，不加入公开路径白名单
    path(
        'oauth2/admin/clients/', enterprise_views.oauth2_admin_clients,
        name='rbac_oauth2_admin_clients',
    ),
    path(
        'oauth2/admin/clients/<str:client_id>/update/',
        enterprise_views.oauth2_admin_client_update,
        name='rbac_oauth2_admin_client_update',
    ),
    path(
        'oauth2/admin/tokens/', enterprise_views.oauth2_admin_tokens,
        name='rbac_oauth2_admin_tokens',
    ),
    path(
        'oauth2/admin/tokens/<str:jti>/revoke/',
        enterprise_views.oauth2_admin_token_revoke,
        name='rbac_oauth2_admin_token_revoke',
    ),
    path(
        'oauth2/admin/device-codes/', enterprise_views.oauth2_admin_device_codes,
        name='rbac_oauth2_admin_device_codes',
    ),

    # OpenID Connect：discovery/JWKS 公开，管理接口由 oidc:manage 保护
    path(
        'oidc/.well-known/openid-configuration', enterprise_views.oidc_discovery,
        name='rbac_oidc_discovery',
    ),
    path('oidc/jwks.json', enterprise_views.oidc_jwks, name='rbac_oidc_jwks'),
    path('oidc/settings/', enterprise_views.oidc_settings, name='rbac_oidc_settings'),
    path(
        'oidc/keys/rotate/', enterprise_views.oidc_rotate_key,
        name='rbac_oidc_rotate_key',
    ),

    # 插件工具链
    path('plugins/install/', enterprise_views.plugin_install, name='rbac_plugin_install'),
    path('plugins/install-status/', enterprise_views.plugin_install_status, name='rbac_plugin_install_status'),
    path('plugins/<str:plugin_key>/config/', enterprise_views.plugin_config_save, name='rbac_plugin_config_save'),
    path('plugins/<str:plugin_key>/enable/', enterprise_views.plugin_enable, name='rbac_plugin_enable'),
    path('plugins/<str:plugin_key>/disable/', enterprise_views.plugin_disable, name='rbac_plugin_disable'),
    path('plugins/<str:plugin_key>/reload/', enterprise_views.plugin_reload, name='rbac_plugin_reload'),
    path('plugins/<str:plugin_key>/unload/', enterprise_views.plugin_unload, name='rbac_plugin_unload'),

    # 高级能力
    path('abac/debug/', enterprise_views.abac_debug, name='rbac_abac_debug'),
    path('current-user/routes/', enterprise_views.current_user_routes, name='rbac_current_user_routes'),
    path('batch-tasks/summary/', enterprise_views.batch_task_summary, name='rbac_batch_task_summary'),
    path('batch-tasks/', enterprise_views.batch_task_list, name='rbac_batch_task_list'),
    path('batch-tasks/update/', enterprise_views.batch_task_update, name='rbac_batch_task_update'),

    # 消息推送管理
    path('message/channels/', views.message_channel_list, name='rbac_message_channel_list'),
    path('message/channels/create/', views.message_channel_create, name='rbac_message_channel_create'),
    path('message/channels/<int:pk>/update/', views.message_channel_update, name='rbac_message_channel_update'),
    path('message/channels/<int:pk>/delete/', views.message_channel_delete, name='rbac_message_channel_delete'),
    path('message/channels/<int:pk>/test/', views.message_channel_test, name='rbac_message_channel_test'),
    path('message/templates/', views.message_template_list, name='rbac_message_template_list'),
    path('message/templates/create/', views.message_template_create, name='rbac_message_template_create'),
    path('message/templates/<int:pk>/update/', views.message_template_update, name='rbac_message_template_update'),
    path('message/templates/<int:pk>/delete/', views.message_template_delete, name='rbac_message_template_delete'),
    path('message/send/', views.message_send, name='rbac_message_send'),
    path('message/logs/', views.message_log_list, name='rbac_message_log_list'),

    # 统计
    path('stats/', views.stats_data, name='rbac_stats_data'),

    # 菜单 CRUD
    path('menus/tree/', views.menu_tree, name='rbac_menu_tree'),
    path('menus/frontend/', views.frontend_menu_tree, name='rbac_frontend_menu_tree'),
    path('menus/create/', views.menu_create, name='rbac_menu_create'),
    path('menus/import/preview/', views.menu_import_preview, name='rbac_menu_import_preview'),
    path('menus/import/', views.menu_import, name='rbac_menu_import'),
    path('menus/<int:pk>/', views.menu_detail, name='rbac_menu_detail'),
    path('menus/<int:pk>/generate-permissions/', views.menu_generate_permissions, name='rbac_menu_generate_permissions'),

    # 角色 CRUD
    path('roles/', views.role_list, name='rbac_role_list'),
    path('roles/batch-delete/', views.role_batch_delete, name='rbac_role_batch_delete'),
    path('roles/create/', views.role_create, name='rbac_role_create'),
    path('roles/<int:pk>/effective_permissions/', views.role_effective_permissions, name='rbac_role_effective_permissions'),
    path('roles/<int:pk>/', views.role_detail, name='rbac_role_detail'),
    path('roles/<int:pk>/update/', views.role_detail, name='rbac_role_update'),
    path('roles/<int:pk>/delete/', views.role_detail, name='rbac_role_delete'),
    path('roles/<int:pk>/status/', views.role_toggle_status, name='rbac_role_status'),
    path('roles/<int:pk>/copy/', views.role_copy, name='rbac_role_copy'),

    # 用户 CRUD
    path('users/', views.user_list, name='rbac_user_list'),
    path('users/org-options/', views.user_org_options, name='rbac_user_org_options'),
    path('users/batch-delete/', views.user_batch_delete, name='rbac_user_batch_delete'),
    path('users/create/', views.user_create, name='rbac_user_create'),
    path('users/<int:pk>/update/', views.user_update, name='rbac_user_update'),
    path('users/<int:pk>/avatar/', views.user_avatar_upload, name='rbac_user_avatar_upload'),
    path('users/<int:pk>/delete/', views.user_delete, name='rbac_user_delete'),
    path('users/<int:pk>/reset-password/', views.user_reset_password, name='rbac_user_reset_password'),
    path('users/<int:pk>/status/', views.user_toggle_status, name='rbac_user_toggle_status'),
    path('users/<int:pk>/position-assignments/', views.user_position_assignments, name='rbac_user_position_assignments'),
    path('position-assignments/<int:pk>/end/', views.end_position_assignment, name='rbac_end_position_assignment'),
    path('position-assignments/export/', data_admin_views.position_assignment_export, name='rbac_position_assignment_export'),
    path('position-changes/', views.position_change_create, name='rbac_position_change_create'),
    path('position-changes/list/', views.position_change_list, name='rbac_position_change_list'),
    path('position-changes/<int:pk>/approve/', views.position_change_decide, {'decision': 'approve'}, name='rbac_position_change_approve'),
    path('position-changes/<int:pk>/reject/', views.position_change_decide, {'decision': 'reject'}, name='rbac_position_change_reject'),
    path('position-changes/<int:pk>/attachments/', views.position_change_attachment, name='rbac_position_change_attachment'),

    # 插件注册
    path('plugins/manifest/', views.plugin_manifest, name='rbac_plugin_manifest'),
    path('plugins/', views.plugin_list, name='rbac_plugin_list'),

    # 1.4.2 ABAC 与数据范围节点
    path('scope-nodes/', views.scope_node_list, name='rbac_scope_node_list'),
    path('scope-nodes/<int:pk>/', views.scope_node_detail, name='rbac_scope_node_detail'),
    path('scope-bindings/', views.scope_bindings, name='rbac_scope_bindings'),
    path('abac-resources/', views.abac_resources, name='rbac_abac_resources'),
    path('abac-policies/', views.abac_policy_list, name='rbac_abac_policy_list'),
    path('abac-policies/<int:pk>/', views.abac_policy_detail, name='rbac_abac_policy_detail'),
    path('abac-check/', views.abac_check, name='rbac_abac_check'),
    path('frontend/permissions/', views.frontend_permissions, name='rbac_frontend_permissions'),

    # 1.4.1 SoD 兼容接口
    path('sod-constraints/check/', views.sod_constraint_check, name='rbac_sod_constraint_check'),
    path('sod-constraints/', views.sod_constraint_list, name='rbac_sod_constraint_list'),
    path('sod-constraints/<int:pk>/', views.sod_constraint_detail, name='rbac_sod_constraint_detail'),

    # RBAC3 / RBAC4 约束与激活角色
    path('constraints/', views.constraint_list, name='rbac_constraint_list'),
    path('constraints/limits/', views.constraint_limits_update, name='rbac_constraint_limits'),
    path('constraints/preview/', views.constraint_preview, name='rbac_constraint_preview'),
    path('constraints/mutex/', views.mutex_create, name='rbac_mutex_create'),
    path('constraints/mutex/<int:pk>/', views.mutex_detail, name='rbac_mutex_detail'),
    path('constraints/prerequisite/', views.prerequisite_create, name='rbac_prerequisite_create'),
    path('constraints/prerequisite/<int:pk>/', views.prerequisite_delete, name='rbac_prerequisite_delete'),
    path('active-roles/', views.active_roles, name='rbac_active_roles'),

    # 数据字典
    path('dictionaries/', dictionary_views.dictionary_list, name='rbac_dictionary_list'),
    path('dictionaries/create/', dictionary_views.dictionary_create, name='rbac_dictionary_create'),
    path('dictionaries/options/<str:code>/', dictionary_views.dictionary_options, name='rbac_dictionary_options'),
    path('dictionaries/<int:pk>/items/', dictionary_views.dictionary_items, name='rbac_dictionary_items'),
    path('dictionaries/<int:pk>/items/create/', dictionary_views.dictionary_item_create, name='rbac_dictionary_item_create'),
    path('dictionaries/<int:pk>/', dictionary_views.dictionary_detail, name='rbac_dictionary_detail'),
    path('dictionary-items/<int:pk>/', dictionary_views.dictionary_item_detail, name='rbac_dictionary_item_detail'),

    # 部门 / 岗位 / 地区 / 会员等级
    path('departments/', data_admin_views.department_list, name='rbac_department_list'),
    path('departments/create/', data_admin_views.department_create, name='rbac_department_create'),
    path('departments/<int:pk>/', data_admin_views.department_detail, name='rbac_department_detail'),
    path('positions/', data_admin_views.position_list, name='rbac_position_list'),
    path('positions/create/', data_admin_views.position_create, name='rbac_position_create'),
    path('positions/<int:pk>/', data_admin_views.position_detail, name='rbac_position_detail'),
    path('permission-catalog/', permission_catalog_views.permission_catalog_list, name='rbac_permission_catalog_list'),
    path('permission-catalog/buttons/create/', permission_catalog_views.permission_catalog_buttons_create, name='rbac_permission_catalog_buttons_create'),
    path('permission-catalog/buttons/<int:pk>/delete/', permission_catalog_views.permission_catalog_buttons_delete, name='rbac_permission_catalog_buttons_delete'),
    path('permission-catalog/<int:pk>/status/', permission_catalog_views.permission_catalog_set_status, name='rbac_permission_catalog_status'),
    path('regions/', data_admin_views.region_list, name='rbac_region_list'),
    path('regions/tree/', data_admin_views.region_tree, name='rbac_region_tree'),
    path('regions/create/', data_admin_views.region_create, name='rbac_region_create'),
    path('regions/<int:pk>/', data_admin_views.region_detail, name='rbac_region_detail'),
    path('member-levels/', data_admin_views.member_level_list, name='rbac_member_level_list'),
    path('member-levels/create/', data_admin_views.member_level_create, name='rbac_member_level_create'),
    path('member-levels/<int:pk>/', data_admin_views.member_level_detail, name='rbac_member_level_detail'),
    path('job-levels/', data_admin_views.job_level_list, name='rbac_job_level_list'),
    path('job-levels/create/', data_admin_views.job_level_create, name='rbac_job_level_create'),
    path('job-levels/<int:pk>/', data_admin_views.job_level_detail, name='rbac_job_level_detail'),

    # 通用数据导入导出与批量操作
    path('data-export/', data_admin_views.data_export, name='rbac_data_export'),
    path('data-import/', data_admin_views.data_import, name='rbac_data_import'),
    path('data-batch-delete/', data_admin_views.data_batch_delete, name='rbac_data_batch_delete'),
    path('data-batch-status/', data_admin_views.data_batch_status, name='rbac_data_batch_status'),

    # 操作日志
    path('logs/', views.log_list, name='rbac_log_list'),
    path('logs/modules/', views.log_modules, name='rbac_log_modules'),

    # 系统配置 CRUD
    path('configs/', views.config_list, name='rbac_config_list'),
    path('configs/create/', views.config_create, name='rbac_config_create'),
    path('configs/<int:pk>/update/', views.config_update, name='rbac_config_update'),
    path('configs/<int:pk>/delete/', views.config_delete, name='rbac_config_delete'),
]
