#!/usr/bin/env bash
# Create the lab signing keys (caller tokens, approver assertions) in ./secrets, once. Implements: SEC-21 (T-029).
# The directory is 0700 and git-ignored. The files are 0444 because Compose file secrets are bind mounts and
# the container user (UID 10001) is not the host owner; the 0700 directory keeps other host users out.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p secrets
chmod 0700 secrets
for name in caller_jwt_key approver_jwt_key; do
  if [[ ! -s secrets/$name ]]; then
    head -c 48 /dev/urandom | base64 | tr -d '\n' > "secrets/$name"
    echo "created secrets/$name"
  fi
  chmod 0444 "secrets/$name"
done
