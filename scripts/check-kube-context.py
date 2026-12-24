#!/usr/bin/env python3
"""校验 Taskfile 与脚本中的 kubectl/flux/helm/helmfile 调用均显式指定 --context 或 --kube-context。"""

from __future__ import annotations

import pathlib
import re
import sys

CLI_RE = re.compile(r"(?<![-./=\w:])(kubectl|flux|helm|helmfile)(?![-\w])")
CTX_RE = re.compile(r"--(?:kube-)?context(?:\s|=)")
IGNORE_RE = re.compile(r"\bcommand\s+-v\s+(?:kubectl|flux|helm|helmfile)\b|^\s*(?:echo|printf)\b|^\s*flux:\s")


def iter_commands(path: pathlib.Path) -> list[tuple[int, str]]:
    lines = path.read_text(errors="ignore").splitlines()
    joined: list[tuple[int, str]] = []
    buf = ""
    start = 0
    for idx, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            if buf:
                joined.append((start, buf))
                buf = ""
            continue
        if not buf:
            start = idx
        if stripped.endswith("\\"):
            buf += " " + stripped[:-1]
            continue
        buf += " " + stripped
        joined.append((start, buf.strip()))
        buf = ""
    if buf:
        joined.append((start, buf.strip()))
    return joined


def check_file(path: pathlib.Path) -> list[str]:
    if path.suffix in {".md", ".py"}:
        return []
    errors: list[str] = []
    for lineno, cmd in iter_commands(path):
        if not CLI_RE.search(cmd) or IGNORE_RE.search(cmd):
            continue
        if re.search(r"\bhelmfile\b.*\btemplate\b", cmd):
            continue
        if not CTX_RE.search(cmd):
            errors.append(f"{path}:{lineno}: {cmd}")
    return errors


def main() -> int:
    errors = [err for arg in sys.argv[1:] for err in check_file(pathlib.Path(arg))]
    if errors:
        sys.stderr.write("以下命令缺少 --context 或 --kube-context：\n")
        sys.stderr.write("\n".join(errors) + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
