# How the estimate works

Adding up model times gives the wrong answer, because dbt runs several at once
and some have to wait for others. So dbt-eta plays the run out.

1. **What will run.** It passes your selection to `dbt ls`, and reads the order
   from `target/manifest.json`. In a `build`, models also wait for the tests on
   the models above them.
2. **How long each takes.** The median of the last five times. Full refreshes are
   kept apart. A model with no past gets the median of the others.
3. **Play it out.** It fills your threads in the order dbt would, a model at a
   time, and notes when the last one ends. That is the time left.
4. **Keep correcting.** It plays the rest out again as models start and end. If
   today is slower than usual, the rest is stretched to match. A model past its
   usual time is given a little more, so the countdown never claims to be done.

The chain of models that decides the end is the one marked in orange on the
timeline. "Holding up the run" is the first model of that chain still going.
"To finish sooner" plays the run again with one model at half its time.

## When it will be off

- A model that is suddenly much slower, such as after a big load of data
- A warehouse that is waking up, or busy with other people's queries
- New models, until they have run once
- More threads than your warehouse can really run at once

If most of what is left has never been timed, it shows progress and no countdown.

## The code

| File | Does |
| --- | --- |
| `schedule.py` | The graph and the playing out. No files, no dbt. |
| `run.py` | What is planned, going and done |
| `history.py` | The saved times |
| `display.py` | Everything drawn on the screen |
| `cli.py` | Runs dbt and reads its JSON log |
