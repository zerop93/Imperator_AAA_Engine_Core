#!/bin/sh
set -e
setsid python3 /app/systems_architecture/agents/sandbox/sandbox_ollama_server.py > /tmp/sandbox_ollama.log 2>&1 < /dev/null &
sleep 1
exec python3 /app/systems_architecture/agents/blender/blender_ticket_pipeline.py --sandbox "$@"