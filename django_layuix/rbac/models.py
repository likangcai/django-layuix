# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : models.py
# -----------------------------
"""django-layuix RBAC 模型。必需 RBAC 引擎，将 'django_layuix.rbac' 加入 INSTALLED_APPS 后启用。"""
import django
import threading
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models import Q
from django.conf import settings
from django.utils import timezone

# Django 5.1 将 CheckConstraint 的 check 参数改名为 condition，6.0 移除旧名。
_CHECK_CONSTRAINT_CONDITION_KWARG = 'condition' if django.VERSION >= (5, 1) else 'check'


class SoftDeleteManager(models.Manager):
    """默认排除软删除记录的模型管理器。"""
    use_in_migrations = True

    def get_queryset(self):
        queryset = super().get_queryset()
        # 历史模型状态可能尚未包含 deleted_at，查询时自动降级为不过滤。
        if any(field.name == 'deleted_at' for field in self.model._meta.get_fields()):
            return queryset.filter(deleted_at__isnull=True)
        return queryset


class AllObjectsManager(models.Manager):
    """包含软删除记录的全量管理器，用于迁移和审计场景。"""
    use_in_migrations = True


def derive_batch_task_tenant_key(tenant_id):
    """由 tenant_id 派生批量任务的非空作用域键。"""
    return ('t:%s' % tenant_id) if tenant_id else ''


_BATCH_TASK_BULK_UPDATE = threading.local()


class BatchTaskQuerySet(models.QuerySet):
    """批量写入也必须按 tenant_id 派生 tenant_key，防止绕过 save()。"""

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        for obj in objs:
            obj.tenant_key = derive_batch_task_tenant_key(obj.tenant_id)
        return super().bulk_create(objs, *args, **kwargs)

    def bulk_update(self, objs, fields, *args, **kwargs):
        objs = list(objs)
        fields = [field for field in fields
                  if field not in ('tenant', 'tenant_id', 'tenant_key')]
        fields.append('tenant_key')
        for obj in objs:
            obj.tenant_key = derive_batch_task_tenant_key(obj.tenant_id)
        _BATCH_TASK_BULK_UPDATE.active = True
        try:
            return super().bulk_update(objs, fields, *args, **kwargs)
        finally:
            _BATCH_TASK_BULK_UPDATE.active = False

    def update(self, **kwargs):
        if not getattr(_BATCH_TASK_BULK_UPDATE, 'active', False):
            protected = {'tenant', 'tenant_id', 'tenant_key'} & set(kwargs)
            if protected:
                raise ValueError(
                    'BatchTask 禁止通过 QuerySet.update() 修改 %s；'
                    'tenant_key 由 tenant_id 派生，请改用 save() 或 bulk_update()。'
                    % ', '.join(sorted(protected))
                )
        return super().update(**kwargs)


class Menu(models.Model):
    """菜单模型"""
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, verbose_name='父级菜单')
    name = models.CharField(max_length=50, verbose_name='菜单名称（中文）')
    name_en = models.CharField(max_length=50, blank=True, default='', verbose_name='菜单名称（英文）')
    name_zh_hans = models.CharField(max_length=50, blank=True, default='', verbose_name='菜单名称（简体中文）')
    icon = models.CharField(max_length=50, default='layui-icon-app', verbose_name='图标')
    path = models.CharField(max_length=200, blank=True, default='', verbose_name='路由地址')
    component = models.CharField(max_length=200, blank=True, default='', verbose_name='组件路径')
    menu_type = models.IntegerField(choices=((1, '目录'), (2, '菜单'), (3, '按钮')), default=2, verbose_name='类型')
    permission = models.CharField(max_length=100, blank=True, default='', verbose_name='权限标识')
    catalog_key = models.CharField(
        max_length=200, null=True, blank=True, unique=True,
        editable=False, verbose_name='权限目录唯一键',
    )
    plugin_key = models.CharField(max_length=100, blank=True, default='', verbose_name='所属插件')
    permission_source = models.CharField(
        max_length=20,
        choices=(('builtin', '内置'), ('business', '业务')),
        default='business',
        verbose_name='权限来源',
    )
    sort = models.IntegerField(default=0, verbose_name='排序')
    visible = models.BooleanField(default=True, verbose_name='是否显示')
    status = models.BooleanField(default=True, verbose_name='状态')
    # 前后端可见性控制
    backend_visible = models.BooleanField(default=True, verbose_name='后台可见')
    frontend_visible = models.BooleanField(default=True, verbose_name='前台可见')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_menu'
        verbose_name = '菜单管理'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['permission'], name='idx_menu_permission'),
            models.Index(fields=['deleted_at', 'menu_type', 'status', 'visible'], name='idx_menu_del_type_status'),
            models.Index(fields=['status', 'permission'], name='idx_menu_status_permission'),
            models.Index(
                fields=['plugin_key', 'status', 'visible', 'sort', 'id'],
                name='idx_menu_plugin_status_sort',
            ),
        ]

    def __str__(self):
        return self.name

    def soft_delete(self, save=True):
        """软删除菜单，默认同步写入数据库。

        同时释放 catalog_key（置 NULL），否则软删后同名权限目录无法重建。
        """
        self.deleted_at = timezone.now()
        self.catalog_key = None
        if save:
            self.save(update_fields=['deleted_at', 'catalog_key', 'update_time'])
        return self
    
    def get_name_by_lang(self, lang_code='zh-hans'):
        """根据语言代码获取对应的菜单名称"""
        lang_map = {
            'zh-hans': self.name_zh_hans or self.name,
            'en': self.name_en or self.name,
        }
        return lang_map.get(lang_code, self.name)

    def save(self, *args, **kwargs):
        if self.deleted_at is None and self.plugin_key == 'permission_catalog' and self.permission:
            self.catalog_key = 'permission_catalog:%s' % self.permission
            self.permission_source = 'builtin'
        else:
            # 软删或非目录菜单释放唯一键，允许后续重建同名目录
            self.catalog_key = None
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'catalog_key', 'permission_source'}
        super().save(*args, **kwargs)


