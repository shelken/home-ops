package main

import rego.v1

valid_digest := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

base_hr_spec := {
	"chartRef": {"name": "app-template"},
	"install": {"remediation": {"retries": -1}},
	"upgrade": {"cleanupOnFail": true},
}

test_image_digest_warns_when_missing_or_truncated if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": object.union(base_hr_spec, {"values": {"controllers": {"demo": {"containers": {
				"missing": {"image": {"repository": "ghcr.io/example/app", "tag": "1.2.3"}},
				"short": {"image": {"repository": "ghcr.io/example/app", "tag": "1.2.3@sha256:abc"}},
				"string_form": {"image": "ghcr.io/example/sidecar:1.0.0"},
			}}}}}),
		},
	}]
	count([m | m := msgs[_]; contains(m, "[image-digest]")]) == 3
}

test_image_digest_passes_with_full_sha256_object_and_string if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": object.union(base_hr_spec, {"values": {"controllers": {"demo": {"containers": {
				"obj": {"image": {"repository": "ghcr.io/example/app", "tag": sprintf("1.2.3@sha256:%s", [valid_digest])}},
				"str": {"image": sprintf("ghcr.io/example/sidecar:1.0.0@sha256:%s", [valid_digest])},
			}}}}}),
		},
	}]
	count(msgs) == 0
}

test_secret_reloader_accepts_matching_secret_and_rejects_false_or_configmap if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/default/ok/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {"values": {"controllers": {"ok": {
					"pod": {"annotations": {"secret.reloader.stakater.com/reload": "a-secret, demo-secret"}},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "demo-secret"}}]}},
				}}}}),
			},
		},
		{
			"path": "k8s/apps/default/bad-false/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {"values": {"controllers": {"bad": {
					"annotations": {"reloader.stakater.com/auto": "false"},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "demo-secret"}}]}},
				}}}}),
			},
		},
		{
			"path": "k8s/apps/default/bad-cm-only/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {"values": {"controllers": {"bad": {
					"annotations": {"configmap.reloader.stakater.com/reload": "demo-cm"},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "demo-secret"}}]}},
				}}}}),
			},
		},
	]
	count([m | m := msgs[_]; contains(m, "[secret-reloader]")]) == 2
	some m1 in msgs
	contains(m1, "bad-false")
	some m2 in msgs
	contains(m2, "bad-cm-only")
}

test_secret_reloader_checks_per_controller if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/multi/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": object.union(base_hr_spec, {"values": {"controllers": {
				"with_reloader": {
					"annotations": {"reloader.stakater.com/auto": "true"},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "s1"}}]}},
				},
				"without_reloader": {
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "s2"}}]}},
				},
			}}}),
		},
	}]
	count([m | m := msgs[_]; contains(m, "[secret-reloader]")]) == 1
	some m in msgs
	contains(m, "controller=without_reloader")
}

test_secret_reloader_accepts_pod_and_deploy_annotations if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/network/demo/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": {
					"chartRef": {"name": "demo"},
					"install": {"remediation": {"retries": -1}},
					"upgrade": {"cleanupOnFail": true},
					"values": {
						"env": [{"name": "TOKEN", "valueFrom": {"secretKeyRef": {"name": "demo-secret", "key": "TOKEN"}}}],
						"podAnnotations": {"secret.reloader.stakater.com/reload": "demo-secret"},
					},
				},
			},
		},
		{
			"path": "k8s/apps/security/demo/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": {
					"chartRef": {"name": "demo"},
					"install": {"remediation": {"retries": -1}},
					"upgrade": {"cleanupOnFail": true},
					"values": {
						"lapi": {
							"deployAnnotations": {"reloader.stakater.com/auto": "true"},
							"envFrom": [{"secretRef": {"name": "demo-secret"}}],
						},
					},
				},
			},
		},
	]
	count(msgs) == 0
}

test_remediation_skips_minimal_overlay_without_chartref if {
	msgs := warn with input as [{
		"path": "k8s/apps/actions-runner-system/runners/repos.yaml",
		"contents": {
			"kind": "HelmRelease",
			"metadata": {"name": "demo"},
			"spec": {"values": {"githubConfigUrl": "https://example.com"}},
		},
	}]
	count(msgs) == 0
}

