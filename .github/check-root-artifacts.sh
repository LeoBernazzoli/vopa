#!/usr/bin/env bash
# Root write policy check: fails if .log/.json/.html outputs land in the
# repository root instead of artifacts/.
# Run as: bash .github/check-root-artifacts.sh
set -euo pipefail

ROOT_DIR="$(git rev-parse --show-toplevel)"
VIOLATIONS=0

for ext in log json html; do
    for f in "$ROOT_DIR"/*."$ext"; do
        [ -e "$f" ] || continue
        # Allow known root config files
        case "$(basename "$f")" in
            package.json|tsconfig.json|pyproject.json|*.config.json) continue ;;
        esac
        echo "WARNING: Root artifact found: $(basename "$f")"
        VIOLATIONS=$((VIOLATIONS + 1))
    done
done

if [ "$VIOLATIONS" -gt 0 ]; then
    echo ""
    echo "Found $VIOLATIONS artifact(s) in repository root."
    echo "Please move outputs to artifacts/ subdirectories."
    exit 1
else
    echo "Root is clean — no stray artifacts."
fi
