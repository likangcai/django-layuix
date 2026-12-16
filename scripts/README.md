# 维护脚本与打包预检

作者：影子（Yingzi）

这些脚本用于维护仓库内的地区种子并执行发布前打包预检，不是运行时依赖。

## 打包说明

- `sdist` 包含 `scripts/*.py` 与 `MANIFEST.in` 声明的文件；`docs/` 不在 sdist 中。
- `wheel` 含包代码、静态资源、模板、locale、settings_templates 和种子数据，但不含 `scripts/`。
- 打包前先运行本地预检，补充校验 CI 未覆盖的关键迁移、文档版本与构建产物；脚本不会推送 Git 或上传 PyPI：

```bash
python scripts/verify_package.py
python scripts/verify_package.py --tag v3.1.216
```

- `verify_package.py` 优先使用 `uv build --offline`，失败时回退到 `python -m build --no-isolation`；构建产物写入 `dist/`。直接运行 `python -m build` 在代理不可达时可能因隔离环境无法安装构建依赖而失败。
- 3.1.159 起 AI 模型配置新增 `max_tokens` 字段（迁移 `django_layuix_ai.0008`）；升级后需在目标环境执行 `python manage.py migrate`。打包预检只校验版本与关键文件，不执行数据库迁移。
- 同一本地包不能在一次 pip 解析中同时以普通版和可编辑版出现；源码安装请合并为 `python -m pip install -e ".[all,dev,test]"`，CI 的 core 场景使用 `python -m pip install -e ".[test]" "<Django 版本约束>"`。`verify_package.py` 会拦截这两类冲突。
- 已安装用户可使用管理命令加载种子：

```bash
python manage.py load_regions --include-villages
```

## 脚本

```bash
# 民政部官方省/市/县
python scripts/update_regions_from_mca.py --dry-run
python scripts/update_regions_from_mca.py

# 街道/乡镇
python scripts/update_streets_from_npm.py --dry-run
python scripts/update_streets_from_npm.py

# 村/社区（输出 gzip）
python scripts/update_villages_from_npm.py --dry-run
python scripts/update_villages_from_npm.py
```

街道与村庄脚本依赖 `registry.npmmirror.com` 的 `china-division` 包；网络不可用时可保留现有种子，不影响安装和运行。

## 建议

如果希望发布后也能直接更新，请把脚本逻辑抽到 `django_layuix.rbac` 包内，并新增管理命令；当前只把种子数据打进 wheel，避免在用户环境中写入仓库路径。
