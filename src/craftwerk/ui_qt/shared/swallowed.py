"""The swallowed debug channel: a trace of each error a host site catches and continues past."""

from agentkern import debug as _dbg

CHANNEL = "swallowed"
_dbg.register_channel(CHANNEL, "errors a host site catches and continues past, with the site")


def swallowed(site: str, exc: BaseException) -> None:
    """Log a caught error and the site that caught it; a no-op while the channel is off."""
    _dbg.log(CHANNEL, f"{site}: {type(exc).__name__}: {exc}")
