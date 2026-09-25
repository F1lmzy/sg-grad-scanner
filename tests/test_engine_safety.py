from pathlib import Path

ENGINE_DIR = Path("/home/kavin/.hermes/skills/productivity/job-application-autofill/scripts")


def test_engines_use_sandboxed_firefox_and_do_not_auto_click_apply():
    dump = (ENGINE_DIR / "jobform_dump.mjs").read_text()
    fill = (ENGINE_DIR / "jobform_fill.mjs").read_text()
    for source in (dump, fill):
        assert "firefox.launch" in source
        assert "chromium.launch" not in source
        assert "--no-sandbox" not in source
    # The dump engine is strictly read-only. It may REPORT navigation controls (openers,
    # with their hrefs) so a plan can navigate straight to a form, but it must never
    # interact with the page, so assert the absence of any interaction primitive. This is
    # stronger than the old string check, which only forbade one variable name.
    assert ".click(" not in dump
    assert "page.keyboard" not in dump
    assert "dispatchEvent" not in dump
    # The fill engine clicks only what a plan step resolves; it must never carry logic that
    # discovers and clicks an apply/opener control on its own.
    assert "openers" not in fill
    assert "execFileSync('python3', [queueCli, 'verify-authorization', auth, url]" in fill
    assert "resolved element is not an actual submit control" in fill
    assert "getByText(step.value" not in fill
    assert "await_security_code" not in fill
    assert "el.closest('label')?.click()" not in fill
