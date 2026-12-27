#!/bin/bash
# setup.sh : puts the programs of others into the home of the factory and makes the sandbox. Can be run again: what is ready stays.
# Nothing outside the home is touched: a Dagu, Claude or Codex of the person stays as it is.
set -eo pipefail; . "$(dirname "$0")/place.sh"; mkdir -p bin msb dagu
say(){ echo "• $*"; }; die(){ echo "Остановился: $*" >&2; exit 1; }
[ "$(uname -sm)" = "Darwin arm64" ] || die "пока Shapito работает только на Mac с Apple Silicon."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || die "нужен Python 3.9 или новее. Поставь инструменты разработчика: xcode-select --install"
git --version > /dev/null 2>&1 || die "нужен git. Поставь инструменты разработчика: xcode-select --install"
[ ${#H} -le 48 ] || die "путь $H слишком длинный для песочницы. Задай короткий: SHAPITO_HOME=/короткий/путь"
[ "$(df -g "$H" | awk 'NR==2{print $4}')" -ge 8 ] || die "нужно 8 ГБ свободного места."
get(){ # name, address, checksum: nothing is unpacked or run before the sum agrees
 [ -f "bin/$1.sum" ] && [ "$(cat "bin/$1.sum")" = "$3" ] && { say "$1 уже есть"; return; }
 say "скачиваю $1"; d=$(mktemp -d "$H/get.XXXXXX"); trap 'rm -rf "$H"/get.*' EXIT
 curl -fsSL --retry 3 "${SHPT_MIRROR:-$2}" -o "$d/a.tgz" || die "не скачалось: $2"
 [ "$(shasum -a 256 "$d/a.tgz" | cut -d' ' -f1)" = "$3" ] || die "$1: файл не тот, контрольная сумма не совпала. Ничего из него не запускал."
 mkdir "$d/x"; tar -xzf "$d/a.tgz" -C "$d/x"; for f in $4; do mv -f "$d/x/$f" "bin/$f"; done; echo "$3" > "bin/$1.sum"; rm -rf "$d"; }
get dagu https://github.com/dagucloud/dagu/releases/download/v2.31.1/dagu_2.31.1_darwin_arm64.tar.gz 862c95254f05a29a60460b17c5746b79477e7d8ee1cae07a05457945c579fa76 dagu
get microsandbox https://github.com/superradcompany/microsandbox/releases/download/v0.8.7/microsandbox-darwin-aarch64.tar.gz 1956b5435c507b37953a03042d4ef9b82a9874a7016432a893552cd927f8a37f "msb libkrunfw.5.dylib"
S=shpt-agents-$(shasum -a 256 "$F/image/setup.sh" | cut -c1-8); export MSB_HOME="$H/msb"
if [ "$(cat sandbox 2>/dev/null)" = "$S" ]; then say "песочница уже есть"; else
 say "готовлю песочницу, это несколько минут"; msb rm -f shpt-setup > /dev/null 2>&1 || true; msb snapshot remove -f "$S" > /dev/null 2>&1 || true
 msb run -n shpt-setup -u 0 -m 3G --root-disk 6G --copy-file "$F/image/setup.sh:/setup.sh" node:22-bookworm-slim -- sh /setup.sh > setup.log 2>&1 && grep -q '^READY' setup.log || die "песочница не собралась. Подробности: $H/setup.log"
 msb snapshot create -q --sandbox shpt-setup -n v1 "$S" >> setup.log 2>&1 || die "песочница не сохранилась. Подробности: $H/setup.log"
 msb rm -f shpt-setup > /dev/null 2>&1; echo "$S" > sandbox; fi
python3 "$F/place.py"; say "фабрика готова"
