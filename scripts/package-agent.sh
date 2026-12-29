#!/usr/bin/env bash
set -euo pipefail
: "${GITHUB_REPOSITORY_OWNER:?}" "${GITHUB_SHA:?}" "${VERSION:?}"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cp -R charts/agent "$out/agent"
registry="ghcr.io/$GITHUB_REPOSITORY_OWNER/agent"
for component in api aegra next; do
  sed -i.bak "s|image: agent-workbench-$component:.*|image: $registry/$component:$GITHUB_SHA|" "$out/agent/values.yaml"
done
rm "$out/agent/values.yaml.bak"
helm lint "$out/agent"
helm lint "$out/agent" -f "$out/agent/values-production.yaml"
helm package "$out/agent" --version "$VERSION" --app-version "$GITHUB_SHA" -d "$out"
chart="$out/agent-$VERSION.tgz"
helm template agent "$chart" -f "$out/agent/values-production.yaml" > "$out/rendered"
for component in api aegra next; do
  grep -F "image: \"$registry/$component:$GITHUB_SHA\"" "$out/rendered"
done
test "$(grep -c '^kind: NetworkPolicy' "$out/rendered")" = 2
helm template agent "$chart" -f "$out/agent/values-kind.yaml" > "$out/kind"
test "$(grep -c '^kind: Deployment' "$out/kind")" = 2

# Verify single-Application App-of-Apps overlay: externalPostgres (CNPG),
# externalRedis (Redis-compatible primary), top-level ingress, api.env/extraEnv,
# serviceAccount, podAnnotations, and extraResources (object + string).
cat > "$out/values-app-of-apps.yaml" <<'EOF'
production: true
local:
  enabled: false
serviceAccount:
  create: true
podAnnotations:
  prometheus.io/scrape: "false"
externalPostgres:
  existingSecret: agent-pg-app
  uriKey: uri
externalRedis:
  host: agent-redis-rw
  port: 6379
  database: 0
  existingSecret: agent-redis-auth
  passwordKey: default-password
  cluster: true
api:
  envSecret: agent-auth
  env:
    AGENT_DEPLOYMENT_PROFILE: cloud
  extraEnv:
    - name: AGENT_RELEASE_NAME
      value: agent
ingress:
  enabled: true
  className: higress
  annotations:
    example.io/release: "{{ .Release.Name }}"
  hosts:
    - host: agent.example.com
  tls:
    - secretName: agent.example.com
      hosts:
        - agent.example.com
extraResources:
  - apiVersion: v1
    kind: ConfigMap
    metadata:
      name: agent-extra-obj
      namespace: "{{ .Release.Namespace }}"
    data:
      owner: "{{ .Release.Name }}"
  - |
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: agent-extra-str
      namespace: "{{ .Release.Namespace }}"
    data:
      mode: single-app
EOF
helm lint "$out/agent" -f "$out/values-app-of-apps.yaml"
helm template agent "$chart" --namespace agent -f "$out/values-app-of-apps.yaml" > "$out/app-of-apps"
test "$(grep -c '^kind: Ingress' "$out/app-of-apps")" = 1
test "$(grep -c '^kind: ServiceAccount' "$out/app-of-apps")" = 1
grep -F 'name: "agent-pg-app"' "$out/app-of-apps"
grep -F 'key: "uri"' "$out/app-of-apps"
grep -F 'key: "default-password"' "$out/app-of-apps"
grep -F 'name: AGENT_REDIS_HOST' "$out/app-of-apps"
grep -F 'value: "agent-redis-rw"' "$out/app-of-apps"
grep -F 'name: REDIS_CLUSTER_MODE' "$out/app-of-apps"
grep -F 'os.execvp("uvicorn"' "$out/app-of-apps"
grep -F 'value: "cloud"' "$out/app-of-apps"
grep -F 'name: AGENT_RELEASE_NAME' "$out/app-of-apps"
grep -F "example.io/release: 'agent'" "$out/app-of-apps"
grep -F 'prometheus.io/scrape: "false"' "$out/app-of-apps"
grep -F 'name: agent-extra-obj' "$out/app-of-apps"
grep -F 'name: agent-extra-str' "$out/app-of-apps"
grep -F "namespace: 'agent'" "$out/app-of-apps"
grep -F 'namespace: "agent"' "$out/app-of-apps"

# Guard against importing aegra_api.settings before DATABASE_URL is assembled in host+secret mode.
helm template agent "$chart" \
  --set production=true \
  --set local.enabled=false \
  --set externalPostgres.host=agent-pg-rw \
  --set externalPostgres.existingSecret=agent-pg-creds \
  --set externalPostgres.usernameKey=username \
  --set externalPostgres.passwordKey=password \
  --set externalRedis.host=agent-redis-rw \
  --set externalRedis.existingSecret=agent-redis-auth \
  --set externalRedis.passwordKey=auth \
  --set api.envSecret=agent-auth > "$out/host-secret"
python3 - "$out/host-secret" <<'PY'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
pos_build = text.index('os.environ["DATABASE_URL"]')
pos_import = text.index("from aegra_api.core.migrations import run_migrations_async")
assert pos_build < pos_import, "DATABASE_URL must be built before importing aegra_api.core.migrations"
PY

cp "$chart" "${DESTINATION:-.}/"
