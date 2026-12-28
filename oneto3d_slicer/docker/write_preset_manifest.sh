#!/bin/bash
# Discover bundled OrcaSlicer presets, flatten inherit chains, write manifest.
set -euo pipefail

ROOT="${ORCA_INSTALL_ROOT:-/opt/orcaslicer/current}"
OUT="${ORCA_PRESET_MANIFEST:-/opt/orcaslicer/preset-manifest.json}"
FLAT_DIR="${ORCA_FLAT_PRESET_DIR:-/opt/orcaslicer/flattened}"

if [ ! -d "$ROOT" ]; then
  echo "write_preset_manifest.sh: missing ORCA install root: $ROOT" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
FLATTEN_PY="${SCRIPT_DIR}/flatten_presets_cli.py"
if [ ! -f "$FLATTEN_PY" ]; then
  FLATTEN_PY="/tmp/flatten_presets_cli.py"
fi
if [ ! -f "$FLATTEN_PY" ]; then
  echo "write_preset_manifest.sh: missing flatten_presets_cli.py" >&2
  exit 1
fi

pick_in_dir() {
  local dir="$1"
  shift
  [ -d "$dir" ] || return 1
  local f pat
  for pat in "$@"; do
    f="$(find "$dir" -type f -iname "$pat" 2>/dev/null | head -1 || true)"
    if [ -n "$f" ]; then
      echo "$f"
      return 0
    fi
  done
  return 1
}

QUOTE_DIR="${ORCA_QUOTE_PRESET_DIR:-}"
if [ -z "$QUOTE_DIR" ]; then
  if [ -d /opt/orcaslicer/quote-src ]; then
    QUOTE_DIR=/opt/orcaslicer/quote-src
  elif [ -d "$SCRIPT_DIR/../profiles/quote" ]; then
    QUOTE_DIR="$(cd "$SCRIPT_DIR/../profiles/quote" && pwd)"
  fi
fi

if [ -n "${QUOTE_DIR}" ] && [ -f "$QUOTE_DIR/Bambu_Lab_A1_0.4_nozzle.json" ] && [ -f "$QUOTE_DIR/0.20mm_Standard_BBL_A1.json" ]; then
  mkdir -p "$FLAT_DIR"
  cp "$QUOTE_DIR"/*.json "$FLAT_DIR/"
  python3 - "$FLAT_DIR" "$OUT" <<'PY'
import json, sys
from pathlib import Path
flat = Path(sys.argv[1])
out = Path(sys.argv[2])

def p(name: str) -> str:
    path = flat / name
    if not path.is_file():
        raise SystemExit(f"missing quote preset: {path}")
    return str(path)

process_020 = p("0.20mm_Standard_BBL_A1.json")
processes = {"0.2": process_020, "0.20": process_020}
for key, name in (
    ("0.08", "0.08mm_Extra_Fine_BBL_A1.json"),
    ("0.12", "0.12mm_Fine_BBL_A1.json"),
    ("0.16", "0.16mm_Optimal_BBL_A1.json"),
    ("0.24", "0.24mm_Draft_BBL_A1.json"),
):
    path = flat / name
    if path.is_file():
        processes[key] = str(path)
manifest = {
    "generated_by": "write_preset_manifest.sh",
    "flattened": True,
    "source": "bambu-studio-quote",
    "printers": {
        "bambu_a1": {
            "printer": p("Bambu_Lab_A1_0.4_nozzle.json"),
            "process_default": process_020,
            "process_by_layer": processes,
        }
    },
    "materials": {
        "pla": {"filament": p("Bambu_PLA_Basic_BBL_A1.json")},
        "petg": {"filament": p("Bambu_PETG_Basic_BBL_A1.json")},
        "asa": {"filament": p("Generic_ASA_BBL_A1.json")},
    },
}
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(f"Wrote Bambu Studio quote preset manifest: {out}")
PY
  exit 0
fi

BBL="$ROOT/resources/profiles/BBL"
PRINTER="$(pick_in_dir "$BBL/machine" '*Bambu Lab A1 0.4 nozzle.json' || true)"
FILAMENT_PETG="$(pick_in_dir "$BBL/filament" 'Bambu PETG Basic @BBL A1.json' || true)"
FILAMENT_PLA="$(pick_in_dir "$BBL/filament" 'Bambu PLA Basic @BBL A1.json' || true)"
FILAMENT_ASA="$(pick_in_dir "$BBL/filament" 'Bambu ASA @BBL A1.json' 'Bambu ASA @BBL A1 0.4 nozzle.json' || true)"
PROCESS_008="$(pick_in_dir "$BBL/process" '0.08mm Extra Fine @BBL A1.json' || true)"
PROCESS_012="$(pick_in_dir "$BBL/process" '0.12mm Fine @BBL A1.json' '*0.12*@BBL A1.json' || true)"
PROCESS_016="$(pick_in_dir "$BBL/process" '0.16mm Optimal @BBL A1.json' '*0.16*@BBL A1.json' || true)"
PROCESS_020="$(pick_in_dir "$BBL/process" '0.20mm Standard @BBL A1.json' || true)"
PROCESS_024="$(pick_in_dir "$BBL/process" '0.24mm Draft @BBL A1.json' '*0.24*@BBL A1.json' || true)"

if [ -z "$PRINTER" ] || [ -z "$FILAMENT_PETG" ] || [ -z "$FILAMENT_PLA" ] || [ -z "$PROCESS_020" ]; then
  echo "write_preset_manifest.sh: missing required A1 printer / PLA / PETG / 0.20 process" >&2
  exit 1
fi

python3 "$FLATTEN_PY" \
  --profiles-root "$ROOT/resources/profiles" \
  --out-dir "$FLAT_DIR" \
  --manifest "$OUT" \
  --printer "$PRINTER" \
  --process-008 "${PROCESS_008:-}" \
  --process-012 "${PROCESS_012:-}" \
  --process-016 "${PROCESS_016:-}" \
  --process-020 "$PROCESS_020" \
  --process-024 "${PROCESS_024:-}" \
  --filament-pla "$FILAMENT_PLA" \
  --filament-petg "$FILAMENT_PETG" \
  --filament-asa "${FILAMENT_ASA:-}"

echo "Wrote preset manifest: $OUT"
