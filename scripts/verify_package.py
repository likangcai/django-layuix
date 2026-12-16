#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# -----------------------------
# @Author    : 影子（Yingzi）
# @FileName  : verify_package.py
# -----------------------------
"""本地打包预检：版本一致性、构建、产物内容与元数据校验。

用法：
    python scripts/verify_package.py
    python scripts/verify_package.py --tag v3.1.214
    python scripts/verify_package.py --no-build

脚本不会推送 Git，也不会上传 PyPI；仅用于 Tag 前本地验收。
"""
import argparse
import email.parser
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
INIT_FILE = ROOT / "django_layuix" / "__init__.py"

WHEEL_REQUIRED = {
    "django_layuix/__init__.py",
    "django_layuix/apps.py",
    "django_layuix/urls.py",
    "django_layuix/static/layui/pages/server.html",
    "django_layuix/static/layui/pages/ai-capabilities.html",
    "django_layuix/static/layui/pages/monitor.html",
    "django_layuix/static/layui/js/common.js",
    "django_layuix/static/layui/css/admin.css",
    "django_layuix/templates/admin/index.html",
    "django_layuix/ai/migrations/0006_skill_package_fields.py",
    "django_layuix/ai/migrations/0007_skill_mcp_market_fields.py",
    "django_layuix/ai/migrations/0008_aimodelconfig_max_tokens.py",
    "django_layuix/ops/migrations/0008_server_scope_node.py",
    "django_layuix/ops/migrations/0009_credential_scope_and_inline_migration.py",
    "django_layuix/ops/migrations/0010_server_audit_scope_indexes.py",
    "django_layuix/ops/migrations/0011_command_blacklist.py",
    "django_layuix/ops/migrations/0012_deactivate_incomplete_credentials.py",
    "django_layuix/ops/migrations/0013_blacklist_match_type.py",
    "django_layuix/ops/migrations/0014_fix_blacklist_seed_patterns.py",
    "django_layuix/ops/migrations/0015_audit_source.py",
    "django_layuix/ops/migrations/0016_batch_execution_results.py",
    "django_layuix/rbac/migrations/0021_remove_ops_automation_menu.py",
    "django_layuix/rbac/data/china_regions.json",
    "django_layuix/settings_templates/settings_all.py",
}

SDIST_REQUIRED = {
    "MANIFEST.in",
    "README.md",
    "LICENSE",
    "pyproject.toml",
    "scripts/README.md",
    "scripts/update_regions_from_mca.py",
    "scripts/verify_package.py",
    "django_layuix/static/layui/pages/server.html",
    "django_layuix/templates/admin/index.html",
}

def get_cache_files():
    """返回所有带静态缓存参数的页面，避免新增页面漏检。"""
    pages_dir = ROOT / "django_layuix" / "static" / "layui" / "pages"
    return tuple(
        str(path.relative_to(ROOT)).replace("\\", "/")
        for path in sorted(pages_dir.glob("*.html"))
        if "?v=" in path.read_text(encoding="utf-8-sig")
    )


def fail(message):
    raise SystemExit("FAIL: %s" % message)


def read_version():
    pyproject = PYPROJECT.read_text(encoding="utf-8")
    package = INIT_FILE.read_text(encoding="utf-8")
    py_match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, flags=re.M)
    pkg_match = re.search(r"__version__\s*=\s*'([^']+)'", package)
    if not py_match:
        fail("pyproject.toml 缺少 [project].version")
    if not pkg_match:
        fail("django_layuix/__init__.py 缺少 __version__")
    version = py_match.group(1)
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        fail("版本号必须为 X.Y.Z：%s" % version)
    if version != pkg_match.group(1):
        fail("版本不一致：pyproject=%s package=%s" % (version, pkg_match.group(1)))
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    if 'version = "%s"' % version not in lock:
        fail("uv.lock 版本不是 %s" % version)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    if version not in readme:
        fail("README.md 未包含当前版本 %s" % version)
    changelog = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
    if "## [%s]" % version not in changelog:
        fail("CHANGELOG.md 缺少版本条目 %s" % version)
    return version


def check_docs(version):
    """校验文档索引版本与其中列出的 Markdown 文件仍然存在。"""
    docs_dir = ROOT / "docs"
    index = docs_dir / "DOCS_INDEX.md"
    if not index.is_file():
        fail("缺少 docs/DOCS_INDEX.md")
    text = index.read_text(encoding="utf-8-sig")
    if "当前项目版本为 %s" % version not in text:
        fail("DOCS_INDEX.md 当前版本不是 %s" % version)
    refs = set(re.findall(r"`([^`]+\.md)`", text))
    missing = sorted(
        ref for ref in refs if not (docs_dir / ref).resolve().is_file()
    )
    if missing:
        fail("DOCS_INDEX.md 引用了不存在的文档：%s" % ", ".join(missing))
    print("OK: 文档索引版本与 %d 个文档引用一致" % len(refs))


def check_settings_sync():
    """校验设置模板与示例工程不含废弃命令配置且包含新缓存配置。"""
    templates = ROOT / "django_layuix" / "settings_templates"
    paths = [
        templates / "settings_ai.py",
        templates / "settings_all.py",
        templates / "settings_ops.py",
        templates / "settings_rbac.py",
    ]
    example_settings = ROOT / "example" / "myproject" / "settings.py"
    if example_settings.is_file():
        paths.append(example_settings)
    for path in paths:
        text = path.read_text(encoding="utf-8-sig")
        for deprecated in ("LAYUIX_OPS_COMMAND_WHITELIST", "LAYUIX_OPS_ALLOWED_COMMANDS"):
            if deprecated in text:
                fail("%s 仍含废弃配置 %s" % (path.name, deprecated))
        if "LAYUIX_OPS_BLACKLIST_CACHE_TTL" not in text:
            fail("%s 缺少 LAYUIX_OPS_BLACKLIST_CACHE_TTL" % path.name)
    print("OK: 设置模板与示例工程命令策略配置一致（%d 个文件）" % len(paths))


