# Source this in every shell of the swarm (docs/plan/swarm/brief.md): the shared Python, no way to a paid model, and
# the settings the tests need. Some machines add a real key to outgoing calls by themselves, so the block matters.
. "${MP_VENV:-$HOME/.mp-swarm}/bin/activate"
. "$(git rev-parse --show-toplevel)/testkit/no_paid_calls.sh"
export MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0 HEAVY_SLOTS="${HEAVY_SLOTS:-2}"