class Role(models.Model):
    """角色模型"""
    name = models.CharField(max_length=50, unique=True, verbose_name='角色名称')
    code = models.CharField(max_length=50, unique=True, verbose_name='角色编码')
    description = models.TextField(blank=True, default='', verbose_name='描述')
    menus = models.ManyToManyField(Menu, blank=True, related_name='roles', verbose_name='关联菜单')
    # RBAC1: 角色继承（多父节点 DAG，symmetrical=False 表示 A 继承 B 不代表 B 继承 A）
    parent_roles = models.ManyToManyField(
        'self', symmetrical=False, blank=True,
        related_name='child_roles', verbose_name='继承角色'
    )
    # 1.4.1 兼容字段：旧版单父继承契约。新代码优先读取 parent_roles。
    parent = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='children', verbose_name='上级角色（兼容）'
    )
    # 1.4.1 数据权限：默认空白/0，不影响未配置的现有角色。
    scope_node = models.CharField(max_length=100, blank=True, default='', verbose_name='数据作用域节点')
    scope_depth = models.PositiveIntegerField(default=0, verbose_name='作用域向下层数')
    # RBAC2: 角色级人数上限，0/None 表示不限
    max_users = models.PositiveIntegerField(null=True, blank=True, verbose_name='人数上限')
    is_system = models.BooleanField(default=False, verbose_name='系统内置')
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_role'
        verbose_name = '角色管理'
        verbose_name_plural = verbose_name
        ordering = ['id']

    def __str__(self):
        return self.name


class RoleMutex(models.Model):
    """RBAC2 角色互斥组：SSD 在分配时校验，DSD 在激活时校验"""
    KIND_CHOICES = (
        ('ssd', '静态职责分离(SSD)'),
        ('dsd', '动态职责分离(DSD)'),
    )
    name = models.CharField(max_length=50, unique=True, verbose_name='互斥组名称')
    kind = models.CharField(max_length=3, choices=KIND_CHOICES, default='ssd', verbose_name='互斥类型')
    roles = models.ManyToManyField(Role, blank=True, related_name='mutex_groups', verbose_name='互斥角色')
    permissions = models.ManyToManyField(Menu, blank=True, related_name='permission_mutex_groups', verbose_name='互斥权限')
    description = models.TextField(blank=True, default='', verbose_name='说明')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_role_mutex'
        verbose_name = '角色互斥组'
        verbose_name_plural = verbose_name
        indexes = [models.Index(fields=['kind', 'is_active'], name='idx_role_mutex_kind_active')]
        ordering = ['id']

    def __str__(self):
        return self.name


class SoDConstraint(RoleMutex):
    """1.4.1 静态职责分离约束的兼容代理。"""

    class Meta:
        proxy = True
        verbose_name = 'SSD 互斥约束'
        verbose_name_plural = verbose_name


class RolePrerequisite(models.Model):
    """RBAC2 前置角色：拥有 role 必须先拥有 prerequisite"""
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='required_by', verbose_name='角色')
    prerequisite = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='prerequisite_for', verbose_name='前置角色')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'sys_role_prerequisite'
        verbose_name = '前置角色'
        verbose_name_plural = verbose_name
        unique_together = [('role', 'prerequisite')]
        ordering = ['id']

    def __str__(self):
        return f'{self.role} <- {self.prerequisite}'


class ScopeNode(models.Model):
    """1.4.2 数据范围层使用的组织节点。"""
    code = models.CharField(max_length=100, unique=True, verbose_name='节点编码')
    name = models.CharField(max_length=100, verbose_name='节点名称')
    parent = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='child_nodes', verbose_name='上级节点'
    )
    sort = models.IntegerField(default=0, verbose_name='排序')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_scope_node'
        verbose_name = '组织节点'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class AbacPolicy(models.Model):
    """1.4.2 行级/字段级表达式策略。无策略时不生效。"""
    EFFECT_CHOICES = (('allow', '允许'), ('deny', '拒绝'))
    name = models.CharField(max_length=100, verbose_name='策略名称')
    resource = models.CharField(max_length=150, verbose_name='资源标识')
    action = models.CharField(max_length=50, default='view', verbose_name='动作')
    field = models.CharField(max_length=100, blank=True, default='', verbose_name='字段（空表示行级）')
    effect = models.CharField(max_length=10, choices=EFFECT_CHOICES, default='allow', verbose_name='效果')
    expression = models.TextField(verbose_name='表达式')
    priority = models.IntegerField(default=100, verbose_name='优先级（越小越高）')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_abac_policy'
        verbose_name = 'ABAC 策略'
        verbose_name_plural = verbose_name
        ordering = ['priority', 'id']

    def __str__(self):
        return self.name


class AuthToken(models.Model):
    """签名访问令牌的持久化状态。"""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='auth_tokens', verbose_name='用户',
    )
    tenant = models.ForeignKey(
        'django_layuix_rbac.Tenant', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='auth_tokens', verbose_name='租户',
    )
    jti = models.CharField(max_length=64, unique=True, verbose_name='Token ID')
    token_type = models.CharField(max_length=20, default='access', verbose_name='Token 类型')
    status = models.PositiveSmallIntegerField(default=1, verbose_name='状态')
    issued_at = models.DateTimeField(verbose_name='签发时间')
    expires_at = models.DateTimeField(verbose_name='过期时间')
    revoked_at = models.DateTimeField(null=True, blank=True, verbose_name='撤销时间')
    revoke_reason = models.CharField(max_length=64, blank=True, default='', verbose_name='撤销原因')
    client_ip = models.CharField(max_length=64, blank=True, default='', verbose_name='客户端 IP')
    device = models.CharField(max_length=150, blank=True, default='', verbose_name='设备')
    user_agent = models.CharField(max_length=512, blank=True, default='', verbose_name='User Agent')
    last_used_at = models.DateTimeField(null=True, blank=True, verbose_name='最后使用时间')
    refresh_jti = models.CharField(max_length=64, null=True, blank=True, unique=True, verbose_name='刷新令牌 ID')
    refresh_expires_at = models.DateTimeField(null=True, blank=True, verbose_name='刷新令牌过期时间')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_auth_token'
        verbose_name = '访问令牌'
        verbose_name_plural = '访问令牌'
        ordering = ['-issued_at']
        indexes = [
            models.Index(fields=['user', 'status', 'expires_at'], name='idx_auth_token_user_status_exp'),
            models.Index(fields=['user', '-issued_at'], name='idx_auth_token_user_issued'),
            models.Index(fields=['expires_at'], name='idx_auth_token_expires_at'),
            models.Index(fields=['refresh_expires_at'], name='idx_auth_token_refresh_exp'),
        ]

    def __str__(self):
        return '%s (%s)' % (self.jti[:12], self.user_id)


