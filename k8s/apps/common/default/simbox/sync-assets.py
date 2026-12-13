#!/usr/bin/env python3
"""Sync local macOS Xcode simulator parts and iOS 27.x runtime into simbox-0 PVC."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

KUBECTL_BASE = ["kubectl", "--context", "home", "-n", "default"]
POD = "simbox-0"
RUNTIMES_ROOT = "/data/simbox/xdg/data/x86sim/runtimes"

UNPACK_RUNTIME_SH = """
set -eu
dst="$1"
bundle="$2"
runtimes="$dst.tmp/extracted/Library/Developer/CoreSimulator/Profiles/Runtimes"
trap 'rm -rf "$dst.tmp"' EXIT
rm -rf "$dst.tmp"
mkdir -p "$runtimes"
tar -xzf - -C "$runtimes"
mkdir -p "$runtimes/$bundle/Contents/Resources/RuntimeRoot/private/var/db/modelmanagerd"
ln -s "extracted/Library/Developer/CoreSimulator/Profiles/Runtimes/$bundle/Contents/Resources/RuntimeRoot" "$dst.tmp/RuntimeRoot"
rm -rf "$dst"
mv "$dst.tmp" "$dst"
""".strip()

FIX_SYMLINKS_PY = """
import os, sys
root = sys.argv[1]
for dp, dn, fn in os.walk(root):
    for name in dn + fn:
        p = os.path.join(dp, name)
        if os.path.islink(p):
            t = os.readlink(p)
            if t.startswith("/"):
                rel = os.path.relpath(root, dp)
                os.unlink(p)
                os.symlink(os.path.normpath(os.path.join(rel, t.lstrip("/"))), p)
