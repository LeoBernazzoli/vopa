# Artifacts Directory

This directory contains generated/runtime outputs only.

## Structure

1. `artifacts/runs/`:
   canonical location for new run folders.
2. `artifacts/logs/`:
   runtime logs (`root/`, `runtime/`).
3. `artifacts/exports/`:
   generated JSON/HTML/package exports.
4. `artifacts/reports/`:
   run reports and analysis snapshots.
5. `artifacts/results/`:
   result payloads and intermediate result sets.
6. `artifacts/outputs/`:
   legacy course output directories, kept for compatibility.
7. `artifacts/manifests/`:
   operational manifests/session files.

## Rule

Do not write generated artifacts in repository root.
