# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @Date      : 2026-12-08
# @FileName  : models.py
# -----------------------------
"""django-layuix AI 能力配置模型。

从 django_layuix.ops 拆出为独立 App；db_table 保持 ops_ai_model_config，
已有数据库无需数据迁移即可继续使用。
"""
from django.db import models


class AIModelConfig(models.Model):
    """AI 模型配置 - 用于智能日志分析等 AI 能力"""
    PROVIDER_CHOICES = [
        ('openai', 'OpenAI'),
        ('zhipu', '智谱清言'),
        ('qwen', '通义千问'),
        ('deepseek', 'DeepSeek'),
        ('moonshot', '月之暗面 (Kimi)'),
        ('custom', '自定义'),
    ]

    name = models.CharField('配置名称', max_length=100)
    provider = models.CharField('服务商', max_length=50, choices=PROVIDER_CHOICES, default='custom')
    api_key = models.CharField('API Key', max_length=500, blank=True, default='', help_text='服务商提供的 API 密钥')
    base_url = models.CharField('Base URL', max_length=500, blank=True, default='', help_text='API 基础地址，留空则使用默认地址')
    model = models.CharField('模型名称', max_length=100, help_text='例如：gpt-4o-mini, qwen-turbo, glm-4')
    max_tokens = models.PositiveIntegerField(
        '最大输出Token', default=8000,
        help_text='AI 单次回复的最大 token 数；需低于模型上下文窗口',
    )
    is_default = models.BooleanField('默认配置', default=False, help_text='标记为默认使用的配置')
    is_active = models.BooleanField('启用状态', default=True)
    description = models.TextField('描述', blank=True, default='')
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        # 保持原表名：拆 App 不需要数据迁移
        db_table = 'ops_ai_model_config'
        verbose_name = 'AI模型配置'
        verbose_name_plural = verbose_name
        ordering = ['-is_default', '-create_time']

    def __str__(self):
        default_mark = ' [默认]' if self.is_default else ''
        return f'{self.name}{default_mark}'

    def save(self, *args, **kwargs):
        """确保只有一个默认配置"""
        if self.is_default:
            AIModelConfig.objects.filter(is_default=True).exclude(id=self.id).update(is_default=False)
        super().save(*args, **kwargs)

    @classmethod
    def get_default_config(cls):
        """获取默认配置"""
        config = cls.objects.filter(is_default=True, is_active=True).first()
        if not config:
            config = cls.objects.filter(is_active=True).first()
        return config


class SkillDefinition(models.Model):
    """AI Skill 定义：可复用的工具能力描述与配置。"""
    name = models.CharField('技能名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    description = models.TextField('技能描述', blank=True, default='')
    prompt = models.TextField('技能提示词', blank=True, default='',
                              help_text='注入到 AI 会话中的能力说明')
    config = models.JSONField('配置', default=dict, blank=True,
                              help_text='技能参数，如超时、输出格式等')
    category = models.CharField('分类', max_length=100, blank=True, default='',
                                help_text='平台展示分类，优先于 config/metadata 推断')
    version = models.CharField('版本', max_length=100, blank=True, default='',
                               help_text='技能版本，优先于 config/metadata 推断')
    tags = models.JSONField('标签', default=list, blank=True,
                            help_text='字符串数组，优先于 config/metadata 推断')
    creator = models.CharField('创建人', max_length=100, blank=True, default='',
                               help_text='创建或导入时记录的操作人')
    license = models.CharField('许可证', max_length=200, blank=True,
                               help_text='SKILL.md frontmatter.license')
    compatibility = models.TextField('兼容性', blank=True,
                                     help_text='SKILL.md frontmatter.compatibility')
    metadata_json = models.JSONField('元数据', default=dict, blank=True,
                                     help_text='SKILL.md frontmatter.metadata')
    allowed_tools = models.CharField('允许的工具', max_length=500, blank=True,
                                     help_text='SKILL.md frontmatter.allowed-tools')
    package_files = models.JSONField('技能包文件', default=dict, blank=True,
                                     help_text='相对路径到文件内容的映射（文本或 base64）')
    source = models.CharField('来源', max_length=20, default='manual',
                              help_text='manual 或 zip')
    is_active = models.BooleanField('启用', default=True)
    sort = models.IntegerField('排序', default=0)
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ai_skill_definition'
        verbose_name = 'AI技能'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']
        indexes = [
            models.Index(fields=['is_active', 'sort'], name='idx_ai_skill_active_sort'),
            models.Index(fields=['category'], name='idx_ai_skill_category'),
        ]

    def __str__(self):
        return self.name


class MCPServer(models.Model):
    """MCP 客户端配置：连接外部 Model Context Protocol 服务。"""
    TRANSPORT_CHOICES = (
        ('stdio', 'STDIO'),
        ('http', 'HTTP/SSE'),
    )
    name = models.CharField('服务名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    transport = models.CharField('传输方式', max_length=20, choices=TRANSPORT_CHOICES, default='stdio')
    category = models.CharField('分类', max_length=100, blank=True, default='',
                                help_text='服务市场分类，独立于 transport')
    type = models.CharField('类型', max_length=50, blank=True, default='',
                            help_text='服务类型，如官方、社区、自定义')
    cover = models.CharField('封面图标', max_length=200, blank=True, default='',
                             help_text='图标类名或 emoji')
    tools = models.JSONField('工具列表', default=list, blank=True,
                             help_text='工具名称或工具描述列表')
    command = models.CharField('启动命令', max_length=500, blank=True, default='',
                               help_text='STDIO 方式：如 npx -y @modelcontextprotocol/server-filesystem /data')
    url = models.CharField('服务地址', max_length=500, blank=True, default='',
                           help_text='HTTP 方式：MCP 服务 URL')
    headers = models.JSONField('请求头', default=dict, blank=True)
    env = models.JSONField('环境变量', default=dict, blank=True)
    timeout = models.IntegerField('超时(秒)', default=30)
    is_active = models.BooleanField('启用', default=True)
    description = models.TextField('描述', blank=True, default='')
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ai_mcp_server'
        verbose_name = 'MCP客户端'
        verbose_name_plural = verbose_name
        ordering = ['code']
        indexes = [
            models.Index(fields=['is_active', 'transport'], name='idx_ai_mcp_active_transport'),
            models.Index(fields=['category', 'type'], name='idx_ai_mcp_category_type'),
        ]

    def __str__(self):
        return self.name
