#!/usr/bin/env bash
set -euo pipefail
: "${GITHUB_REPOSITORY_OWNER:?}" "${GITHUB_SHA:?}" "${VERSION:?}"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cp -R charts/agent "$out/agent"
registry="ghcr.io/$GITHUB_REPOSITORY_OWNER/agent-workbench"
for component in api aegra next; do
  sed -i.bak "s|image: agent-workbench-$component:.*|image: $registry-$component:$GITHUB_SHA|" "$out/agent/values.yaml"
done
rm "$out/agent/values.yaml.bak"
helm lint "$out/agent"
helm lint "$out/agent" -f "$out/agent/values-production.yaml"
helm package "$out/agent" --version "$VERSION" --app-version "$GITHUB_SHA" -d "$out"
chart="$out/agent-$VERSION.tgz"
helm template agent "$chart" -f "$out/agent/values-production.yaml" > "$out/rendered"
for component in api aegra next; do
  grep -F "image: \"$registry-$component:$GITHUB_SHA\"" "$out/rendered"
done
test "$(grep -c '^kind: NetworkPolicy' "$out/rendered")" = 2
helm template agent "$chart" -f "$out/agent/values-kind.yaml" > "$out/kind"
test "$(grep -c '^kind: Deployment' "$out/kind")" = 2
cp "$chart" "${DESTINATION:-.}/"