""".strip()


def pod_exec(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*KUBECTL_BASE, "exec", POD, "--", *args],
        text=True,
        check=check,
    )


def pod_path_exists(expr: str) -> bool:
    res = subprocess.run(
        [*KUBECTL_BASE, "exec", POD, "--", "sh", "-c", expr],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def sync_applesim(*, force: bool, dry_run: bool) -> None:
    if not force and pod_path_exists('test -f "$XDG_DATA_HOME/x86sim/applesim/stamp.json"'):
        print("applesim 已存在，跳过（强制重传请加 FORCE=1）")
        return

    dev_dir = subprocess.check_output(["xcode-select", "-p"], text=True).strip()
    pkg = Path(dev_dir.removesuffix("/Developer")) / "Resources/Packages/XcodeSystemResources.pkg"
    if not pkg.is_file():
        raise SystemExit(f"未找到 XcodeSystemResources.pkg: {pkg}")

    print(f"==> 同步 applesim: {pkg}")
    if dry_run:
        return

    remote_pkg = "/tmp/XcodeSystemResources.pkg"
    subprocess.run([*KUBECTL_BASE, "cp", str(pkg), f"{POD}:{remote_pkg}"], check=True)
    try:
        pod_exec(["sh", "-eu", "-c", '"$SIMBOX_X86SIM_BIN" ctl xip applesim "$1"', "_", remote_pkg])
    finally:
        subprocess.run([*KUBECTL_BASE, "exec", POD, "--", "rm", "-f", remote_pkg], check=False)


def select_runtime(build: str | None) -> dict:
    raw = subprocess.check_output(["xcrun", "simctl", "runtime", "list", "-j"], text=True)
    items = [
        rt
        for rt in json.loads(raw).values()
        if rt.get("platformIdentifier") == "com.apple.platform.iphonesimulator"
        and rt.get("state") == "Ready"
        and "arm64" in rt.get("supportedArchitectures", [])
        and str(rt.get("version", "")).startswith("27.")
    ]
    if not items:
        raise SystemExit("本机未找到 Ready 状态的 iOS 27.x arm64 Runtime，请先运行: xcodebuild -downloadPlatform iOS")

    if build:
        matched = [rt for rt in items if rt.get("build") == build]
        if not matched:
            avail = ", ".join(f"{rt['version']} ({rt['build']})" for rt in items)
            raise SystemExit(f"未找到 build={build} 的本机 Runtime；可用: {avail}")
        return matched[0]

    if len(items) == 1:
        return items[0]

    avail = "\n".join(f"  - BUILD={rt['build']} (iOS {rt['version']})" for rt in items)
    raise SystemExit(f"本机存在多个 iOS 27.x Runtime，请显式传参 BUILD=<build>:\n{avail}")


def sync_runtime(runtime: dict, *, force: bool, dry_run: bool) -> None:
    version = runtime["version"]
    build = runtime["build"]
    bundle = Path(runtime["runtimeBundlePath"])
    if not bundle.is_dir():
        raise SystemExit(f"本机 Runtime 挂载目录不存在: {bundle}")

    dst = f"{RUNTIMES_ROOT}/ios-{version}-{build}-arm64"
    runtime_root = (
        f"{dst}/extracted/Library/Developer/CoreSimulator/Profiles/Runtimes/"
        f"{bundle.name}/Contents/Resources/RuntimeRoot"
    )
    cache = f"{runtime_root}/System/Library/Caches/com.apple.dyld/dyld_sim_shared_cache_arm64"
    if not force and pod_path_exists(f'test -f "{cache}"'):
        print(f"Runtime iOS {version} ({build}) 已存在，跳过（强制重传请加 FORCE=1）")
        return

    print(f"==> 同步 iOS {version} ({build}): {bundle} -> {dst}")
    if dry_run:
        return

    # 跳过仅 _modelmanagerd 可读的空目录，其余按流经 gzip 管道直落 PVC（绕开 2Gi /tmp 限制）
    tar_proc = subprocess.Popen(
        [
            "tar",
            "--disable-copyfile",
            "--no-xattrs",
            "--exclude=*/private/var/db/modelmanagerd",
            "-C",
            str(bundle.parent),
            "-cf",
            "-",
            bundle.name,
        ],
        stdout=subprocess.PIPE,
    )
    gzip_proc = subprocess.Popen(["gzip", "-1"], stdin=tar_proc.stdout, stdout=subprocess.PIPE)
    assert tar_proc.stdout is not None
    tar_proc.stdout.close()

    unpack_proc = subprocess.Popen(
        [*KUBECTL_BASE, "exec", "-i", POD, "--", "sh", "-eu", "-c", UNPACK_RUNTIME_SH, "_", dst, bundle.name],
        stdin=gzip_proc.stdout,
    )
    assert gzip_proc.stdout is not None
    gzip_proc.stdout.close()

    unpack_rc = unpack_proc.wait()
    gzip_rc = gzip_proc.wait()
    tar_rc = tar_proc.wait()
    if tar_rc != 0 or gzip_rc != 0 or unpack_rc != 0:
        raise SystemExit(f"流式传输失败 (tar={tar_rc}, gzip={gzip_rc}, unpack={unpack_rc})")

    # Apple cryptex 挂载目录含绝对路径符号链接，需转为相对 RuntimeRoot 的链接才能在容器内生效
    print("==> 修正容器 Runtime 绝对符号链接")
    pod_exec(["python3", "-c", FIX_SYMLINKS_PY, runtime_root])


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync local Xcode assets and iOS 27.x runtime into simbox-0.")
    parser.add_argument("--build", default="", help="Target iOS runtime build")
    parser.add_argument("--force", action="store_true", help="Overwrite existing assets in PVC")
    parser.add_argument("--dry-run", action="store_true", help="Resolve paths and print plan without modifying PVC")
    args = parser.parse_args()

    os.environ.setdefault("KUBECONFIG", str(Path.home() / ".kube/home-ops.yaml"))
    sync_applesim(force=args.force, dry_run=args.dry_run)
    runtime = select_runtime(args.build.strip() or None)
    sync_runtime(runtime, force=args.force, dry_run=args.dry_run)
    if not args.dry_run:
        pod_exec(["simbox", "native", "status"], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