class PluginRegistry(models.Model):
    """已注册的 django-layuix 插件元数据（重启后保留）。"""
    key = models.CharField(
        max_length=100, unique=True, verbose_name='插件标识',
        help_text='插件唯一标识，用于菜单归属、依赖声明与启停接口定位',
    )
    name = models.CharField(
        max_length=100, verbose_name='插件名称', help_text='插件展示名称',
    )
    version = models.CharField(
        max_length=30, default='1.0.0', verbose_name='版本', help_text='插件申报版本',
    )
    description = models.TextField(
        blank=True, default='', verbose_name='说明', help_text='插件功能说明',
    )
    api_prefix = models.CharField(
        max_length=200, blank=True, default='', verbose_name='API 前缀',
        help_text='插件 API 使用的 URL 前缀',
    )
    menu_path = models.CharField(
        max_length=200, blank=True, default='', verbose_name='菜单路径',
        help_text='插件页面的静态页路径',
    )
    app_label = models.CharField(
        max_length=100, blank=True, default='', verbose_name='Django App Label',
        help_text='插件 Django App 标签；带模型插件需要加入 INSTALLED_APPS',
    )
    dependencies = models.TextField(
        blank=True, default='', verbose_name='依赖声明',
        help_text='包或插件依赖声明；plugin:<key> 表示依赖另一插件',
    )
    source = models.CharField(
        max_length=20, default='app', verbose_name='来源', help_text='插件来源：app/entry_point/installed',
    )
    validation_error = models.TextField(
        blank=True, default='', verbose_name='校验错误', help_text='插件元数据或依赖校验失败原因',
    )
    desired_active = models.BooleanField(
        default=True, verbose_name='用户期望启用', help_text='管理员期望的启用状态，重启或重新注册后保持',
    )
    is_active = models.BooleanField(
        default=True, verbose_name='是否启用', help_text='当前进程实际生效的启用状态',
    )
    module_path = models.CharField(
        max_length=200, blank=True, default='', verbose_name='代码模块路径',
        help_text='插件 Python 模块导入路径，用于代码级加载、重载与卸载',
    )
    installed_version = models.CharField(
        max_length=30, blank=True, default='', verbose_name='已安装版本',
        help_text='当前已安装插件版本，由插件元数据写入',
    )
    code_loaded_at = models.DateTimeField(
        null=True, blank=True, verbose_name='代码加载时间', help_text='插件代码最近一次成功加载的时间',
    )
    requires_restart = models.BooleanField(
        default=False, verbose_name='需要迁移或重启',
        help_text='含 Django 模型或 INSTALLED_APPS 变更时，需要迁移或重启后生效',
    )
    install_status = models.CharField(
        max_length=20, default='registered', verbose_name='安装状态',
        help_text='安装状态：registered/installed/pending_restart/failed',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间', help_text='记录更新时间')

    class Meta:
        db_table = 'sys_plugin_registry'
        verbose_name = '插件注册'
        verbose_name_plural = verbose_name
        ordering = ['key']
        indexes = [
            models.Index(fields=['is_active', 'key'], name='idx_plugin_registry_active_key'),
        ]
        constraints = [
            models.CheckConstraint(**{
                _CHECK_CONSTRAINT_CONDITION_KWARG: Q(
                    install_status__in=['registered', 'installed', 'pending_restart', 'failed']
                ),
                'name': 'ck_plugin_install_status',
            }),
            models.CheckConstraint(**{
                _CHECK_CONSTRAINT_CONDITION_KWARG: Q(source__in=['app', 'entry_point', 'installed']),
                'name': 'ck_plugin_source',
            }),
        ]

    def __str__(self):
        return self.name


class UserProfile(AbstractUser):
    """用户模型 - 扩展Django AbstractUser"""
    phone = models.CharField(max_length=20, blank=True, default='', verbose_name='手机号')
    avatar = models.ImageField(upload_to='avatar/%Y/%m/', blank=True, null=True, verbose_name='头像')
    nickname = models.CharField(max_length=50, blank=True, default='', verbose_name='昵称')
    roles = models.ManyToManyField(Role, blank=True, related_name='users', verbose_name='角色')
    department = models.ForeignKey(
        'Department', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='users', verbose_name='部门',
    )
    position = models.ForeignKey(
        'Position', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='users', verbose_name='主岗',
    )
    positions = models.ManyToManyField(
        'Position', blank=True, related_name='multi_users', verbose_name='兼任岗位',
    )
    position_start_date = models.DateField(
        null=True, blank=True, verbose_name='任职生效日期',
        help_text='用户当前任职生效日期；岗位变动时同步更新岗位任职记录',
    )

    # 主题配置 - 深色/浅色双模式
    THEME_CHOICES = [
        ('默认浅色', '默认浅色'),
        ('默认深色', '默认深色'),
        ('高对比度', '高对比度'),
    ]
    theme = models.CharField(max_length=20, default='默认浅色', choices=THEME_CHOICES, verbose_name='主题')
    custom_theme = models.JSONField(
        default=dict, blank=True, verbose_name='自定义主题变量',
        help_text='当前用户自定义 CSS 变量 JSON，键为白名单变量名，值为颜色字符串',
    )
    language = models.CharField(max_length=10, default='zh-hans', choices=(('zh-hans', '简体中文'), ('en', 'English')), verbose_name='语言')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_user'
        verbose_name = '用户管理'
        verbose_name_plural = verbose_name
        ordering = ['id']

    def __str__(self):
        return self.username

    @property
    def avatar_url(self):
        if self.avatar:
            return self.avatar.url
        return ''

    def has_perm(self, perm, obj=None):
        from .engine import get_effective_permissions, is_full_access
        from .permission_registry import is_registered_permission

        if not perm or not is_registered_permission(perm):
            return False
        if is_full_access(self):
            return True
        if perm in get_effective_permissions(self):
            return True
        return False

    def has_module_perms(self, app_label):
        from .engine import get_effective_permissions, is_full_access
        from .permission_registry import is_registered_permission

        effective = [p for p in get_effective_permissions(self) if is_registered_permission(p)]
        if is_full_access(self):
            return any(is_registered_permission(p) for p in effective) or any(
                p.startswith(str(app_label)) for p in effective
            )
        return any(p.startswith(str(app_label)) for p in effective)


class OperationLog(models.Model):
    """操作日志模型"""
    # BUG-27 FIX: 使用 settings.AUTH_USER_MODEL 而非硬编码 UserProfile
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name='+', verbose_name='操作用户',
    )
    module = models.CharField(max_length=50, blank=True, default='', verbose_name='模块')
    action = models.CharField(max_length=200, verbose_name='操作内容')
    ip = models.GenericIPAddressField(blank=True, null=True, verbose_name='IP地址')
    method = models.CharField(max_length=10, blank=True, default='', verbose_name='请求方法')
    url = models.CharField(max_length=500, blank=True, default='', verbose_name='请求URL')
    status = models.IntegerField(default=1, verbose_name='状态(1成功0失败)')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_operation_log'
        verbose_name = '操作日志'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['deleted_at', 'status', 'create_time'], name='idx_oplog_deleted_status_time'),
            models.Index(fields=['deleted_at', 'module', 'status'], name='idx_oplog_del_module_status'),
        ]
        constraints = [
            models.CheckConstraint(**{
                _CHECK_CONSTRAINT_CONDITION_KWARG: Q(status__in=[0, 1]),
                'name': 'ck_oplog_status_0_1',
            }),
        ]

    def __str__(self):
        return f'{self.user} - {self.action}' if self.user else self.action

    def soft_delete(self, save=True):
        """软删除日志，默认同步写入数据库。"""
        self.deleted_at = timezone.now()
        if save:
            self.save(update_fields=['deleted_at'])
        return self


