#!/usr/bin/env python3
"""Renovate 配置一致性校验（停用模块目录与 .renovaterc.json5 ignorePaths 双向同步）。"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

JSON5_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/')
IGNORE_BLOCK = re.compile(r'(?:["\']?ignorePaths["\']?)\s*:\s*\[([^\]]*)\]')
APP_GLOB = re.compile(r'["\'](k8s/apps/[^"\']+)/\*\*["\']')
RESOURCE_LINE = re.compile(r"^\s*(#\s*)?-\s+([^\s#]+)")


def strip_json5(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8")
    return JSON5_TOKEN.sub(lambda m: m.group(0) if m.group(0)[0] in ('"', "'") else "", text)


def check_disabled_apps(root: pathlib.Path) -> list[str]:
    apps_dir = (root / "k8s/apps").resolve()
    root_resolved = root.resolve()
    enabled, disabled = set(), set()
    queue, visited = [apps_dir / "kustomization.yaml"], set()

    while queue:
        kust = queue.pop().resolve()
        if kust in visited or not kust.is_file():
            continue
        visited.add(kust)
        in_res = False
        for line in kust.read_text(encoding="utf-8").splitlines():
            if not in_res:
                in_res = bool(re.match(r"^\s*resources\s*:\s*(?:#.*)?$", line))
                continue
            if re.match(r"^[A-Za-z0-9_-]+\s*:", line):
                break
            m = RESOURCE_LINE.match(line)
            if not m:
                continue
            target = (kust.parent / m.group(2)).resolve()
            if not target.is_relative_to(apps_dir):
                continue
            is_active = m.group(1) is None
            if target.name == "ks.yaml" and target.is_file():
                (enabled if is_active else disabled).add(target.parent.relative_to(root_resolved).as_posix())
            elif target.suffix not in (".yaml", ".yml") and (target / "kustomization.yaml").is_file():
                rel = target.relative_to(root_resolved).as_posix()
                (enabled if is_active else disabled).add(rel)
                if is_active:
                    queue.append(target / "kustomization.yaml")

    block = IGNORE_BLOCK.search(strip_json5(root / ".renovaterc.json5"))
    ignored = set(APP_GLOB.findall(block.group(1))) if block else set()
    checks = [
        ("停用模块未加入 .renovaterc.json5 ignorePaths（漏屏蔽）：", disabled - ignored),
        ("启用中模块误留在 .renovaterc.json5 ignorePaths（误屏蔽）：", ignored & enabled),
        (".renovaterc.json5 ignorePaths 存在无效路径（幽灵项）：", ignored - disabled - enabled),
    ]
    return [f"{msg}\n" + "\n".join(f'  - "{d}/**"' for d in sorted(items)) for msg, items in checks if items]


def main() -> int:
    errors = check_disabled_apps(ROOT)
    if errors:
        sys.stderr.write("\n\n".join(errors) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
