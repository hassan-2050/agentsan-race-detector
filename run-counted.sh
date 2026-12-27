#!/bin/bash
# Counted runs: both models, one after the other, one run at a time. Resumable: run it again after an interruption.
cd "$(dirname "$0")"; mkdir -p logs; [ -f .env ] || { echo "missing .env"; exit 1; }
git diff --quiet detector-freeze -- agentsan2/detector.py agentsan2/rules.py agentsan2/baselines.py || { echo "detector differs from the frozen version"; exit 1; }
B=~/competition-ai/runtime/llama-cuda-v1.2.0/bin; export LD_LIBRARY_PATH=$B
one() {
  curl -s -m 1 localhost:11510/health >/dev/null && { echo "port 11510 is in use, stop that server first"; exit 1; }
  $B/llama-server -m "$2" --host 127.0.0.1 --port 11510 --alias $1 -ngl 99 -np 4 -c 32768 -ctk q8_0 -ctv q8_0 -fa on --jinja > logs/$1.log 2>&1 & S=$!
  trap 'kill $S 2>/dev/null' EXIT
  until curl -sf -m 1 localhost:11510/health >/dev/null; do kill -0 $S 2>/dev/null || { echo "$1 did not start"; exit 1; }; sleep 1; done
  .venv/bin/python -m agentsan2.bench --model $1 --out results2/main --natural 8 --reps 2 &&
  .venv/bin/python -m agentsan2.bench --model $1 --out results2/main --natural 8 --reps 2 --apps inventory --fixes 3
  kill $S; wait $S 2>/dev/null
}
one gemma-4-e4b ~/banny-ai/models/gemma-4-e4b-it-gguf/gemma-4-E4B_q4_0-it.gguf
one qwen3-30b-a3b ~/competition-ai/models/qwen3-30b/Qwen3-30B-A3B-Q4_K_M.gguf
