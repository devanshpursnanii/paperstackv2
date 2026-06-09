#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
VENV_ACTIVATE="$ROOT_DIR/.venv/bin/activate"

log() {
  printf '[paperstack] %s\n' "$*"
}

port_listening() {
  local port="$1"
  lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
}

worker_running() {
  pgrep -f "arq .*app.worker.WorkerSettings" >/dev/null 2>&1
}

launch_terminal_script() {
  local name="$1"
  local script_path="$2"

  if ! command -v osascript >/dev/null 2>&1; then
    log "osascript is not available. Run $script_path manually in a separate terminal."
    return 1
  fi

  osascript <<EOF >/dev/null
tell application "Terminal"
  activate
  do script "/bin/bash $(printf '%q' "$script_path")"
end tell
EOF

  log "started $name"
}

create_service_script() {
  local path="$1"
  local body="$2"
  cat >"$path" <<EOF
#!/usr/bin/env bash
set -euo pipefail
$body
EOF
  chmod +x "$path"
}

tmp_dir="$(mktemp -d "${TMPDIR:-/tmp}/paperstack-run.XXXXXX")"
trap 'rm -rf "$tmp_dir"' EXIT

backend_script="$tmp_dir/backend.sh"
frontend_script="$tmp_dir/frontend.sh"
redis_script="$tmp_dir/redis.sh"
arq_script="$tmp_dir/arq.sh"

create_service_script "$backend_script" "
cd \"$BACKEND_DIR\"
if [ -f \".env\" ]; then
  set -a
  source .env
  set +a
fi
if [ -f \"$VENV_ACTIVATE\" ]; then
  # shellcheck disable=SC1090
  source \"$VENV_ACTIVATE\"
fi
exec uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
"

create_service_script "$frontend_script" "
cd \"$FRONTEND_DIR\"
if [ -f \".env.local\" ]; then
  set -a
  source .env.local
  set +a
fi
exec npm run dev -- --hostname 0.0.0.0 --port 3000
"

create_service_script "$redis_script" "
exec redis-server --save '' --appendonly no
"

create_service_script "$arq_script" "
cd \"$BACKEND_DIR\"
if [ -f \".env\" ]; then
  set -a
  source .env
  set +a
fi
if [ -f \"$VENV_ACTIVATE\" ]; then
  # shellcheck disable=SC1090
  source \"$VENV_ACTIVATE\"
fi
exec arq app.worker.WorkerSettings
"

log "starting Paperstack services"

if port_listening 8000; then
  log "backend already listening on port 8000, skipping"
else
  launch_terminal_script "backend" "$backend_script"
fi

if port_listening 3000; then
  log "frontend already listening on port 3000, skipping"
else
  launch_terminal_script "frontend" "$frontend_script"
fi

if port_listening 6379; then
  log "redis already listening on port 6379, skipping"
else
  if command -v redis-server >/dev/null 2>&1; then
    launch_terminal_script "redis" "$redis_script"
  else
    log "redis-server not found; start Redis manually if needed"
  fi
fi

if worker_running; then
  log "arq worker already running, skipping"
else
  launch_terminal_script "arq worker" "$arq_script"
fi

log "done. Each service should be in its own Terminal window/tab."
