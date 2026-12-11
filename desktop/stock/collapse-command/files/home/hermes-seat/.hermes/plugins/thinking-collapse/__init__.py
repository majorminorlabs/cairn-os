"""Adds /collapse — fold or unfold the model's thinking in the chat.

The chat's thinking section has three modes: ``expanded`` (all thinking visible, always
open — the default), ``collapsed`` (folded under a "▸ Thinking" line) and ``hidden``
(off). ``/collapse`` flips between folded and all-visible; with an argument it sets a
mode directly. It writes the same ``display.sections.thinking`` setting the built-in
``/verbose details thinking <mode>`` uses, so the two stay in sync.
"""
from __future__ import annotations

_KEY = "display.sections.thinking"
_MODES = ("collapsed", "expanded", "hidden")
_LABEL = {
    "collapsed": "collapsed — folded under a ▸ Thinking line",
    "expanded": "expanded — all thinking visible, always open",
    "hidden": "hidden — no thinking",
}
_HELP = (
    "/collapse — fold or unfold the model's thinking in the chat\n"
    "  /collapse           toggle folded ↔ all visible\n"
    "  /collapse on        fold it under a ▸ Thinking line\n"
    "  /collapse off       show all thinking, always open\n"
    "  /collapse hidden    no thinking at all\n"
    "  /collapse status    show the current mode"
)
_ALIASES = {
    "on": "collapsed", "collapse": "collapsed", "collapsed": "collapsed", "fold": "collapsed",
    "off": "expanded", "expand": "expanded", "expanded": "expanded", "show": "expanded", "all": "expanded",
    "hidden": "hidden", "hide": "hidden", "none": "hidden",
}


def _current_mode() -> str:
    """The effective thinking-section mode (``expanded`` is the default)."""
    try:
        from hermes_cli.config import load_config
        display = (load_config() or {}).get("display") or {}
        mode = str((display.get("sections") or {}).get("thinking") or "").strip().lower()
    except Exception:
        mode = ""
    return mode if mode in _LABEL else "expanded"


def _set_mode(mode: str) -> None:
    from hermes_cli.config import get_config_path
    from hermes_cli.config_backend import write_config_key
    write_config_key(get_config_path(), _KEY, mode)


def _handle_collapse(raw_args: str = "", **kwargs) -> str:
    arg = (raw_args or "").strip().lower().split()[0] if (raw_args or "").strip() else ""
    if arg in {"status", "state", "?"}:
        return f"Thinking display: {_LABEL[_current_mode()]}."
    if arg in {"help", "-h", "--help"}:
        return _HELP
    if arg in {"", "toggle", "cycle"}:
        target = "expanded" if _current_mode() == "collapsed" else "collapsed"
    elif arg in _ALIASES:
        target = _ALIASES[arg]
    else:
        return f"Unknown option: {arg}\n\n{_HELP}"
    try:
        _set_mode(target)
    except Exception as exc:  # never surface a traceback in the chat
        return f"Could not change the thinking display: {exc}"
    return f"Thinking display set to {_LABEL[target]}."


def register(ctx) -> None:
    ctx.register_command(
        "collapse",
        handler=_handle_collapse,
        description="Fold or unfold the model's thinking in the chat.",
    )
