# 发布流程说明

作者：影子（Yingzi）　版本：v2.00　适用：GitHub Actions

## 1. 结论

1. 推送 `v*` Tag 后自动运行测试、构建 `sdist`/`wheel` 并发布到 PyPI，不再需要本地手动 `twine upload`。
2. 普通分支提交不会触发发布；`workflow_dispatch` 仅测试与构建，不发布。
3. 本地手动 `twine upload`；正常发布由 Tag 流程完成，发布前会校验 Tag、`pyproject.toml` 与包内 `__version__` 三者一致。

工作流文件：`.github/workflows/release.yml`

### 打 Tag 前本地预检（必须）

```bash
python scripts/verify_package.py
python scripts/verify_package.py --tag v<X.Y.Z>
```

预检会校验 `pyproject.toml` 与包内 `__version__`、可选 Tag 版本、sdist/wheel 构建结果、`METADATA`、静态资源缓存参数及关键文件（页面、模板、迁移、种子数据、设置模板）。脚本优先使用 `uv build --offline`，未安装 `uv` 或失败时回退到 `python -m build --no-isolation`；不会推送 Git，也不会上传 PyPI。只有本地预检 PASS 后才建议打 Tag。`test` extra 已包含 `PyYAML>=6.0`，确保 core 测试矩阵可执行 Skill ZIP 导入测试。

> 本机若配置了不可达的 pip 代理/镜像，直接运行 `python -m build` 会在隔离环境安装 `setuptools` / `wheel` 时失败；发布前请统一使用 `python scripts/verify_package.py`。

## 2. 触发方式

```bash
# 先确认 pyproject.toml 的 version，把 <X.Y.Z> 换成实际版本号
VERSION=$(python -c "import pathlib,re; print(re.search(r'^version\s*=\s*\"([^\"]+)\"', pathlib.Path('pyproject.toml').read_text(), re.M).group(1))")
echo "将发布版本：v$VERSION"
git tag "v$VERSION"
git push origin "v$VERSION"
```

Tag 版本必须符合 `X.Y.Z` 格式（三段均为非负整数），且必须与 `pyproject.toml` 的 `[project].version`、包内 `__version__` 完全一致，否则构建任务会失败。每次代码、页面或文档功能修改后，先按 X.Y.Z 规则升版再提交：不兼容变更为 X，向后兼容功能新增为 Y，向后兼容修复为 Z。

也可以在 GitHub Actions 页面手动触发 `Release`，此时只执行测试与构建，不发布（因为 `publish` job 要求 Tag ref）。

## 3. 发布前配置（二选一）

### 方式 A：PyPI API Token（推荐先用这个）

在 GitHub 仓库 `Settings → Secrets and variables → Actions` 新建 Secret：

- 名称：`PYPI_API_TOKEN`
- 值：PyPI 账户的 API Token（`pypi-` 开头）

工作流检测到该 Secret 后自动使用 Token 发布。

### 方式 B：Trusted Publishing（OIDC，无需长期 Token）

1. 在 PyPI 项目页面添加 Trusted Publisher：
   - Owner：`likangcai`（按实际仓库所属账号填写）
   - Repository：`django-layuix`
   - Workflow：`release.yml`
   - Environment：`pypi`
2. 不要配置 `PYPI_API_TOKEN`，工作流会使用 OIDC 发布。

## 4. 流程阶段

| 阶段 | 内容 | 失败处理 |
|---|---|---|
| test | Python 3.9–3.14 安装依赖、Django check、`manage.py test django_layuix.rbac`（3.9 核心依赖 + Django 4.2，3.14 核心依赖 + Django 6.0/6.1，数量以 CI 输出为准） | 修复代码后重推 Tag |
| build | 校验 Tag 与版本号、构建 sdist/wheel、`twine check` | 修正版本号或打包配置 |
| publish | 下载构建产物并发布到 PyPI | 检查 Token/OIDC 配置后重跑 job |

## 5. 发布后验证

```bash
pip install --upgrade django-layuix
python -c "import django_layuix; print(django_layuix.__version__)"
```

同时检查 PyPI 页面是否出现对应版本，以及 `sdist`/`wheel` 是否都上传成功。

## 6. 回滚

PyPI 不支持删除已发布版本。若版本有严重问题：

1. 在 PyPI 后台将该版本标记为 yanked；
2. 修复后发布新补丁版本；
3. 不要删除已推送的 Git Tag，避免用户校验来源失败。
