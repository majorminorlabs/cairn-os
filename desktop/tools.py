"""Hermes stdio server tools for the installed graphical seat."""
import client


def request(action, value=None):
    """Return refusals and failures as text: the MCP server replaces exception messages with a
    generic "Error executing tool", which would hide validation diagnostics from Hermes."""
    try:
        return client.request(action, value)
    except ValueError as error:
        return str(error)
    except OSError as error:
        return f"The graphical seat did not answer ({error}). Check workspace_history before retrying."


def register(server):
    @server.tool()
    def workspace_overview() -> str:
        """Call this first whenever the user wants to change, redesign or add to their screen or
        workspace (bars, menus, panels, launchers, docks, widgets, a desktop, clocks, layouts,
        where chat sits). Returns the guide to the workspace project (component format, placement,
        the JavaScript `hermes` API for window focus and app menus) and the current files, settings
        and history."""
        return request("workspace_overview")

    @server.tool()
    def read_workspace_file(path: str) -> str:
        """Read one file of the active workspace project, e.g. workspace.json or
        components/launcher/index.html."""
        return request("read_workspace_file", path)

    @server.tool()
    def apply_workspace_change(summary: str, files: dict[str, str] | None = None,
                               replacements: list[dict[str, str]] | None = None,
                               delete: list[str] | None = None, check_only: bool = False) -> str:
        """Create or revise workspace components and settings as one change, then make it live.
        summary: short description for the history, e.g. "Add a top bar with the focused app's menus".
        files: {path: full new content} for new or rewritten files (workspace.json or
        components/<name>/<file>). replacements: [{"path", "old", "new"}] edits where old occurs
        exactly once. delete: paths of files or whole components/<name> to remove.
        The seat validates the candidate, loads it off screen with the real focus and menu data,
        and only then replaces the running workspace and commits it to Git. On failure nothing
        changes and the diagnostics (JavaScript errors with file and line, invalid manifests) are
        returned so you can fix and retry. On success it returns the commit and what each component
        now shows. check_only=true runs the same checks without changing anything."""
        return request("apply_workspace_change", {"summary": summary, "files": files or {},
                                                  "replacements": replacements or [],
                                                  "delete": delete or [], "check_only": check_only})

    @server.tool()
    def workspace_status() -> str:
        """Inspect the running workspace: the focused app and the menus it exports, open windows,
        and for each component its screen region, the text it currently shows, JavaScript errors
        and console output. Use it to verify a change or diagnose a problem."""
        return request("workspace_status")

    @server.tool()
    def workspace_history(limit: int = 12) -> str:
        """List recent accepted workspace changes (commit, time, summary)."""
        return request("workspace_history", limit)

    @server.tool()
    def undo_workspace_change() -> str:
        """Undo the most recent workspace change (components or settings) and restore the previous
        running interface. Use this when the user says "undo that" about the workspace or screen.
        Repeated calls walk further back."""
        return request("undo")

    @server.tool()
    def change_workspace(action: str, value: str = "") -> str:
        """Quick predefined settings. set_chat_side left or right (where chat sits while apps are open),
        set_chat_width (percentage 25-60), set_chat_idle full or side (whether chat fills the screen
        when no apps are open), set_theme dark or light, set_layout minimal or familiar (Minimal: chat and the top bar;
        Familiar: adds a dock and chat as a side panel; the user's own components stay),
        name_machine (display name),
        undo (same as undo_workspace_change), settings (read current settings).
        Beyond these two layouts there is no built-in desktop: for any other interface, build
        components with workspace_overview and apply_workspace_change."""
        return str(request(action, value))

    @server.tool()
    def open_desktop_app(app: str) -> str:
        """Open or focus terminal, files or browser (Cairn Web). Open apps tile beside chat."""
        return request("open", app.lower())

    @server.tool()
    def close_desktop_app(app: str) -> str:
        """Request a normal window close for browser (Cairn Web), terminal or files."""
        name = app.strip().lower()
        return request("close", "browser" if name in ("firefox", "cairn web", "web") else name)

    @server.tool()
    def tile_two_apps(left: str, right: str) -> str:
        """Open or reuse two apps and arrange their existing windows side by side.
        Available names: terminal, files, browser."""
        return request("arrange", [left.lower(), right.lower()])
