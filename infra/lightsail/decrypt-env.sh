#!/usr/bin/env bash
# Decrypt an age ciphertext into apps/backend/.env (or a chosen path).
# Never prints secret values. After decrypt, use: node scripts/env_check.mjs NAME
#
# Usage:
#   bash infra/lightsail/decrypt-env.sh \
#     --identity ~/aidjobs-age-identity.txt \
#     --ciphertext /path/to/env.age \
#     --output ~/AidJobs/apps/backend/.env
#
# Local smoke (identity stays off git; see testdata/README.md):
#   age-keygen -o ~/aidjobs-age-identity.txt
#   age -r '<age1...>' -o /tmp/env.age infra/lightsail/testdata/throwaway.env.example
#   bash infra/lightsail/decrypt-env.sh \
#     --identity ~/aidjobs-age-identity.txt \
#     --ciphertext /tmp/env.age \
#     --output /tmp/aidjobs-throwaway.env \
#     --check AIDJOBS_DB_URL AIDJOBS_DISABLE_SCHEDULER
set -euo pipefail

IDENTITY=""
CIPHERTEXT=""
OUTPUT=""
CHECK_NAMES=()

die() { printf 'decrypt-env: ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf 'decrypt-env: %s\n' "$*"; }

usage() {
  cat <<'EOF'
Usage: decrypt-env.sh --identity PATH --ciphertext PATH --output PATH [--check NAME ...]

Decrypts with age (-d). Writes OUTPUT with mode 600. Does not cat or echo values.
Optional --check runs node scripts/env_check.mjs on the listed names (set/length/shape only).
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --identity) IDENTITY="${2:-}"; shift 2 ;;
    --ciphertext) CIPHERTEXT="${2:-}"; shift 2 ;;
    --output) OUTPUT="${2:-}"; shift 2 ;;
    --check) shift; while [ $# -gt 0 ] && [[ "$1" != --* ]]; do CHECK_NAMES+=("$1"); shift; done ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

[ -n "$IDENTITY" ] || die "--identity required"
[ -n "$CIPHERTEXT" ] || die "--ciphertext required"
[ -n "$OUTPUT" ] || die "--output required"
[ -f "$IDENTITY" ] || die "identity not found: $IDENTITY"
[ -f "$CIPHERTEXT" ] || die "ciphertext not found: $CIPHERTEXT"
command -v age >/dev/null 2>&1 || die "age not on PATH (https://age-encryption.org/)"

out_dir="$(dirname "$OUTPUT")"
mkdir -p "$out_dir"
tmp="$(mktemp "${out_dir}/.aidjobs-env.XXXXXX")"
chmod 600 "$tmp"
cleanup() { rm -f "$tmp"; }
trap cleanup EXIT

# age writes plaintext to stdout; capture to a 600 temp file, never log it.
if ! age -d -i "$IDENTITY" -o "$tmp" "$CIPHERTEXT"; then
  die "age decrypt failed (identity/ciphertext mismatch?)"
fi

# Atomic-ish replace: move into place then chmod.
mv -f "$tmp" "$OUTPUT"
trap - EXIT
chmod 600 "$OUTPUT"
log "wrote $OUTPUT (mode 600); contents not printed"

if [ "${#CHECK_NAMES[@]}" -gt 0 ]; then
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  root="$(cd "$script_dir/../.." && pwd)"
  checker="$root/scripts/env_check.mjs"
  [ -f "$checker" ] || die "env_check.mjs not found at $checker"
  # env_check reads apps/backend/.env relative to cwd. Stage a private layout so
  # arbitrary --output paths still work without printing values.
  stage="$(mktemp -d)"
  mkdir -p "$stage/apps/backend"
  abs_out="$(cd "$(dirname "$OUTPUT")" && pwd)/$(basename "$OUTPUT")"
  ln -sf "$abs_out" "$stage/apps/backend/.env"
  (cd "$stage" && node "$checker" "${CHECK_NAMES[@]}")
  rm -rf "$stage"
fi
