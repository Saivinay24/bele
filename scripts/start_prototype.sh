#!/bin/sh
# One command to run the Bele prototype: the API and the built phone web app on one port.
#   sh scripts/start_prototype.sh            (port 8000; PORT=8100 to change; FRESH=1 starts on a new seeded database; SEED=0 leaves it empty)
# Phones on the same Wi-Fi open http://<this machine's address>:8000
# BELE_DEMO=1: one-time codes are shown on screen (no SMS gateway), sign-ups are active at once, and the test clock
# is available. BELE_DEAL_LOCK=1: binding bids with an earnest deposit, full payment per load before it moves.
# BELE_LANGS: the farmer languages offered; the prototype adds English (for judges and testing) to Kannada, Telugu
# and Hindi. A server started without BELE_LANGS offers the three farmer-script languages only.
cd "$(dirname "$0")/.." || exit 1
if [ ! -f web/dist/index.html ]; then (cd web && npm install && npm run build) || exit 1; fi
DB="${BELE_DB_FILE:-$PWD/prototype.sqlite3}"
if [ "${FRESH:-0}" = "1" ] && [ -f "$DB" ]; then mkdir -p superseded && mv "$DB" "superseded/prototype-$(date +%Y%m%d-%H%M%S).sqlite3"; fi
export BELE_DEMO=1 BELE_DEAL_LOCK=1 BELE_DB="sqlite:///$DB" BELE_LANGS="${BELE_LANGS:-kn,te,hi,en}" PYTHONPATH=src
# a database with no lot yet is seeded at startup (farmers' lots, buyers with needs and bids, transporters, finished
# sales): bele/seed.py create_seeded_app
export BELE_SEED="${SEED:-1}"
exec .venv/bin/python -m uvicorn bele.seed:create_seeded_app --factory --host 0.0.0.0 --port "${PORT:-8000}"
