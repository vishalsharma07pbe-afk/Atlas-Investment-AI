#!/usr/bin/env python3
"""Convert resolved Maven runtime and installed Python packages to an OSV input."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import quote

MAVEN = re.compile(
    r"\s+([\w.-]+):([\w.-]+):jar:([\w.+-]+):(compile|runtime)(?:\s.*)?"
)
PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")


def sbom(maven: str, python_packages: list[dict]) -> dict:
    components = []
    if "The following files have been resolved:" not in maven:
        raise ValueError("MAVEN_RUNTIME_INVENTORY_MISSING")
    for line in maven.splitlines():
        if not line.startswith("   ") or not line.strip():
            continue
        match = MAVEN.fullmatch(line)
        if not match:
            raise ValueError("UNRECOGNIZED_MAVEN_RUNTIME_PACKAGE")
        group, name, version, _ = match.groups()
        components.append({"type": "library", "group": group, "name": name, "version": version,
                           "purl": f"pkg:maven/{group}/{name}@{quote(version, safe='')}"})
    if not components or not python_packages:
        raise ValueError("RUNTIME_INVENTORY_EMPTY")
    for row in python_packages:
        name, version = row["name"].lower(), row["version"]
        if not PACKAGE.fullmatch(name) or not PACKAGE.fullmatch(version):
            raise ValueError("INVALID_PYTHON_PACKAGE")
        components.append({"type": "library", "name": name, "version": version,
                           "purl": f"pkg:pypi/{name}@{quote(version, safe='')}"})
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "components": components}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", required=True, type=Path)
    parser.add_argument("--python-packages", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    value = sbom(args.maven.read_text(encoding="utf-8"), json.loads(args.python_packages.read_bytes()))
    args.output.write_text(json.dumps(value), encoding="utf-8")


if __name__ == "__main__":
    main()
