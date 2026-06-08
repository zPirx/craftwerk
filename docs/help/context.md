# Context & Memory

The agent has two kinds of memory.

## Short-term: context

**Context** is the conversation currently in front of the agent — bounded, because
no model can hold unlimited history. As it fills, older turns are folded into
summaries or set aside.

## Why nothing is lost

Every reduction is **reversible**. Folding, hiding, and setting-aside are all
recorded as overlays on the log, never deletions. You can always reclaim a turn.

## Long-term: knowledge

Durable findings about your project are saved separately as **knowledge** — facts
that outlive any single conversation.
