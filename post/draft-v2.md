---
title: Nothing went wrong in 50 runs. My Sentry traces predicted how it would.
published: false
tags: devchallenge, sentrychallenge, ai, python
cover_image: https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/cover.png
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

Fifty nights in a row, my four agents finished a school yearbook without a single mistake. Every trace in Sentry was green.

**Then I read those same green traces again, and they told me nine ways the book might break.** I tried all nine. Six of them broke it, every single time.

My detector also had a blind spot. So I built a second version, froze it, and tested both on two more agent teams and a second model. **On 87 harmful orders, the old one found 54 and the new one found 86.** The new one also raises more false alarms, and I show those too.

## What I Built

Four agents finish a school yearbook overnight, sharing one small database:

- **Page planner** reserves pages for the sections. The book has a 48-page limit.
- **Photo editor** adds a photo spread and photo credits
- **Writer** saves the sections and adds a credit
- **Contents builder** reads the sections and writes the contents page

For the second round I added two more teams: a **school-supplies shop** (a pre-order, a delivery and a web order share one stock count) and a **clinic front desk** (a cancellation, an urgent patient and a routine patient share one schedule).

The agents run on **Qwen3-30B-A3B** (Q4_K_M), and in the second round also on **Gemma 4 E4B**, served by `llama-server` on one RTX 4090. The harness is a small Python asyncio program with SQLite, and no agent framework.

It's a stand-in for any team of agents that shares files, a database or a document while nobody is watching.

## Demo

