"""An append-only, hash-chained audit log (JSON lines).

Each entry records who did what, when, and the SHA-256 of the previous entry; its own hash
covers all of that. Editing, deleting or reordering any earlier line breaks every hash after
it, so ``verify`` can show exactly where a log was tampered with. This is evidence, not
security: whoever holds the file can rewrite the whole chain, so the latest hash should also
be stored elsewhere (e.g. in the signed report).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def _digest(entry: dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def head(self) -> str:
        entries = self.entries()
        return str(entries[-1]["hash"]) if entries else GENESIS

    def append(self, actor: str, action: str, **details: Any) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "seq": len(self.entries()),
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "actor": actor,
            "action": action,
            "details": details,
            "prev": self.head(),
        }
        entry["hash"] = _digest(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True, default=str) + "\n")
        return entry

    def verify(self) -> list[str]:
        """Problems found, empty if the chain is intact."""
        problems = []
        prev = GENESIS
        for i, e in enumerate(self.entries()):
            if e.get("seq") != i:
                problems.append(f"entry {i}: sequence number {e.get('seq')}")
            if e.get("prev") != prev:
                problems.append(f"entry {i}: does not follow entry {i - 1}")
            if e.get("hash") != _digest(e):
                problems.append(f"entry {i}: contents changed after it was written")
            prev = str(e.get("hash"))
        return problems
