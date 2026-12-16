# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : models.py
# -----------------------------
"""django-layuix 运维模型，包含 SSH 服务器管理和用于智能日志分析的 AI 模型配置。"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class Credential(models.Model):
    """SSH 凭据：集中存放密码/私钥，供多台服务器复用。

    敏感字段使用与 Server 相同的 Fernet 字段级加密；密钥来自
    LAYUIX_OPS_FERNET_KEY 环境变量。
    """
    # 可选数据范围层：受限角色只能查看/使用自身范围内的凭据。
    SCOPE_FIELD = 'scope_node'
    TYPE_CHOICES = (('password', '密码'), ('key', '私钥'))
    name = models.CharField('凭据名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    cred_type = models.CharField('凭据类型', max_length=20, choices=TYPE_CHOICES, default='password')
    password = models.CharField('密码', max_length=500, blank=True, default='')
    private_key = models.TextField('私钥', blank=True, default='')
    description = models.TextField('描述', blank=True, default='')
    scope_node = models.CharField(max_length=100, blank=True, default='', verbose_name='数据范围节点')
    is_active = models.BooleanField('启用', default=True)
    version = models.PositiveIntegerField('乐观锁版本', default=0)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ops_credential'
        verbose_name = 'SSH凭据'
        verbose_name_plural = verbose_name
        ordering = ['code']
        indexes = [
            models.Index(fields=['is_active', 'cred_type'], name='idx_ops_cred_active_type'),
            models.Index(fields=['is_active', 'scope_node'], name='idx_ops_cred_active_scope'),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        from .crypto import encrypt, is_encrypted
        encrypted_fields = set()
        if self.password and not is_encrypted(self.password):
            self.password = encrypt(self.password)
            encrypted_fields.add('password')
        if self.private_key and not is_encrypted(self.private_key):
            self.private_key = encrypt(self.private_key)
            encrypted_fields.add('private_key')
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and encrypted_fields:
            kwargs['update_fields'] = set(update_fields) | encrypted_fields
        super().save(*args, **kwargs)

    def get_password(self):
        from .crypto import decrypt
        return decrypt(self.password)

    def get_private_key(self):
        from .crypto import decrypt
        return decrypt(self.private_key)


class Server(models.Model):
    """服务器模型"""
    # 可选数据范围层通过该字段做服务器级行过滤；未配置范围时不影响任何查询。
    SCOPE_FIELD = 'scope_node'

    name = models.CharField(max_length=100, verbose_name='服务器名称')
    host = models.CharField(max_length=200, verbose_name='主机地址')
    port = models.IntegerField(default=22, verbose_name='SSH端口')
    username = models.CharField(max_length=100, verbose_name='SSH用户名')
    credential = models.ForeignKey(
        'Credential', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='servers', verbose_name='复用凭据',
    )
    auth_type = models.CharField(max_length=20, choices=(
        ('password', '密码认证'),
        ('key', '密钥认证')
    ), default='password', verbose_name='认证方式')
    password = models.CharField(max_length=500, blank=True, default='', verbose_name='密码')
    private_key = models.TextField(blank=True, default='', verbose_name='私钥')
    description = models.TextField(blank=True, default='', verbose_name='描述')
    scope_node = models.CharField(max_length=100, blank=True, default='', verbose_name='数据范围节点')
    is_active = models.BooleanField(default=True, verbose_name='状态')
    version = models.PositiveIntegerField(default=0, verbose_name='乐观锁版本')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'ops_server'
        verbose_name = '服务器管理'
        verbose_name_plural = verbose_name
        ordering = ['id']
        indexes = [
            models.Index(fields=['scope_node', 'is_active'], name='idx_ops_server_scope_active'),
            models.Index(fields=['is_active', 'auth_type'], name='idx_ops_server_active_auth'),
        ]

    def __str__(self):
        return f'{self.name} ({self.host})'

    # ---- 凭据加解密（兼容存量明文） ----
    def set_password(self, value):
        from .crypto import encrypt
        self.password = encrypt(value)

    def get_password(self):
        from .crypto import decrypt
        return decrypt(self.password)

    def set_private_key(self, value):
        from .crypto import encrypt
        self.private_key = encrypt(value)

    def get_private_key(self):
        from .crypto import decrypt
        return decrypt(self.private_key)

    def save(self, *args, **kwargs):
        """保存时把明文凭据自动加密；已加密值不重复加密。"""
        from .crypto import encrypt, is_encrypted
        encrypted_fields = set()
        if self.password and not is_encrypted(self.password):
            self.password = encrypt(self.password)
            encrypted_fields.add('password')
        if self.private_key and not is_encrypted(self.private_key):
            self.private_key = encrypt(self.private_key)
            encrypted_fields.add('private_key')
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and encrypted_fields:
            # 只在实际发生加密时补字段，避免局部更新把空值写进凭据列
            kwargs['update_fields'] = set(update_fields) | encrypted_fields
        super().save(*args, **kwargs)

    def resolve_credentials(self):
        """优先使用类型与范围均匹配的复用凭据，否则回退 Server 内嵌凭据。"""
        if self.credential_id and self.credential.is_active:
            credential = self.credential
            type_matches = not self.auth_type or credential.cred_type == self.auth_type
            scope_matches = (credential.scope_node or '') == (self.scope_node or '')
            if type_matches and scope_matches:
                return credential.get_password(), credential.get_private_key()
        return self.get_password(), self.get_private_key()

    def get_ssh_client(self):
        """获取 SSH 连接客户端"""
        import paramiko
        client = paramiko.SSHClient()
        # 默认严格校验主机密钥，避免首次连接被中间人替换；历史环境可显式降级。
        strict = getattr(settings, 'LAYUIX_OPS_STRICT_HOST_KEY_CHECKING', True)
        client.load_system_host_keys()
        known_hosts = getattr(settings, 'LAYUIX_OPS_KNOWN_HOSTS_FILE', '')
        if known_hosts:
            try:
                client.load_host_keys(known_hosts)
            except OSError:
                pass
        if strict:
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
        else:
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            connect_timeout = int(getattr(
                settings, 'LAYUIX_OPS_SSH_CONNECT_TIMEOUT_SECONDS', 10
            ))
            connect_timeout = max(1, connect_timeout)
        except (TypeError, ValueError):
            connect_timeout = 10
        try:
            password, private_key = self.resolve_credentials()
            if self.auth_type == 'key':
                if not private_key:
                    raise ValueError('密钥认证缺少有效的私钥，请检查凭据配置')
                import io
                key_file = io.StringIO(private_key)
                # 尝试不同的键类型
                pkey = None
                for key_cls in [paramiko.RSAKey, paramiko.ECDSAKey, paramiko.Ed25519Key]:
                    try:
                        pkey = key_cls.from_private_key(key_file)
                        break
                    except (paramiko.SSHException, ValueError):
                        key_file.seek(0)
                        continue
                if pkey is None:
                    raise ValueError('无法解析私钥，请检查格式（支持 RSA/ECDSA/Ed25519）')
                client.connect(
                    hostname=self.host,
                    port=self.port,
                    username=self.username,
                    pkey=pkey,
                    timeout=connect_timeout,
                    allow_agent=False,
                    look_for_keys=False
                )
            else:
                client.connect(
                    hostname=self.host,
                    port=self.port,
                    username=self.username,
                    password=password,
                    timeout=connect_timeout,
                    allow_agent=False,
                    look_for_keys=False
                )
        except Exception as e:
            client.close()
            raise
        return client



# ---- AIModelConfig 已迁移到 django_layuix.ai.models，此处 re-export 保持向后兼容 ----
from django_layuix.ai.models import AIModelConfig  # noqa: E402,F401


class MonitorPlatform(models.Model):
    """第三方监控/运维平台集成配置。

    预置常见平台类型，用户只需填写 URL 与可选凭据即可一键跳转；
    health_path 用于连通性探测（GET 请求，2xx 视为健康）。
    """
    TYPE_CHOICES = (
        ('prometheus', 'Prometheus'),
        ('grafana', 'Grafana'),
        ('zabbix', 'Zabbix'),
        ('netdata', 'Netdata'),
        ('nightingale', '夜莺 Nightingale'),
        ('skywalking', 'SkyWalking'),
        ('opentelemetry', 'OpenTelemetry Collector'),
        ('zipkin', 'Zipkin'),
        ('jenkins', 'Jenkins'),
        ('nginx', 'NGINX Status'),
        ('kibana', 'Kibana'),
        ('custom', '自定义'),
    )
    CATEGORY_CHOICES = (
        ('metrics', '指标监控'),
        ('tracing', '链路追踪'),
        ('logging', '日志'),
        ('ci', '持续集成'),
        ('infra', '基础设施'),
        ('custom', '自定义'),
    )

    name = models.CharField('平台名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    platform_type = models.CharField('平台类型', max_length=30, choices=TYPE_CHOICES, default='custom')
    category = models.CharField('分类', max_length=20, choices=CATEGORY_CHOICES, default='metrics')
    url = models.CharField('访问地址', max_length=500, help_text='平台首页 URL，用于一键跳转')
    health_path = models.CharField('健康检查路径', max_length=200, blank=True, default='',
                                   help_text='留空则不检查；如 /api/v1/query 或 /-/healthy')
    auth_token = models.CharField('访问令牌', max_length=500, blank=True, default='',
                                  help_text='可选，仅用于健康检查请求头 Bearer Token')
    icon = models.CharField('图标类名', max_length=100, blank=True, default='layui-icon-website')
    description = models.TextField('描述', blank=True, default='')
    is_active = models.BooleanField('启用', default=True)
    sort = models.IntegerField('排序', default=0)
    last_check_at = models.DateTimeField('最后检查时间', null=True, blank=True)
    last_check_ok = models.BooleanField('最后检查状态', default=False)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ops_monitor_platform'
        verbose_name = '监控平台集成'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['is_active', 'category'], name='idx_ops_monitor_active_cat'),
        ]

    def __str__(self):
        return self.name
    def save(self, *args, **kwargs):
        """auth_token 字段级加密；掩码值不覆盖已存令牌。"""
        from .crypto import encrypt, is_encrypted
        if self.auth_token == '******':
            # 前端回显掩码，保留原值需要重新读取
            if self.pk:
                self.auth_token = MonitorPlatform.objects.filter(pk=self.pk).values_list(
                    'auth_token', flat=True
                ).first() or ''
            else:
                self.auth_token = ''
        if self.auth_token and not is_encrypted(self.auth_token):
            self.auth_token = encrypt(self.auth_token)
        super().save(*args, **kwargs)

    def get_auth_token(self):
        from .crypto import decrypt
        return decrypt(self.auth_token)



class SshOperationLog(models.Model):
    """SSH 命令操作审计日志。"""
    SOURCE_CHOICES = (
        ('single', '单机执行'),
        ('batch', '批量执行'),
        ('scheduled', '定时任务'),
        ('terminal', '终端'),
    )
    source = models.CharField('数据来源', max_length=20, choices=SOURCE_CHOICES, default='single')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                             null=True, blank=True, related_name='ssh_operations', verbose_name='操作人')
    server = models.ForeignKey(Server, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='ssh_logs', verbose_name='目标服务器')
    server_snapshot = models.CharField('服务器快照', max_length=300, blank=True, default='',
                                       help_text='服务器删除后仍保留主机信息')
    scope_node = models.CharField('数据范围节点快照', max_length=100, blank=True, default='',
                                  help_text='服务器删除后仍按原范围过滤审计记录')
    command = models.TextField('执行命令')
    exit_code = models.IntegerField('退出码', default=0)
    output_excerpt = models.TextField('输出摘要', blank=True, default='',
                                      help_text='截断保存，避免日志表膨胀')
    duration_ms = models.IntegerField('耗时(毫秒)', default=0)
    success = models.BooleanField('成功', default=True)
    batch_id = models.CharField('批次ID', max_length=64, blank=True, default='',
                                help_text='批量执行时用于聚合同一批次的记录')
    create_time = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'ops_ssh_operation_log'
        verbose_name = 'SSH操作审计'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['scope_node', 'create_time'], name='idx_ops_ssh_scope_time'),
            models.Index(fields=['source', 'create_time'], name='idx_ops_ssh_source_time'),
            models.Index(fields=['user', 'create_time'], name='idx_ops_sshlog_user_time'),
            models.Index(fields=['batch_id'], name='idx_ops_sshlog_batch'),
        ]

    def __str__(self):
        return '%s @ %s' % (self.command[:40], self.server_snapshot)


class ScheduledCommand(models.Model):
    """ARQ 定时命令任务：按 cron 表达式在多台服务器执行命令。"""
    name = models.CharField('任务名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    cron_expression = models.CharField('Cron 表达式', max_length=100,
                                       help_text='5 段：分 时 日 月 周，如 "*/5 * * * *"')
    command = models.TextField('执行命令')
    servers = models.ManyToManyField(Server, blank=True, related_name='scheduled_commands',
                                     verbose_name='目标服务器')
    timeout = models.IntegerField('超时(秒)', default=30)
    is_active = models.BooleanField('启用', default=True)
    last_run_at = models.DateTimeField('最后执行', null=True, blank=True)
    description = models.TextField('描述', blank=True, default='')
    version = models.PositiveIntegerField('乐观锁版本', default=0)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ops_scheduled_command'
        verbose_name = '定时任务'
        verbose_name_plural = verbose_name
        ordering = ['code']
        indexes = [
            models.Index(fields=['is_active'], name='idx_ops_sched_active'),
        ]

    def __str__(self):
        return self.name


class BatchExecutionResult(models.Model):
    """批量执行结果：缓存只用于幂等，真实结果落库以便重启后追溯。"""
    batch_id = models.CharField('批次ID', max_length=64, db_index=True)
    server = models.ForeignKey(Server, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='batch_results', verbose_name='目标服务器')
    server_snapshot = models.CharField('服务器快照', max_length=300, blank=True, default='')
    scope_node = models.CharField('数据范围节点', max_length=100, blank=True, default='')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                             null=True, blank=True, verbose_name='执行人')
    command = models.TextField('执行命令')
    success = models.BooleanField('成功', default=False)
    exit_code = models.IntegerField('退出码', default=-1)
    output = models.TextField('标准输出', blank=True, default='')
    error = models.TextField('错误输出', blank=True, default='')
    duration_ms = models.IntegerField('耗时(毫秒)', default=0)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    execute_time = models.DateTimeField('执行时间', default=timezone.now)

    class Meta:
        db_table = 'ops_batch_execution_result'
        verbose_name = '批量执行结果'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['batch_id', 'create_time'], name='idx_ops_batch_result_batch'),
            models.Index(fields=['scope_node', 'create_time'], name='idx_ops_batch_result_scope'),
        ]

    def __str__(self):
        return '%s @ %s' % (self.batch_id, self.server_snapshot)


class CommandBlacklist(models.Model):
    """全局命令黑名单：除命中的命令外，其他命令均允许执行。"""
    MATCH_TYPE_CHOICES = (
        ('regex', '正则表达式'),
        ('contains', '字符串包含'),
    )
    name = models.CharField('名称', max_length=100, unique=True)
    match_type = models.CharField('匹配类型', max_length=20, choices=MATCH_TYPE_CHOICES, default='regex')
    pattern = models.TextField('匹配规则', help_text='按匹配类型解析；命中命令原文时拦截')
    description = models.TextField('说明', blank=True, default='')
    is_active = models.BooleanField('启用', default=True)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ops_command_blacklist'
        verbose_name = '命令黑名单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        indexes = [
            models.Index(fields=['is_active'], name='idx_ops_blacklist_active'),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from .command_policy import clear_blacklist_cache
        clear_blacklist_cache()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        from .command_policy import clear_blacklist_cache
        clear_blacklist_cache()
        return result
