import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# GitHub uses numeric severity bands, matching Grype's SARIF fallback values.
SEVERITY = {"Critical": 9, "High": 7, "Medium": 4, "Low": 1}


def scan(image):
    result = subprocess.run(
        [os.environ["GRYPE"], "--by-cve", "-o", "json", f"registry:{image}"],
        stdout=subprocess.PIPE,
        check=True,
    )
    matches = json.loads(result.stdout)["matches"]
    selected = []
    for match in matches:
        entry = finding(image, match)
        if entry:
            selected.append((match["vulnerability"]["id"], entry))
    return len(matches), selected


def finding(image, match):
    vuln = match["vulnerability"]
    metadata = [vuln, *(match.get("relatedVulnerabilities") or [])]
    kev = any(item.get("knownExploited") for item in metadata)
    epss = max((e["epss"] for item in metadata for e in item.get("epss", [])), default=0)
    severity = vuln.get("severity", "Unknown")
    fix = vuln["fix"]
    if not kev:
        if fix["state"] != "fixed" or not fix["versions"]:
            return None
        if severity != "Critical" and not (severity == "High" and epss >= 0.1):
            return None

    package = match["artifact"]
    versions = ", ".join(fix["versions"] or []) or "暂无修复版本"
    detail = f"{image} — {package['name']} {package['version']} → {versions}"
    if not kev and severity == "High":
        detail += f" (EPSS {epss:.1%})"
    return kev, SEVERITY.get(severity, 0), detail


def report(groups):
    rules, results = [], []
    for identifier, findings in sorted(groups.items()):
        priority = "P0 · KEV" if any(kev for kev, _, _ in findings) else "P1 · 有修复版本"
        score = max(score for _, score, _ in findings)
        title = f"{priority} · {identifier}"
        rules.append({
            "id": identifier,
            "shortDescription": {"text": title},
            "properties": {"tags": ["security"], "security-severity": f"{score}.0"},
        })
        details = sorted({detail for _, _, detail in findings})
        results.append({
            "ruleId": identifier,
            "level": "error",
            "message": {"text": "\n".join([title, *details])},
            "locations": [{"physicalLocation": {
                "artifactLocation": {"uri": "k8s/clusters/home/kustomization.yaml"}
            }}],
        })
    return {"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "Grype", "rules": rules}},
        "results": results,
    }]}


def main():
    images = json.loads(sys.argv[1])
    if not images:
        sys.exit("No images rendered")
    groups = defaultdict(set)
    total = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for count, selected in pool.map(scan, images):
            total += count
            for identifier, entry in selected:
                groups[identifier].add(entry)

    Path("home.sarif").write_text(json.dumps(report(groups)))
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"扫描 {len(images)} 个镜像，匹配 {total} 项，筛选去重后 {len(groups)} 条告警。", file=summary)


if __name__ == "__main__":
    main()
