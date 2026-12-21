#!/usr/bin/env python3
"""Renovate 配置一致性校验（停用目录同步 / 标签表同步 / customManagers 正则实测命中）。"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

JSON5_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/')
IGNORE_BLOCK = re.compile(r'(?:["\']?ignorePaths["\']?)\s*:\s*\[([^\]]*)\]')
APP_GLOB = re.compile(r'["\'](k8s/apps/[^"\']+)/\*\*["\']')
RESOURCE_LINE = re.compile(r"^\s*(#\s*)?-\s+([^\s#]+)")
LABEL_NAME = re.compile(r"^\s*-\s*name:\s*['\"]?([^\s'\"]+)")
ADD_LABELS = re.compile(r"addLabels\s*:\s*\[([^\]]*)\]")
QUOTED_STR = re.compile(r'["\']([^"\']+)["\']')
RENOVATE_HINT = re.compile(r"#\s*renovate:\s*datasource=\S+\s+depName=\S+")


def strip_json5(path: pathlib.Path) -> str:
    text = path.read_text(encoding="utf-8")
    return JSON5_TOKEN.sub(lambda m: m.group(0) if m.group(0)[0] in ('"', "'") else "", text)


def parse_json_array_after(text: str, key: str) -> list[str]:
    start = text.index("[", text.index(key))
    cleaned = re.sub(r",(\s*[\]}])", r"\1", text[start:])
    arr, _ = json.JSONDecoder().raw_decode(cleaned)
    return arr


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


def check_labels(root: pathlib.Path) -> list[str]:
    declared = {m.group(1) for line in (root / ".github/labels.yaml").read_text(encoding="utf-8").splitlines() if (m := LABEL_NAME.match(line))}
    used = {lbl for grp in ADD_LABELS.findall(strip_json5(root / ".renovate/labels.json5")) for lbl in QUOTED_STR.findall(grp)}
    missing = sorted(used - declared)
    if not missing:
        return []
    return [".renovate/labels.json5 引用了未在 .github/labels.yaml 声明的标签：\n" + "\n".join(f"  - {x}" for x in missing)]


def check_custom_managers(root: pathlib.Path) -> list[str]:
    patterns = parse_json_array_after(strip_json5(root / ".renovate/customManagers.json5"), "matchStrings")
    errors: list[str] = []
    compiled: list[re.Pattern[str]] = []

    for i, pat in enumerate(patterns):
        # Renovate 使用 RE2 全文非 multiline 匹配，裸 $ 只匹配 EOF；允许显式 (?:\r?\n|$)
        if pat.endswith("$") and not pat.endswith("|$)") and "(?m)" not in pat:
            errors.append(f".renovate/customManagers.json5 matchStrings[{i}] 以裸 $ 结尾（Renovate 非 multiline 会只匹配 EOF）")
        compiled.append(re.compile(re.sub(r"\(\?<([a-zA-Z0-9_]+)>", r"(?P<\1>", pat)))

    tracked = subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "*.yaml", "*.yml", "*.sh", "*.env"],
        text=True,
    ).splitlines()
    for rel in tracked:
        if rel.startswith(".renovate/"):
            continue
        content = (root / rel).read_text(encoding="utf-8")
        expected = len(RENOVATE_HINT.findall(content))
        if expected == 0:
            continue
        matched = 0
        for rx in compiled:
            for m in rx.finditer(content):
                matched += 1
                groups = m.groupdict()
                cur_val = groups.get("currentValue") or ""
                if "@sha256:" in cur_val and not groups.get("currentDigest"):
                    errors.append(f"{rel}: customManagers 捕获的 currentValue 误含 digest（{cur_val}）")
        if matched < expected:
            errors.append(f"{rel}: 存在 {expected} 处 `# renovate:` 注解，但 customManagers 仅命中 {matched} 处")
    return errors


def main() -> int:
    errors = [*check_disabled_apps(ROOT), *check_labels(ROOT), *check_custom_managers(ROOT)]
    if errors:
        sys.stderr.write("\n\n".join(errors) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
