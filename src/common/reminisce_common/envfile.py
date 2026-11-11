"""Read KEY=VALUE settings files (.env.example, .env) for tools that run on the host.

The services get their settings from docker compose. Host-side tools (tests, scripts) read the
same files with this one parser, layered like compose: .env.example first, then .env on top.
"""

from pathlib import Path


def parse_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE pairs; skips blank and comment lines and strips ` # inline comments`."""
    values = {}
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if not sep or line.lstrip().startswith("#"):
            continue
        values[key.strip()] = value.split(" #")[0].strip()
    return values


def read_env_files(root: Path) -> dict[str, str]:
    """.env.example overlaid with .env (if present). An empty value in .env means "not set
    here", so it never blanks a default from .env.example."""
    values = parse_env_file(root / ".env.example")
    local = root / ".env"
    if local.is_file():
        values.update({k: v for k, v in parse_env_file(local).items() if v})
    return values
