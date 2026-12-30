"""Golden hashes of the eight starter renders: the engine must keep producing the same HTML for the same data."""

from __future__ import annotations

import hashlib

import pytest

from seav import engine

# SHA-256 of the HTML text as UTF-8 with LF line endings (read_text folds the CRLF that Windows writes, so the hash
# does not depend on the platform). Nothing else is normalised: the HTML holds no absolute path and no timestamp.
# The four graphic ones changed on purpose (2026-12-19): a CV with no appearance has a clean header, no dark band.
# 2026-12-29: the ATS ones changed on purpose (the detail of every formation is printed, pagination rules), and the
# generalist graphic one (several pages allowed) now flows over the sheets (`visuel-flux.css`, ADR 0021).
# 2026-12-30: all eight changed on purpose (the default characters are bigger: titles, jobs, meta lines; ADR 0022).
# Change these values only when a template, stylesheet or starter file changes on purpose.
GOLDEN = {
    ("generaliste", "visuel"): "4d158498aabcae6e5227563fc918f6522bd0453edbe71915c9824771260fce1b",
    ("generaliste", "ats"): "4f95258df984aed7b80990bf2a78c00c03078749d6aa0fd66052e22b9779540f",
    ("backend", "visuel"): "c37b53a76ba4e840130b3acc33f6317287b91193285e07a0f55e15e33ef2e986",
    ("backend", "ats"): "fa617de8faebbe0218a3a7d4aea04e5542c3d33d979e8f69a8867a2a015383c2",
    ("logiciel", "visuel"): "9ebc5ddfda7afaf3c3b10992acf001931f5e31d392859fbd66a01632e6def692",
    ("logiciel", "ats"): "103f38c5366911609dbff8ec6d10db1d8a356e27073eec61d65f2ef1755466c9",
    ("web", "visuel"): "54fa9d49b27e0df0369e695b65a33ddfd8dbb1b6579f0a62559d7209cfcb87e2",
    ("web", "ats"): "e1a042a2f0fe048847daac8435d820ee66292c589e6692a2e793498f4d198962",
}


def digest(html_path) -> str:
    return hashlib.sha256(html_path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


@pytest.mark.parametrize(("name", "layout"), list(GOLDEN))
def test_starter_render_is_byte_identical(workspace, name, layout):
    assert digest(engine.render_profile(name, final=False, layout=layout)) == GOLDEN[(name, layout)]