class MessageChannel(models.Model):
    """消息推送渠道配置。敏感字段由适配器在展示时脱敏。"""
    CHANNEL_CHOICES = (
        ('wecom', '企业微信'),
        ('dingtalk', '钉钉'),
        ('feishu', '飞书'),
        ('email', '邮箱'),
        ('webhook', '通用 Webhook'),
        ('api', '对外 API'),
    )
    SENSITIVE_KEYS = (
        'token', 'secret', 'password', 'api_key', 'apikey', 'access_key',
        'webhook', 'url', 'endpoint', 'authorization', 'cookie',
    )
    # 请求头本身是排查配置，允许明文查看；仅其内部敏感键脱敏。
    # 注意：不要将 'headers' 加入 SENSITIVE_KEYS，否则整个 JSON 会被打码。

    name = models.CharField(max_length=100, verbose_name='渠道名称')
    code = models.CharField(max_length=100, unique=True, verbose_name='渠道编码')
    tenant = models.ForeignKey(
        'django_layuix_rbac.Tenant', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='message_channels', verbose_name='租户',
    )
    channel_type = models.CharField(max_length=20, choices=CHANNEL_CHOICES, verbose_name='渠道类型')
    config = models.JSONField(default=dict, blank=True, verbose_name='渠道配置')
    template = models.ForeignKey(
        'django_layuix_rbac.MessageTemplate', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='channels', verbose_name='绑定模板',
    )
    enabled = models.BooleanField(default=True, verbose_name='是否启用')
    description = models.TextField(blank=True, default='', verbose_name='说明')
    sort = models.IntegerField(default=0, verbose_name='排序')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_message_channel'
        verbose_name = '消息推送渠道'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['deleted_at', 'channel_type', 'enabled'], name='idx_msg_ch_deleted_type'),
        ]

    def __str__(self):
        return self.name

    @classmethod
    def _mask_value(cls, key, value):
        lower = str(key).lower()
        # 请求头整体明文展示便于排查，仅对内部敏感键（Authorization/Cookie/Token）打码
        if lower == 'headers' and isinstance(value, str) and value.strip():
            try:
                import json
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    masked = {k: ('******' if any(
                        word in str(k).lower().replace('-', '_')
                        for word in ('authorization', 'cookie', 'token', 'secret', 'api_key', 'apikey')
                    ) and v else v) for k, v in parsed.items()}
                    return json.dumps(masked, ensure_ascii=False)
            except (ValueError, TypeError):
                pass
            return value
        if isinstance(value, dict):
            return cls.mask_config(value)
        if isinstance(value, list):
            return [cls._mask_value(key, item) for item in value]
        if any(word in lower for word in cls.SENSITIVE_KEYS):
            return '******' if value else ''
        return value

    @classmethod
    def mask_config(cls, config):
        """返回脱敏后的配置副本，供 API 输出使用。"""
        if not isinstance(config, dict):
            return {}
        return {key: cls._mask_value(key, value) for key, value in config.items()}

    def soft_delete(self, save=True):
        self.deleted_at = timezone.now()
        self.enabled = False
        if save:
            self.save(update_fields=['deleted_at', 'enabled', 'update_time'])
        return self


class MessageTemplate(models.Model):
    """消息推送模板：预设标题与正文，发送时快速选用。"""
    TEMPLATE_TYPE_CHOICES = (
        ('markdown', 'Markdown'),
        ('html', 'HTML'),
        ('text', '纯文本'),
    )
    name = models.CharField(max_length=100, verbose_name='模板名称')
    code = models.CharField(max_length=100, verbose_name='模板编码')
    tenant = models.ForeignKey(
        'django_layuix_rbac.Tenant', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='message_templates', verbose_name='租户',
    )
    template_type = models.CharField(
        max_length=20, choices=TEMPLATE_TYPE_CHOICES, default='markdown', verbose_name='内容格式',
    )
    subject = models.CharField(max_length=200, verbose_name='消息标题')
    content = models.TextField(verbose_name='消息内容', help_text='支持 {{变量名}} 占位符')
    variables = models.JSONField(default=list, blank=True, verbose_name='模板变量')
    default_values = models.JSONField(default=dict, blank=True, verbose_name='变量默认值',
                                      help_text='未填变量时使用的兜底值，JSON 键值对')
    is_default = models.BooleanField(default=False, verbose_name='默认模板')
    # NULL 哨兵唯一键：仅默认模板写入，非默认为 NULL（NULL 不参与 UNIQUE）。
    # MySQL 不支持 Django 的 condition 唯一约束，此方案跨 MySQL/SQLite/PostgreSQL 通用。
    default_key = models.CharField(max_length=120, null=True, blank=True, unique=True,
                                   editable=False, verbose_name='默认模板唯一键')
    enabled = models.BooleanField(default=True, verbose_name='是否启用')
    sort = models.IntegerField(default=0, verbose_name='排序')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_message_template'
        verbose_name = '消息推送模板'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['deleted_at', 'enabled', 'sort'], name='idx_msg_tpl_deleted_enabled'),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # 维护默认模板唯一键：仅默认且未软删的模板写入，其余为 NULL。
        key = None
        if self.is_default and self.deleted_at is None:
            key = 'tpl:%s:%s' % (self.template_type, self.tenant_id or 0)
        self.default_key = key
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'default_key'}

        if not key:
            super().save(*args, **kwargs)
            return
        # 并发安全：在同一事务内原子清除同 scope 的其他默认项，
        # 用 QuerySet.update 绕过 save 递归；事务保证"清+设"不被并发穿插。
        with transaction.atomic():
            MessageTemplate.objects.filter(
                is_default=True,
                tenant_id=self.tenant_id,
                template_type=self.template_type,
            ).exclude(pk=self.pk).update(
                is_default=False, default_key=None, update_time=timezone.now(),
            )
            super().save(*args, **kwargs)

    @classmethod
    def get_default_template(cls, template_type=None, tenant_id=None):
        """取默认模板；租户自己的默认优先于全局默认。

        tenant_id 为空时只取全局模板，避免系统级任务误用某个租户的私有模板。
        """
        queryset = cls.objects.filter(is_default=True, enabled=True)
        if template_type:
            queryset = queryset.filter(template_type=template_type)
        if tenant_id:
            from django.db.models import Case, IntegerField, Q, When
            queryset = queryset.filter(Q(tenant_id=tenant_id) | Q(tenant_id__isnull=True))
            # 租户自己的模板排前面
            queryset = queryset.order_by(
                Case(When(tenant_id=tenant_id, then=0), default=1, output_field=IntegerField()),
                'sort', 'id',
            )
        else:
            queryset = queryset.filter(tenant_id__isnull=True).order_by('sort', 'id')
        return queryset.first()

    def soft_delete(self, save=True):
        self.deleted_at = timezone.now()
        self.enabled = False
        self.is_default = False
        if save:
            # save() 会按 is_default=False 清空 default_key
            self.save(update_fields=['deleted_at', 'enabled', 'is_default', 'update_time'])
        return self


