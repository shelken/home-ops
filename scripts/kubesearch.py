#!/usr/bin/env python3
"""从 kubesearch.dev 轻量检索社区 HelmRelease 参考链接，按 star 降序分页输出。"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

BASE_URL = "https://kubesearch.dev"
CACHE_DIR = pathlib.Path(os.environ.get("XDG_CACHE_HOME", pathlib.Path.home() / ".cache")) / "home-ops-kubesearch"
CACHE_TTL = 24 * 3600
MAX_AUTO_SLUGS = 10

WINDOW_DATA_RE = re.compile(r'window\.__(APP|PAGE)_DATA__\s*=\s*"([^"]+)"')


def cache_path(name: str) -> pathlib.Path:
    return CACHE_DIR / name


def read_cache(path: pathlib.Path, refresh: bool) -> dict | None:
    if refresh or not path.exists():
        return None
    if time.time() - path.stat().st_mtime > CACHE_TTL:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write_cache(path: pathlib.Path, data: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "home-ops-kubesearch/1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def extract_window_json(html: str, kind: str) -> dict:
    for match in WINDOW_DATA_RE.finditer(html):
        if match.group(1) == kind:
            payload = gzip.decompress(base64.b64decode(match.group(2))).decode("utf-8")
            return json.loads(payload)
    raise RuntimeError(f"页面缺少 window.__{kind}_DATA__")


def load_index(refresh: bool) -> dict:
    path = cache_path("index.json")
    cached = read_cache(path, refresh)
    if cached is not None:
        return cached
    data = extract_window_json(fetch_text(f"{BASE_URL}/"), "APP")
    write_cache(path, data)
    return data


def load_slug_repos(slug: str, key_file_map: dict, refresh: bool) -> list[dict]:
    key = f"/hr/{slug}"
    shard = key_file_map.get(key)
    if shard is not None:
        path = cache_path(f"shard-{shard}.json")
        cached = read_cache(path, refresh)
        if cached is None:
            cached = json.loads(fetch_text(f"{BASE_URL}/hr/data-{shard}.json"))
            write_cache(path, cached)
        return cached.get(key, {}).get("repos", [])

    safe = slug.replace("/", "_")
    path = cache_path(f"page-{safe}.json")
    cached = read_cache(path, refresh)
    if cached is None:
        cached = extract_window_json(fetch_text(f"{BASE_URL}{key}"), "PAGE")
        write_cache(path, cached)
    return cached.get("repos", [])


def match_releases(releases: list, query: str, exact_slug: str | None) -> list[list]:
    if exact_slug:
        return [r for r in releases if r[3] == exact_slug]
    q = query.lower()
    hits = [r for r in releases if q in r[0].lower() or q in r[1].lower() or q in r[2].lower() or q in r[3].lower()]
    hits.sort(key=lambda r: (r[3].lower() != q, r[0].lower() != q, -(r[5] or 0), r[3]))
    return hits


def print_slug_list(hits: list[list], query: str) -> None:
    print(f"匹配到 {len(hits)} 个 HelmRelease slug（关键词：{query}）：")
    for r in hits[:20]:
        print(f"  {r[5]:>4}  {r[3]}")
    if len(hits) > 20:
        print(f"  ... 其余 {len(hits) - 20} 个已省略")
    print("请使用 --chart <slug> 精确查询，或缩小关键词。")


def sort_key(item: dict) -> tuple[int, int, str]:
    try:
        ts = int(item.get("timestamp") or 0)
    except ValueError:
        ts = 0
    return (-(item.get("stars") or 0), -ts, item.get("repo") or "")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="从 kubesearch.dev 搜索 HelmRelease 参考链接，按 star 降序输出。")
    parser.add_argument("query", nargs="?", default="", help="搜索关键词（匹配 release 名 / chart 名 / slug）")
    parser.add_argument("--chart", help="精确指定 /hr/<slug>")
    parser.add_argument("--page", type=int, default=1, help="页码（从 1 开始）")
    parser.add_argument("--limit", type=int, default=10, help="每页条数（默认 10）")
    parser.add_argument("--list", action="store_true", help="仅列出匹配的 slug，不拉取详情")
    parser.add_argument("--refresh", action="store_true", help="忽略本地缓存强制刷新")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.query and not args.chart:
        print("请提供搜索关键词或 --chart <slug>", file=sys.stderr)
        return 2
    if args.page < 1 or args.limit < 1:
        print("--page 和 --limit 必须为正整数", file=sys.stderr)
        return 2

    try:
        index = load_index(args.refresh)
    except (urllib.error.URLError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"加载 kubesearch 索引失败：{exc}", file=sys.stderr)
        return 1

    hits = match_releases(index.get("releases", []), args.query, args.chart)
    if not hits:
        print(f"未在 kubesearch.dev 找到匹配项：{args.chart or args.query}")
        return 1

    if args.list or (not args.chart and len(hits) > MAX_AUTO_SLUGS):
        print_slug_list(hits, args.query)
        return 0

    key_file_map = index.get("keyFileMap", {})
    seen_urls: set[str] = set()
    items: list[dict] = []
    for rel in hits:
        slug = rel[3]
        try:
            repos = load_slug_repos(slug, key_file_map, args.refresh)
        except (urllib.error.URLError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"警告：拉取 {slug} 失败：{exc}", file=sys.stderr)
            continue
        for entry in repos:
            url = entry.get("url")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            entry = dict(entry)
            entry["_slug"] = slug
            items.append(entry)

    items.sort(key=sort_key)
    total = len(items)
    if total == 0:
        print("命中 slug 下暂无参考链接。")
        return 1

    pages = (total + args.limit - 1) // args.limit
    start = (args.page - 1) * args.limit
    if start >= total:
        print(f"页码超出范围：共 {total} 条，{pages} 页。")
        return 2

    label = args.chart or args.query
    slug_note = f"{len(hits)} slug，" if len(hits) > 1 and not args.chart else ""
    list_hint = "，--list 看 slug" if len(hits) > 1 and not args.chart else ""
    print(f"{label}: {total} 条（{slug_note}第 {args.page}/{pages} 页{list_hint}）")

    for idx, entry in enumerate(items[start : start + args.limit], start=start + 1):
        stars = entry.get("stars") or 0
        version = entry.get("chart_version") or "-"
        print(f"{idx:>2}. ★{stars:<5} {version:<8} {entry['url']}")

    if args.page < pages:
        print(f"下一页：--page {args.page + 1}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
