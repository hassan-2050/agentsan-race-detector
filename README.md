# Races hiding in green traces

Four AI agents finish a school yearbook overnight, sharing one small database. This project reads their **passing** traces back from Sentry, predicts which steps could collide, then forces each collision to see if it is real.

![Nine forced orders before and after the fixes](post/fig-orders.png)

Version 1, on the yearbook:

| | Normal runs correct | Forced runs correct | Races found |
|---|---|---|---|
| Before | 50 of 50 | 15 of 45 | 9 |
| First fix | 50 of 50 | 35 of 45 | 0 |
| Second fix | 70 of 70 | 45 of 45 | 0 |

## Version 2

The first detector trusted version checks, and missed the order bugs behind them. Version 2 reports those too, and was frozen (git tag `detector-freeze`) before the clinic app was written. 640 runs, 3 apps, 2 models, every conflicting pair forced into the opposite order:

![Harmful orders found by each detector](post/fig-v2-found.png)

| | Error monitoring | V1 | V2 |
|---|---|---|---|
| Harmful orders found | 0 of 87 | 54 of 87 | 86 of 87 |
| In the held-out clinic app | 0 of 38 | 24 of 38 | 38 of 38 |
| False alarms, out of 153 harmless orders | 0 | 26 | 44 |
| Precision | none raised | 0.68 | 0.66 |
| Recall | 0.00 | 0.62 | 0.99 |
| F1 | 0.00 | 0.65 | 0.79 |

190 forced runs gave a wrong result, and Sentry created no issue for any of them, because nothing threw an exception.

Overhead (`results2/overhead.json`): about 11 microseconds per tool call to record reads and writes, no extra tokens, and 0.06 ms to check a finished trace.

![Forced runs that broke each app, before and after each fix](post/fig-v2-fixes.png)

- `agentsan2/detector.py`, `rules.py`: the detector, and the app rules it can use (plain data)
- `agentsan2/engine.py`, `apps/`: the harness and the three apps
- `agentsan2/bench.py`, `analyse.py`, `sentry_read.py`: runs, scoring, and reading spans back from Sentry
- `results2/main/`: the counted runs. `results2/posthoc/`: fix 4, decided after seeing them. The other folders are pilots and are not counted
- `post/results.html`: every method, every case

```
python -m pytest tests2                 # no model or Sentry needed
./run-counted.sh                        # set the model paths inside first
python -m agentsan2.analyse results2/main --source sentry
python -m agentsan2.overhead            # what the detector costs
python -m agentsan2.demo                # one live clinic run with a bad order forced
```

## Version 1: how it works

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