class MessageSendLog(models.Model):
    """消息推送发送记录。"""
    STATUS_CHOICES = (
        ('success', '成功'),
        ('failed', '失败'),
        ('skipped', '跳过'),
    )

    channel = models.ForeignKey(
        MessageChannel, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='send_logs', verbose_name='渠道',
    )
    template = models.ForeignKey(
        MessageTemplate, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='send_logs', verbose_name='使用模板',
    )
    tenant = models.ForeignKey(
        'django_layuix_rbac.Tenant', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='message_send_logs', verbose_name='租户',
    )
    channel_type = models.CharField(max_length=20, blank=True, default='', verbose_name='渠道类型')
    subject = models.CharField(max_length=200, blank=True, default='', verbose_name='消息标题')
    content_preview = models.CharField(max_length=500, blank=True, default='', verbose_name='内容摘要')
    recipients = models.CharField(max_length=500, blank=True, default='', verbose_name='接收人')
    targets = models.CharField(max_length=500, blank=True, default='', verbose_name='推送目标')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='failed', verbose_name='发送状态')
    error = models.TextField(blank=True, default='', verbose_name='错误信息')
    request_id = models.CharField(max_length=100, blank=True, default='', verbose_name='请求标识')
    cost_ms = models.PositiveIntegerField(default=0, verbose_name='耗时(ms)')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_message_send_log'
        verbose_name = '消息发送记录'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['deleted_at', 'channel', 'create_time'], name='idx_msg_log_del_channel'),
            models.Index(fields=['deleted_at', 'status', 'create_time'], name='idx_msg_log_del_status'),
            models.Index(fields=['deleted_at', 'channel_type', 'create_time'], name='idx_msg_log_deleted_type_time'),
        ]

    def __str__(self):
        return '%s %s' % (self.channel_type, self.status)

    def soft_delete(self, save=True):
        self.deleted_at = timezone.now()
        if save:
            self.save(update_fields=['deleted_at'])
        return self


class Tenant(models.Model):
    """租户。多租户关闭时默认租户仍可存在，避免业务代码分支膨胀。"""
    name = models.CharField(max_length=150, verbose_name='租户名称')
    code = models.CharField(max_length=100, unique=True, verbose_name='租户编码')
    description = models.TextField(blank=True, default='', verbose_name='说明')
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name='删除时间')

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    class Meta:
        db_table = 'sys_tenant'
        verbose_name = '租户'
        verbose_name_plural = verbose_name
        base_manager_name = 'all_objects'
        ordering = ['id']
        indexes = [
            models.Index(fields=['deleted_at', 'status'], name='idx_tenant_deleted_status'),
        ]

    def __str__(self):
        return self.name


class TenantMembership(models.Model):
    """用户与租户的关联。"""
    tenant = models.ForeignKey(
        Tenant, on_delete=models.CASCADE,
        related_name='memberships', verbose_name='租户',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='tenant_memberships', verbose_name='用户',
    )
    is_default = models.BooleanField(default=False, verbose_name='默认租户')
    # NULL 哨兵唯一键：同一用户只允许一个默认租户（MySQL 不支持条件唯一约束）
    default_key = models.CharField(max_length=120, null=True, blank=True, unique=True,
                                   editable=False, verbose_name='默认租户唯一键')
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'sys_tenant_membership'
        verbose_name = '租户成员'
        verbose_name_plural = verbose_name
        ordering = ['-is_default', 'id']
        indexes = [
            models.Index(
                fields=['user', 'status', 'is_default'],
                name='idx_tenant_mem_user_st_default',
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'user'], name='uk_tenant_membership_tenant_user'
            ),
        ]

    def __str__(self):
        return '%s @ %s' % (self.user_id, self.tenant_id)

    def save(self, *args, **kwargs):
        # 仅默认且启用的成员关系写入唯一键，其余为 NULL
        key = 'tenant:%s' % self.user_id if (self.is_default and self.status) else None
        self.default_key = key
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'default_key'}

        if not key:
            super().save(*args, **kwargs)
            return
        with transaction.atomic():
            TenantMembership.objects.filter(
                user_id=self.user_id, is_default=True,
            ).exclude(pk=self.pk).update(is_default=False, default_key=None)
            super().save(*args, **kwargs)


class OAuth2Client(models.Model):
    """OAuth2/OIDC 客户端。"""
    GRANT_CHOICES = (
        ('authorization_code', '授权码'),
        ('implicit', '隐式授权'),
        ('client_credentials', '客户端凭证'),
        ('password', '密码凭证'),
        ('refresh_token', '刷新令牌'),
        ('urn:ietf:params:oauth:grant-type:device_code', '设备码'),
    )
    client_id = models.CharField(
        max_length=100, unique=True, verbose_name='Client ID', help_text='客户端唯一标识，授权请求中的 client_id',
    )
    client_secret_hash = models.CharField(
        max_length=128, blank=True, default='', verbose_name='Client Secret 哈希',
        help_text='机密客户端密钥 SHA-256 哈希；公开客户端为空',
    )
    is_public = models.BooleanField(
        default=False, verbose_name='公开客户端',
        help_text='公开客户端以 PKCE 证明持有者，无需 client_secret；机密客户端必须配置 client_secret',
    )
    name = models.CharField(max_length=150, verbose_name='客户端名称', help_text='客户端展示名称')
    redirect_uris = models.JSONField(
        default=list, blank=True, verbose_name='回调地址', help_text='允许的回调地址白名单，JSON 数组',
    )
    grant_types = models.JSONField(
        default=list, blank=True, verbose_name='授权类型', help_text='客户端可用的授权类型，JSON 数组',
    )
    scopes = models.JSONField(
        default=list, blank=True, verbose_name='权限范围', help_text='客户端可申请的 scope 白名单，JSON 数组',
    )
    status = models.BooleanField(default=True, verbose_name='状态', help_text='是否启用该客户端')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间', help_text='记录更新时间')

    class Meta:
        db_table = 'sys_oauth2_client'
        verbose_name = 'OAuth2 客户端'
        verbose_name_plural = verbose_name
        ordering = ['id']

    def __str__(self):
        return self.name


