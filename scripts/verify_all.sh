#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [1/2] Running Backend & Database pytest suite..."
backend/.venv/bin/pytest -c backend/pyproject.toml -v

if [ -f "frontend/package.json" ]; then
  echo "==> [2/2] Running Frontend typecheck, unit tests, and production build..."
  cd frontend
  npx tsc --noEmit
  npm run test
  npm run build
else
  echo "==> [2/2] Frontend package.json not scaffolded yet; skipping frontend checks."
fi

echo "==> All checks passed!"
