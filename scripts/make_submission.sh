#!/usr/bin/env bash
# Build the submission zip: code, data, README, docs, reports, deliverables.
# Excludes .env, caches, the venv and per-ticket run caches.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-submission_pantrio_triage.zip}"
rm -f "$OUT"
python - "$OUT" <<'PY'
import sys, zipfile, pathlib
out = sys.argv[1]
root = pathlib.Path(".")
skip_dirs = {".venv", "__pycache__", ".pytest_cache", ".cache", ".adk", "runs", ".git"}
skip_files = {".env", out}
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(root.rglob("*")):
        if p.is_dir() or any(part in skip_dirs for part in p.parts) or p.name in skip_files \
                or p.suffix in (".pyc", ".zip") or p.name.endswith(".egg-info") or ".egg-info" in str(p):
            continue
        z.write(p, pathlib.Path("pantrio-triage") / p)
        n += 1
print(f"{out}: {n} files")
PY