class OAuth2AuthorizationCode(models.Model):
    """OAuth2 授权码。"""
    code = models.CharField(
        max_length=128, unique=True, verbose_name='授权码', help_text='一次性授权码，换取令牌后立即失效',
    )
    client = models.ForeignKey(
        OAuth2Client, on_delete=models.CASCADE,
        related_name='authorization_codes', verbose_name='客户端', help_text='授权码所属客户端',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='oauth2_codes', verbose_name='用户', help_text='授权码对应的资源所有者',
    )
    redirect_uri = models.CharField(
        max_length=500, blank=True, default='', verbose_name='回调地址', help_text='换取令牌时必须匹配的回调地址',
    )
    scopes = models.JSONField(
        default=list, blank=True, verbose_name='权限范围', help_text='本次授权实际授予的 scope',
    )
    code_challenge = models.CharField(
        max_length=128, blank=True, default='', verbose_name='PKCE 挑战', help_text='PKCE 挑战值',
    )
    code_challenge_method = models.CharField(
        max_length=20, blank=True, default='', verbose_name='PKCE 方法', help_text='PKCE 方法：plain 或 S256',
    )
    nonce = models.CharField(
        max_length=255, blank=True, default='', verbose_name='OIDC nonce',
        help_text='OIDC 授权请求中的 nonce，原样写入 id_token',
    )
    tenant_id = models.BigIntegerField(
        null=True, blank=True, verbose_name='授权时租户',
        help_text='授权请求发生时用户选择的租户；兑换时沿用，避免租户漂移',
    )
    expires_at = models.DateTimeField(verbose_name='过期时间', help_text='授权码过期时间，默认签发后 10 分钟')
    used_at = models.DateTimeField(
        null=True, blank=True, verbose_name='使用时间', help_text='授权码被消费的时间，非空表示已使用',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')

    class Meta:
        db_table = 'sys_oauth2_code'
        verbose_name = 'OAuth2 授权码'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['client', 'expires_at'], name='idx_oauth_code_client_exp'),
        ]

    def __str__(self):
        return self.code[:12]


class OAuth2SigningKey(models.Model):
    """OIDC 签名密钥：私钥只落盘，数据库仅保存公钥 PEM 与文件路径。"""
    STATUS_ACTIVE = 'active'
    STATUS_RETIRED = 'retired'

    kid = models.CharField(
        max_length=64, unique=True, verbose_name='密钥 ID', help_text='JWKS 与 id_token 头部使用的密钥标识',
    )
    algorithm = models.CharField(
        max_length=16, default='RS256', verbose_name='签名算法', help_text='id_token 签名算法，当前固定 RS256',
    )
    status = models.CharField(
        max_length=16, default=STATUS_ACTIVE, verbose_name='状态', help_text='密钥状态：active 或 retired',
    )
    public_key_pem = models.TextField(
        verbose_name='公钥 PEM', help_text='用于 JWKS 与验签的 RSA 公钥 PEM，绝不包含私钥',
    )
    private_key_path = models.CharField(
        max_length=500, verbose_name='私钥文件路径',
        help_text='私钥 PEM 相对密钥目录的文件名，仅服务端使用，不通过 API 暴露',
    )
    is_current = models.BooleanField(
        default=False, verbose_name='当前密钥', help_text='是否为当前用于签发 id_token 的密钥',
    )
    activated_at = models.DateTimeField(
        null=True, blank=True, verbose_name='启用时间', help_text='密钥被设为当前的时间',
    )
    retired_at = models.DateTimeField(
        null=True, blank=True, verbose_name='停用时间', help_text='密钥被轮换下线的时间',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间', help_text='记录更新时间')

    class Meta:
        db_table = 'sys_oidc_signing_key'
        verbose_name = 'OIDC 签名密钥'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['status', 'is_current'], name='idx_oidc_key_status_current'),
        ]

    def __str__(self):
        return self.kid


class OAuth2Token(models.Model):
    """OAuth2 访问/刷新令牌。"""
    access_jti = models.CharField(
        max_length=64, unique=True, verbose_name='访问令牌 ID', help_text='access token 的 jti，唯一且用于状态校验',
    )
    refresh_jti = models.CharField(
        max_length=64, null=True, blank=True, unique=True, verbose_name='刷新令牌 ID',
        help_text='refresh token 的 jti；隐式授权等不下发刷新令牌时为空',
    )
    client = models.ForeignKey(
        OAuth2Client, on_delete=models.CASCADE,
        related_name='tokens', verbose_name='客户端', help_text='令牌所属客户端',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='oauth2_tokens', verbose_name='用户', help_text='令牌对应的资源所有者；客户端凭证可为空',
    )
    scopes = models.JSONField(
        default=list, blank=True, verbose_name='权限范围', help_text='令牌实际授予的 scope 列表',
    )
    expires_at = models.DateTimeField(verbose_name='访问令牌过期时间', help_text='access token 过期时间')
    refresh_expires_at = models.DateTimeField(
        null=True, blank=True, verbose_name='刷新令牌过期时间', help_text='refresh token 过期时间',
    )
    revoked_at = models.DateTimeField(
        null=True, blank=True, verbose_name='撤销时间', help_text='令牌被撤销的时间，非空即不可用',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')

    class Meta:
        db_table = 'sys_oauth2_token'
        verbose_name = 'OAuth2 令牌'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['client', 'revoked_at'], name='idx_oauth_token_client_revoked'),
        ]

    def __str__(self):
        return self.access_jti[:12]


