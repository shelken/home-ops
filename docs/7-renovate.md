# Renovate 自动化升级

Renovate 自动化升级由 GitHub Actions 驱动，配置文件位于 [`.renovaterc.json5`](../.renovaterc.json5)，分组与规则位于 [`.renovate/`](../.renovate/)

启用或禁用 `k8s/apps/common/` 下的应用时，同步维护 `.renovate/packageRules.json5` 中的 `Disabled Packages`（详见 [`CODING_STANDARDS.md`](../CODING_STANDARDS.md)）
