"""E4: the honest baseline arm - what everyone else does (eval-harness s5.1).
A plain message-LIST loop: no store, no assembler, no sweeps, no findings, no
folds. Over-budget => truncate OLDEST (after msg 0). Driven by the SAME
ScriptedLLM as the full arm. DO NOT make this share HarnessRun machinery -
shared help understates AND dishonestly flavors the lift."""
from __future__ import annotations


def _est_tokens(msg: dict) -> int:
    return max(1, len(str(msg.get("content", ""))) // 4)


class BaselineRun:
    """Usage:
        b = BaselineRun(script=ScriptedLLM([...]), window_tokens=8000)
        b.run("do the thing")
        assert b.metrics["fold_events"] == 0   # honesty is self-policed
    """

    def __init__(self, script, window_tokens: int = 8000,
                 truncate_fraction: float = 0.8, turn_limit: int = 25):
        self.script = script
        self.window_tokens = int(window_tokens)
        self.truncate_fraction = float(truncate_fraction)
        self.turn_limit = int(turn_limit)
        self.messages: list[dict] = []
        self.truncated_count = 0
        # negative asserts AS metrics: the arm polices its own honesty (s5.1)
        self.metrics = {"tokens": 0, "tool_calls": 0, "fold_events": 0,
                        "findings_written": 0, "prefix_breaks": 0,
                        "reprocess_events": 0, "truncated_msgs": 0}

    def _truncate_if_over(self):
        budget = int(self.window_tokens * self.truncate_fraction)
        while (len(self.messages) > 2
               and sum(_est_tokens(m) for m in self.messages) > budget):
            # drop the OLDEST non-initial message - naive, deliberately
            dropped = self.messages.pop(1)
            self.truncated_count += 1
            self.metrics["truncated_msgs"] = self.truncated_count
            del dropped  # gone forever: the point of the baseline

    def run(self, prompt: str) -> dict:
        self.messages.append({"role": "user", "content": prompt})
        for _ in range(self.turn_limit):
            self._truncate_if_over()
            ast_content, tool_starts = "", []
            for etype, edata in self.script(None, "", list(self.messages), [], {}):
                if etype == "text":
                    ast_content += edata
                elif etype == "tool_start":
                    tool_starts.append(edata)
                    self.metrics["tool_calls"] += 1
            self.messages.append({"role": "assistant", "content": ast_content})
            if not tool_starts:
                break  # natural exit, same shape as AgentLoop
            for ts in tool_starts:
                self.messages.append({"role": "tool",
                                      "content": f"[baseline: no tool execution for {ts.get('name')}]"})
        self.metrics["tokens"] = sum(_est_tokens(m) for m in self.messages)
        return self.metrics
