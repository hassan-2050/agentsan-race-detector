# Races hiding in green traces

Four AI agents finish a school yearbook overnight, sharing one small database. This project reads their **passing** traces back from Sentry, predicts which steps could collide, then forces each collision to see if it is real.

![Nine forced orders before and after the fixes](post/fig-orders.png)

| | Normal runs correct | Forced runs correct | Races found |
|---|---|---|---|
| Before | 50 of 50 | 15 of 45 | 9 |
| First fix | 50 of 50 | 35 of 45 | 0 |
| Second fix | 70 of 70 | 45 of 45 | 0 |

## How it works

- `agentsan/yearbook.py`: the four agents, the two fixes, and the switch that forces an order
- `agentsan/telemetry.py`: the Sentry spans (`gen_ai.invoke_agent`, `gen_ai.chat`, `gen_ai.execute_tool`)
- `agentsan/sentry_read.py`: reads the tool spans back from Sentry
- `agentsan/detector.py`: finds pairs of steps that touch the same data with nothing ordering them
- `agentsan/book.py`: the shared database and the checker for the finished book
- `results/`: every run behind the numbers above, one JSON line each

## Run it

You need an OpenAI-compatible model server with tool calling. I used Qwen3-30B-A3B (Q4_K_M) with `llama-server`.

```
pip install -r requirements.txt
cp .env.example .env            # then fill it in
python -m pytest tests          # no model or Sentry needed
python -m agentsan.demo         # one live night with a bad order forced
python -m agentsan.run natural --n 50
python -m agentsan.run predict  # reads from Sentry, needs the Sentry CLI signed in
python -m agentsan.run forced --reps 5
python -m agentsan.run report
```

Add `--fixed 1` or `--fixed 2` to try a fix. `results/` already holds my runs, and finished run IDs are skipped, so move that folder away to start fresh.
