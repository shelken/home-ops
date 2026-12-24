package main

import rego.v1

# 允许跨目录共用的资源白名单（name -> 允许引用的路径前缀集合）
allowed_shared_secrets := {
	"ooooo-space-tls": {"k8s/apps/"},
	"immich-secret": {"k8s/apps/default/immich/"},
}

allowed_shared_configmaps := {
	"immich-configmap": {"k8s/apps/default/immich/"},
}

allowed_shared_pvc_sources := {"k8s/apps/default/smb-volumes/"}

dir_of(p) := concat("/", array.slice(parts, 0, count(parts) - 1)) if {
	parts := split(p, "/")
	count(parts) > 1
}

dir_of(p) := "." if {
	not contains(p, "/")
}

norm_dir(p) := trim_suffix(trim_prefix(p, "./"), "/")

is_dynamic_name(s) if {
	startswith(s, "{{")
}

is_dynamic_name(s) if {
	startswith(s, "$")
}

is_allowed(allow_map, name, use_dir) if {
	prefixes := allow_map[name]
	some prefix in prefixes
	startswith(concat("", [use_dir, "/"]), prefix)
}

# 从 Flux Kustomization 建立「资源目录 -> 目标命名空间」映射，避免跨命名空间同名资源误匹配
dir_ns[d] := ns if {
	item := input[_]
	item.contents.kind == "Kustomization"
	startswith(object.get(item.contents, "apiVersion", ""), "kustomize.toolkit.fluxcd.io/")
	spec := object.get(item.contents, "spec", {})
	path := object.get(spec, "path", "")
	path != ""
	d := norm_dir(path)
	meta_ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	ns := object.get(spec, "targetNamespace", meta_ns)
	ns != ""
}

ns_of(item) := ns if {
	ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	ns != ""
}

ns_of(item) := ns if {
	meta_ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	meta_ns == ""
	ns := dir_ns[dir_of(item.path)]
}

ns_of(item) := "" if {
	meta_ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	meta_ns == ""
	not dir_ns[dir_of(item.path)]
}

# 索引所有 ExternalSecret 的 [namespace, 目标 Secret 名] -> 定义目录集合
es_dirs[[ns, name]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "ExternalSecret"
	meta_name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name := object.get(object.get(object.get(item.contents, "spec", {}), "target", {}), "name", meta_name)
	name != ""
	ns := ns_of(item)
}

# 索引所有 ConfigMap（独立资源、configMapGenerator、app-template 内嵌 configMaps）
cm_dirs[[ns, name]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "ConfigMap"
	name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name != ""
	ns := ns_of(item)
}

cm_dirs[[ns, name]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "Kustomization"
	endswith(item.path, "/kustomization.yaml")
	gen := item.contents.configMapGenerator[_]
	name := object.get(gen, "name", "")
	name != ""
	ns := ns_of(item)
}

cm_dirs[[ns, name]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	cms := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "configMaps", {})
	is_object(cms)
	some cname
	cms[cname]
	name := cname
	ns := ns_of(item)
}

cm_dirs[[ns, full]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	hr_name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	hr_name != ""
	cms := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "configMaps", {})
	is_object(cms)
	some cname
	cms[cname]
	full := sprintf("%s-%s", [hr_name, cname])
	ns := ns_of(item)
}

# 索引所有 PVC（直接声明 + kopiur/backup 组件按 APP 生成的 PVC）
pvc_dirs[[ns, name]] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "PersistentVolumeClaim"
	name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name != ""
	ns := ns_of(item)
}

pvc_dirs[[ns, app]] contains norm_dir(spec.path) if {
	item := input[_]
	item.contents.kind == "Kustomization"
	startswith(object.get(item.contents, "apiVersion", ""), "kustomize.toolkit.fluxcd.io/")
	spec := object.get(item.contents, "spec", {})
	comp := spec.components[_]
	contains(comp, "kopiur/backup")
	app := object.get(object.get(object.get(spec, "postBuild", {}), "substitute", {}), "APP", "")
	app != ""
	object.get(spec, "path", "") != ""
	meta_ns := object.get(object.get(item.contents, "metadata", {}), "namespace", "")
	ns := object.get(spec, "targetNamespace", meta_ns)
}

# 规则 #5a：跨目录引用 Secret（含 spec.valuesFrom）
secret_ref_name(kp, v) := v.name if {
	kp[count(kp) - 1] in {"secretRef", "secretKeyRef"}
	is_object(v)
	is_string(v.name)
}

secret_ref_name(_, v) := v.name if {
	is_object(v)
	v.type == "secret"
	is_string(v.name)
}

secret_ref_name(kp, v) := v.name if {
	count(kp) >= 2
	kp[count(kp) - 2] == "valuesFrom"
	is_object(v)
	v.kind == "Secret"
	is_string(v.name)
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [kp, v])
	sname := secret_ref_name(kp, v)
	not is_dynamic_name(sname)
	ns := ns_of(item)
	def_dirs := es_dirs[[ns, sname]]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	not is_allowed(allowed_shared_secrets, sname, use_dir)
	msg := sprintf("[cross-dir-secret] %s 引用了 %s（定义在 %s）", [item.path, sname, concat(", ", sort([d | d := def_dirs[_]]))])
}

# 规则 #5b：跨目录引用 ConfigMap（含 configMapKeyRef 与 spec.valuesFrom）
cm_ref_name(kp, v) := v.name if {
	kp[count(kp) - 1] in {"configMapRef", "configMapKeyRef"}
	is_object(v)
	is_string(v.name)
}

cm_ref_name(_, v) := v.name if {
	is_object(v)
	v.type == "configMap"
	is_string(v.name)
}

cm_ref_name(kp, v) := v.name if {
	count(kp) >= 2
	kp[count(kp) - 2] == "valuesFrom"
	is_object(v)
	v.kind == "ConfigMap"
	is_string(v.name)
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [kp, v])
	cname := cm_ref_name(kp, v)
	not is_dynamic_name(cname)
	ns := ns_of(item)
	def_dirs := cm_dirs[[ns, cname]]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	not is_allowed(allowed_shared_configmaps, cname, use_dir)
	msg := sprintf("[cross-dir-configmap] %s 引用了 %s（定义在 %s）", [item.path, cname, concat(", ", sort([d | d := def_dirs[_]]))])
}

# 规则 #5c：跨目录引用非共享 PVC
is_shared_pvc_dir(d) if {
	some prefix in allowed_shared_pvc_sources
	startswith(concat("", [d, "/"]), prefix)
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [kp, v])
	kp[count(kp) - 1] == "existingClaim"
	is_string(v)
	ns := ns_of(item)
	def_dirs := pvc_dirs[[ns, v]]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	every d in def_dirs {
		not is_shared_pvc_dir(d)
	}
	msg := sprintf("[cross-dir-pvc] %s 引用了 %s（定义在 %s）", [item.path, v, concat(", ", sort([d | d := def_dirs[_]]))])
}
