# The Append-Only Log

Dev-Center records everything as an ever-growing log. New events are **added** to
the top; old ones are never overwritten.

## What this buys you

- **Reversibility** — any reduction (fold, hide, restore) can be undone by pointing
  back to an earlier entry.
- **Honesty** — the history shows what really happened, in order.
- **Safety** — the app cannot lose your data behind your back.

## The one exception

You may *deliberately* delete your own data. That is your choice, made explicitly —
distinct from the app never destroying anything on its own.
