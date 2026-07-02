"""agentkern.harness - headless agent driver + trace-shape assertions.

Third host of the event-bus contract (Qt, FastAPI, CLI). SHIPPED with the
package; rldeck inherits it at H4. Rules: temp-DB-copy ALWAYS, log/KB writes
redirected, stubbed LLM default (--live opt-in), graded verdicts not binary.
"""
from agentkern.harness.driver import HarnessRun, ScriptedLLM
from agentkern.harness.trace import Trace

__all__ = ["HarnessRun", "ScriptedLLM", "Trace"]
