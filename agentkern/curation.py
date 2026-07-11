"""K6 curation matrix - the ONE autonomy resolver (memory.md s8.2).
Pure function: (decision_kind, options) -> autonomy verdict. No I/O.
The gate at ToolRegistry.execute consults this; N tools, one resolver."""

# s8.2 defaults - today's behavior expressed as data. Unlisted kind = autonomous
# (the implicit default before K6), so unregistered tools are unaffected.
DEFAULTS = {
    "proc_stdin": "confirm",   # 1084: F11 stdin injection

    "save_finding": "autonomous",
    "distill":      "autonomous",
    "evict":        "confirm",
    "supersede":    "confirm",
    "delete":       "human-only",
}
VERDICTS = ("autonomous", "confirm", "suggest", "human-only")


def decision_for(kind, options=None):
    """Resolve the autonomy verdict for a decision-kind.
    options['curation_matrix'][kind] overrides DEFAULTS[kind].
    A session autonomy grant (options['autonomy_grant'] True, or the legacy
    options['allow_agent_delete'] for kind='delete') RELAXES confirm/human-only
    to autonomous - it changes WHO authorizes, never the mechanism."""
    opts = options or {}
    if not kind:
        return "autonomous"
    matrix = (opts.get("curation_matrix") or {})
    # 1084: fail-CLOSED - a tool that DECLARES a kind with no row gets
    # confirm, never autonomous (gate-not-prompt; the DEFAULTS-gap hole).
    verdict = matrix.get(kind, DEFAULTS.get(kind, "confirm"))
    if verdict not in VERDICTS:
        verdict = "autonomous"
    granted = bool(opts.get("autonomy_grant"))
    if kind == "delete" and opts.get("allow_agent_delete"):
        granted = True   # legacy delete opt-in maps to the grant (byte-parity)
    if granted and verdict in ("confirm", "human-only"):
        return "autonomous"
    return verdict


def needs_authorization(kind, options=None):
    """True if the op may not auto-execute (confirm/suggest/human-only after grant)."""
    return decision_for(kind, options) != "autonomous"
