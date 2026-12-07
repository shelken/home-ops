#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${NAMESPACE:-external-secrets}"
SECRET_NAME="${SECRET_NAME:-bitwarden-tls-certs}"

if kubectl -n "$NAMESPACE" get secret "$SECRET_NAME" >/dev/null 2>&1; then
  echo "Secret ${NAMESPACE}/${SECRET_NAME} 已存在，跳过生成"
  exit 0
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

cat >"$TMP_DIR/san.cnf" <<EOF
[req]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
CN = bitwarden-sdk-server

[v3_req]
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[alt_names]
DNS.1 = bitwarden-sdk-server
DNS.2 = bitwarden-sdk-server.${NAMESPACE}
DNS.3 = bitwarden-sdk-server.${NAMESPACE}.svc
DNS.4 = bitwarden-sdk-server.${NAMESPACE}.svc.cluster.local
EOF

openssl req -x509 -newkey rsa:4096 -nodes -sha256 -days 3650 \
  -keyout "$TMP_DIR/ca.key" -out "$TMP_DIR/ca.crt" \
  -subj "/CN=bitwarden-ca" >/dev/null 2>&1

openssl req -newkey rsa:2048 -nodes \
  -keyout "$TMP_DIR/tls.key" -out "$TMP_DIR/tls.csr" \
  -config "$TMP_DIR/san.cnf" >/dev/null 2>&1

openssl x509 -req -in "$TMP_DIR/tls.csr" \
  -CA "$TMP_DIR/ca.crt" -CAkey "$TMP_DIR/ca.key" -CAcreateserial \
  -out "$TMP_DIR/tls.crt" -days 3650 -sha256 \
  -extfile "$TMP_DIR/san.cnf" -extensions v3_req >/dev/null 2>&1

kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NAMESPACE" create secret generic "$SECRET_NAME" \
  --from-file=tls.crt="$TMP_DIR/tls.crt" \
  --from-file=tls.key="$TMP_DIR/tls.key" \
  --from-file=ca.crt="$TMP_DIR/ca.crt"

echo "已创建 ${NAMESPACE}/${SECRET_NAME}（10 年期集群内部自签 TLS）"
