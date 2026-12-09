# django-layuix 分场景配置模板

作者：影子（Yingzi）　版本：v1.1　日期：2026-12-08

## 快速开始

复制本目录文件到你的 Django 项目（与 `manage.py` 同级的包内），选择对应场景：

| 场景 | 模板 | 需要的包 | INSTALLED_APPS | 用户模型 |
|---|---|---|---|---|
| 主题-only | `settings_theme.py` | `django-layuix` | `django_layuix` | 用你项目自己的 |
| 核心 RBAC | `settings_rbac.py` | `django-layuix` | + `rbac` | `UserProfile` |
| 运维 | `settings_ops.py` | `django-layuix[ops]` | + `rbac` + `ops` | `UserProfile` |
| AI | `settings_ai.py` | `django-layuix[ai]` | + `rbac` + `ai` | `UserProfile` |
| 全部 | `settings_all.py` | `django-layuix[all]` | + `rbac` + `ops` + `ai` | `UserProfile` |

**必须一起复制**：`settings_base.py` 和场景文件（场景文件 `from settings_base import *`；`settings_ops/ai/all` 还需要 `settings_rbac.py`）。

## 使用步骤

```bash
# 1. 复制模板到你的项目（假设你的项目包叫 myproject）
cp django_layuix/settings_templates/settings_base.py myproject/
cp django_layuix/settings_templates/settings_rbac.py myproject/   # 按场景选
cp django_layuix/settings_templates/settings_all.py myproject/

# 2. 修改「必改」项：SECRET_KEY / DATABASES / ALLOWED_HOSTS / ROOT_URLCONF

# 3. 指定 settings 并初始化
export DJANGO_SETTINGS_MODULE=myproject.settings_all
python manage.py migrate
python manage.py init_menu          # 仅 rbac/ops/ai/all 场景需要
python manage.py createsuperuser
python manage.py runserver
```

## 修改清单（最小）

每个模板顶部「必改」项：

- `SECRET_KEY` — 生产必须替换（模板已支持环境变量 `DJANGO_SECRET_KEY`）
- `DATABASES` — 默认 SQLite；生产改 MySQL/PostgreSQL
- `ALLOWED_HOSTS` — 你的域名
- `ROOT_URLCONF` — 默认 `myproject.urls`，改成你的项目包名

## 各场景特有配置

### 主题-only

- `LAYUI_CONFIG.theme_only = True`（关键）
- 不需要 `AUTH_USER_MODEL`、`migrate init_menu`
- 公共能力：仪表盘（系统监控）+ 系统管理 → 主题编辑器

### 运维 / 全部

- 凭据加密：生成密钥并设 `LAYUIX_OPS_FERNET_KEY` 环境变量
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- 定时任务：需单独启动 ARQ worker，见 `docs/OPS_AI_INTEGRATION.md` 第 9.4 节
- WebSSH：需运行 wssh 服务（可选）

### AI / 全部

- `LAYUI_AI_API_KEY` 建议只从环境变量读，不要写进 settings 文件

## 模板设计说明

【事实】`settings_base.py` **保留官方 `django-admin startproject` 生成的完整结构**（BASE_DIR / SECRET_KEY / DEBUG / ALLOWED_HOSTS / INSTALLED_APPS / MIDDLEWARE / ROOT_URLCONF / TEMPLATES / WSGI_APPLICATION / DATABASES / AUTH_PASSWORD_VALIDATORS / 国际化 / STATIC_URL / MAILERS），只在必要处加入 django-layuix 的配置段落与注释——不是精简版，便于对照标准 Django 项目理解。

【判断】36 个 `LAYUIX_*`/`LAYUI_*` 配置项没有全部写进模板：常用展示项（LAYUI_CONFIG 8 项）与 Token/安全项显式给出；高级项（iframe、代理信任、cron 等）以注释形式列出或指向 `docs/CONFIG_REFERENCE.md`。全部铺开会让模板臃肿，反而增加阅读负担。

## 注意事项

- 【事实】模板**不含演示数据 app**（store/permission_demo），与仓库根目录的 `example/myproject/settings.py` 不同——那个是开发用完整示例
- 【事实】模板不含任何真实密钥、数据库口令
- 【判断】生产环境建议用环境变量管理密钥，模板已预留 `os.environ.get` 读取方式
- 完整配置项见 `docs/CONFIG_REFERENCE.md`；配置优先级见其第 1.1 节