def check_install_commands():
    """校验本地包安装命令不会让 pip 同时解析普通版和可编辑版。"""
    pyproject = PYPROJECT.read_text(encoding="utf-8")
    self_ref = re.search(
        r'^\s*"django-layuix\[[^\]]+\]"\s*,?\s*$', pyproject, flags=re.M
    )
    if self_ref:
        fail("pyproject.toml 的 extras 自引用 django-layuix，安装本地包时会产生依赖冲突")

    workflows = sorted((ROOT / '.github' / 'workflows').glob('*.yml'))
    if not workflows:
        fail("缺少 .github/workflows/*.yml，无法校验安装命令")
    editable_dot = re.compile(r'pip install\s+-e\s+\.(?:\s|$)')
    local_extra = re.compile(r'"\.[^"]+"')
    for workflow in workflows:
        text = workflow.read_text(encoding='utf-8')
        for lineno, line in enumerate(text.splitlines(), 1):
            if editable_dot.search(line) and local_extra.search(line):
                fail(
                    '%s:%d 同时安装本地包普通版与可编辑版：%s'
                    % (workflow.relative_to(ROOT), lineno, line.strip())
                )
    print("OK: 工作流安装命令与 pyproject extras 无本地包重复解析")


def run_build(out_dir):
    """优先离线构建，避免代理/镜像不可达时隔离环境安装构建依赖失败。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    commands = []
    if shutil.which("uv"):
        commands.append(["uv", "build", "--offline", "--out-dir", str(out_dir)])
    commands.append([
        sys.executable, "-m", "build", "--no-isolation", "--outdir", str(out_dir)
    ])
    last_error = None
    try:
        for command in commands:
            print("BUILD:", " ".join(command))
            try:
                subprocess.run(command, cwd=ROOT, check=True)
                return
            except subprocess.CalledProcessError as exc:
                last_error = exc
        fail("构建失败：%s" % last_error)
    finally:
        # setuptools 会在源码树生成 build/lib，属于临时目录，不应进入版本库。
        shutil.rmtree(ROOT / "build", ignore_errors=True)


def check_sdist(path, version):
    prefix = "django_layuix-%s/" % version
    with tarfile.open(path, "r:gz") as archive:
        names = set(archive.getnames())
    missing = sorted(name for name in SDIST_REQUIRED if prefix + name not in names)
    if missing:
        fail("sdist 缺少文件：%s" % ", ".join(missing))
    print("OK: sdist 关键文件齐全（%d 项）" % len(SDIST_REQUIRED))


def check_wheel(path, version):
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = sorted(name for name in WHEEL_REQUIRED if name not in names)
        if missing:
            fail("wheel 缺少文件：%s" % ", ".join(missing))
        metadata_name = next(
            (name for name in names if name.endswith(".dist-info/METADATA")), None
        )
        if not metadata_name:
            fail("wheel 缺少 METADATA")
        metadata = email.parser.Parser().parsestr(
            archive.read(metadata_name).decode("utf-8")
        )
        if metadata.get("Name", "").lower() != "django-layuix":
            fail("wheel 元数据 Name 不正确：%s" % metadata.get("Name"))
        if metadata.get("Version") != version:
            fail("wheel 元数据 Version 不正确：%s" % metadata.get("Version"))
        if metadata.get("License-Expression") != "MIT":
            fail("wheel 元数据 License-Expression 不正确：%s"
                 % metadata.get("License-Expression"))
        cache_files = get_cache_files()
        for name in cache_files:
            text = archive.read(name).decode("utf-8")
            if "?v=%s" % version not in text:
                fail("%s 静态缓存版本不是 %s" % (name, version))
    print("OK: wheel 关键文件、版本与静态缓存参数齐全（%d 项关键文件，%d 项缓存页面）"
          % (len(WHEEL_REQUIRED), len(cache_files)))


def main():
    parser = argparse.ArgumentParser(description="django-layuix 本地打包预检")
    parser.add_argument("--out-dir", default="dist", help="构建输出目录，默认 dist")
    parser.add_argument("--tag", help="可选：校验 Git Tag 与当前版本一致")
    parser.add_argument("--no-build", action="store_true", help="只检查已有产物")
    args = parser.parse_args()

    version = read_version()
    print("OK: pyproject 与包内版本一致：%s" % version)
    check_docs(version)
    check_settings_sync()
    check_install_commands()
    if args.tag:
        tag = args.tag[1:] if args.tag.startswith("v") else args.tag
        if tag != version:
            fail("Tag %s 与版本 %s 不一致" % (args.tag, version))
        print("OK: Tag 与版本一致：%s" % args.tag)

    out_dir = (ROOT / args.out_dir).resolve()
    if not args.no_build:
        run_build(out_dir)

    sdist = out_dir / ("django_layuix-%s.tar.gz" % version)
    wheel = out_dir / ("django_layuix-%s-py3-none-any.whl" % version)
    for path in (sdist, wheel):
        if not path.is_file():
            fail("缺少构建产物：%s" % path)
    check_sdist(sdist, version)
    check_wheel(wheel, version)
    print("PASS: 本地打包预检通过，可继续提交 Tag。")


if __name__ == "__main__":
    main()
