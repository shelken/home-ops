#!/usr/bin/env bash
set -euo pipefail

tool="${1:?usage: mise-version.sh <tool> [mise.toml]}"
file="${2:-mise.toml}"
escaped="$(printf '%s' "$tool" | sed 's/[.[\*^$\/]/\\&/g')"
version="$(sed -n -E "s/^\"?${escaped}\"? = \"([^\"]+)\".*/\\1/p" "$file" | head -n 1)"
[ -n "$version" ] || { echo "mise.toml 中未找到工具版本: $tool" >&2; exit 1; }
printf '%s\n' "$version"
