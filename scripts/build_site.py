"""Build a static, read-only snapshot of the app for GitHub Pages.

Renders every page through the app itself (FastAPI's test client), rewrites links to flat
.html files, and copies the report packs. No server needed to view it.

    uv run python scripts/signoff.py navi --decision clarify ...   # (packs, optional)
    uv run python scripts/build_site.py                            # -> site/
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def flat(path: str) -> str:
    if path in ("", "/"):
        return "index.html"
    if path.startswith("/reports/"):
        return "reports/" + path.removeprefix("/reports/")
    return path.strip("/").replace("/", "-").replace(".md", "") + ".html"


def main() -> None:
    os.environ["COVENANTDESK_STATIC"] = "1"
    os.environ.setdefault("COVENANTDESK_STATE", str(ROOT / "results"))
    from fastapi.testclient import TestClient

    from covenantdesk.app import main as app_module
    from covenantdesk.workflow.review import ISSUERS

    client = TestClient(app_module.app)
    pages = ["/", "/evals"]
    pages += [f"/issuer/{k}" for k in ISSUERS] + [f"/audit/{k}" for k in ISSUERS]
    results = ROOT / "results"
    for md in sorted(results.glob("*.md")):
        pages.append(f"/results/{md.name}")
    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "reports").mkdir(parents=True)
    banner = (
        "<p style='background:#fff6e5;padding:8px;border-radius:6px'>Read-only snapshot "
        "of <a href='https://github.com/Kingdarklord15/CovenantDesk'>CovenantDesk</a>, built "
        "from public filings. Sign-off runs in the full app.</p>"
    )
    for path in pages:
        r = client.get(path)
        if r.status_code != 200:
            print("skip", path, r.status_code)
            continue
        html = r.text.replace("<h1>", banner + "<h1>", 1)
        html = html.replace(
            "</title>",
            "</title><meta name='claude:search' content='A read-only snapshot of a covenant "
            "monitoring tool for Indian listed bonds: a watchlist of issuers with headroom and "
            "breach probability, issuer pages with tie-outs and findings, audit trails and "
            "evaluation reports. Plain tables on a white page.'>",
            1,
        )
        html = re.sub(r"href='(/[^']*)'", lambda m: f"href='{flat(m.group(1))}'", html)
        (SITE / flat(path)).write_text(html, encoding="utf-8")
    for f in (results / "reports").glob("*"):
        shutil.copy(f, SITE / "reports" / f.name)
    (SITE / ".nojekyll").write_text("")
    print(f"built {len(list(SITE.glob('*.html')))} pages in {SITE}")


if __name__ == "__main__":
    main()
