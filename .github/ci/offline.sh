# Run a workflow step with loopback only. Drop privileges before executing project code.
set -eu
exec sudo unshare --net -- sh -ec '
    ip link set lo up
    exec sudo -u "$1" -- env -i HOME="$2" PATH="$3" LANG=C.UTF-8 CI=true \
        UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never HF_HUB_OFFLINE=1 ANONYMIZED_TELEMETRY=False \
        EVAL_MODE=replay TOOLS_MODE=fixture LD_LIBRARY_PATH="$5" bash -euo pipefail "$4"
' sh "$(id -un)" "$HOME" "$PATH" "$1" "${LD_LIBRARY_PATH:-}"
