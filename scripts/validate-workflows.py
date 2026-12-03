#!/usr/bin/env python3
"""Guard gegen unmaskierte Secrets in $GITHUB_ENV (Issue #194).

Regel: Ein Token/Secret darf nur dann nach $GITHUB_ENV geschrieben werden, wenn
im selben Step vorher ``::add-mask::`` fuer **dieselbe** Variable lief. Besser:
gar nicht exportieren, sondern step-lokal halten.

Geprueft werden die aktuell bekannten Variablen TS_TOKEN und ACCESS_TOKEN.
Heredoc-Writes (z. B. PRIVATE_KEY in 00-generate-ssh-key) sind bewusst nicht
Teil dieses Guards; sie werden in einem separaten Follow-up-Issue behandelt.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

WRITE = re.compile(r"(?:echo|printf)\b.*?\b(TS_TOKEN|ACCESS_TOKEN)=.*GITHUB_ENV")
RHS = re.compile(r"(?:TS_TOKEN|ACCESS_TOKEN)=\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?")
MASK = re.compile(r"::add-mask::\s*\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?")

LOOKBACK = 10


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if not WRITE.search(line):
            continue
        m = RHS.search(line)
        if not m:
            errors.append(f"{path}:{i + 1}: TS_TOKEN/ACCESS_TOKEN-Export ohne erkennbare Quelle.")
            continue
        var = m.group(1)
        start = max(0, i - LOOKBACK)
        masked = any(
            MASK.search(lines[j]) and MASK.search(lines[j]).group(1) == var
            for j in range(start, i)
            if not lines[j].lstrip().startswith("#")
        )
        if not masked:
            errors.append(
                f"{path}:{i + 1}: '{var}' wird nach GITHUB_ENV geschrieben, aber "
                f"::add-mask::{{{var}}} fehlt davor (#194)."
            )
    return errors


def main() -> int:
    root = Path.cwd()
    wf_dir = root / ".github" / "workflows"
    if not wf_dir.is_dir():
        print(f"FEHLER: {wf_dir} nicht gefunden (cwd={root})", file=sys.stderr)
        return 2
    errors: list[str] = []
    files = sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")))
    for path in files:
        errors.extend(check_file(path))
    if errors:
        print("Workflow-Secret-Hygiene: Verstoesse gefunden (#194):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"Workflow-Secret-Hygiene: OK ({len(files)} Workflows geprueft, keine unmaskierten Exporte).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
