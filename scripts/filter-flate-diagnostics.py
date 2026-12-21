#!/usr/bin/env python3
"""提取 flate stderr 中的诊断条目，并排除已知误报。"""

from __future__ import annotations

import pathlib
import sys

DIAGNOSTIC_TAGS = ("[StaleValues]", "[ConflictingProducers]")
FLUX_SYSTEM_KS = "Kustomization.kustomize.toolkit.fluxcd.io/flux-system/flux-system"
HOME_CONFLICT_DETAIL = f'entry path "k8s/clusters/home", {FLUX_SYSTEM_KS}'

# (首行前缀或完整首行, 精确明细行列表；明细为 None 表示不限明细)
IGNORED: list[tuple[str, list[str] | None]] = [
    # fluent-bit 配置经 tpl 引用 .Values.logLevel，flate 静态分析看不到
    ("[StaleValues] HelmRelease observability/fluent-bit:", None),
    # flate 0.8.2 在 k8s/clusters/home/kustomization.yaml 与含变量的 sync.path 共存时的误报
    (
        f"[ConflictingProducers] Kustomization flux-system/apps: conflicting producers; using {FLUX_SYSTEM_KS}",
        [HOME_CONFLICT_DETAIL],
    ),
    (
        f"[ConflictingProducers] Kustomization flux-system/flux-repositories: conflicting producers; using {FLUX_SYSTEM_KS}",
        [HOME_CONFLICT_DETAIL],
    ),
]


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def is_ignored(header: str, details: list[str]) -> bool:
    h = header.strip()
    ds = [line.strip() for line in details]
    for prefix, expected in IGNORED:
        if expected is None and h.startswith(prefix):
            return True
        if expected is not None and h == prefix and ds == expected:
            return True
    return False


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("用法: filter-flate-diagnostics.py <flate.log>")

    lines = pathlib.Path(sys.argv[1]).read_text().splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith(DIAGNOSTIC_TAGS):
            i += 1
            continue

        header = lines[i]
        header_indent = indent_of(header)
        j = i + 1
        while j < len(lines) and lines[j].strip() and indent_of(lines[j]) > header_indent:
            j += 1

        details = lines[i + 1 : j]
        if not is_ignored(header, details):
            print(header)
            for line in details:
                print(line)
        i = j


if __name__ == "__main__":
    main()