class OAuth2DeviceCode(models.Model):
    """OAuth2 设备授权码（RFC 8628）。"""
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_DENIED = 'denied'
    STATUS_USED = 'used'
    STATUS_EXPIRED = 'expired'

    device_code = models.CharField(
        max_length=128, unique=True, verbose_name='设备码', help_text='设备端持有的长码，用于 token 端点轮询',
    )
    user_code = models.CharField(
        max_length=32, unique=True, verbose_name='用户码', help_text='用户在验证页面输入并确认的短码',
    )
    client = models.ForeignKey(
        OAuth2Client, on_delete=models.CASCADE,
        related_name='device_codes', verbose_name='客户端', help_text='设备授权请求所属客户端',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='oauth2_device_codes', verbose_name='用户', help_text='确认授权的用户，拒绝或未确认时为空',
    )
    scopes = models.JSONField(
        default=list, blank=True, verbose_name='权限范围', help_text='设备授权请求的 scope 列表',
    )
    tenant_id = models.BigIntegerField(
        null=True, blank=True, verbose_name='授权时租户',
        help_text='用户确认设备授权时选择的租户；轮询时沿用，避免租户漂移',
    )
    status = models.CharField(
        max_length=20, default=STATUS_PENDING, verbose_name='状态',
        help_text='状态：pending/approved/denied/used/expired',
    )
    verification_uri = models.CharField(
        max_length=500, verbose_name='验证地址', help_text='用户完成设备授权确认的页面地址',
    )
    expires_at = models.DateTimeField(verbose_name='过期时间', help_text='设备码过期时间')
    interval = models.PositiveSmallIntegerField(
        default=5, verbose_name='轮询间隔（秒）', help_text='设备端 token 轮询的最小间隔秒数',
    )
    last_polled_at = models.DateTimeField(
        null=True, blank=True, verbose_name='最近轮询时间', help_text='设备端最近一次轮询时间，用于 slow_down 判定',
    )
    used_at = models.DateTimeField(
        null=True, blank=True, verbose_name='使用时间', help_text='设备码被消费或拒绝的时间',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间', help_text='记录创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间', help_text='记录更新时间')

    class Meta:
        db_table = 'sys_oauth2_device_code'
        verbose_name = 'OAuth2 设备码'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return self.user_code


class PluginConfig(models.Model):
    """插件级配置。"""
    plugin_key = models.CharField(max_length=100, unique=True, verbose_name='插件标识')
    config = models.JSONField(default=dict, blank=True, verbose_name='配置')
    enabled = models.BooleanField(default=True, verbose_name='启用')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_plugin_config'
        verbose_name = '插件配置'
        verbose_name_plural = verbose_name
        ordering = ['plugin_key']

    def __str__(self):
        return self.plugin_key


class BatchTask(models.Model):
    """批量任务进度记录。"""
    STATUS_CHOICES = (
        ('pending', '等待中'),
        ('running', '进行中'),
        ('success', '成功'),
        ('failed', '失败'),
    )
    objects = BatchTaskQuerySet.as_manager()
    task_key = models.CharField(max_length=100, verbose_name='任务标识')
    tenant = models.ForeignKey(
        'Tenant', null=True, blank=True, on_delete=models.CASCADE,
        related_name='batch_tasks', verbose_name='租户',
    )
    tenant_key = models.CharField(
        max_length=120, default='', editable=False, verbose_name='租户唯一键',
        help_text='单租户为空串，多租户为 t:<tenant_id>；与 task_key 组成唯一约束',
    )
    name = models.CharField(max_length=200, verbose_name='任务名称')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='状态')
    total = models.PositiveIntegerField(default=0, verbose_name='总数')
    completed = models.PositiveIntegerField(default=0, verbose_name='已完成')
    percent = models.PositiveSmallIntegerField(default=0, verbose_name='进度')
    message = models.CharField(max_length=500, blank=True, default='', verbose_name='说明')
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='batch_tasks', verbose_name='创建人',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_batch_task'
        verbose_name = '批量任务'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['status', 'create_time'], name='idx_batch_task_status_time'),
            models.Index(fields=['tenant', 'status', 'create_time'], name='idx_batch_task_tenant_status'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['tenant_key', 'task_key'], name='uniq_batch_task_scope_key'
            ),
        ]

    def save(self, *args, **kwargs):
        self.tenant_key = derive_batch_task_tenant_key(self.tenant_id)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            fields = set(update_fields)
            if fields:
                fields.add('tenant_key')
            kwargs['update_fields'] = fields
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class SystemConfig(models.Model):
    """系统配置模型"""
    CONFIG_TYPE_CHOICES = [
        ('string', '字符串'),
        ('integer', '整数'),
        ('boolean', '布尔值'),
        ('json', 'JSON'),
        ('image', '图片'),
        ('color', '颜色'),
        ('text', '文本'),
        ('url', 'URL'),
    ]
    
    key = models.CharField(max_length=100, unique=True, verbose_name='配置键')
    value = models.TextField(blank=True, default='', verbose_name='配置值')
    description = models.CharField(max_length=200, blank=True, default='', verbose_name='描述')
    config_type = models.CharField(
        max_length=20, 
        default='string', 
        choices=CONFIG_TYPE_CHOICES,
        verbose_name='配置类型'
    )
    sort = models.IntegerField(default=0, verbose_name='排序')
    # True=init_menu 写入的库默认值；False=后台显式修改过。
    # 用于配置优先级判定：库默认值不覆盖 settings 显式配置，后台改过的值优先。
    is_default = models.BooleanField(default=True, verbose_name='是否为库默认值')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_config'
        verbose_name = '系统配置'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return self.key


