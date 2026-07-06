"""Trace: the assertion vocabulary - queries over emitted AgentEvents.

This IS the harness API (decided before scenario #2, per H5 spec). A scenario
asserts SHAPE, not strings: fold_fired, keep_from, tool_sequence,
thinking_tokens, evictions, reread_after_own_edit.
"""
from __future__ import annotations
from typing import Any


class Trace:
    """Recorder + query surface over one HarnessRun's AgentEvents."""

    def __init__(self):
        self.events: list = []  # AgentEvent, in emit order

    # -- recorder (subscribe target) --
    def __call__(self, event):
        self.events.append(event)

    # -- primitive queries --
    def of_type(self, etype: str) -> list:
        return [e for e in self.events if e.type == etype]

    def count(self, etype: str) -> int:
        return len(self.of_type(etype))

    # -- vocabulary --
    def tool_sequence(self) -> list[str]:
        """Tool names in call order (tool_start events)."""
        return [e.data["name"] for e in self.of_type("tool_start")]

    def prefix_breaks(self) -> int:
        # patch801: 800 guard events; a stable-head scenario asserts 0
        return sum(1 for e in self.events if getattr(e, "type", None) == "prefix_break")

    def hygiene_actions(self) -> list:
        # patch804: (action, count) per hygiene_report event (803)
        return [(e.data.get("action"), e.data.get("count"))
                for e in self.events if getattr(e, "type", None) == "hygiene_report"]

    def fingerprint(self) -> str:
        # patch805: canonical behavior hash - event types + data-key shapes,
        # in order, never values. Same core+host => same fingerprint.
        import hashlib
        try:
            from agentkern.contract.shapes import CONTRACT_VERSION
        except Exception:
            CONTRACT_VERSION = 0
        parts = [f"v{CONTRACT_VERSION}"]
        for e in self.events:
            t = getattr(e, "type", "?")
            d = getattr(e, "data", None)
            keys = ",".join(sorted(d.keys())) if isinstance(d, dict) else ""
            parts.append(f"{t}({keys})")
        return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]

    def deferred(self) -> bool:
        """patch853: agent DEFERRED a soft-triggered fold (852 A4.2).
        A compaction_status carrying deferred:true, emitted in the band."""
        return any(isinstance(e.data, dict) and e.data.get("deferred")
                   for e in self.of_type("compaction_status"))

    def fold_fired(self) -> bool:
        """A compaction actually FOLDED (615: a noop or over_soft is NOT a fold)."""
        return bool(self.of_type("compaction_start") or self.of_type("compaction_cut")
                    or self.of_type("compaction_summary"))

    def keep_from(self):
        """The keep-from resolution (601): {'candidate','proposed','resolved'} or None."""
        evs = self.of_type("compaction_cut")
        return evs[-1].data if evs else None

    def thinking_tokens(self) -> int:
        """Approx thinking volume: sum of thinking delta lengths (chars/4)."""
        n = sum(len(e.data.get("delta", "")) for e in self.of_type("message_update")
                if isinstance(e.data, dict) and e.data.get("type") == "thinking")
        return n // 4

    def evictions(self) -> list[str]:
        """Names of tools whose results were auto-evicted (582/583) - read from
        the store, not events: query evict_stub rows written during the run."""
        from agentkern import store_db
        with store_db.connect() as c:
            rows = c.execute(
                "SELECT event_id FROM chat_turns WHERE in_context=2").fetchall()
        return [r[0] for r in rows]

    def reread_after_own_edit(self) -> list[str]:
        """Paths read AFTER this run edited them (discipline assert, 387-class)."""
        edited, violations = set(), []
        write_tools = {"apply_patch", "write_file", "replace_text", "replace_regex"}
        for e in self.of_type("tool_start"):
            name = e.data["name"]
            if name in write_tools:
                edited.add(e.data.get("id"))
        # coarse v1: any read_file tool_start following any write in event order
        seen_write = False
        for e in self.of_type("tool_start"):
            if e.data["name"] in write_tools:
                seen_write = True
            elif e.data["name"] == "read_file" and seen_write:
                violations.append(e.data.get("id", "?"))
        return violations

    def summary(self) -> dict[str, Any]:
        return {
            "evicted": getattr(self, "evicted_count", 0),
            "events": len(self.events),
            "turns": self.count("turn_start"),
            "tools": self.tool_sequence(),
            "prefix_breaks": self.prefix_breaks(),
            "hygiene": self.hygiene_actions(),
            "fingerprint": self.fingerprint(),
            "seq_range": getattr(self, "seq_range", (None, None)),
            "fold_fired": self.fold_fired(),
            "deferred": self.deferred(),
            "keep_from": self.keep_from(),
            "thinking_tokens": self.thinking_tokens(),
        }
