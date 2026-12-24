package main

import rego.v1

digest_re := `@sha256:[0-9a-f]{64}$`

is_dynamic(s) if {
	startswith(s, "$")
}

is_dynamic(s) if {
	startswith(s, "{")
}

# 规则 #2：镜像必须固定完整 64 位 @sha256: digest（对象与字符串形式，含停用应用）
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, img])
	path[count(path) - 1] == "image"
	is_object(img)
	repo := sprintf("%v", [object.get(img, "repository", "")])
	tag := sprintf("%v", [object.get(img, "tag", "")])
	repo != ""
	tag != ""
	not is_dynamic(tag)
	not regex.match(digest_re, tag)
	not regex.match(`^sha256:[0-9a-f]{64}$`, sprintf("%v", [object.get(img, "digest", "")]))
	msg := sprintf("[image-digest] %s: %s:%s 缺少完整 @sha256: digest", [item.path, repo, tag])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, img])
	path[count(path) - 1] == "image"
	is_string(img)
	img != ""
	not is_dynamic(img)
	not regex.match(digest_re, img)
	msg := sprintf("[image-digest] %s: %s 缺少完整 @sha256: digest", [item.path, img])
}

# 规则 #3：secretRef / secretKeyRef 应声明有效 Reloader 注解（仅查 env，跳过证书卷）
reloader_keys := {"annotations", "podAnnotations", "deployAnnotations"}

ann_reloads(ann, sname) if {
	sprintf("%v", [object.get(ann, "reloader.stakater.com/auto", false)]) == "true"
}

ann_reloads(ann, sname) if {
	raw := object.get(ann, "secret.reloader.stakater.com/reload", "")
	is_string(raw)
	raw != ""
	is_dynamic(sname)
}

ann_reloads(ann, sname) if {
	raw := object.get(ann, "secret.reloader.stakater.com/reload", "")
	is_string(raw)
	some entry in split(raw, ",")
	trim_space(entry) == sname
}

ctrl_reloads(ctrl, sname) if {
	ann_reloads(object.get(ctrl, "annotations", {}), sname)
}

ctrl_reloads(ctrl, sname) if {
	ann_reloads(object.get(object.get(ctrl, "pod", {}), "annotations", {}), sname)
}

doc_reloads(doc, sname) if {
	walk(doc, [path, obj])
	path[count(path) - 1] in reloader_keys
	is_object(obj)
	ann_reloads(obj, sname)
}

secret_env(path, v) := sprintf("%v", [v.name]) if {
	path[count(path) - 1] in {"secretRef", "secretKeyRef"}
	is_object(v)
	object.get(v, "name", "") != ""
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	ctrls := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "controllers", null)
	is_object(ctrls)
	some cname, ctrl in ctrls
	walk(ctrl, [path, v])
	sname := secret_env(path, v)
	not ctrl_reloads(ctrl, sname)
	msg := sprintf("[secret-reloader] %s (controller=%s): 引用了 Secret %s 但未声明有效的 Reloader 注解", [item.path, cname, sname])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	not is_object(object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "controllers", null))
	walk(item.contents, [path, v])
	sname := secret_env(path, v)
	not doc_reloads(item.contents, sname)
	msg := sprintf("[secret-reloader] %s: 引用了 Secret %s 但未声明有效的 Reloader 注解", [item.path, sname])
}

# 规则 #4：独立 chartRef 的 HelmRelease 应显式设置 install.remediation.retries 与 upgrade.cleanupOnFail
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	spec := object.get(item.contents, "spec", {})
	object.get(spec, "chartRef", null) != null
	object.get(object.get(object.get(spec, "install", {}), "remediation", {}), "retries", null) == null
	msg := sprintf("[remediation] %s: 缺少 spec.install.remediation.retries", [item.path])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	spec := object.get(item.contents, "spec", {})
	object.get(spec, "chartRef", null) != null
	object.get(object.get(spec, "upgrade", {}), "cleanupOnFail", null) == null
	msg := sprintf("[remediation] %s: 缺少 spec.upgrade.cleanupOnFail", [item.path])
}

# 规则 #6：HelmRelease / ExternalSecret 不应硬编码 metadata.namespace
warn contains msg if {
	item := input[_]
	item.contents.kind in {"HelmRelease", "ExternalSecret"}
	ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	ns != ""
	msg := sprintf("[hardcoded-namespace] %s: %s 硬编码了 metadata.namespace=%s", [item.path, item.contents.kind, ns])
}
