package main

import rego.v1

dig := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

base := {
	"chartRef": {"name": "app-template"},
	"install": {"remediation": {"retries": -1}},
	"upgrade": {"cleanupOnFail": true},
}

hr(p, spec) := {"path": p, "contents": {"kind": "HelmRelease", "spec": spec}}

test_image_digest if {
	msgs := warn with input as [hr("a/helmrelease.yaml", object.union(base, {"values": {"c": {
		"ok_obj": {"image": {"repository": "r", "tag": sprintf("1.0@sha256:%s", [dig])}},
		"ok_str": {"image": sprintf("r:1.0@sha256:%s", [dig])},
		"miss": {"image": {"repository": "r", "tag": "1.1"}},
		"short": {"image": {"repository": "r", "tag": "1.0@sha256:abc"}},
		"str": {"image": "r:1.0"},
	}}}))]
	count([m | m := msgs[_]; contains(m, "[image-digest]")]) == 3
}

test_reloader if {
	msgs := warn with input as [hr("a/helmrelease.yaml", object.union(base, {"values": {"controllers": {
		"ok": {"pod": {"annotations": {"secret.reloader.stakater.com/reload": "s1, s2"}}, "containers": {"app": {"envFrom": [{"secretRef": {"name": "s2"}}]}}},
		"bad_false": {"annotations": {"reloader.stakater.com/auto": "false"}, "containers": {"app": {"envFrom": [{"secretRef": {"name": "s3"}}]}}},
		"bad_cm": {"annotations": {"configmap.reloader.stakater.com/reload": "cm1"}, "containers": {"app": {"envFrom": [{"secretRef": {"name": "s4"}}]}}},
	}}}))]
	count([m | m := msgs[_]; contains(m, "[secret-reloader]")]) == 2
}

test_remediation_and_namespace if {
	msgs := warn with input as [
		hr("a/repos.yaml", {"values": {}}),
		hr("b/helmrelease.yaml", {"chartRef": {"name": "app-template"}}),
		{"path": "c/helmrelease.yaml", "contents": {"kind": "HelmRelease", "metadata": {"namespace": "db"}, "spec": base}},
	]
	count([m | m := msgs[_]; contains(m, "[remediation]")]) == 2
	count([m | m := msgs[_]; contains(m, "[hardcoded-namespace]")]) == 1
}

test_colocation if {
	msgs := warn with input as [
		{"path": "a/externalsecret.yaml", "contents": {"kind": "ExternalSecret", "spec": {"target": {"name": "a-sec"}}}},
		{"path": "a/kustomization.yaml", "contents": {"kind": "Kustomization", "configMapGenerator": [{"name": "a-cm"}]}},
		{"path": "k8s/apps/default/immich/app/externalsecret.yaml", "contents": {"kind": "ExternalSecret", "spec": {"target": {"name": "immich-secret"}}}},
		hr("b/helmrelease.yaml", object.union(base, {
			"valuesFrom": [{"kind": "ConfigMap", "name": "a-cm"}],
			"values": {"controllers": {"b": {"annotations": {"reloader.stakater.com/auto": "true"}, "containers": {"app": {"envFrom": [{"secretRef": {"name": "a-sec"}}], "env": [{"valueFrom": {"configMapKeyRef": {"name": "a-cm"}}}]}}}}},
		})),
		hr("k8s/apps/default/immich/microservices/helmrelease.yaml", object.union(base, {"values": {"controllers": {"m": {"annotations": {"reloader.stakater.com/auto": "true"}, "containers": {"app": {"envFrom": [{"secretRef": {"name": "immich-secret"}}]}}}}}})),
	]
	count([m | m := msgs[_]; contains(m, "[cross-dir-secret]")]) == 1
	count([m | m := msgs[_]; contains(m, "[cross-dir-configmap]")]) == 1
}

test_ocirepository if {
	msgs := warn with input as [
		{"path": "a/oci.yaml", "contents": {"kind": "OCIRepository", "spec": {"ref": {"tag": "1.0.0", "digest": sprintf("sha256:%s", [dig])}}}},
		{"path": "b/oci.yaml", "contents": {"kind": "OCIRepository", "spec": {"ref": {"tag": "1.0.0"}}}},
		{"path": "c/oci.yaml", "contents": {"kind": "OCIRepository", "spec": {"ref": {"digest": sprintf("sha256:%s", [dig])}}}},
	]
	count([m | m := msgs[_]; contains(m, "[oci-ref-pin]")]) == 2
}