class Dictionary(models.Model):
    """数据字典：一组命名的可复用选项值。"""
    code = models.CharField(max_length=64, unique=True, verbose_name='字典编码')
    name = models.CharField(max_length=100, verbose_name='字典名称')
    description = models.CharField(max_length=200, blank=True, default='', verbose_name='描述')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    is_system = models.BooleanField(default=False, verbose_name='系统内置')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_dictionary'
        verbose_name = '数据字典'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class DictionaryItem(models.Model):
    """数据字典中的单个可选项。"""
    dictionary = models.ForeignKey(
        Dictionary, related_name='items', on_delete=models.CASCADE,
        verbose_name='所属字典',
    )
    label = models.CharField(max_length=100, verbose_name='显示名称')
    value = models.CharField(max_length=100, verbose_name='数据值')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    is_default = models.BooleanField(default=False, verbose_name='默认项')
    css_class = models.CharField(max_length=50, blank=True, default='', verbose_name='样式类')
    remark = models.CharField(max_length=200, blank=True, default='', verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_dictionary_item'
        verbose_name = '字典项'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']
        unique_together = [('dictionary', 'value')]

    def __str__(self):
        return '%s = %s' % (self.label, self.value)


class Department(models.Model):
    """树形部门或组织单元。"""
    TYPE_CHOICES = [
        (1, '公司'),
        (2, '子公司'),
        (3, '部门'),
        (4, '小组'),
    ]
    name = models.CharField(max_length=150, verbose_name='部门名称')
    code = models.CharField(max_length=64, unique=True, verbose_name='部门编码')
    type = models.IntegerField(choices=TYPE_CHOICES, default=3, verbose_name='部门类型')
    parent = models.ForeignKey(
        'self', null=True, blank=True, related_name='children',
        on_delete=models.SET_NULL, verbose_name='上级部门',
    )
    leader = models.CharField(max_length=50, blank=True, default='', verbose_name='负责人')
    phone = models.CharField(max_length=30, blank=True, default='', verbose_name='联系电话')
    email = models.EmailField(blank=True, default='', verbose_name='邮箱')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    note = models.CharField(max_length=255, blank=True, default='', verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_department'
        verbose_name = '部门'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class Position(models.Model):
    """岗位。"""
    name = models.CharField(max_length=150, verbose_name='岗位名称')
    code = models.CharField(max_length=64, unique=True, verbose_name='岗位编码')
    job_level = models.ForeignKey(
        'JobLevel', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='positions', verbose_name='职级',
    )
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    note = models.CharField(max_length=255, blank=True, default='', verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_position'
        verbose_name = '岗位'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class PositionAssignment(models.Model):
    """岗位任职历史，包括主岗变更。"""

    user = models.ForeignKey(
        'UserProfile', on_delete=models.CASCADE,
        related_name='position_assignments', verbose_name='用户',
    )
    position = models.ForeignKey(
        Position, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='assignments', verbose_name='岗位',
    )
    position_name = models.CharField(max_length=150, blank=True, default='', verbose_name='岗位快照')
    is_primary = models.BooleanField(default=False, verbose_name='是否主岗')
    start_date = models.DateField(default=timezone.localdate, verbose_name='生效日期')
    end_date = models.DateField(null=True, blank=True, verbose_name='结束日期')
    change_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='变更原因')
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+', verbose_name='操作人',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_position_assignment'
        verbose_name = '岗位任职记录'
        verbose_name_plural = verbose_name
        ordering = ['-start_date', '-id']
        indexes = [
            models.Index(fields=['user', 'end_date'], name='idx_pos_assign_user_end'),
            models.Index(fields=['position', 'end_date'], name='idx_pos_assign_pos_end'),
        ]

    def __str__(self):
        return '%s - %s' % (self.user_id, self.position_name or self.position_id)


class PositionChangeRequest(models.Model):
    """调岗申请。审批通过后写入 PositionAssignment。"""

    STATUS_PENDING = 0
    STATUS_APPROVED = 1
    STATUS_REJECTED = 2
    STATUS_CHOICES = (
        (STATUS_PENDING, '待审批'),
        (STATUS_APPROVED, '已通过'),
        (STATUS_REJECTED, '已拒绝'),
    )

    user = models.ForeignKey(
        'UserProfile', on_delete=models.CASCADE,
        related_name='position_change_requests', verbose_name='用户',
    )
    target_position = models.ForeignKey(
        Position, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='change_requests', verbose_name='目标岗位',
    )
    target_position_name = models.CharField(max_length=150, verbose_name='目标岗位名称')
    effective_date = models.DateField(default=timezone.localdate, verbose_name='生效日期')
    reason = models.CharField(max_length=500, blank=True, default='', verbose_name='调岗原因')
    status = models.PositiveSmallIntegerField(
        default=STATUS_PENDING, choices=STATUS_CHOICES, verbose_name='审批状态',
    )
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+', verbose_name='申请人',
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+', verbose_name='审批人',
    )
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name='审批时间')
    reject_reason = models.CharField(max_length=255, blank=True, default='', verbose_name='拒绝原因')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_position_change_request'
        verbose_name = '调岗申请'
        verbose_name_plural = verbose_name
        ordering = ['-create_time', '-id']
        indexes = [
            models.Index(fields=['user', 'status'], name='idx_pos_change_user_status'),
            models.Index(fields=['status', 'create_time'], name='idx_pos_change_status_time'),
        ]

    def __str__(self):
        return '%s -> %s' % (self.user_id, self.target_position_name)


class PositionChangeAttachment(models.Model):
    """调岗申请附件。"""

    request = models.ForeignKey(
        PositionChangeRequest, on_delete=models.CASCADE,
        related_name='attachments', verbose_name='调岗申请',
    )
    file = models.FileField(upload_to='position_changes/%Y/%m/', verbose_name='附件')
    original_name = models.CharField(max_length=255, verbose_name='原始文件名')
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+', verbose_name='上传人',
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')

    class Meta:
        db_table = 'sys_position_change_attachment'
        verbose_name = '调岗申请附件'
        verbose_name_plural = verbose_name
        ordering = ['-create_time', '-id']
        indexes = [
            models.Index(fields=['request', 'create_time'], name='idx_pos_attach_request_time'),
        ]

    def __str__(self):
        return self.original_name


class Region(models.Model):
    """行政区划树。"""
    LEVEL_CHOICES = [
        (1, '省份'),
        (2, '城市'),
        (3, '县区'),
        (4, '街道'),
        (5, '村/社区'),
    ]
    name = models.CharField(max_length=150, verbose_name='地区名称')
    code = models.CharField(max_length=20, unique=True, verbose_name='行政编码')
    level = models.IntegerField(choices=LEVEL_CHOICES, default=1, verbose_name='层级')
    parent = models.ForeignKey(
        'self', null=True, blank=True, related_name='children',
        on_delete=models.SET_NULL, verbose_name='上级地区',
    )
    sort = models.BigIntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    note = models.CharField(max_length=255, blank=True, default='', verbose_name='备注')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_region'
        verbose_name = '地区'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['level', 'sort'], name='idx_region_level_sort'),
            models.Index(fields=['level', 'code'], name='idx_region_level_code'),
        ]

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class JobLevel(models.Model):
    """组织职级，与会员等级分开维护。"""

    name = models.CharField(max_length=150, verbose_name='职级名称')
    code = models.CharField(max_length=64, unique=True, verbose_name='职级编码')
    level_order = models.IntegerField(default=0, verbose_name='职级序号')
    description = models.CharField(max_length=255, blank=True, default='', verbose_name='说明')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_job_level'
        verbose_name = '职级'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['status', 'sort'], name='idx_job_level_status_sort'),
        ]

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


class MemberLevel(models.Model):
    """会员等级或客户层级。"""
    name = models.CharField(max_length=150, verbose_name='等级名称')
    code = models.CharField(max_length=64, unique=True, verbose_name='等级编码')
    min_points = models.IntegerField(default=0, verbose_name='最低积分')
    discount = models.DecimalField(
        max_digits=5, decimal_places=2, default=100, verbose_name='折扣比例',
    )
    icon = models.CharField(max_length=50, blank=True, default='', verbose_name='图标')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.BooleanField(default=True, verbose_name='状态')
    description = models.CharField(max_length=255, blank=True, default='', verbose_name='说明')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'sys_member_level'
        verbose_name = '会员等级'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return '%s (%s)' % (self.name, self.code)


def _invalidate_permission_registry_cache(**kwargs):
    from .permission_registry import clear_permission_registry_cache
    clear_permission_registry_cache()


from django.db.models.signals import post_delete, post_save
post_save.connect(_invalidate_permission_registry_cache, sender=Menu, dispatch_uid='layuix_menu_save_permission_cache')
post_delete.connect(_invalidate_permission_registry_cache, sender=Menu, dispatch_uid='layuix_menu_delete_permission_cache')
