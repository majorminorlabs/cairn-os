"""Local prototype. Use a dedicated bare repository for one terminal app."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import uuid

IMAGE = "gcc:14-bookworm@sha256:5e927c284bf55a7dc796262e311a0703344f62f41f5621eb56843111b1d37e15"


def git(*args, data=None):
    return subprocess.check_output(["git", "--git-dir", str(repo), *args], input=data)


def head():
    result = subprocess.run(["git", "--git-dir", str(repo), "rev-parse", "--verify",
                             "--quiet", "refs/heads/app"], capture_output=True)
    return result.stdout.decode().strip()


def exercise(source, preview=False):
    if os.environ.get("HERMES_OS_RUNNER") == "bubblewrap":
        # RLIMIT_NPROC counts threads for the whole kiosk UID, including Hermes.
        command = [
            "prlimit", "--as=268435456", "--cpu=8", "--fsize=8388608",
            "--nofile=64", "--nproc=128", "--", "bwrap", "--unshare-all",
            "--die-with-parent", "--new-session", "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin", "--ro-bind", "/usr", "/usr",
            "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
            "--size", "33554432", "--tmpfs", "/tmp", "--chdir", "/tmp",
            "/bin/sh", "-ec", "/usr/bin/gcc -std=c11 -Wall -x c -o app - && exec ./app",
        ]
        subprocess.run(command, input=source, timeout=30, check=True,
                       stdout=subprocess.DEVNULL if preview else None,
                       stderr=subprocess.DEVNULL if preview else None)
        return
    name = "hermes-app-" + uuid.uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "-i", "--network", "none",
               "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--user", "65534:65534", "--memory", "256m", "--cpus", "1",
               "--pids-limit", "32", "--log-driver", "none",
               "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=32m,mode=1777",
               IMAGE, "sh", "-ec", "cd /tmp; cc -std=c11 -Wall -x c -o app - && exec ./app"]
    try:
        subprocess.run(command, input=source, timeout=30, check=True,
                       stdout=subprocess.DEVNULL if preview else None,
                       stderr=subprocess.DEVNULL if preview else None)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def activate(tree, parent, message):
    args = ["commit-tree", tree]
    if parent:
        args.extend(["-p", parent])
    commit = git(*args, "-m", message).decode().strip()
    git("update-ref", "refs/heads/app", commit, parent or "0" * 40)
    print(commit)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("repo", type=Path)
parser.add_argument("action", choices=["init", "apply", "run", "undo"])
parser.add_argument("source", nargs="?", type=Path)
args = parser.parse_args()
repo = args.repo.resolve()
if args.action == "init":
    repo.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "init", "--bare", "-b", "app", str(repo)], check=True)
    activate(git("mktree", data=b"").decode().strip(), "", "Empty workspace")
    sys.exit()
parent = head()
if not parent:
    parser.error("Initialize a dedicated app repository first")
if args.action == "apply":
    if not args.source:
        parser.error("apply requires a C source file")
    source = args.source.read_bytes()
    if len(source) > 65536:
        parser.error("Source exceeds 64 KiB")
    exercise(source, preview=True)
    blob = git("hash-object", "-w", "--stdin", data=source).strip()
    tree = git("mktree", data=b"100644 blob " + blob + b"\tapp.c\n").decode().strip()
    activate(tree, parent, "Apply " + args.source.name)
elif args.action == "run":
    if not git("ls-tree", parent, "app.c"):
        print("Empty workspace")
    else:
        exercise(git("show", parent + ":app.c"))
else:
    # Follow the logical edit history even when the latest commit is an undo.
    current = parent
    message = git("show", "-s", "--format=%s", current).decode().strip()
    if message.startswith("Restore "):
        current = message.split()[1]
    previous = git("rev-list", "--parents", "-n1", current).decode().split()[1:]
    if not previous:
        parser.error("Already at the empty workspace")
    target = previous[0]
    restored = git("show", "-s", "--format=%s", target).decode().strip()
    if restored.startswith("Restore "):
        target = restored.split()[1]
    activate(git("rev-parse", target + "^{tree}").decode().strip(), parent, "Restore " + target)
