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


class PromptTemplate(models.Model):
    """AI 提示词模板，支持 {{变量}} 占位符。"""
    name = models.CharField('提示词名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    category = models.CharField('分类', max_length=50, default='general')
    content = models.TextField('提示词内容', help_text='支持 {{变量名}} 占位符')
    variables = models.JSONField('变量列表', default=list, blank=True)
    is_active = models.BooleanField('启用', default=True)
    description = models.TextField('描述', blank=True, default='')
    create_time = models.DateTimeField('创建时间', auto_now_add=True)
    update_time = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'ai_prompt_template'
        verbose_name = 'AI提示词'
        verbose_name_plural = verbose_name
        ordering = ['category', 'code']
        indexes = [
            models.Index(fields=['is_active', 'category'], name='idx_ai_prompt_active_cat'),
        ]

    def __str__(self):
        return self.name

    def render(self, context=None):
        """用 context 渲染 {{变量}} 占位符，未提供的变量保留原样。"""
        import re
        result = self.content
        for key in re.findall(r'\{\{\s*(\w+)\s*\}\}', result):
            if context and key in context:
                result = re.sub(
                    r'\{\{\s*%s\s*\}\}' % re.escape(key),
                    lambda _m, v=str(context[key]): v,
                    result,
                )
        return result


class SkillDefinition(models.Model):
    """AI Skill 定义：可复用的工具能力描述与配置。"""
    name = models.CharField('技能名称', max_length=100)
    code = models.CharField('标识', max_length=100, unique=True)
    description = models.TextField('技能描述', blank=True, default='')
    prompt = models.TextField('技能提示词', blank=True, default='',
                              help_text='注入到 AI 会话中的能力说明')
    config = models.JSONField('配置', default=dict, blank=True,
                              help_text='技能参数，如超时、输出格式等')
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
        ]

    def __str__(self):
        return self.name
