#!/usr/bin/env python3
"""校验 k8s/apps 停用模块目录与 .renovaterc.json5 ignorePaths 的一一对应关系。"""

from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
APPS_ROOT = "k8s/apps"

RESOURCES_HEADER = re.compile(r"^\s*resources\s*:\s*(?:#.*)?$")
TOP_LEVEL_KEY = re.compile(r"^[A-Za-z0-9_-]+\s*:")
ACTIVE_ITEM = re.compile(r"^\s*-\s+([^\s#]+)")
COMMENTED_ITEM = re.compile(r"^\s*#\s*-\s+([^\s#]+)")

JSON5_TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/'
)
IGNORE_PATHS_KEY = re.compile(r'(?:"ignorePaths"|\'ignorePaths\'|ignorePaths)\s*:')
TRAILING_COMMA = re.compile(r",(\s*[\]}])")
IGNORE_APP_GLOB = re.compile(r"^(k8s/apps/.+)/\*\*$")


def _strip_json5_comments(text: str) -> str:
    """安全剥离 // 与 /* */ 注释，保留字符串字面量内容。"""
    return JSON5_TOKEN.sub(
        lambda m: m.group(0) if m.group(0).startswith(('"', "'")) else "",
        text,
    )


def parse_ignored_dirs(renovate_path: pathlib.Path) -> set[str]:
    """解析 .renovaterc.json5 的 ignorePaths 中所有 k8s/apps/.../** 目录。"""
    cleaned = _strip_json5_comments(renovate_path.read_text(encoding="utf-8"))
    key_match = IGNORE_PATHS_KEY.search(cleaned)
    if not key_match:
        raise ValueError(f"{renovate_path} 中未找到 ignorePaths 配置")

    start = cleaned.find("[", key_match.end())
    if start == -1:
        raise ValueError(f"{renovate_path} 中 ignorePaths 不是数组")

    depth = 0
    in_string: str | None = None
    escaped = False
    end = -1
    for idx in range(start, len(cleaned)):
        ch = cleaned[idx]
        if in_string is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue
        if ch in ('"', "'"):
            in_string = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = idx + 1
                break

    if end == -1:
        raise ValueError(f"{renovate_path} 中 ignorePaths 数组括号未闭合")

    array_src = TRAILING_COMMA.sub(r"\1", cleaned[start:end])
    items = json.loads(array_src)
    ignored: set[str] = set()
    for item in items:
        if isinstance(item, str):
            match = IGNORE_APP_GLOB.match(item)
            if match:
                ignored.add(match.group(1))
    return ignored


def _parse_kustomization_resources(
    kust_path: pathlib.Path,
) -> tuple[list[str], list[str]]:
    """提取 kustomization.yaml 中 resources 段的启用条目与注释停用条目。"""
    active: list[str] = []
    commented: list[str] = []
    in_resources = False

    for line in kust_path.read_text(encoding="utf-8").splitlines():
        if not in_resources:
            if RESOURCES_HEADER.match(line):
                in_resources = True
            continue

        if TOP_LEVEL_KEY.match(line):
            break

        if m := ACTIVE_ITEM.match(line):
            active.append(m.group(1))
        elif m := COMMENTED_ITEM.match(line):
            commented.append(m.group(1))

    return active, commented


def collect_kustomize_dirs(
    root: pathlib.Path,
) -> tuple[set[str], set[str]]:
    """从 k8s/apps/kustomization.yaml 递归收集启用与停用的模块目录。"""
    apps_dir = (root / APPS_ROOT).resolve()
    root_resolved = root.resolve()
    enabled_dirs: set[str] = set()
    disabled_dirs: set[str] = set()
    visited: set[pathlib.Path] = set()

    def walk(kust_path: pathlib.Path) -> None:
        resolved_kust = kust_path.resolve()
        if resolved_kust in visited or not resolved_kust.is_file():
            return
        visited.add(resolved_kust)

        base_dir = resolved_kust.parent
        active_entries, commented_entries = _parse_kustomization_resources(
            resolved_kust
        )

        for entry, is_active in [
            *((e, True) for e in active_entries),
            *((e, False) for e in commented_entries),
        ]:
            target = (base_dir / entry).resolve()
            try:
                target.relative_to(apps_dir)
            except ValueError:
                continue

            if target.name == "ks.yaml":
                if not target.is_file():
                    continue
                rel_dir = target.parent.relative_to(root_resolved).as_posix()
                (enabled_dirs if is_active else disabled_dirs).add(rel_dir)
                continue

            # 跳过单文件资源（如 magpie.yaml、sakamoto-storage.yaml），仅处理命名空间/分组目录
            if target.suffix in (".yaml", ".yml"):
                continue

            sub_kust = target / "kustomization.yaml"
            if not sub_kust.is_file():
                continue

            rel_dir = target.relative_to(root_resolved).as_posix()
            if is_active:
                enabled_dirs.add(rel_dir)
                walk(sub_kust)
            else:
                disabled_dirs.add(rel_dir)

    walk(apps_dir / "kustomization.yaml")
    return enabled_dirs, disabled_dirs


def check_sync(root: pathlib.Path = ROOT) -> list[str]:
    """执行三类双向同步校验，返回中文错误列表。"""
    enabled_dirs, disabled_dirs = collect_kustomize_dirs(root)
    ignored_dirs = parse_ignored_dirs(root / ".renovaterc.json5")

    errors: list[str] = []

    missing = sorted(disabled_dirs - ignored_dirs)
    if missing:
        errors.append(
            "以下停用模块尚未加入 .renovaterc.json5 的 ignorePaths（漏屏蔽，请补充）：\n"
            + "\n".join(f'  - "{d}/**"' for d in missing)
        )

    false_ignored = sorted(ignored_dirs & enabled_dirs)
    if false_ignored:
        errors.append(
            "以下启用中模块仍留在 .renovaterc.json5 的 ignorePaths（误屏蔽，请移除）：\n"
            + "\n".join(f'  - "{d}/**"' for d in false_ignored)
        )

    ghosts = sorted(ignored_dirs - disabled_dirs - enabled_dirs)
    if ghosts:
        errors.append(
            ".renovaterc.json5 的 ignorePaths 包含不存在或未纳管的路径（幽灵项，请清理）：\n"
            + "\n".join(f'  - "{d}/**"' for d in ghosts)
        )

    return errors


def main() -> int:
    errors = check_sync(ROOT)
    if errors:
        sys.stderr.write("\n\n".join(errors) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
