"""Exercise the same stdio MCP transport used by the chat client."""
import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify(repo):
    directory = Path(__file__).parent
    subprocess.run([sys.executable, directory / "app.py", repo, "init"], check=True)
    params = StdioServerParameters(command=sys.executable, args=[str(directory / "adapter.py"), str(repo)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == {
            "current_source", "apply_source", "undo_change"}
        source = (directory / "checklist.c").read_text()
        assert not (await client.call_tool("apply_source", {"source": source})).is_error
        assert (await client.call_tool("apply_source", {"source": "invalid C"})).is_error
        assert (await client.call_tool("current_source", {})).content[0].text == source
        assert not (await client.call_tool("undo_change", {})).is_error
        assert not subprocess.check_output(["git", "--git-dir", repo, "ls-tree", "HEAD"])
        print("PASS: MCP discovery, apply, reject, read and undo")


with tempfile.TemporaryDirectory() as work:
    asyncio.run(verify(Path(work) / "app.git"))
