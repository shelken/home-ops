#!/usr/bin/env python3
"""从启用的 k8s/apps 清单中提取容器镜像引用。"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
APPS_ROOT = ROOT / "k8s/apps"
ROOT_KUSTOMIZATION = APPS_ROOT / "kustomization.yaml"

KEY_VALUE_RE = re.compile(r"^(\s*)(-\s+)?([A-Za-z0-9_.-]+)\s*:\s*(.*)$")
LIST_ITEM_RE = re.compile(r"^(\s*)-\s+(.*)$")


def strip_yaml_comment(line: str) -> str:
    """剥离行内未加引号的 YAML 注释。"""
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            if idx == 0 or line[idx - 1] != "\\":
                in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def clean_scalar(raw: str) -> str:
    """清理 YAML 标量值：去空白、剥离 anchor 前缀并去除成对引号。"""
    val = raw.strip()
    if not val:
        return ""
    if val.startswith("&"):
        parts = val.split(None, 1)
        val = parts[1].strip() if len(parts) == 2 else ""
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1].strip()
    return val


def is_valid_token(val: str) -> bool:
    """过滤空值、模板占位符、YAML 引用及 OCI/URL 前缀。"""
    if not val:
        return False
    if val[0] in ("&", "*", "{", "[", "|", ">"):
        return False
    if val.lower() in ("null", "~", "true", "false"):
        return False
    if any(marker in val for marker in ("${", "{{", "}}", "<", ">", "://")):
        return False
    if any(ch.isspace() for ch in val):
        return False
    return True


def parse_kustomization_resources(kustomization_path: pathlib.Path) -> list[str]:
    """解析 kustomization.yaml 中未注释的 resources 列表。"""
    items: list[str] = []
    in_resources = False
    resources_indent = -1

    for raw_line in kustomization_path.read_text(encoding="utf-8").splitlines():
        line = strip_yaml_comment(raw_line).rstrip()
        if not line.strip() or line.strip() == "---":
            continue

        indent = len(line) - len(line.lstrip(" "))
        stripped = line.lstrip(" ")

        if not in_resources:
            if stripped.startswith("resources:"):
                rest = stripped[len("resources:") :].strip()
                if rest == "[]":
                    continue
                in_resources = True
                resources_indent = indent
            continue

        if indent <= resources_indent and not stripped.startswith("- "):
            in_resources = False
            if stripped.startswith("resources:"):
                rest = stripped[len("resources:") :].strip()
                if rest != "[]":
                    in_resources = True
                    resources_indent = indent
            continue

        list_match = LIST_ITEM_RE.match(line)
        if list_match:
            item = clean_scalar(list_match.group(2))
            if item:
                items.append(item)

    return items


def parse_ks_paths(ks_path: pathlib.Path) -> list[pathlib.Path]:
    """解析 Flux Kustomization (ks.yaml) 中所有未注释的 spec.path。"""
    paths: list[pathlib.Path] = []
    for raw_line in ks_path.read_text(encoding="utf-8").splitlines():
        line = strip_yaml_comment(raw_line).rstrip()
        if not line.strip():
            continue
        match = KEY_VALUE_RE.match(line)
        if match and match.group(3) == "path":
            rel = clean_scalar(match.group(4))
            if rel and not rel.startswith("${"):
                paths.append((ROOT / rel).resolve())
    return paths


def collect_enabled_targets(
    kustomization_path: pathlib.Path,
    visited_dirs: set[pathlib.Path],
    visited_files: set[pathlib.Path],
    enabled_files: set[pathlib.Path],
    enabled_dirs: set[pathlib.Path],
) -> None:
    """从根 kustomization.yaml 递归收集启用的清单文件与目录。"""
    kustomization_path = kustomization_path.resolve()
    base_dir = kustomization_path.parent
    if base_dir in visited_dirs:
        return
    visited_dirs.add(base_dir)
    enabled_dirs.add(base_dir)

    for entry in parse_kustomization_resources(kustomization_path):
        target = (base_dir / entry).resolve()
        if not target.exists():
            continue
        if target.is_dir():
            sub_kustomization = target / "kustomization.yaml"
            if sub_kustomization.is_file():
                collect_enabled_targets(
                    sub_kustomization,
                    visited_dirs,
                    visited_files,
                    enabled_files,
                    enabled_dirs,
                )
            else:
                enabled_dirs.add(target)
                for yml in sorted(target.rglob("*.yaml")) + sorted(target.rglob("*.yml")):
                    enabled_files.add(yml.resolve())
        elif target.is_file():
            if target in visited_files:
                continue
            visited_files.add(target)
            if target.name == "ks.yaml" or target.name.endswith(".ks.yaml"):
                for ks_dir in parse_ks_paths(target):
                    if not ks_dir.exists() or not ks_dir.is_dir():
                        continue
                    sub_kustomization = ks_dir / "kustomization.yaml"
                    if sub_kustomization.is_file():
                        collect_enabled_targets(
                            sub_kustomization,
                            visited_dirs,
                            visited_files,
                            enabled_files,
                            enabled_dirs,
                        )
                    else:
                        enabled_dirs.add(ks_dir)
                        for yml in sorted(ks_dir.rglob("*.yaml")) + sorted(ks_dir.rglob("*.yml")):
                            enabled_files.add(yml.resolve())
            elif target.suffix in (".yaml", ".yml"):
                enabled_files.add(target)

    # 包含当前启用目录下的辅助 YAML（如 configMapGenerator 引用的 values.yaml）
    for sibling in sorted(base_dir.iterdir()):
        if sibling.is_file() and sibling.suffix in (".yaml", ".yml"):
            if sibling.name != "kustomization.yaml" and not sibling.name.endswith("ks.yaml"):
                enabled_files.add(sibling.resolve())


def build_enabled_index() -> tuple[set[pathlib.Path], set[pathlib.Path]]:
    """构建当前仓库启用的文件集合与目录集合。"""
    visited_dirs: set[pathlib.Path] = set()
    visited_files: set[pathlib.Path] = set()
    enabled_files: set[pathlib.Path] = set()
    enabled_dirs: set[pathlib.Path] = set()
    if ROOT_KUSTOMIZATION.is_file():
        collect_enabled_targets(
            ROOT_KUSTOMIZATION,
            visited_dirs,
            visited_files,
            enabled_files,
            enabled_dirs,
        )
    return enabled_files, enabled_dirs


def flush_block(block: dict[str, str], images: set[str]) -> None:
    """将完整的 repository+tag(+digest) 块转换为镜像引用。"""
    repo = block.get("repository", "")
    tag = block.get("tag", "")
    digest = block.get("digest", "")
    if not (is_valid_token(repo) and is_valid_token(tag)):
        return
    if "@" in tag:
        images.add(f"{repo}:{tag}")
    elif is_valid_token(digest):
        images.add(f"{repo}:{tag}@{digest}")
    else:
        images.add(f"{repo}:{tag}")


def extract_images_from_file(path: pathlib.Path) -> set[str]:
    """从单个 YAML 文件提取容器镜像引用。"""
    images: set[str] = set()
    blocks: dict[int, dict[str, str]] = {}

    def flush_ge(threshold: int) -> None:
        for lvl in sorted([k for k in blocks if k >= threshold], reverse=True):
            flush_block(blocks.pop(lvl), images)

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = strip_yaml_comment(raw_line).rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "---":
            flush_ge(0)
            continue

        kv = KEY_VALUE_RE.match(line)
        if not kv:
            list_m = LIST_ITEM_RE.match(line)
            if list_m:
                flush_ge(len(list_m.group(1)))
            else:
                indent = len(line) - len(line.lstrip(" "))
                flush_ge(indent + 1)
            continue

        leading_spaces = len(kv.group(1))
        has_dash = kv.group(2) is not None
        key = kv.group(3)
        val = clean_scalar(kv.group(4))

        if has_dash:
            flush_ge(leading_spaces)
            key_indent = leading_spaces + len(kv.group(2) or "")
        else:
            flush_ge(leading_spaces + 1)
            key_indent = leading_spaces

        if key == "image":
            if is_valid_token(val) and ":" in val and not val.endswith(":"):
                images.add(val)
        elif key in ("repository", "tag", "digest"):
            block = blocks.setdefault(key_indent, {})
            if key in block:
                flush_block(block, images)
                block.clear()
            if val:
                block[key] = val

    flush_ge(0)
    return images


def resolve_files_mode(paths: list[str]) -> list[pathlib.Path]:
    """过滤 --files 参数，仅保留启用范围内位于 k8s/apps/ 的 YAML 文件。"""
    enabled_files, enabled_dirs = build_enabled_index()
    selected: list[pathlib.Path] = []
    apps_root_resolved = APPS_ROOT.resolve()

    for raw in paths:
        raw = raw.strip()
        if not raw:
            continue
        candidate = pathlib.Path(raw)
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        candidate = candidate.resolve()
        if not candidate.is_file() or candidate.suffix not in (".yaml", ".yml"):
            continue
        try:
            candidate.relative_to(apps_root_resolved)
        except ValueError:
            continue
        if candidate in enabled_files or candidate.parent in enabled_dirs:
            selected.append(candidate)

    return sorted(set(selected))


def main() -> int:
    parser = argparse.ArgumentParser(description="从启用的 k8s/apps 清单提取容器镜像。")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="提取全部启用应用的镜像")
    group.add_argument("--files", nargs="*", help="仅从指定的改动文件中提取镜像")
    group.add_argument("--stdin", action="store_true", help="从 stdin 读取换行分隔的文件路径")
    args = parser.parse_args()

    if args.all:
        enabled_files, _ = build_enabled_index()
        targets = sorted(enabled_files)
    elif args.stdin:
        targets = resolve_files_mode(sys.stdin.read().splitlines())
    else:
        targets = resolve_files_mode(args.files or [])

    images: set[str] = set()
    for target in targets:
        images.update(extract_images_from_file(target))

    for image in sorted(images):
        print(image)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
