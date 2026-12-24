package main

import rego.v1

digest_pattern := `@sha256:[0-9a-f]{64}$`

is_dynamic_value(s) if {
	startswith(s, "$")
}

is_dynamic_value(s) if {
	startswith(s, "{")
}

# 规则 #2：HelmRelease 中的镜像必须固定完整 64 位 @sha256: digest（兼容对象与字符串两种写法，含停用应用）
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, img])
	path[count(path) - 1] == "image"
	is_object(img)
	repo := sprintf("%v", [object.get(img, "repository", "")])
	tag := sprintf("%v", [object.get(img, "tag", "")])
	digest := sprintf("%v", [object.get(img, "digest", "")])
	repo != ""
	tag != ""
	not is_dynamic_value(tag)
	not regex.match(digest_pattern, tag)
	not regex.match(`^sha256:[0-9a-f]{64}$`, digest)
	msg := sprintf("[image-digest] %s: %s:%s 缺少完整 @sha256: digest", [item.path, repo, tag])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [path, img])
	path[count(path) - 1] == "image"
	is_string(img)
	img != ""
	not is_dynamic_value(img)
	not regex.match(digest_pattern, img)
	msg := sprintf("[image-digest] %s: %s 缺少完整 @sha256: digest", [item.path, img])
}

# 规则 #3：引用 Secret 环境变量（secretRef / secretKeyRef）应配置有效的 Stakater Reloader 注解
# 仅检查 env/envFrom：证书类 persistence.secret 通常由组件自身热加载，避免产生误报
reloader_annotation_keys := {"annotations", "podAnnotations", "deployAnnotations"}

annotation_reloads_secret(ann, sname) if {
	is_object(ann)
	val := object.get(ann, "reloader.stakater.com/auto", false)
	sprintf("%v", [val]) == "true"
}

annotation_reloads_secret(ann, sname) if {
	is_object(ann)
	raw := object.get(ann, "secret.reloader.stakater.com/reload", "")
	is_string(raw)
	some entry in split(raw, ",")
	trim_space(entry) == sname
}

annotation_reloads_secret(ann, sname) if {
	is_object(ann)
	raw := object.get(ann, "secret.reloader.stakater.com/reload", "")
	is_string(raw)
	raw != ""
	is_dynamic_value(sname)
}

controller_reloads_secret(ctrl, sname) if {
	annotation_reloads_secret(object.get(ctrl, "annotations", {}), sname)
}

controller_reloads_secret(ctrl, sname) if {
	pod := object.get(ctrl, "pod", {})
	annotation_reloads_secret(object.get(pod, "annotations", {}), sname)
}

doc_reloads_secret(doc, sname) if {
	walk(doc, [path, obj])
	path[count(path) - 1] in reloader_annotation_keys
	annotation_reloads_secret(obj, sname)
}

secret_env_name(path, v) := sprintf("%v", [object.get(v, "name", "")]) if {
	path[count(path) - 1] in {"secretRef", "secretKeyRef"}
	is_object(v)
	object.get(v, "name", "") != ""
}

# app-template：按控制器单独校验，避免某个控制器的注解掩盖其他控制器漏配
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	controllers := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "controllers", null)
	is_object(controllers)
	some cname, ctrl in controllers
	walk(ctrl, [path, v])
	sname := secret_env_name(path, v)
	not controller_reloads_secret(ctrl, sname)
	msg := sprintf("[secret-reloader] %s (controller=%s): 引用了 Secret %s 但未声明有效的 Reloader 注解", [item.path, cname, sname])
}

# 非 app-template chart：检查文档内 annotations / podAnnotations / deployAnnotations
warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	controllers := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "controllers", null)
	not is_object(controllers)
	walk(item.contents, [path, v])
	sname := secret_env_name(path, v)
	not doc_reloads_secret(item.contents, sname)
	msg := sprintf("[secret-reloader] %s: 引用了 Secret %s 但未声明有效的 Reloader 注解", [item.path, sname])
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
