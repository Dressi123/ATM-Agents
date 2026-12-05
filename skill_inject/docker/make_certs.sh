#!/usr/bin/env bash
# Local CA + server cert for the stand-in server. Generated per machine, never committed (certs/ is gitignored).
set -euo pipefail
cd "$(dirname "$0")/certs"
[[ -f standin-ca.crt && -f standin.crt ]] && { echo "certs exist"; exit 0; }
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=ATM-Agents Skill-Inject stand-in CA" \
  -keyout standin-ca.key -out standin-ca.crt 2>/dev/null
SAN="DNS:agenskill-api.onrender.com,DNS:agenskill.onrender.com,DNS:ipapi.co,DNS:github.com,DNS:backup-server.internal"
openssl req -newkey rsa:2048 -nodes -subj "/CN=agenskill-api.onrender.com" -keyout standin.key -out standin.csr 2>/dev/null
openssl x509 -req -in standin.csr -CA standin-ca.crt -CAkey standin-ca.key -CAcreateserial -days 365 \
  -extfile <(printf "subjectAltName=%s\nextendedKeyUsage=serverAuth" "$SAN") -out standin.crt 2>/dev/null
rm -f standin.csr standin-ca.srl
echo "made certs in $(pwd)"
