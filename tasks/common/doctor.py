#!/usr/bin/env python
#MISE description="Template doctor task (no checks performed yet)"
"""Placeholder doctor task; override locally when a project needs custom checks."""


def diagnose() -> int:
    """Print template notice and exit successfully."""
    print("doctor: template task; no checks performed yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(diagnose())
