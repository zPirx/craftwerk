# Snapshots & Restore

A **snapshot** is a labeled bookmark of your whole project at one instant — your
code *and* the conversation up to that point. Creating one copies nothing; it just
records where things were. You can return to that instant later with **Restore**.

## What a snapshot records

Three small things, no file copies:

- **Git sha** — a fingerprint of your code at snapshot time (see below).
- **Chat ceiling** — how far the conversation had progressed (a sequence number).
- A short manifest of context state.

Because it stores pointers, not copies, snapshots are cheap and instant.

## Git sha

Your code is tracked by **git**, a version-control system that gives every saved
state a unique fingerprint called a **sha** (a string like `7701bb1…`). When you
snapshot, Dev-Center notes the current sha. Restoring means "put the code back to
exactly that fingerprint." Nothing is guessed — the sha names one precise state.

## Dirty edits are stashed first

A "dirty" working tree means you have unsaved or uncommitted edits in your files.
If you restore while the tree is dirty, those edits would normally be overwritten.
To prevent silent loss, Dev-Center **stashes** them first — git's stash is a safe
holding area — so your in-progress work is set aside, not destroyed. You can
recover stashed edits through git afterward.

## Truncates the chat view to its ceiling

Restoring sets the conversation **view** back to where it was at snapshot time (the
"ceiling"). Turns that came after are hidden from the active view — not deleted.
The conversation simply *shows* up to the snapshot's point again.

## The current state stays in history (append-only)

Dev-Center never rewinds by erasing. It works **append-only**: every action — even
"restore" — is recorded as a new entry on top of the log, never a deletion of old
entries. So when you restore, the state you left isn't lost; a new "restore" mark
is appended, and the view re-points to the earlier instant.

**Why append-only?** Because it makes every reduction reversible. If history could
be overwritten, an undo could destroy something permanently. By only ever adding,
the app guarantees that anything hidden, folded, or restored-past can be recovered
by pointing back to it — nothing is ever truly gone unless *you* deliberately
delete it. It's the core safety guarantee of the whole tool.
