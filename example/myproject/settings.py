# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子
# @Date      : 2026-11-26 22:19
# @FileName  : settings.py
# -----------------------------
"""
Django settings for example project using django-layuix
展示 django-layuix 完整功能的示例配置
"""
import os
import secrets
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_local_dotenv(path):
    """轻量加载 example/.env；不引入新依赖，也不覆盖已存在的进程环境变量。"""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_local_dotenv(BASE_DIR / '.env')

# 开发模式：将 django-layuix 源码目录添加到 Python 路径
# 这样 example 项目会优先使用本地的 django-layuix 源码，而不是 pip 安装的包
django_layuix_src = str(BASE_DIR.parent)  # 指向 django_layuix 项目根目录
if django_layuix_src not in sys.path:
    sys.path.insert(0, django_layuix_src)

import django_layuix

def _example_secret_key():
    """示例工程使用持久密钥，避免重启后 JWT/Django session 全部失效。"""
    configured = os.environ.get('DJANGO_SECRET_KEY', '').strip()
    if configured:
        return configured
    key_file = BASE_DIR / '.django_secret_key'
    try:
        if key_file.is_file():
            saved = key_file.read_text(encoding='utf-8').strip()
            if saved:
                return saved
        key = secrets.token_urlsafe(48)
        key_file.write_text(key, encoding='utf-8')
        try:
            key_file.chmod(0o600)
        except OSError:
            pass
        return key
    except OSError:
        # 只读环境下退化为进程内密钥；重启仍需重新登录。
        return secrets.token_urlsafe(48)


SECRET_KEY = _example_secret_key()

DEBUG = os.environ.get('DJANGO_DEBUG', '0') == '1'

ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get(
        'DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver'
    ).split(',') if host.strip()
]

