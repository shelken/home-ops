#!/usr/bin/env python3
"""并行调用 Grype 扫描 stdin 传入的 `image\\tnamespace[\\tos]` 列表，输出 Markdown 摘要并可选生成 SARIF。"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

SEV_RANK = {"Critical": 0, "High": 1}
SEV_SCORE = {"Critical": "9.5", "High": "7.5", "Medium": "5.0", "Low": "3.0"}


def docker_grype(grype_image: str, cache_dir: str, args: list[str], auto_update: bool = False) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="grype-") as tmp_dir:
        cmd = [
            "docker", "run", "--rm",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{tmp_dir}:/tmp",
            "-e", "HOME=/tmp",
            "-v", f"{cache_dir}:/cache",
            "-e", "GRYPE_DB_CACHE_DIR=/cache",
            "-e", f"GRYPE_DB_AUTO_UPDATE={'true' if auto_update else 'false'}",
            grype_image, *args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, check=False)


def scan_one(grype_image: str, cache_dir: str, image: str, ns: str) -> tuple[str, str, list[dict] | None]:
    res = docker_grype(grype_image, cache_dir, [image, "-o", "json"])
    if res.returncode != 0:
        detail = next((line.strip() for line in res.stderr.splitlines() if line.strip()), f"exit {res.returncode}")
        sys.stderr.write(f"::warning::Failed to scan image {image}: {detail}\n")
        return image, ns, None
    try:
        return image, ns, json.loads(res.stdout).get("matches") or []
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"::warning::Invalid Grype JSON output for {image}: {exc}\n")
        return image, ns, None


def parse_findings(scan_results: list[tuple[str, str, list[dict] | None]]) -> tuple[list[dict], list[str]]:
    findings: list[dict] = []
    seen: set[tuple[str, ...]] = set()
    failures: list[str] = []

    for image, ns, matches in scan_results:
        if matches is None:
            failures.append(image)
            continue
        for match in matches:
            vuln = match.get("vulnerability") or {}
            art = match.get("artifact") or {}
            sev = vuln.get("severity") or "Unknown"
            is_kev = bool(vuln.get("knownExploited") or vuln.get("known_exploited"))
            has_fix = (vuln.get("fix") or {}).get("state") == "fixed"
            if not is_kev and not (sev in SEV_RANK and has_fix):
                continue

            cve = vuln.get("id") or "-"
            pkg = art.get("name") or "-"
            installed = art.get("version") or "-"
            fixed = ", ".join((vuln.get("fix") or {}).get("versions") or []) or "-"
            key = (image, pkg, installed, fixed, sev, cve)
            if key in seen:
                continue
            seen.add(key)

            epss_list = vuln.get("epss") or []
            score = epss_list[0].get("epss") if epss_list and isinstance(epss_list[0], dict) else None
            findings.append({
                "image": image,
                "ns": ns,
                "pkg": pkg,
                "installed": installed,
                "fixed": fixed,
                "sev": sev,
                "kev": is_kev,
                "epss": f"{score:.4f}" if isinstance(score, (int, float)) else "-",
                "cve": cve,
                "desc": (vuln.get("description") or f"{cve} ({sev})").strip()[:1000],
                "url": vuln.get("dataSource") or "",
            })

    findings.sort(key=lambda r: (0 if r["kev"] else 1, SEV_RANK.get(r["sev"], 2), r["image"], r["cve"]))
    return findings, sorted(failures)


def partition_targets(lines: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    by_image: dict[str, list[tuple[str, str]]] = {}
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        img = parts[0]
        ns = parts[1]
        target_os = (parts[2] if len(parts) >= 3 and parts[2] else "linux").lower()
        by_image.setdefault(img, []).append((ns, target_os))

    linux_targets: list[tuple[str, str]] = []
    skipped_platform: list[str] = []
    for img in sorted(by_image):
        entries = by_image[img]
        linux_ns = next((ns for ns, target_os in entries if target_os == "linux"), None)
        if linux_ns is not None:
            linux_targets.append((img, linux_ns))
        else:
            oses = "/".join(sorted({target_os for _, target_os in entries}))
            skipped_platform.append(f"{img} ({oses})")
    return linux_targets, skipped_platform


def render_markdown(
    title: str,
    findings: list[dict],
    failures: list[str],
    skipped_platform: list[str] | None = None,
) -> str:
    kev_count = sum(1 for r in findings if r["kev"])
    lines = [f"### {title}", ""]
    if findings:
        lines += [
            f"Found **{len(findings)}** fixable Critical/High or KEV finding(s) (KEV: **{kev_count}**).",
            "",
            "| Image | Package | Installed | Fixed | Severity | KEV | EPSS | CVE |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
            *(
                f"| `{r['image']}` | `{r['pkg']}` | `{r['installed']}` | `{r['fixed']}` "
                f"| {r['sev']} | {'YES' if r['kev'] else 'no'} | {r['epss']} | {r['cve']} |"
                for r in findings
            ),
        ]
    else:
        lines.append("No fixable Critical/High or CISA KEV findings in the scanned images.")
    if skipped_platform:
        lines += [
            "",
            f"Ignored **{len(skipped_platform)}** non-Linux image(s): "
            + ", ".join(f"`{i}`" for i in skipped_platform),
        ]
    if failures:
        lines += ["", f"Failed to scan **{len(failures)}** image(s): " + ", ".join(f"`{i}`" for i in failures)]
    return "\n".join(lines) + "\n"


def write_sarif(out_path: pathlib.Path, findings: list[dict]) -> None:
    rules: dict[str, dict] = {}
    results: list[dict] = []
    for r in findings:
        if not r["kev"] and r["sev"] != "Critical":
            continue
        cve = r["cve"]
        if cve not in rules:
            rule = {
                "id": cve,
                "name": cve,
                "shortDescription": {"text": f"{cve} ({r['sev']})"},
                "fullDescription": {"text": r["desc"]},
                "properties": {"security-severity": SEV_SCORE.get(r["sev"], "5.0"), "tags": ["security", "container-image"]},
            }
            if r["url"]:
                rule["helpUri"] = r["url"]
            rules[cve] = rule

        uri = f"k8s/apps/{r['ns']}/kustomization.yaml"
        if not pathlib.Path(uri).is_file():
            uri = "k8s/apps/kustomization.yaml"
        fingerprint = hashlib.sha256(f"{r['image']}|{r['pkg']}|{r['installed']}|{cve}".encode("utf-8")).hexdigest()
        results.append({
            "ruleId": cve,
            "level": "error" if r["sev"] in SEV_RANK else "warning",
            "message": {
                "text": (
                    f"Image {r['image']} contains {r['pkg']} {r['installed']} affected by {cve} "
                    f"(severity: {r['sev']}, fixed: {r['fixed']}, KEV: {'yes' if r['kev'] else 'no'}, EPSS: {r['epss']})."
                )
            },
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"}, "region": {"startLine": 1}}}],
            "partialFingerprints": {"grype/v1": fingerprint},
        })

    sarif = {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/sarif-2.1/schema/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": {"name": "Grype", "informationUri": "https://github.com/anchore/grype", "rules": list(rules.values())}}, "results": results}],
    }
    out_path.write_text(json.dumps(sarif, indent=2) + "\n", encoding="utf-8")


def update_db(grype_image: str, cache_dir: pathlib.Path) -> int:
    cache_dir.mkdir(parents=True, exist_ok=True)
    upd = docker_grype(grype_image, str(cache_dir), ["db", "update"], auto_update=True)
    if upd.returncode != 0:
        sys.stderr.write(upd.stderr)
    return upd.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="并行扫描容器镜像 CVE")
    parser.add_argument("--title")
    parser.add_argument("--sarif", type=pathlib.Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cache-dir", type=pathlib.Path, default=pathlib.Path.home() / ".cache" / "grype")
    parser.add_argument("--update-db-only", action="store_true", help="只更新漏洞库，不扫描镜像")
    args = parser.parse_args()

    grype_image = os.environ["GRYPE_IMAGE"]
    if args.update_db_only:
        return update_db(grype_image, args.cache_dir)
    if not args.title:
        parser.error("--title is required unless --update-db-only")

    raw_lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
    targets, skipped_platform = partition_targets(raw_lines)
    if not targets:
        if args.sarif:
            sys.stderr.write("::error::No Linux container images extracted; refusing to write empty SARIF.\n")
            return 1
        msg = f"### {args.title}\n\nNo new or updated Linux container images in rendered manifests.\n"
        if skipped_platform:
            msg += (
                f"\nIgnored **{len(skipped_platform)}** non-Linux image(s): "
                + ", ".join(f"`{i}`" for i in skipped_platform)
                + "\n"
            )
        sys.stdout.write(msg)
        return 0

    if rc := update_db(grype_image, args.cache_dir):
        return rc

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(scan_one, grype_image, str(args.cache_dir), img, ns) for img, ns in targets]
        scan_results = [f.result() for f in futs]

    findings, failures = parse_findings(scan_results)
    sys.stdout.write(render_markdown(args.title, findings, failures, skipped_platform))
    if args.sarif:
        if failures:
            sys.stderr.write(f"::error::Refusing to write SARIF because {len(failures)} image(s) failed to scan.\n")
            return 1
        write_sarif(args.sarif, findings)

    kev_count = sum(1 for r in findings if r["kev"])
    if kev_count:
        sys.stderr.write(f"::warning::Detected {kev_count} CISA KEV vulnerability(ies).\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
