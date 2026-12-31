#!/bin/bash
# release.sh VERSION DIR : builds what a release holds from the last commit: the archive and an install.sh that knows its checksum. Publishes nothing.
set -eo pipefail; cd "$(dirname "$0")/.."; V=$1; O=$2; mkdir -p "$O"; O=$(cd "$O" && pwd)
# map-fixture is the trial build that the checks make for themselves
[ "$V" = map-fixture ] || [ -f "$(git rev-parse --git-common-dir)/shapito-checked/$(git rev-parse 'HEAD^{tree}')/release" ] || { echo "this version has not passed its checks: factory/checks/run.sh release"; exit 1; }
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
git archive HEAD factory instruments method templates tools/sddlint.py shapito README.md LICENSE \
  .sdd/journal.jsonl .sdd/objects docs/agent-factory docs/factory-install | tar -x -C "$t"
mkdir "$t/third-party"; (cd "$t/shapito/vendor" && find . -name LICENSE -o -name PATENTS | tar -c -T - ) | tar -x -C "$t/third-party"
(cd "$t/shapito" && for b in shapito:. recorder:./recorder; do GOOS=darwin GOARCH=arm64 CGO_ENABLED=0 go build -trimpath -buildvcs=false -ldflags "-s -w" -o "$t/bin/${b%%:*}" "${b#*:}"; done); rm -rf "$t/shapito"
tar -czf "$O/shapito-$V-darwin-arm64.tar.gz" -C "$t" .
git show HEAD:install.sh | sed "s/@VERSION@/$V/; s/@SUM@/$(shasum -a 256 "$O/shapito-$V-darwin-arm64.tar.gz" | cut -d' ' -f1)/" > "$O/install.sh"; ls -l "$O"
