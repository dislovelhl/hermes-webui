#!/usr/bin/env bash
# setup_legalguard_provider.sh
# Idempotent bootstrap: registers LegalGuard as a named custom_providers entry
# in ~/.hermes/webui/config.yaml so hermes-webui routes requests to port 30000.
#
# Usage:
#   bash scripts/setup_legalguard_provider.sh           # live run
#   bash scripts/setup_legalguard_provider.sh --dry-run # validate only, no writes
#
# WARNING (Issue #195): env-var bleed between concurrent hermes-webui sessions
# is confirmed at N>=2 (HERMES_SESSION_KEY / HERMES_SESSION_ID leak).
# Until Issue #195 is fixed, run ONLY ONE browser/CLI session at a time.

set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
    [[ "$arg" == "--dry-run" ]] && DRY_RUN=1
done

LEGALGUARD_URL="http://127.0.0.1:30000"
CONFIG_PATH="${HOME}/.hermes/config.yaml"

# ── 1. Check LegalGuard service ─────────────────────────────────────────────
echo "==> Checking LegalGuard service at ${LEGALGUARD_URL}/v1/models ..."
if ! curl -sf "${LEGALGUARD_URL}/v1/models" -m 5 -o /dev/null; then
    echo ""
    echo "ERROR: LegalGuard is not reachable at ${LEGALGUARD_URL}"
    echo "Start it first:"
    echo ""
    echo "  bash /root/start_acgs_legalguard_webservice.sh"
    echo ""
    if [[ $DRY_RUN -eq 1 ]]; then
        echo "(--dry-run: skipping exit so validation continues)"
    else
        exit 1
    fi
else
    echo "    LegalGuard reachable."
fi

# ── 2. Check / write config.yaml ────────────────────────────────────────────
echo "==> Checking ${CONFIG_PATH} ..."

python3 - <<'PYEOF'
import sys, pathlib, shutil, datetime

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML not available — install with: pip install pyyaml")
    sys.exit(1)

import os
dry_run = os.environ.get("_SETUP_DRY_RUN", "0") == "1"
cfg_path = pathlib.Path(os.path.expanduser("~/.hermes/config.yaml"))
cfg_path.parent.mkdir(parents=True, exist_ok=True)

if cfg_path.exists():
    existing = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
else:
    existing = {}

custom_providers = existing.get("custom_providers", [])
if not isinstance(custom_providers, list):
    custom_providers = []

already = any(
    "LegalGuard" in str(e.get("name", ""))
    for e in custom_providers
    if isinstance(e, dict)
)

if already:
    print("    LegalGuard entry already present — skipping write.")
elif dry_run:
    print("    --dry-run: would append LegalGuard entry to", cfg_path)
else:
    # Backup existing file
    if cfg_path.exists():
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = cfg_path.with_suffix(f".yaml.bak_{ts}")
        shutil.copy2(cfg_path, bak)
        print(f"    Backup saved to {bak}")

    custom_providers.append({
        "name": "LegalGuard (ACGS local)",
        "base_url": "http://127.0.0.1:30000/v1",
        "model": "ACGS Legalguard",
    })
    existing["custom_providers"] = custom_providers
    cfg_path.write_text(
        yaml.dump(existing, default_flow_style=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"    Written: {cfg_path}")

# Verify parse
cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
ok = any("LegalGuard" in str(e.get("name", "")) for e in cfg.get("custom_providers", []))
print("    config_parse_ok:", ok)
if not ok and not dry_run:
    sys.exit(1)
PYEOF

# ── 3. Safety warning ───────────────────────────────────────────────────────
echo ""
echo "┌─────────────────────────────────────────────────────────────────┐"
echo "│  WARNING — Issue #195 (env-var bleed)                           │"
echo "│  Do NOT run concurrent hermes-webui sessions until #195 is      │"
echo "│  fixed.  HERMES_SESSION_KEY / HERMES_SESSION_ID leak at N>=2.   │"
echo "│  MVP testing must be single-user only.                          │"
echo "└─────────────────────────────────────────────────────────────────┘"
echo ""

# ── 4. Smoke test hint ──────────────────────────────────────────────────────
echo "==> Smoke test commands:"
echo ""
echo "  # Verify LegalGuard models endpoint:"
echo "  curl -sf http://127.0.0.1:30000/v1/models | python3 -m json.tool | grep 'ACGS Legalguard'"
echo ""
echo "  # Single completion (direct to LegalGuard):"
echo "  curl -sf http://127.0.0.1:30000/v1/chat/completions \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d '{\"model\":\"ACGS Legalguard\",\"messages\":[{\"role\":\"user\",\"content\":\"Define duty of care in Canadian law in one sentence.\"}],\"max_tokens\":80}' \\"
echo "    | python3 -m json.tool"
echo ""
echo "Done."
