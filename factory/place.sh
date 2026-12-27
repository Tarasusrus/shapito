# Sourced by every script: F is the code, H the home of the factory. The script then works in H.
F=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); export SHAPITO_HOME="${SHAPITO_HOME:-$HOME/.shapito/factory}"; H=$SHAPITO_HOME
export DAGU_HOME="$H/dagu" PATH="$H/bin:$PATH"; mkdir -p "$H/runs" "$H/orders"; cd "$H" || exit 9
