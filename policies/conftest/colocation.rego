package main

import rego.v1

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

is_allowed(allow_map, name, use_dir) if {
	some prefix in allow_map[name]
	startswith(concat("", [use_dir, "/"]), prefix)
}

es_dirs[name] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "ExternalSecret"
	meta_name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name := object.get(object.get(object.get(item.contents, "spec", {}), "target", {}), "name", meta_name)
	name != ""
}

cm_dirs[name] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "ConfigMap"
	name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name != ""
}

cm_dirs[name] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "Kustomization"
	endswith(item.path, "/kustomization.yaml")
	name := object.get(item.contents.configMapGenerator[_], "name", "")
	name != ""
}

cm_dirs[name] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	cms := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "configMaps", {})
	is_object(cms)
	some cname
	cms[cname]
	name := cname
}

cm_dirs[sprintf("%s-%s", [hr_name, cname])] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	hr_name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	hr_name != ""
	cms := object.get(object.get(object.get(item.contents, "spec", {}), "values", {}), "configMaps", {})
	is_object(cms)
	some cname
	cms[cname]
}

pvc_dirs[name] contains dir_of(item.path) if {
	item := input[_]
	item.contents.kind == "PersistentVolumeClaim"
	name := object.get(object.get(item.contents, "metadata", {}), "name", "")
	name != ""
}

res_ref_name(kp, v, ref_keys, vol_type, vf_kind) := v.name if {
	kp[count(kp) - 1] in ref_keys
	is_object(v)
	is_string(v.name)
}

res_ref_name(_, v, _, vol_type, _) := v.name if {
	is_object(v)
	v.type == vol_type
	is_string(v.name)
}

res_ref_name(kp, v, _, _, vf_kind) := v.name if {
	count(kp) >= 2
	kp[count(kp) - 2] == "valuesFrom"
	is_object(v)
	v.kind == vf_kind
	is_string(v.name)
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [kp, v])
	sname := res_ref_name(kp, v, {"secretRef", "secretKeyRef"}, "secret", "Secret")
	not is_dynamic(sname)
	def_dirs := es_dirs[sname]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	not is_allowed(allowed_shared_secrets, sname, use_dir)
	msg := sprintf("[cross-dir-secret] %s 引用了 %s（定义在 %s）", [item.path, sname, concat(", ", sort([d | d := def_dirs[_]]))])
}

warn contains msg if {
	item := input[_]
	item.contents.kind == "HelmRelease"
	walk(item.contents, [kp, v])
	cname := res_ref_name(kp, v, {"configMapRef", "configMapKeyRef"}, "configMap", "ConfigMap")
	not is_dynamic(cname)
	def_dirs := cm_dirs[cname]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	not is_allowed(allowed_shared_configmaps, cname, use_dir)
	msg := sprintf("[cross-dir-configmap] %s 引用了 %s（定义在 %s）", [item.path, cname, concat(", ", sort([d | d := def_dirs[_]]))])
}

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
	def_dirs := pvc_dirs[v]
	count(def_dirs) > 0
	use_dir := dir_of(item.path)
	not use_dir in def_dirs
	every d in def_dirs {
		not is_shared_pvc_dir(d)
	}
	msg := sprintf("[cross-dir-pvc] %s 引用了 %s（定义在 %s）", [item.path, v, concat(", ", sort([d | d := def_dirs[_]]))])
}
