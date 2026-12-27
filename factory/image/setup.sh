#!/bin/sh
# Runs once, as root, in a fresh node:22-bookworm-slim with network: puts in what the agents and the checks of a project need.
# Later sandboxes start from its snapshot, without network, so everything must be here.
set -e; GO=go1.26.1.linux-arm64.tar.gz; SUM=a290581cfe4fe28ddd737dde3095f3dbeb7f2e4065cab4eae44dfc53b760c2f7
apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends git curl ca-certificates ripgrep python3 procps > /dev/null; rm -rf /var/lib/apt/lists/*
curl -fsSL https://go.dev/dl/$GO -o /tmp/go.tgz; echo "$SUM  /tmp/go.tgz" | sha256sum -c - > /dev/null; tar -C /usr/local -xzf /tmp/go.tgz; rm /tmp/go.tgz
npm i -g --silent @anthropic-ai/claude-code@2.1.358 @openai/codex@0.180.0
id agent > /dev/null 2>&1 || useradd -m -u 1500 agent; mkdir -p /work; chown agent /work
export PATH=/usr/local/go/bin:$PATH
su agent -c 'export PATH=/usr/local/go/bin:$PATH ; go env -w GOTOOLCHAIN=local GOFLAGS=-buildvcs=false; go build std; mkdir /tmp/w; cd /tmp/w; go mod init w > /dev/null 2>&1; printf "package w\nimport \"testing\"\nfunc TestW(t *testing.T) {}\n" > w_test.go; go vet ./... && go test ./... > /dev/null; rm -r /tmp/w'
claude --version; codex --version; go version; sync; echo READY
