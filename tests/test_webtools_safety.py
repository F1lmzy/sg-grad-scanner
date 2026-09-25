"""Safety properties of the browser web tools.

These are source-level assertions, matching tests/test_engine_safety.py: the web
tools are Node scripts, so the guarantees that matter are checked by inspecting
what they are actually written to do.
"""

import re
from pathlib import Path

JOBSCAN = Path("/home/kavin/jobscan")
SEARCH_ENGINE = JOBSCAN / "websearch_browser.mjs"
FETCH_ENGINE = JOBSCAN / "webfetch_browser.mjs"
LAUNCHER = JOBSCAN / "webtools.py"


def read(path):
    return path.read_text(encoding="utf-8")


def test_engines_are_present():
    for path in (SEARCH_ENGINE, FETCH_ENGINE, LAUNCHER):
        assert path.exists(), f"missing {path}"


def test_engines_use_sandboxed_firefox_not_chromium():
    """Chromium cannot be sandboxed on this host, so Playwright appends
    --no-sandbox; the web tools must drive Firefox. Prose about Chromium is fine
    -- what matters is that nothing launches it or disables the sandbox."""
    for path in (SEARCH_ENGINE, FETCH_ENGINE):
        source = read(path)
        assert "import { firefox } from 'playwright'" in source, f"{path.name} must import firefox"
        assert "firefox.launch" in source, f"{path.name} must launch firefox"
        assert "chromium.launch" not in source, f"{path.name} must not launch chromium"
        # Match a real launch flag, not a comment mentioning the flag.
        assert not re.search(r"args\s*:\s*\[[^\]]*no-sandbox", source), \
            f"{path.name} must not pass --no-sandbox to launch"


def test_launcher_routes_through_the_dns_pinning_proxy():
    """webfetch_browser fetches externally-sourced URLs, so egress must be
    validated public-only by safe_connect_proxy rather than trusted."""
    source = read(LAUNCHER)
    assert "safe_connect_proxy" in source
    assert "safe_proxy()" in source
    assert "WEBTOOL_PROXY" in source


def test_launcher_passes_argv_without_a_shell():
    """Externally-sourced URLs must never become shell syntax."""
    source = read(LAUNCHER)
    assert "shell=True" not in source
    assert "os.system" not in source
    assert '["node", str(engine), *forwarded]' in source


def test_launcher_sets_a_timeout():
    assert "timeout=ns.timeout" in read(LAUNCHER)


def test_fetch_fails_on_error_pages_that_return_http_200():
    """A soft-404 answers 200 with real body text. Treating text length as proof
    of success makes a broken fetch indistinguishable from a real page."""
    source = read(FETCH_ENGINE)
    assert "ERROR_URL_MARKERS" in source
    assert "errortype=" in source
    # detectBlock must consider the resolved URL, not just the text.
    assert "function detectBlock(text, finalUrl, requestedUrl)" in source
    assert "detectBlock(result.text, result.final_url, result.url)" in source


def test_fetch_rejects_non_https_and_private_targets_before_launching():
    source = read(FETCH_ENGINE)
    assert "preflight" in source
    assert "only https is supported" in source
    assert "private/loopback address rejected" in source
    assert "credential-bearing URL rejected" in source


def test_both_engines_fail_loud_instead_of_returning_empty_success():
    """SearXNG's failure mode is HTTP 200 with an empty result set. Neither tool
    may reproduce it: a blocked or unparsed page is an error, never zero results."""
    search = read(SEARCH_ENGINE)
    assert "BLOCK_MARKERS" in search
    assert "ALL ENGINES FAILED" in search
    assert "process.exit(2)" in search

    fetch = read(FETCH_ENGINE)
    assert "blocked or empty page" in fetch
    assert "process.exit(result.blocked ? 3 : 2)" in fetch


def test_search_filters_ad_tracking_redirects():
    """ddg.py leaked ad_provider=/click_metadata= redirects as organic results."""
    source = read(SEARCH_ENGINE)
    assert "ad_provider=" in source
    assert "click_metadata=" in source
    assert "function unwrap" in source
