#!/bin/bash
# Installs Shapito for this user: curl -fsSL https://github.com/Tarasusrus/shapito/releases/latest/download/install.sh | bash
# Everything goes to ~/.shapito, and one link to ~/.local/bin. Can be run again.
main(){ set -eo pipefail; V=@VERSION@; SUM=@SUM@; A=$HOME/.shapito/app; L=$HOME/.local/bin/shapito
die(){ echo "Остановился: $*" >&2; exit 1; }
[ "$(uname -sm)" = "Darwin arm64" ] || die "пока Shapito работает только на Mac с Apple Silicon."
mkdir -p "$A" "$HOME/.local/bin"; d=$(mktemp -d "$A/get.XXXXXX"); trap 'rm -rf "$d"' EXIT
[ ! -e "$L" ] && [ ! -L "$L" ] || [[ "$(readlink "$L")" = "$A/"* ]] || die "$L уже есть, и это не ссылка на Shapito. Убери или переименуй его и повтори."
echo "Ставлю Shapito $V"; curl -fsSL --retry 3 "${SHAPITO_FROM:-https://github.com/Tarasusrus/shapito/releases/download/$V}/shapito-$V-darwin-arm64.tar.gz" -o "$d/a.tgz" || die "не скачалось."
[ "$(shasum -a 256 "$d/a.tgz" | cut -d' ' -f1)" = "$SUM" ] || die "файл не тот, контрольная сумма не совпала. Ничего из него не запускал."
mkdir "$d/x"; tar -xzf "$d/a.tgz" -C "$d/x"; rm -rf "${A:?}/$V"; mv "$d/x" "$A/$V"; ln -sfn "$A/$V" "$A/current"
mkdir -p "$HOME/.shapito/factory/bin"; for b in shapito recorder; do ln -sfn "$A/current/bin/$b" "$HOME/.shapito/factory/bin/$b"; done
"$A/current/factory/setup.sh" < /dev/null; ln -sfn "$A/current/bin/shapito" "$L"
case ":$PATH:" in *":$HOME/.local/bin:"*) W=shapito;; *) W=$L;; esac
echo; echo "Готово. Дальше: $W login, потом в папке своего git-проекта: $W do"; }
main
