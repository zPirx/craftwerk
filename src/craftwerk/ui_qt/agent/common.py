"""What the agent controller and its parts share: the debug channel and the context hygiene lines."""

from craftwerk.ui_qt.shared import theme


CH_THINKING = "thinking"  # debug channel: the agent titlebar shows the thinking state line

# what the chat shows in an evicted container, per hygiene action; a keep_result pin is never greyed
HYGIENE_STUBS = {
    "size_cap": "[auto-evicted: oversized result - restore_evicted to reload, or grep a span]",
    "size_cap_store": "[auto-evicted: oversized result - restore_evicted to reload, or grep a span]",
    "ephemeral_sweep": "[auto-collapsed: transient introspection result]",
}
# actions the chat names in a system line: evictions that take content out of the context
HYGIENE_CHAT_LABELS = {
    "size_cap": "oversized tool result(s) auto-evicted",
    "size_cap_store": "oversized tool result(s) auto-evicted",
}


def _hygiene_chat_line(d):
    """The chat system line for a hygiene_report that took content out of the context, else None."""
    label = HYGIENE_CHAT_LABELS.get(d.get("action"))
    count = int(d.get("count") or 0)
    if not label or not count:
        return None
    tok = int(d.get("tokens") or 0)
    size = (f" ({tok / 1000:.1f}k tokens)" if tok >= 1000 else f" ({tok} tokens)") if tok else ""
    return (
        f'<div style="color:{theme.FG_MUTE};margin-top:6px;border-left:2px solid {theme.WARN};'
        f'padding-left:8px">Context hygiene: {count} {label}{size} - restore_evicted reloads them.</div>'
    )
