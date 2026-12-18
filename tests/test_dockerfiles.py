"""Dockerfile.vercel must build the same image as Dockerfile, on Vercel's port.

Vercel's Container Runtime sends requests to port 80 unless the project sets a
PORT variable, while Dockerfile keeps 8000 for `docker run` and the current
host. A second Dockerfile drifts silently (a new COPY added to one file only
breaks just one deploy target), so this pins the two files together.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERCEL_PORT = "80"


def _instructions(path: Path) -> list[str]:
    """Return a Dockerfile's instructions with comments dropped and line continuations folded."""
    instructions: list[str] = []
    pending = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.endswith("\\"):
            pending += line[:-1].strip() + " "
            continue
        instructions.append(" ".join((pending + line).split()))
        pending = ""
    assert not pending, f"{path.name} ends inside a line continuation"
    return instructions


def _ports(instructions: list[str]) -> set[str]:
    """Collect every port number set through ENV PORT= or EXPOSE."""
    ports: set[str] = set()
    for line in instructions:
        ports.update(re.findall(r"\bPORT=(\d+)", line))
        if line.startswith("EXPOSE "):
            ports.update(line.split()[1:])
    return ports


def _without_ports(instructions: list[str]) -> list[str]:
    """Blank out port numbers so two files can be compared on everything else."""
    out = []
    for line in instructions:
        line = re.sub(r"\bPORT=\d+", "PORT=<port>", line)
        if line.startswith("EXPOSE "):
            line = "EXPOSE <port>"
        out.append(line)
    return out


def test_vercel_dockerfile_listens_on_vercel_default_port():
    vercel = _instructions(ROOT / "Dockerfile.vercel")
    assert _ports(vercel) == {VERCEL_PORT}


def test_vercel_dockerfile_matches_dockerfile_except_port():
    base = _instructions(ROOT / "Dockerfile")
    vercel = _instructions(ROOT / "Dockerfile.vercel")
    assert _without_ports(vercel) == _without_ports(base)