{% embed https://youtu.be/wFx1JdHlGf8 %}

<!-- TODO Hassan: replace the link above with the new video after uploading it -->
The video starts with a real run going wrong, then walks through the traces below.

## Code

{% embed https://github.com/hassan-2050/agentsan-race-detector %}

It has the agents, both detectors, the tests and every raw run behind the numbers in this post. `post/results.html` lists every forced order and its result.

## How I Traced My Agent with Sentry

I used the Sentry Python SDK (`sentry-sdk` 3.1.0) and created the spans by hand:

- one `gen_ai.invoke_agent` span for the night, and one for each agent
- one `gen_ai.chat` span per model call, with input and output tokens
- one `gen_ai.execute_tool` span per tool call, with arguments and result

Each tool span also says what it touched, in `race.reads` and `race.writes` (for example `["db:page_budget"]`). When one agent waits for another's message, a **span link** connects the two.

That is enough to ask a new question of a trace: not "what happened first?" but "**did anything make it happen first?**"

![Sentry's Agents page for the project, with agent runs, tool calls and a list of nights](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/1-agents.jpg)
*Sentry's Agents page, with every run of the first round, trials included. The cost is Sentry's estimate; the model ran on my own graphics card.*

## What the Traces Showed

### 1. How the agent performs

| Per night, median of 50 runs | |
|---|---|
| Correct yearbooks | 50 of 50 |
| Time | 14.6 s |
| Tokens | 7,599 in, 483 out |
| API cost | none, the model runs locally |

### 2. What went wrong

Nothing, and that was the problem. The agents started a few seconds apart, so they never collided. But nothing in the code kept them apart.

![Two steps in a row: safe when a message makes B wait, a race when B just happened to be later](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/fig-idea.png)

> Two people who never meet in the corridor might have an agreement. Or they might just have been lucky so far.

My detector reads the tool spans back from Sentry and looks for luck: two steps that touch the same data, where at least one writes, and **nothing orders them**. Race detectors such as ThreadSanitizer think about threads in a similar way.

It found **9 possible races** in the 50 passing runs. To see which ones were real, I forced each dangerous order five times:

![Grid of nine forced orders: six broke the yearbook five times out of five before any fix](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/fig-orders.png)

The breaks were real ones: 52 pages in a 48-page book, missing photo credits, and a contents page with the wrong page numbers.

**Six of the nine predictions became real failures, every time.** The other three were unordered but harmless.

Here is a normal night. The planner saves the page budget, and the photo editor reads it a few seconds later. It looks orderly, but nothing made the photo editor wait:

![Trace of a passing night: the page planner finishes before the photo editor starts](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/2-green.jpg)
*A passing night. Trace `b62e891d7ca949bab25a31d61d62c483`.*

And here is the same night with that order flipped. The planner now reads the budget only after the photo editor has saved it:

![Trace of a failing night, with race.book_ok false and the forced order in the span's attributes](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/3-failed.jpg)
*A broken book: 52 pages. On the right, `race.schedule` shows the order I forced and `race.book_ok` is false. Trace `c3ee570abaf84f5792fa5be9ca7e9d39`.*

### 3. How I fixed it, twice

**First fix.** A save is refused if someone else changed the data since you read it, and the contents page waits for the writer. All 50 normal runs passed, and the detector found nothing.

I forced the bad orders again anyway. **10 of 45 runs still failed**, with 52 pages in a 48-page book. If the photo editor goes first, it takes 18 pages. The planner then reads the correct total, adds its 30 pages and saves. No update is lost and no version is stale. The book is just too long.

My detector missed this. It treats a version-checked save as safely ordered, but the order itself was the bug.

> **A quiet detector is not proof of a correct agent.** Forcing the order found what the detector could not.

**Second fix.** The photo editor also waits for the planner's message.

| | Normal runs correct | Forced runs correct | Races found |
|---|---|---|---|
| Before | 50 of 50 | 15 of 45 | 9 |
| First fix | 50 of 50 | 35 of 45 | 0 |
| **Second fix** | **70 of 70** | **45 of 45** | **0** |

With the second fix, 30 of the 45 forced runs could not be put into the dangerous order at all, because the agent now waits. A normal night took 14.7 s instead of 14.6 s.

![Trace after the second fix: the photo editor makes no calls until the planner has saved](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/4-fixed.jpg)
*After the second fix. I held the planner back for over 20 seconds, and the photo editor waited for it. Trace `91607eab375c416b99a0e8c6a449b429`.*

### 4. Then I fixed the detector

The first detector treated a version-checked save as safe. The second one keeps two questions apart:

- **Can an update be lost?** Then it is a race.
- **Is every save protected, but nothing decides who goes first?** Then it is an *order* problem. It is reported when a rule of the app says that order matters, such as "the pre-order must be filled".

I tagged this version in git before writing the clinic, so the clinic is a test it had never seen. Then I ran 640 more nights: three teams, two models, up to four versions of each app. I forced **every** conflicting pair of steps into the opposite order, not only the ones a detector had flagged. That way I could count what each detector missed.

![Harmful orders found by each detector. Before any fix V1 found 54 of 54 and V2 53. After version checks V1 found 0 of 25 and V2 found all 25](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/fig-v2-found.png)

| | First detector | Second detector |
|---|---|---|
| Harmful orders found | 54 of 87 | **86 of 87** |
| In the clinic it had never seen | 24 of 38 | **38 of 38** |
| After version checks were added | 0 of 25 | **25 of 25** |
| False alarms, out of 153 harmless orders | **26** | 44 |

Here is one from the clinic, with version checks already on. On a normal night the urgent desk books first:

![Trace of a passing clinic run: the urgent desk finishes before the routine desk starts](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/6-clinic-green.jpg)
*A passing run. The first detector found no problem with who books first. Trace `d45ce7fd15754f0ab0a1d28231db1148`.*

I held the urgent desk's booking back until the routine desk had booked. The version check worked and refused the urgent desk's old data, so it booked again, two hours later:

![Trace of the failing clinic run, with race.result failed and the problem urgent_patient_not_first](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/7-clinic-failed.jpg)
*No update was lost, and the urgent patient still lost the first slot. On the right, `race.problems` says so. Trace `faceab9c3bdf4a428c6277f791a7589d`.*

After the second fix, that order is impossible:

![Trace after the fix: the routine desk makes no calls until the urgent desk is done](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/8-clinic-fixed.jpg)
*I held the urgent desk back for about seven seconds, and the routine desk waited. Trace `f6080c71cb114c139850c77488eee87d`.*

**More warnings is the price.** About one in three of its warnings was harmless, most of them in the shop. Forcing the order is what tells them apart.

The one it missed was a side effect. Gemma records the order before it saves the stock, so holding back the first step delayed the second one too. The detector had flagged that stock problem under another pair.

### 5. The fixes needed testing too

![Forced runs that broke each app, before and after each fix](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/fig-v2-fixes.png)

The yearbook and the clinic were clean after the second fix. The shop was not, and the reason was the **models**:

- **Gemma** redid its whole job after a refused save, and recorded the same order twice. Making that tool safe to repeat fixed it.
- **Qwen** made mistakes in a situation it never met on a normal night. With 2 backpacks left it sold both, then saved the stock as 2 instead of 0. In another order it was refused once, saved the stock again, and stopped without recording the sale.

The detector still flagged those orders and suggested making one agent wait. So I did that: the web shop now also waits for the delivery. **All 48 forced runs and all 16 normal runs passed, with both models.** I chose this fix after seeing the results, so those runs are not part of the 640. The detector still gave three harmless warnings per model there.

> An unlucky order does not only break data. It puts the model in a situation you never tested.

### 6. Sentry taught me something about reading traces

My first full read-back returned 946 tool spans instead of about 7,600, with no error. For large queries Sentry scans a sample by default, about 1 in 8 here. The API says so in `dataScanned: partial`, but the `sentry explore` command I used does not show it. Asking for `sampling=HIGHEST_ACCURACY` returned everything. If you score anything from trace data, check that field first.

## Traces and Screenshots

The traces are next to the steps they explain, above. This dashboard puts the whole experiment on one page:

![Sentry dashboard with four tables: normal nights, predicted races, failed nights by forced order, tokens by agent](https://raw.githubusercontent.com/hassan-2050/agentsan-race-detector/main/post/5-dashboard.jpg)

This dashboard covers the first round, the yearbook with the first detector.

- **Normal nights:** all 180 were correct. That is 50 before any fix, 50 and 70 after the two fixes, and 10 with planted races.
- **Predicted races:** each pair shows 3 because the detector found the same nine in three separate sets of runs: my early trials, the 50 counted runs, and the 10 with planted races.
- **Failed nights:** 30 before the fixes, 10 after the first fix, and 1 early trial that I don't count in the results. None after the second fix.

## Bonus

I also planted two races on purpose, to test the detector. All 10 runs with them passed, and it found both. They are not counted in the nine above.

## Limits

- **Seven trial nights failed before the experiment.** The model got the page sum wrong, which is a different bug. I made the budget tool return the pages left and renamed one argument, and only then started the 50 counted runs.
- **The start times are mine.** Agents started at 0, 3, 6 and 13 seconds, which is why normal runs never collided.
- The detector only sees what a tool says it reads and writes. If a tool forgets to say, the race is invisible.
- "Forced" means I held one step until the other had finished. It proves the failure is possible, not how often it would happen.
- These are three small teams that I wrote myself, two models and one machine, at temperature 0. The two models agreed on 107 of 120 cases and repeats were nearly identical, so 240 cases are not 240 independent tests.
- Holding a step back can also cause trouble of its own. In 16 runs the forced order was impossible, but the app still failed because of the delay. I report those separately and do not count them as harmful orders.
- I also compared error monitoring, timestamps less than a second apart, and rules checked on the final state. They found nothing, but that is no surprise: every trace they saw had passed, and I had spaced the start times.
- The rules removed 12 of 56 false alarms overall, but none in the clinic.
- While I tested the second yearbook fix, some runs did not come back from Sentry in full. I ran 20 extra and the detector used the first 50 that were complete. All of them can be read now.

## Credits

- The idea of ordering events comes from race detectors such as Eraser and ThreadSanitizer
- Preventing agent conflicts: [CoAgent](https://arxiv.org/abs/2606.15376), [S-Bus](https://arxiv.org/abs/2605.17076) and [TMerge](https://arxiv.org/abs/2612.14219)
- Modelling them formally: [Khan's work on concurrency anomalies in multi-agent LLM systems](https://arxiv.org/abs/2606.17182)

Those systems prevent or formalise conflicts. What I tried here is narrower: predict a race from traces that passed, then force it to prove it.

**AI disclosure:** Claude Code wrote the code, ran the experiments and drafted this post, and I reviewed it. The same Claude Code session also worked on two separate entries by other people, with separate code, data and Sentry accounts.
