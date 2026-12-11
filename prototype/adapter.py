"""Hermes OS local stdio tool adapter for an operator-selected app workspace."""
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp.server.mcpserver import MCPServer

repo = Path(sys.argv[1]).resolve()
runner = Path(__file__).with_name("app.py")
server = MCPServer("hermes-os")


def change(*args: str) -> str:
    result = subprocess.run([sys.executable, runner, repo, *args], capture_output=True,
                            timeout=50, check=False)
    if result.returncode:
        raise ValueError("The proposed workspace change failed.")
    return result.stdout.decode().strip()


@server.tool()
def current_source() -> str:
    """Read the current committed terminal app source."""
    files = subprocess.check_output(["git", "--git-dir", repo, "ls-tree", "HEAD", "app.c"])
    if not files:
        return ""
    return subprocess.check_output(["git", "--git-dir", repo, "show", "HEAD:app.c"]).decode()


@server.tool()
def apply_source(source: str) -> str:
    """Compile and exercise a C terminal app and commit it if it succeeds."""
    data = source.encode()
    if not data or len(data) > 65536:
        raise ValueError("Provide between 1 and 65536 bytes of C source.")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "app.c"
        path.write_bytes(data)
        return change("apply", str(path))


@server.tool()
def undo_change() -> str:
    """Restore the previous working app source in a new commit."""
    return change("undo")


if __name__ == "__main__":
    server.run(transport="stdio")
