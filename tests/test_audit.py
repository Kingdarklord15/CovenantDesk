import json
from pathlib import Path

from covenantdesk.audit.log import GENESIS, AuditLog


def test_chain_verifies(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    first = log.append("system", "loaded", issuer="X")
    second = log.append("keshav", "approved", note="ok")
    assert first["prev"] == GENESIS and second["prev"] == first["hash"]
    assert log.verify() == []


def test_edit_is_detected(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    log.append("system", "tested", status="potential_breach")
    log.append("keshav", "approved")
    lines = log.path.read_text().splitlines()
    entry = json.loads(lines[0])
    entry["details"]["status"] = "pass"  # quietly soften the record
    lines[0] = json.dumps(entry, sort_keys=True)
    log.path.write_text("\n".join(lines) + "\n")
    assert log.verify() == ["entry 0: contents changed after it was written"]


def test_deletion_is_detected(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    for i in range(3):
        log.append("system", f"step {i}")
    lines = log.path.read_text().splitlines()
    log.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
    problems = log.verify()
    assert any("does not follow" in p for p in problems)