test_remediation_warns_when_missing if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": {"chartRef": {"name": "app-template"}},
		},
	}]
	count([m | m := msgs[_]; contains(m, "[remediation]")]) == 2
}

test_hardcoded_namespace_warns if {
	msgs := warn with input as [{
		"path": "k8s/apps/database/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"metadata": {"name": "demo", "namespace": "database"},
			"spec": base_hr_spec,
		},
	}]
	some m in msgs
	contains(m, "[hardcoded-namespace]")
}

test_cross_dir_secret_respects_namespace_and_whitelist if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/default/a/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "a", "namespace": "default"},
				"spec": {"path": "./k8s/apps/default/a/app", "targetNamespace": "default"},
			},
		},
		{
			"path": "k8s/apps/default/a/app/externalsecret.yaml",
			"contents": {"kind": "ExternalSecret", "metadata": {"name": "a"}, "spec": {"target": {"name": "shared-name"}}},
		},
		{
			"path": "k8s/apps/other/b/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "b", "namespace": "other"},
				"spec": {"path": "./k8s/apps/other/b/app", "targetNamespace": "other"},
			},
		},
		{
			"path": "k8s/apps/other/b/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {"values": {"controllers": {"b": {
					"annotations": {"reloader.stakater.com/auto": "true"},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "shared-name"}}]}},
				}}}}),
			},
		},
		{
			"path": "k8s/apps/default/immich/app/externalsecret.yaml",
			"contents": {"kind": "ExternalSecret", "metadata": {"name": "immich"}, "spec": {"target": {"name": "immich-secret"}}},
		},
		{
			"path": "k8s/apps/default/immich/microservices/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {"values": {"controllers": {"m": {
					"annotations": {"reloader.stakater.com/auto": "true"},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "immich-secret"}}]}},
				}}}}),
			},
		},
	]
	count([m | m := msgs[_]; contains(m, "[cross-dir-secret]")]) == 0
}

test_cross_dir_valuesfrom_and_configmapkeyref_warn if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/kube-system/cilium/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "cilium", "namespace": "kube-system"},
				"spec": {"path": "./k8s/apps/kube-system/cilium/app", "targetNamespace": "kube-system"},
			},
		},
		{
			"path": "k8s/apps/kube-system/cilium/app/kustomization.yaml",
			"contents": {
				"kind": "Kustomization",
				"configMapGenerator": [{"name": "cilium-values", "files": ["values.yaml"]}],
			},
		},
		{
			"path": "k8s/apps/kube-system/other/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "other", "namespace": "kube-system"},
				"spec": {"path": "./k8s/apps/kube-system/other/app", "targetNamespace": "kube-system"},
			},
		},
		{
			"path": "k8s/apps/kube-system/other/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {
					"valuesFrom": [{"kind": "ConfigMap", "name": "cilium-values"}],
					"values": {"controllers": {"o": {"containers": {"app": {"env": [
						{"name": "K", "valueFrom": {"configMapKeyRef": {"name": "cilium-values", "key": "k"}}},
					]}}}}},
				}),
			},
		},
	]
	count([m | m := msgs[_]; contains(m, "[cross-dir-configmap]")]) == 1
}

test_cross_dir_kopiur_generated_pvc_warns if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/default/frigate/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "frigate", "namespace": "default"},
				"spec": {
					"path": "./k8s/apps/default/frigate/app",
					"targetNamespace": "default",
					"components": ["../../../../components/kopiur/backup"],
					"postBuild": {"substitute": {"APP": "frigate"}},
				},
			},
		},
		{
			"path": "k8s/apps/default/other/ks.yaml",
			"contents": {
				"apiVersion": "kustomize.toolkit.fluxcd.io/v1",
				"kind": "Kustomization",
				"metadata": {"name": "other", "namespace": "default"},
				"spec": {"path": "./k8s/apps/default/other/app", "targetNamespace": "default"},
			},
		},
		{
			"path": "k8s/apps/default/other/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": object.union(base_hr_spec, {
					"values": {"persistence": {"data": {"existingClaim": "frigate"}}},
				}),
			},
		},
	]
	some m in msgs
	contains(m, "[cross-dir-pvc]")
	contains(m, "frigate")
}
