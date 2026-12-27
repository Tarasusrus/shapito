#!/bin/bash
# login.sh : logins of its own for Shapito, apart from those of the person. No key is shown or written to a log.
. "$(dirname "$0")/place.sh"; X=${SHPT_CODEX_HOME:-$HOME/.codex-shapito}
for p in claude codex; do command -v $p > /dev/null || { echo "Нужна программа $p: войти без неё нельзя. Поставь её и повтори."; exit 1; }; done
if [ -f "$X/auth.json" ] && [ "$1" != again ]; then echo "Codex: вход есть"; else
 echo "Codex: откроется браузер. Обычный вход Codex на этом компьютере не изменится."; mkdir -p "$X"; chmod 700 "$X"
 grep -qs credentials_store "$X/config.toml" || echo 'cli_auth_credentials_store = "file"' >> "$X/config.toml"; CODEX_HOME=$X codex login || exit 1; fi
if security find-generic-password -s shapito-claude > /dev/null 2>&1 && [ "$1" != again ]; then echo "Claude: вход есть"; else
 echo "Claude: в конце появится токен sk-ant-oat…, скопируй его."; claude setup-token || exit 1
 printf 'Вставь токен, его не будет видно, и нажми Enter: '; read -rs T; echo; T=$(printf %s "$T" | tr -d '[:space:]')
 case "$T" in sk-ant-oat*) printf 'add-generic-password -U -a shapito -s shapito-claude -w "%s"\n' "$T" | security -i > /dev/null && echo "Claude: вход есть, лежит в связке ключей";; *) echo "Это не похоже на токен, не сохранил."; exit 1;; esac; fi
