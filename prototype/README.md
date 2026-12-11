# First personalization experiment

On December 4, 2026, a Mac-hosted Linux container compiled and ran the Night Shift checklist. A second source revision changed its title to Day Shift. Invalid C failed compilation and left the active Git revision intact. Two successive undo operations restored Night Shift and then the empty workspace. Each invocation reopened the repository from disk.

To repeat, use Python 3, Git with a configured author, and Docker. From the project root run:

    trial=$(mktemp -d)
    python3 prototype/app.py "$trial/app.git" init
    python3 prototype/app.py "$trial/app.git" apply prototype/checklist.c
    python3 prototype/app.py "$trial/app.git" run
    python3 prototype/app.py "$trial/app.git" undo
    python3 prototype/app.py "$trial/app.git" run

A trial compile and execution must succeed before the Git reference advances. The runner rebuilds committed source using the same pinned compiler image. Container jobs have temporary storage, CPU and memory limits, a 30-second deadline and no network or host mounts. Docker is a development fixture. This experiment used reviewed source and direct CLI input. Interactive apps, untrusted output handling, the Hermes tool adapter, boot image, persistent Portal login and physical cold boot still require implementation or verification.

A second local check used the MCP Python client over stdio to discover the adapter's three tools, submit checklist.c, reject invalid C, read the retained source and undo the working change. Run prototype/verify_adapter.py with the dependencies in prototype/requirements.txt and Docker available. The adapter takes one operator-selected bare repository path. Runtime discovery inside Hermes remains to be verified.

The upstream Hermes CLI at revision 0009d168594ffabd0f326f9d63ac70bc264260fa also discovered current_source, apply_source and undo_change using its own "mcp test os" command. This check used a temporary home, an isolated config and an empty inherited environment on macOS. Install dependencies using Python 3.14 and the upstream frozen uv lock with the mcp extra. Plain pip-style resolution missed the project's dependency overrides.

A host integration test then submitted “Build Night Shift” to the real pinned Hermes chat CLI. The loopback fixture selected the MCP apply operation. Git recorded 9f2d859, and a separate launch of the committed app printed Night Shift. A fresh invocation submitted “Undo that,” producing restore commit 458c047 and an empty active tree. The test used scripted inference and the Docker compiler on the Mac. It exercised the client, local gateway, provider protocol, tool invocation and app repository. Earlier attempts exposed a slow gateway cold start, deferred tools, and the runtime's minimum model context requirement.
