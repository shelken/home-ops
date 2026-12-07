#!/usr/bin/env python3
"""渲染模板中的 BWS 占位符，裸写或 {{bws://...}} 包裹均可。

来源:
  bws://<name>[/<json_key>]  Bitwarden Secrets Manager，调用 bws，
                            需要环境变量 BWS_ACCESS_TOKEN、BWS_PROJECT_ID

用法:
  secret-inject.py print <file>    # 渲染到 stdout（管道场景，如 kubectl apply）

同一批文件中每个引用只获取一次，bws 整个项目只调用一次 secret list；
无占位符的模板静默原样输出。日志全部走 stderr，stdout 只有渲染结果，任何日志都不含 secret 值。
"""

import json
import os
import re
import subprocess
import sys
from functools import cache
from pathlib import Path
from typing import NoReturn


def die(msg: str) -> NoReturn:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd: list[str], what: str) -> str:
    try:
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    except FileNotFoundError:
        die(f"'{cmd[0]}' 未安装或不在 PATH 中")
    except subprocess.CalledProcessError as e:
        die(f"{what} 失败: {e.stderr.strip()}")


@cache
def bws_secrets() -> dict[str, list[str]]:
    """整个项目只列一次；同名 secret 在 BWS 中合法，所以每个名字保留全部值。"""
    hints = {
        "BWS_ACCESS_TOKEN": "机器账号访问令牌，在 shell 里 export，不进仓库",
        "BWS_PROJECT_ID": "BWS 项目 ID，在仓库目录内由 mise.toml 的 [env] 提供，需激活 mise",
    }
    if missing := [name for name in hints if not os.environ.get(name)]:
        die(
            "缺少环境变量:\n"
            + "\n".join(f"  {name}  {hints[name]}" for name in missing)
        )
    project = os.environ["BWS_PROJECT_ID"]
    print("获取: bws secret list", file=sys.stderr)
    out = run(["bws", "secret", "list", project, "-o", "json"], "bws 获取 secret 列表")
    try:
        items = json.loads(out)
    except json.JSONDecodeError as e:
        die(f"bws secret list 输出不是合法 JSON: {e}")
    secrets: dict[str, list[str]] = {}
    for item in items:
        secrets.setdefault(item["key"], []).append(item["value"])
    return secrets


def fetch_bws(name: str) -> str:
    matches = bws_secrets().get(name)
    if not matches:
        die(f"BWS 项目中找不到名为 {name} 的 secret")
    if len(matches) > 1:
        die(f"BWS 项目中有 {len(matches)} 个同名 secret: {name}，请先去重")
    return matches[0]


# 优先匹配包裹形式，避免裸匹配提前截断；路径中允许 ${ENV_VAR} 占位符。
PLACEHOLDER = re.compile(
    r"\{\{(bws://[^{}]+)\}\}|(bws://(?:[A-Za-z0-9._/-]|\$\{[A-Za-z0-9_]+\})+)"
)
ENV_VAR = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


def expand_env(ref: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        val = os.environ.get(name)
        if not val:
            die(f"引用 {ref} 缺少环境变量 {name}")
        return val

    return ENV_VAR.sub(_replace, ref)


def extract_json_key(label: str, value: str, json_key: str) -> str:
    try:
        data = json.loads(value)
    except json.JSONDecodeError as e:
        die(f"{label} 不是合法 JSON，无法取键 {json_key}: {e}")
    if not isinstance(data, dict) or json_key not in data:
        die(f"{label} 中不存在键 {json_key}")
    value = data[json_key]
    # 值为 null 时若静默写出 "null"，产物看似合法但配置错误，且不会中止
    if value is None:
        die(f"{label} 的键 {json_key} 值为 null")
    # 与 jq -r 行为一致：非字符串 JSON 值原样序列化
    if not isinstance(value, str):
        value = json.dumps(value)
    return value


def resolve(ref: str) -> str:
    ref = expand_env(ref)
    name, separator, json_key = ref.removeprefix("bws://").partition("/")
    value = fetch_bws(name)
    if not separator:
        return value
    return extract_json_key(f"bws://{name}", value, json_key)


def render_text(text: str) -> str:
    return PLACEHOLDER.sub(lambda m: resolve(m.group(1) or m.group(2)), text)


def main():
    args = sys.argv[1:]
    if len(args) != 2 or args[0] != "print":
        die(f"用法: {sys.argv[0]} print <file>")
    path = Path(args[1])
    if not path.is_file():
        die(f"文件不存在: {path}")
    sys.stdout.write(render_text(path.read_text()))


if __name__ == "__main__":
    main()
