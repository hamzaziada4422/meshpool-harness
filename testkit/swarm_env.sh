# Source this in every shell of the swarm (docs/plan/swarm/brief.md): the shared Python, no way to a paid model, and
# the settings the tests need. Some machines add a real key to outgoing calls by themselves, so the block matters.
# It is found beside this file, wherever the shell stands, and the way out is shut first: a missing block opens nothing.
for v in HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy; do export "$v=http://127.0.0.1:9"; done
unset MESHPOOL_API_KEY
. "${MP_VENV:-$HOME/.mp-swarm}/bin/activate"
. "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/no_paid_calls.sh" || echo "swarm_env.sh: the block on paid calls was not found. The way out stays shut." >&2
export MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0 HEAVY_SLOTS="${HEAVY_SLOTS:-2}"
