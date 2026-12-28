"""The applicants and programs lists in a browser: search, filters, Back, statistics, shading, phone width and dark."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from nrmps.tests.e2e.test_pages import PHONE, _overflow, _serious_violations

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

EXAMPLE = "/examples/nrmp-like-market/applicants/"
SEARCHED = r"\?q=applicant(\+|%20)1"  # HTMX writes a space as %20, a form as +


def _count(page) -> str:
    return page.locator("#table-count").inner_text()


def _mean(page, label: str) -> str:
    row = page.locator("#table-stats tbody tr").filter(has=page.get_by_role("rowheader", name=label, exact=True))
    return row.locator("td").nth(1).inner_text()


def test_search_and_filters_update_the_rows_in_place_and_back_returns(logged_in_page, live, finished_run):
    page = logged_in_page
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    url = f"{live}/simulations/{finished_run.simulation_id}/runs/1/applicants/"
    page.goto(url)
    page.evaluate("window.notReloaded = true")
    expect(page.locator("#table-count")).to_have_text("All 60 applicants")
    mean_before = _mean(page, "Strength")

    # Typing searches as you type; the address keeps it, and the focus stays in the box.
    search = page.get_by_role("searchbox", name="Search applicants by name")
    search.press_sequentially("applicant 1", delay=20)
    expect(page.locator("#table-count")).to_have_text("11 of 60 applicants match the filters")
    expect(page).to_have_url(re.compile(re.escape(url) + SEARCHED + "$"))
    expect(search).to_be_focused()
    rows = page.locator("#table-results tbody tr")
    expect(rows).to_have_count(11)
    expect(page.get_by_role("link", name="Remove the filter: Name contains “applicant 1”")).to_be_visible()

    # A range: the rows, the count, the statistics and the badge follow; empty fields stay out of the address.
    page.locator("#table-filters summary").click()
    strength = page.get_by_role("spinbutton", name="Strength from")
    strength.fill("0")
    strength.press("Enter")
    expect(page).to_have_url(re.compile(SEARCHED + "&strength_min=0$"))
    expect(page.locator("#filter-count")).to_have_text("1 active")
    filtered = int(_count(page).split()[0])
    assert 0 < filtered < 11
    expect(rows).to_have_count(filtered)
    assert _mean(page, "Strength") != mean_before
    expect(page.locator("#table-stats")).to_contain_text("Mean of all")

    # Back returns to the search alone, with the form to match; Forward again.
    page.go_back()
    expect(page).to_have_url(re.compile(re.escape(url) + SEARCHED + "$"))
    expect(page.locator("#table-count")).to_have_text("11 of 60 applicants match the filters")
    expect(page.locator("input[name=strength_min]")).to_have_value("")
    expect(page.locator("#table-filters details")).not_to_have_attribute("open", "")  # folded: no column filter
    expect(page.get_by_role("searchbox", name="Search applicants by name")).to_have_value("applicant 1")
    page.go_back()
    expect(page).to_have_url(url)
    expect(page.locator("#table-count")).to_have_text("All 60 applicants")
    page.go_forward()
    expect(page.locator("#table-count")).to_have_text("11 of 60 applicants match the filters")

    # Removing a filter by its link, and sorting and paging inside the filtered rows, keep the page.
    page.get_by_role("link", name=re.compile("^Remove the filter: Name contains")).click()
    expect(page.locator("#table-count")).to_have_text("All 60 applicants")
    expect(page.get_by_role("searchbox", name="Search applicants by name")).to_have_value("")
    page.get_by_role("combobox", name="Rows per page").select_option("25")
    expect(rows).to_have_count(25)
    page.locator("#sort-strength").click()
    expect(page).to_have_url(re.compile(r"sort=strength"))
    expect(page.locator("#sort-strength")).to_be_focused()
    strengths = [float(text) for text in rows.locator("td:nth-child(4)").all_inner_texts()]
    assert strengths == sorted(strengths)
    page.get_by_role("navigation", name="Applicant pages").get_by_role("link", name="2", exact=True).click()
    expect(page).to_have_url(re.compile(r"page=2"))
    expect(page.locator("#table-results .table-scroll")).to_be_focused()
    assert page.evaluate("window.notReloaded") is True  # all of it without a page load
    assert errors == []


def test_shading_turns_on_shows_its_key_and_is_remembered(logged_in_page, live, finished_run):
    page = logged_in_page
    page.goto(f"{live}/simulations/{finished_run.simulation_id}/runs/1/programs/")
    cell = page.locator("#table-results td.shade-5").first
    legend = page.locator(".shade-legend").first
    switch = page.get_by_role("switch", name="Shade values")
    transparent = "rgba(0, 0, 0, 0)"
    expect(switch).not_to_be_checked()  # off until the reader turns it on
    expect(legend).to_be_hidden()
    assert cell.evaluate("cell => getComputedStyle(cell).backgroundColor") in {transparent, ""}
    switch.check()
    expect(legend).to_be_visible()
    assert cell.evaluate("cell => getComputedStyle(cell).backgroundColor") != transparent
    # The display settings menu shows the same choice, and a filter keeps it.
    assert page.locator("#display-shading").is_checked()
    page.get_by_role("searchbox", name="Search programs by name").fill("Program")
    expect(page.locator("#table-count")).to_have_text("8 of 8 programs match the filters")
    expect(page.locator("#table-results td.shade-5").first).not_to_have_css("background-color", transparent)
    page.reload()
    expect(page.get_by_role("switch", name="Shade values")).to_be_checked()
    assert page.evaluate("document.documentElement.dataset.tableShading") == "on"
    page.locator("#display-shading").evaluate("box => box.click()")  # the menu turns it off again
    expect(page.get_by_role("switch", name="Shade values")).not_to_be_checked()
    expect(page.locator(".shade-legend").first).to_be_hidden()


def test_the_lists_fit_a_phone_with_the_filters_folded(logged_in_page, live, finished_run):
    page = logged_in_page
    page.set_viewport_size(PHONE)
    page.goto(f"{live}/simulations/{finished_run.simulation_id}/runs/1/applicants/?strength_min=0")
    assert _overflow(page) <= 0
    page.goto(f"{live}/simulations/{finished_run.simulation_id}/runs/1/applicants/")
    filters = page.locator("#table-filters details")
    expect(filters).not_to_have_attribute("open", "")
    expect(page.get_by_role("spinbutton", name="Strength from")).to_be_hidden()
    page.locator("#table-filters summary").click()
    expect(page.get_by_role("spinbutton", name="Strength from")).to_be_visible()
    assert _overflow(page) <= 0
    assert _serious_violations(page) == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_shaded_and_filtered_lists_have_no_serious_accessibility_violations(logged_in_page, live, finished_run, scheme):
    """axe checks the contrast of the numbers on every shading step, in both themes."""
    page = logged_in_page
    page.emulate_media(color_scheme=scheme)
    page.add_init_script("localStorage.setItem('table-shading', 'on')")
    for side in ("applicants", "programs"):
        page.goto(f"{live}/simulations/{finished_run.simulation_id}/runs/1/{side}/?percentile_min=10")
        expect(page.locator("#table-filters details")).to_have_attribute("open", "")  # a column filter opens them
        expect(page.locator(".shade-legend").first).to_be_visible()
        assert _serious_violations(page) == [], side


def test_a_visitor_filters_an_examples_list(page, live):
    page.goto(live + EXAMPLE)
    page.evaluate("window.notReloaded = true")
    page.locator("#table-filters summary").click()
    page.get_by_role("checkbox", name="us_img", exact=True).check()
    expect(page.locator("#table-count")).to_contain_text("applicants match the filters")
    expect(page).to_have_url(f"{live}{EXAMPLE}?group=us_img")
    groups = page.locator("#table-results tbody td:nth-child(3)").all_inner_texts()
    assert groups
    assert set(groups) == {"us_img"}
    assert page.locator("#page_size option").all_inner_texts() == ["25", "50", "100"]
    assert page.locator("form[method=post]").count() == 0
    assert page.evaluate("window.notReloaded") is True


def test_the_download_follows_the_filters(logged_in_page, live, finished_run):
    page = logged_in_page
    page.goto(f"{live}/simulations/{finished_run.simulation_id}/runs/1/applicants/")
    expect(page.get_by_role("link", name="Download all 60 rows (CSV)")).to_be_visible()
    search = page.get_by_role("searchbox", name="Search applicants by name")
    search.fill("applicant 1")
    link = page.get_by_role("link", name="Download these 11 rows (CSV)")
    expect(link).to_be_visible()
    # Leaving the field updates the rows once more. The click would do that at the same moment as the download, and
    # two requests at once can fail here: the live server's threads share one connection to the in-memory database.
    with page.expect_response(lambda response: "/applicants/" in response.url):
        search.blur()
    page.wait_for_load_state("networkidle")
    with page.expect_download() as download:
        link.click()
    assert download.value.suggested_filename.endswith("-run-1-applicants_table.csv")
    lines = Path(download.value.path()).read_text().splitlines()
    assert lines[0].startswith("number,name,group,outcome,")
    assert len(lines) == 12
    assert all("Applicant 1" in line for line in lines[1:])
