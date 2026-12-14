#!/usr/bin/env python3
"""校验 k8s/apps 停用模块目录与 .renovaterc.json5 ignorePaths 的一一对应关系。"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
APPS_DIR = (ROOT / "k8s/apps").resolve()

JSON5_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/')
IGNORE_BLOCK = re.compile(r'(?:["\']?ignorePaths["\']?)\s*:\s*\[([^\]]*)\]')
APP_GLOB = re.compile(r'["\'](k8s/apps/[^"\']+)/\*\*["\']')
RESOURCE_LINE = re.compile(r"^\s*(#\s*)?-\s+([^\s#]+)")


def parse_ignored_dirs(renovate_path: pathlib.Path) -> set[str]:
    text = renovate_path.read_text(encoding="utf-8")
    cleaned = JSON5_TOKEN.sub(lambda m: m.group(0) if m.group(0)[0] in ('"', "'") else "", text)
    block = IGNORE_BLOCK.search(cleaned)
    if not block:
        raise ValueError(f"{renovate_path} 中未找到 ignorePaths 数组")
    return set(APP_GLOB.findall(block.group(1)))


def parse_resources(kust_path: pathlib.Path) -> list[tuple[str, bool]]:
    entries: list[tuple[str, bool]] = []
    in_resources = False
    for line in kust_path.read_text(encoding="utf-8").splitlines():
        if not in_resources:
            if re.match(r"^\s*resources\s*:\s*(?:#.*)?$", line):
                in_resources = True
            continue
        if re.match(r"^[A-Za-z0-9_-]+\s*:", line):
            break
        if m := RESOURCE_LINE.match(line):
            entries.append((m.group(2), m.group(1) is None))
    return entries


def collect_kustomize_dirs(root: pathlib.Path) -> tuple[set[str], set[str]]:
    apps_dir = (root / "k8s/apps").resolve()
    root_resolved = root.resolve()
    enabled, disabled = set(), set()
    queue = [apps_dir / "kustomization.yaml"]
    visited: set[pathlib.Path] = set()

    while queue:
        kust = queue.pop().resolve()
        if kust in visited or not kust.is_file():
            continue
        visited.add(kust)

        for entry, is_active in parse_resources(kust):
            target = (kust.parent / entry).resolve()
            if not target.is_relative_to(apps_dir):
                continue
            if target.name == "ks.yaml" and target.is_file():
                (enabled if is_active else disabled).add(target.parent.relative_to(root_resolved).as_posix())
            elif target.suffix not in (".yaml", ".yml") and (target / "kustomization.yaml").is_file():
                rel = target.relative_to(root_resolved).as_posix()
                (enabled if is_active else disabled).add(rel)
                if is_active:
                    queue.append(target / "kustomization.yaml")

    return enabled, disabled


def check_sync(root: pathlib.Path = ROOT) -> list[str]:
    enabled, disabled = collect_kustomize_dirs(root)
    ignored = parse_ignored_dirs(root / ".renovaterc.json5")
    checks = [
        ("以下停用模块尚未加入 .renovaterc.json5 的 ignorePaths（漏屏蔽，请补充）：", disabled - ignored),
        ("以下启用中模块仍留在 .renovaterc.json5 的 ignorePaths（误屏蔽，请移除）：", ignored & enabled),
        (".renovaterc.json5 的 ignorePaths 包含不存在或未纳管的路径（幽灵项，请清理）：", ignored - disabled - enabled),
    ]
    return [f"{msg}\n" + "\n".join(f'  - "{d}/**"' for d in sorted(items)) for msg, items in checks if items]


def main() -> int:
    errors = check_sync(ROOT)
    if errors:
        sys.stderr.write("\n\n".join(errors) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
