#!/usr/bin/env bash
set -euo pipefail

PROFILE="COMPUTE"
PERFLEVEL="manual"
SCLK_LEVELS=(0 1)

ROCM_SMI="/usr/bin/rocm-smi"
LOGGER_TAG="w6800-tune"

log() {
  logger -t "$LOGGER_TAG" "$*"
  echo "$*"
}

if [[ ! -x "$ROCM_SMI" ]]; then
  echo "rocm-smi not found at $ROCM_SMI" >&2
  exit 1
fi

log "Applying W6800 tuning: profile=$PROFILE perflevel=$PERFLEVEL sclk_levels=${SCLK_LEVELS[*]}"

"$ROCM_SMI" --setprofile "$PROFILE"
"$ROCM_SMI" --setperflevel "$PERFLEVEL"
sleep 1
"$ROCM_SMI" --setsclk "${SCLK_LEVELS[@]}"

log "Result:"
"$ROCM_SMI" --showprofile
"$ROCM_SMI" --showperflevel
"$ROCM_SMI" --showclocks
