package main

import rego.v1

test_image_digest_warns_when_missing if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": {
				"chartRef": {"name": "app-template"},
				"install": {"remediation": {"retries": -1}},
				"upgrade": {"cleanupOnFail": true},
				"values": {"controllers": {"demo": {"containers": {"app": {
					"image": {"repository": "ghcr.io/example/app", "tag": "1.2.3"},
				}}}}},
			},
		},
	}]
	some m in msgs
	contains(m, "[image-digest]")
}

test_image_digest_passes_with_sha256 if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": {
				"chartRef": {"name": "app-template"},
				"install": {"remediation": {"retries": -1}},
				"upgrade": {"cleanupOnFail": true},
				"values": {"controllers": {"demo": {"containers": {"app": {
					"image": {"repository": "ghcr.io/example/app", "tag": "1.2.3@sha256:abc"},
				}}}}},
			},
		},
	}]
	count(msgs) == 0
}

test_secret_reloader_accepts_specific_reload_annotation if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": {
				"chartRef": {"name": "app-template"},
				"install": {"remediation": {"retries": -1}},
				"upgrade": {"cleanupOnFail": true},
				"values": {"controllers": {"demo": {
					"pod": {"annotations": {"secret.reloader.stakater.com/reload": "demo-secret"}},
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "demo-secret"}}]}},
				}}},
			},
		},
	}]
	count(msgs) == 0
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

test_secret_reloader_warns_when_missing if {
	msgs := warn with input as [{
		"path": "k8s/apps/default/demo/app/helmrelease.yaml",
		"contents": {
			"kind": "HelmRelease",
			"spec": {
				"chartRef": {"name": "app-template"},
				"install": {"remediation": {"retries": -1}},
				"upgrade": {"cleanupOnFail": true},
				"values": {"controllers": {"demo": {
					"containers": {"app": {"envFrom": [{"secretRef": {"name": "demo-secret"}}]}},
				}}},
			},
		},
	}]
	some m in msgs
	contains(m, "[secret-reloader]")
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
			"spec": {
				"chartRef": {"name": "app-template"},
				"install": {"remediation": {"retries": -1}},
				"upgrade": {"cleanupOnFail": true},
			},
		},
	}]
	some m in msgs
	contains(m, "[hardcoded-namespace]")
}

test_cross_dir_secret_warns_and_allows_same_dir_and_whitelist if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/default/a/app/externalsecret.yaml",
			"contents": {"kind": "ExternalSecret", "metadata": {"name": "a"}, "spec": {"target": {"name": "a-secret"}}},
		},
		{
			"path": "k8s/apps/default/b/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": {
					"chartRef": {"name": "app-template"},
					"install": {"remediation": {"retries": -1}},
					"upgrade": {"cleanupOnFail": true},
					"values": {"controllers": {"b": {
						"annotations": {"reloader.stakater.com/auto": "true"},
						"containers": {"app": {"envFrom": [{"secretRef": {"name": "a-secret"}}]}},
					}}},
				},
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
				"spec": {
					"chartRef": {"name": "app-template"},
					"install": {"remediation": {"retries": -1}},
					"upgrade": {"cleanupOnFail": true},
					"values": {"controllers": {"m": {
						"annotations": {"reloader.stakater.com/auto": "true"},
						"containers": {"app": {"envFrom": [{"secretRef": {"name": "immich-secret"}}]}},
					}}},
				},
			},
		},
	]
	count([m | m := msgs[_]; contains(m, "[cross-dir-secret]")]) == 1
	some m in msgs
	contains(m, "b/app/helmrelease.yaml")
}

test_cross_dir_configmap_generator_warns if {
	msgs := warn with input as [
		{
			"path": "k8s/apps/network/external/caddy-external/app/kustomization.yaml",
			"contents": {
				"kind": "Kustomization",
				"configMapGenerator": [{"name": "caddy-external-scripts", "files": ["ip-selector.sh"]}],
			},
		},
		{
			"path": "k8s/apps/network/external/ss-rust/app/helmrelease.yaml",
			"contents": {
				"kind": "HelmRelease",
				"spec": {
					"chartRef": {"name": "app-template"},
					"install": {"remediation": {"retries": -1}},
					"upgrade": {"cleanupOnFail": true},
					"values": {"persistence": {"scripts": {"type": "configMap", "name": "caddy-external-scripts"}}},
				},
			},
		},
	]
	some m in msgs
	contains(m, "[cross-dir-configmap]")
}