# ============================================================
# ① INSTALLED_APPS：django_layuix 必须在 django.contrib.admin 之前
#    django_layuix.rbac：开启 RBAC 用户/角色/菜单/权限管理
#    django_layuix.ops：开启运维管理（服务器/AI日志分析），可选
# ============================================================
INSTALLED_APPS = [
    'django_layuix',           # 必须放在 django.contrib.admin 之前！
    'django_layuix.rbac',      # RBAC 扩展（用户/角色/菜单/操作日志/系统配置）
    'django_layuix.ops',       # 运维管理扩展（服务器管理），可选
    'django_layuix.ai',        # AI 能力扩展（模型配置/日志分析/Skill/MCP），可选
    'store.apps.StoreConfig',  # 演示应用：商品管理（必须在 admin 之前，确保在 django_layuix ready() 前导入 admin.py）
    'permission_demo.apps.PermissionDemoConfig',  # 可复制的权限示例应用
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

# ============================================================
# ② 中间件：SAMEORIGIN 只阻止跨站嵌套，同源 iframe 子页面仍可加载
# ============================================================
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django_layuix.rbac.middleware.ForceUtf8Middleware',  # 强制 UTF-8 编码，解决中文乱码
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',     # 国际化（rbac apps.py 会自动注入，手动加也没问题）
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
X_FRAME_OPTIONS = 'SAMEORIGIN'

ROOT_URLCONF = 'myproject.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# 默认使用 SQLite；需要 MySQL 等数据库时通过环境变量提供连接信息，不把口令写入仓库。
DB_ENGINE = os.environ.get('LAYUIX_DB_ENGINE', 'django.db.backends.sqlite3')
DATABASES = {
    'default': {
        'ENGINE': DB_ENGINE,
    }
}
if 'sqlite3' in DB_ENGINE:
    DATABASES['default']['NAME'] = BASE_DIR / 'db.sqlite3'
else:
    db_name = os.environ.get('LAYUIX_DB_NAME', '').strip()
    if not db_name:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(
            'LAYUIX_DB_NAME is required when LAYUIX_DB_ENGINE is not SQLite'
        )
    DATABASES['default'].update({
        'NAME': db_name,
        'USER': os.environ.get('LAYUIX_DB_USER', ''),
        'PASSWORD': os.environ.get('LAYUIX_DB_PASSWORD', ''),
        'HOST': os.environ.get('LAYUIX_DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('LAYUIX_DB_PORT', ''),
        **({'OPTIONS': {'charset': 'utf8mb4'}} if 'mysql' in DB_ENGINE else {}),
    })


LANGUAGE_CODE = 'zh-hans'
LAYUIX_RESPECT_EXPLICIT_LANGUAGE = True
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# 开发环境：让 example 使用主项目的静态文件（指向 django_layuix/static）
STATICFILES_DIRS = [
    BASE_DIR.parent / 'django_layuix' / 'static',
    BASE_DIR / 'store' / 'static',
    BASE_DIR / 'permission_demo' / 'static',
]
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ============================================================
# ③ RBAC 自定义用户模型
#    注意：AUTH_USER_MODEL 必须在项目创建之初就设置好，不可中途修改！
# ============================================================
AUTH_USER_MODEL = 'django_layuix_rbac.UserProfile'

# ============================================================
# ④ django-layuix 界面配置（所有配置均有默认值，不填也能正常运行）
# ============================================================
LAYUI_CONFIG = {
    'system_name': 'Layui Admin 演示',
    'system_version': django_layuix.__version__,
    'system_description': 'django-layuix 功能演示项目',
    'logo_icon': 'layui-icon-code-circle',
    # 使用自定义图片
    # 'logo_url': '/static/your-logo.png',
    'login_bg_type': 'gradient',                    # gradient / color / image
    'login_bg_value': 'linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)',
    'copyright': 'Yingzi © 2026 Django Layuix Admin',
    
    # 首页自定义链接
    'home_quick_links': [
        {'name': 'Django官网', 'icon': 'layui-icon-website', 'url': 'https://www.djangoproject.com/'},
        {'name': 'Layui文档', 'icon': 'layui-icon-template', 'url': 'https://www.layui.dev/'},
        {'name': 'GitHub', 'icon': 'layui-icon-github', 'url': 'https://github.com/likangcai/django-layuix'},
        {'name': 'Gitee', 'icon': 'layui-icon-gitee', 'url': 'https://gitee.com/yingzi_shadow/django-layuix'}
        # {'name': '自定义页面', 'icon': 'layui-icon-app', 'url': '/custom-page/'},
    ],
    
    # 首页统计卡片（默认显示，可自定义）
    'home_stats_cards': [
        {'title': '用户总数', 'icon': 'layui-icon-user', 'color': '#1E9FFF', 'api_field': 'user_count'},
        {'title': '角色数量', 'icon': 'layui-icon-group', 'color': '#5FB878', 'api_field': 'role_count'},
        {'title': '菜单数量', 'icon': 'layui-icon-menu-fill', 'color': '#FFB800', 'api_field': 'menu_count'},
        {'title': '操作日志', 'icon': 'layui-icon-log', 'color': '#FF5722', 'api_field': 'log_count'},
    ],
    
    # 'frontend_url': 'http://localhost:3000/',     # 前端项目地址（顶部"访问前台"按钮）
}

# ============================================================
# ⑤ 操作日志配置（可选，不填使用默认值）
#    默认记录 /admin/api/rbac/ 和 /admin/api/ops/ 下的写操作
# ============================================================
# OPERATION_LOG = {
#     'PREFIXES': ['/admin/api/rbac/', '/admin/api/ops/', '/api/'],
#     'IGNORE_KEYWORDS': ['login', 'logout', 'register', 'upload', 'system/info', 'stats'],
#     'EXCLUDE_PREFIXES': ['/api/public/'],
# }

# ============================================================
# ⑥ AI 日志分析配置（可选，也可在后台"AI 能力 → 模型配置"页面配置）
#    支持 OpenAI、智谱AI、DeepSeek、通义千问、Moonshot 等 OpenAI 兼容协议
# ============================================================
# LAYUI_AI_API_KEY = 'sk-xxx'
# LAYUI_AI_BASE_URL = 'https://open.bigmodel.cn/api/paas/v4/'   # 智谱AI 示例
# LAYUI_AI_MODEL = 'gpt-4o-mini'   # 代码默认值；可改为 glm-4-flash 等兼容模型

# ============================================================
# ⑦ Token / 多实例缓存
#    Token 状态写入 sys_auth_token，并缓存到 Django cache。
#    多实例部署请配置 Redis 作为共享缓存；单实例可用默认 LocMemCache。
# ============================================================
TOKEN_EXPIRE_SECONDS = 24 * 60 * 60
LAYUI_JWT_ISSUER = 'django-layuix'
LAYUIX_ALLOW_LEGACY_TOKEN = os.environ.get('LAYUIX_ALLOW_LEGACY_TOKEN', '0') == '1'
LAYUIX_TOKEN_CACHE_PREFIX = 'layuix:auth:'
# 后台 API 写请求必须使用 Authorization: Bearer 或 X-Token，登录/注册除外
LAYUIX_REQUIRE_TOKEN_FOR_WRITES = True
LAYUI_RBAC_ALLOW_UNREGISTERED_PERMISSIONS = False
LAYUI_ALLOW_REGISTRATION = False

# 默认不初始化 61 万条村/社区数据；需要完整数据时设为 True 或执行
# python manage.py load_regions --include-villages
LAYUI_RBAC_SEED_VILLAGES = False

# CACHES = {
#     'default': {
#         'BACKEND': 'django.core.cache.backends.redis.RedisCache',
#         'LOCATION': 'redis://127.0.0.1:6379/1',
#     }
# }

# ============================================================
# ⑧ 数据权限（1.4.2 可选，不配置时行为与旧版本一致）
#    取消下面注释并配合角色 scope_node/scope_depth 即可启用层级展开
# ============================================================
# LAYUIX_SCOPE_HIERARCHY = ['global', 'region', 'team']
# LAYUIX_SCOPE_TREE = {
#     'global': ['east_region', 'west_region'],
#     'east_region': ['east_team_a', 'east_team_b'],
# }

# ============================================================
# 可调阈值（默认值与包内一致，按需覆盖；详见 docs/CONFIG_REFERENCE.md）
# ============================================================
LAYUIX_DEFAULT_PAGE_SIZE = 10
LAYUIX_MAX_PAGE_SIZE = 100
LAYUIX_ROLE_PAGE_SIZE_DEFAULT = 20
LAYUIX_ROLE_PAGE_SIZE_MIN = 10
LAYUIX_ROLE_PAGE_SIZE_MAX = 200
LAYUIX_DATA_IMPORT_MAX_BYTES = 5 * 1024 * 1024
LAYUIX_DATA_IMPORT_MAX_ROWS = 10000
LAYUIX_DATA_BATCH_MAX_IDS = 500
LAYUIX_OPS_BATCH_MAX_SERVERS = 100
LAYUIX_OPS_BATCH_MAX_WORKERS = 10
LAYUIX_OPS_SSH_TIMEOUT_SECONDS = 30
LAYUIX_OPS_SSH_TIMEOUT_MAX_SECONDS = 300
LAYUIX_OPS_SSH_CONNECT_TIMEOUT_SECONDS = 10
LAYUIX_OPS_MONITOR_TIMEOUT_SECONDS = 10
LAYUIX_OPS_BLACKLIST_CACHE_TTL = 300
LAYUIX_OPS_IDEMPOTENCY_TTL = 300
LAYUIX_OPS_LOG_ALLOWED_DIRS = '/var/log,/var/logs,/data/logs,/opt/logs'
LAYUIX_OPS_SSH_OUTPUT_LIMIT = 1048576
# 后台内终端（WebSocket）：一次性票据有效期、连接上限与跨域放行（Daphne 同端口提供）
LAYUIX_OPS_TERMINAL_WS_BASE_URL = ''
LAYUIX_OPS_TERMINAL_TICKET_TTL_SECONDS = 60
LAYUIX_OPS_TERMINAL_MAX_SECONDS = 3600
LAYUIX_OPS_TERMINAL_ALLOWED_ORIGINS = ()
LAYUIX_MESSAGE_MAX_CONNECTIONS = 100
LAYUIX_MESSAGE_KEEPALIVE_CONNECTIONS = 20
LAYUIX_MESSAGE_KEEPALIVE_EXPIRY_SECONDS = 30
LAYUIX_MESSAGE_MAX_REDIRECTS = 5
LAYUIX_MESSAGE_HTTP_TIMEOUT_SECONDS = 10
LAYUIX_AI_LOG_MAX_CHARS = 50000
LAYUIX_AI_ANALYSIS_TEMPERATURE = 0.3
# 日志分析系统提示词：留空使用内置提示词；非空时整体覆盖内置提示词。
# 页面选择已启用 Skill 时，会把该 Skill 的 prompt 追加到本次系统提示词。
LAYUIX_AI_LOG_ANALYSIS_PROMPT = ''
# 日志分析全局默认输出 Token；模型配置中的 max_tokens 优先，仅在无模型配置或字段时回退。
LAYUIX_AI_ANALYSIS_MAX_TOKENS = 8000
LAYUIX_OIDC_FALLBACK_BASE_URL = 'http://localhost:8000'
LAYUIX_JWT_CLOCK_SKEW_SECONDS = 60
LAYUIX_STREAM_TICKET_TTL_SECONDS = 60
OAUTH2_AUTH_CODE_EXPIRE_SECONDS = 600
LAYUIX_SERVE_STATIC = os.environ.get('LAYUIX_SERVE_STATIC', '1') == '1'
# 多租户与凭据加密密钥均从环境变量读取（本地可用 example/.env），不在代码库写入密钥。
LAYUIX_ENABLE_MULTI_TENANT = os.environ.get('LAYUIX_ENABLE_MULTI_TENANT', '0') == '1'
LAYUIX_OPS_FERNET_KEY = os.environ.get('LAYUIX_OPS_FERNET_KEY', '')
# ============================================================
# ⑨ ASGI / Channels：后台终端 WebSocket 需以 Daphne 在同端口提供 HTTP/WS
# ============================================================
ASGI_APPLICATION = 'myproject.asgi.application'
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}
