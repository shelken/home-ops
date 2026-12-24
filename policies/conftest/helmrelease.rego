package main

import rego.v1

# 规则 #2：HelmRelease 中的镜像 tag 必须固定 @sha256: digest（含停用应用）
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, img])
	path[count(path) - 1] == "image"
	is_object(img)
	repo := object.get(img, "repository", "")
	tag := sprintf("%v", [object.get(img, "tag", "")])
	repo != ""
	tag != ""
	not startswith(tag, "$")
	not startswith(tag, "{")
	not contains(tag, "@sha256:")
	msg := sprintf("[image-digest] %s: %s:%s 缺少 @sha256: digest", [item.path, repo, tag])
}

# 规则 #3：引用 Secret 的 HelmRelease 应配置 Stakater Reloader 注解
reloader_annotation_keys := {"annotations", "podAnnotations", "deployAnnotations"}

has_reloader(doc) if {
	walk(doc, [path, obj])
	path[count(path) - 1] in reloader_annotation_keys
	is_object(obj)
	some k
	obj[k]
	startswith(k, "reloader.stakater.com/")
}

has_reloader(doc) if {
	walk(doc, [path, obj])
	path[count(path) - 1] in reloader_annotation_keys
	is_object(obj)
	some k
	obj[k]
	contains(k, ".reloader.stakater.com/reload")
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, _])
	path[count(path) - 1] in {"secretRef", "secretKeyRef"}
	not has_reloader(item.contents)
	msg := sprintf("[secret-reloader] %s: 引用了 Secret 但未声明 reloader.stakater.com/* 注解", [item.path])
}

# 规则 #4：独立声明 chartRef 的 HelmRelease 应显式设置 install.remediation.retries 与 upgrade.cleanupOnFail
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	spec := object.get(item.contents, "spec", {})
	object.get(spec, "chartRef", null) != null
	retries := object.get(object.get(object.get(spec, "install", {}), "remediation", {}), "retries", null)
	retries == null
	msg := sprintf("[remediation] %s: 缺少 spec.install.remediation.retries", [item.path])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	spec := object.get(item.contents, "spec", {})
	object.get(spec, "chartRef", null) != null
	cleanup := object.get(object.get(spec, "upgrade", {}), "cleanupOnFail", null)
	cleanup == null
	msg := sprintf("[remediation] %s: 缺少 spec.upgrade.cleanupOnFail", [item.path])
}

# 规则 #6：HelmRelease / ExternalSecret 不应硬编码 metadata.namespace（统一由 ks.yaml 的 targetNamespace 驱动）
warn contains msg if {
	item := input[_]
	item.contents.kind in {"HelmRelease", "ExternalSecret"}
	ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	ns != ""
	msg := sprintf("[hardcoded-namespace] %s: %s 硬编码了 metadata.namespace=%s", [item.path, item.contents.kind, ns])
}
