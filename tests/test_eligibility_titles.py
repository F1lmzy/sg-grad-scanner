"""Eligibility gate: title vocabulary must not silently discard real roles.

Regression cover for a role that sat unread on a registered portal for 24 days
(JPMorganChase "Currencies & Emerging Markets, Trading Assistant - Analyst",
req 210787022, posted 02/09/2026, found 26/09/2026). Both gates -- the fetch
layer's KEYWORDS/DOMAINS and the queue's _eligible() -- decide on the TITLE
alone, so a title using vocabulary absent from those regexes is invisible no
matter how often the portal is rechecked.
"""

import pytest

from jobscan.apply import queue as application_queue
import sg_ats_fetch


def eligible(title, location="Singapore"):
    ok, _ = application_queue._eligible({"title": title, "location": location})
    return ok


def reason(title, location="Singapore"):
    _, why = application_queue._eligible({"title": title, "location": location})
    return why


def test_the_role_that_was_missed_is_now_eligible():
    """The exact title that cost 24 days: no software noun, and "Analyst" alone
    (without the word "program") used to fail the entry-band keyword list."""
    assert eligible("Currencies & Emerging Markets, Trading Assistant - Analyst")


@pytest.mark.parametrize("title", [
    "Commodities Trading Analyst",
    "Equities Derivatives Analyst, Singapore",
    "Treasury Analyst",
    "Portfolio Analyst",
    "Investment Analyst",
    "Fixed Income Analyst",
])
def test_front_office_markets_titles_are_eligible(title):
    assert eligible(title), f"{title} should be in the quant/markets target domain"


def test_bare_analyst_counts_as_entry_band():
    assert sg_ats_fetch.KEYWORDS.search("Analyst")


@pytest.mark.parametrize("title,expect", [
    ("Analyst Program", "graduate"),
    ("Graduate Software Engineer", "graduate"),
    ("Junior Machine Learning Engineer", "junior"),
    ("Associate Engineer", "associate"),
])
def test_existing_entry_band_keywords_still_work(title, expect):
    assert sg_ats_fetch.KEYWORDS.search(title), f"{expect} marker should still match"


@pytest.mark.parametrize("title", [
    "Software Engineer Intern",
    "Software Engineering Internship",
    "Data Engineer Co-op",
    "Contract Data Engineer",
    "Part-Time Software Engineer",
    "Temporary Analyst",
    "Engineering Apprenticeship",
])
def test_non_full_time_titles_remain_excluded(title):
    assert not eligible(title), f"{title} must stay excluded"
    assert "full-time" in (reason(title) or "")


@pytest.mark.parametrize("title", [
    "Senior Software Engineer",
    "Senior Trading Analyst",
    "Principal Engineer",
    "Staff Data Engineer",
    "Director of Engineering",
    "VP, Currencies and Emerging Markets",
    "Head of Trading Technology",
])
def test_senior_titles_remain_excluded(title):
    assert not eligible(title), f"{title} must stay excluded"


@pytest.mark.parametrize("title", [
    "Business Analyst",
    "Executive Assistant",
    "Marketing Manager",
    "Administrative Assistant",
])
def test_non_target_titles_remain_excluded(title):
    assert not eligible(title), f"{title} must stay excluded"


def test_marketing_does_not_match_market():
    """"market" must not fire inside "marketing" -- word boundaries guard the
    markets nouns that were just added."""
    assert not sg_ats_fetch.DOMAINS.search("Marketing Manager")
    assert not sg_ats_fetch.DOMAINS.search("Digital Marketing Specialist")
    assert sg_ats_fetch.DOMAINS.search("Emerging Markets Trading")
    assert sg_ats_fetch.DOMAINS.search("FX Markets Analyst")


def test_markets_nouns_are_usable_from_the_domains_constant():
    assert sg_ats_fetch.MARKETS_DOMAINS
    assert sg_ats_fetch.MARKETS_DOMAINS in sg_ats_fetch.DOMAINS.pattern


def test_location_must_be_explicitly_singapore():
    assert not eligible("Commodities Trading Analyst", location="London")
    assert not eligible("Commodities Trading Analyst", location="APAC")
    assert eligible("Commodities Trading Analyst", location="Singapore")


def test_known_gap_plain_engineer_titles_are_still_missed():
    """Documented limitation, asserted so it stays visible rather than silent.

    A role whose title carries NO entry-band word cannot pass either gate, no
    matter how plainly the job description says "minimum Bachelor's degree, no
    years of experience required". Fixing this needs description-based evidence,
    not more vocabulary -- see tests/test_webtools_safety.py for the browser
    fetch tool that could supply it.
    """
    assert not eligible("Machinery Engineer")
    assert not eligible("Engineer (Switchgears)")
    assert "graduate/entry-level title" in (reason("Machinery Engineer") or "")


def test_a_stale_coverage_gap_is_not_a_silent_one():
    """Guard the guard: if someone adds these words later, this test fails and
    forces the documented limitation to be revisited."""
    blocked = ["Machinery Engineer", "Engineer (Switchgears)"]
    still_blocked = [t for t in blocked if not eligible(t)]
    assert still_blocked, "plain-Engineer gap appears to be closed; update the docs"


def test_the_unspaced_fullstack_spelling_is_now_in_scope():
    """IBM *Associate Application Consultant-Experience FullStack* req 135306:
    verified entry-band (Bachelor's floor, no years floor, Position type Entry
    Level) but the queue refused it as "outside target technical domains" because
    the camel-case spelling carries no separator, so `full.stack` never fired."""
    assert sg_ats_fetch.DOMAINS.search("FullStack")
    assert application_queue.TARGET_DOMAIN.search("FullStack")
    assert eligible("Associate Application Consultant-Experience FullStack")
    # A plain "Full Stack Developer" is in-scope but still needs an entry-band
    # word, exactly like "Machinery Engineer".
    assert sg_ats_fetch.DOMAINS.search("Full Stack Developer")
    assert not eligible("Full Stack Developer")
    assert eligible("Graduate Full Stack Developer")
    assert eligible("Full-Stack Developer (Junior)")


@pytest.mark.parametrize("title", [
    "Trader",
    "Junior Trader",
    "Quantitative Trader",
    "Graduate Trader",
])
def test_trader_titles_are_in_scope(title):
    """DRW req 8210375 (posting text: "As a Junior Trader...") and QCP Capital's
    Junior Trader were both invisible to the domain gate: `\\btrading\\b` does not
    match "Trader", so neither the fetch layer nor the queue could see them.
    Admission still needs an entry-band word or hash-pinned JD evidence."""
    assert sg_ats_fetch.DOMAINS.search(title), f"{title} should be a markets noun"
    assert application_queue.TARGET_DOMAIN.search(title)


def test_trader_wording_still_requires_an_entry_band_word():
    """"Trader" carries no entry-band word, so it is in-scope but not admitted on
    the title alone -- the same shape as "Machinery Engineer"."""
    assert sg_ats_fetch.DOMAINS.search("Trader")
    assert not eligible("Trader")
    assert "graduate/entry-level title" in (reason("Trader") or "")
    assert eligible("Graduate Trader")
