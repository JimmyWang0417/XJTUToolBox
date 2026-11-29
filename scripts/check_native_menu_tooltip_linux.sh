#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0

python="$1"
machine="$2"
export QT_OPENGL=software LIBGL_ALWAYS_SOFTWARE=1
xvfb-run -a "$python" scripts/check_native_menu_tooltip.py xcb --machine "$machine"

wayland_runtime=$(mktemp -d)
chmod 700 "$wayland_runtime"
export XDG_RUNTIME_DIR="$wayland_runtime" WAYLAND_DISPLAY=wayland-tooltip-test XDG_SESSION_TYPE=wayland
weston --backend=headless-backend.so --use-pixman --no-config --idle-time=0 \
    --width=1024 --height=768 --socket="$WAYLAND_DISPLAY" >"$wayland_runtime/weston.log" 2>&1 &
weston_pid=$!
trap 'kill "$weston_pid" 2>/dev/null || true; wait "$weston_pid" 2>/dev/null || true' EXIT

for ((attempt = 0; attempt < 60; attempt++)); do
    test ! -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" || break
    kill -0 "$weston_pid" 2>/dev/null || break
    sleep 0.15
done
if [ ! -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]; then
    cat "$wayland_runtime/weston.log"
    exit 1
fi

"$python" scripts/check_native_menu_tooltip.py wayland --machine "$machine"
