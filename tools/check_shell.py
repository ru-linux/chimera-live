#!/usr/bin/env python3
"""Lint every tracked/new shell source; no sandbox/build trees are traversed."""
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def shell_files():
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    ).split(b"\0")
    result = []
    for name in sorted(set(names)):
        path = ROOT / name.decode()
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_bytes()
        if path.suffix == ".sh" or text.startswith(b"#!/bin/sh"):
            result.append(path)
    return result


def main():
    for tool in ("dash", "shellcheck"):
        if not shutil.which(tool):
            sys.exit(f"Required tool not found: {tool}")
    sources = shell_files()
    for path in sources:
        text = path.read_text()
        if text.splitlines()[0] != "#!/bin/sh":
            sys.exit(f"{path}: shell scripts must start with #!/bin/sh")
        # Supplement ShellCheck's POSIX syntax checks with a GNU-userland ban.
        # The short options used by this project are also listed in README.md.
        forbidden = re.search(
            r"(?m)\b(?:ls|cp|rm|grep|sed|awk|find|tar)\s+[^\n]*"
            r"(?:--[a-z]|-printf\b|-regextype\b|-maxdepth\b|-mindepth\b|"
            r"-readable\b|-writable\b|-iname\b|-i\b|-P\b)", text
        )
        if forbidden:
            sys.exit(f"{path}: nonportable utility invocation: {forbidden.group()}")
        subprocess.run(["dash", "-n", str(path)], cwd=ROOT, check=True)
    subprocess.run(["shellcheck", "-s", "sh", *map(str, sources)], cwd=ROOT, check=True)
    print(f"PASS: dash -n / shellcheck -s sh / utility policy: {len(sources)} shell files")


if __name__ == "__main__":
    main()
