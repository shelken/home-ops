package main

import rego.v1

# OCIRepository 的 spec.ref 须同时声明 tag 与完整 sha256 digest（升级交给 Renovate）
warn contains msg if {
	item := input[_]
	item.contents.kind == "OCIRepository"
	ref := object.get(object.get(item.contents, "spec", {}), "ref", {})
	tag := sprintf("%v", [object.get(ref, "tag", "")])
	digest := sprintf("%v", [object.get(ref, "digest", "")])
	not ok_oci_ref(tag, digest)
	msg := sprintf("[oci-ref-pin] %s: spec.ref 须同时声明 tag 与完整 sha256 digest", [item.path])
}

ok_oci_ref(tag, digest) if {
	tag != ""
	regex.match(`^sha256:[0-9a-f]{64}$`, digest)
}
