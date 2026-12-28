"""The applicants and programs lists: filters, name search, sorting, statistics and shading (nrmps.tables)."""

import csv
import re

import numpy as np
import pytest
from django.http import QueryDict
from django.urls import reverse
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from nrmps.examples import saved_run
from nrmps.runs import RunData
from nrmps.tables import (
    SHADE_STEPS,
    active_filters,
    applicant_table,
    clear_query,
    column_stats,
    csv_lines,
    download_query,
    filter_rows,
    parse_query,
    program_table,
    shade_steps,
    sort_rows,
)

pytestmark = pytest.mark.django_db

HTMX = {"HTTP_HX_REQUEST": "true", "HTTP_HX_TARGET": "table-results"}


@pytest.fixture
def data(finished_run):
    return RunData(finished_run)


@pytest.fixture
def applicants(data):
    return applicant_table(data, data.applicant_results, data.program_results)


@pytest.fixture
def programs(data):
    return program_table(data, data.applicant_results, data.program_results)


def _rows(table, query: str):
    state = parse_query(table, QueryDict(query))
    return state, filter_rows(table, state)


def _url(run, page: str = "applicants") -> str:
    return reverse(f"nrmps:run_{page}", kwargs={"pk": run.simulation_id, "number": run.number})


def _text(response) -> str:
    return " ".join(response.content.decode().split())


# --- Reading the query ------------------------------------------------------------------------------------------------


def test_the_query_gives_ranges_choices_texts_and_the_sort(applicants):
    state = parse_query(
        applicants, QueryDict("q=Applicant 1&strength_min=0.5&strength_max=2&group=us_md&sort=strength&order=desc")
    )
    assert state.texts == {"q": "Applicant 1"}
    assert state.ranges == {"strength": (0.5, 2.0)}
    assert state.choices == {"group": ("us_md",)}
    assert (state.sort, state.order) == ("strength", "desc")
    assert (state.active, state.column_filters) == (3, 2)
    assert state.problems == []


def test_bad_values_are_left_out_and_reported(applicants):
    query = "strength_min=abc&strength_max=inf&percentile_min=nan&fidelity_max=" + "9" * 40 + "&group=nope&sort=bogus"
    state = parse_query(applicants, QueryDict(query + "&order=sideways&interviews_min=%20"))
    assert state.ranges == {}
    assert state.choices == {}
    assert (state.sort, state.order) == ("index", "asc")
    assert len(state.problems) == 5
    assert "Strength from: “abc” is not a number." in state.problems
    assert "Group: there is no “nope”." in state.problems


def test_one_end_of_a_range_is_enough_and_every_value_of_a_choice_is_no_filter(applicants):
    every_group = "&".join(f"group={name}" for name, _label in applicants.choices[0].choices)
    state = parse_query(applicants, QueryDict(f"interviews_max=3&{every_group}"))
    assert state.ranges == {"interviews": (None, 3.0)}
    assert state.choices == {}
    assert state.active == 1


def test_text_filters_are_trimmed_and_bounded(applicants):
    state = parse_query(applicants, QueryDict("q=%20%20" + "x" * 300))
    assert state.texts["q"] == "x" * 100


# --- Filtering --------------------------------------------------------------------------------------------------------


def test_a_range_keeps_both_ends_and_drops_missing_values(applicants, data):
    strength = data.population.applicants.strength
    low, high = (float(end) for end in np.quantile(strength, [0.25, 0.75]))
    _state, rows = _rows(applicants, f"strength_min={low!r}&strength_max={high!r}")
    assert rows.tolist() == np.flatnonzero((strength >= low) & (strength <= high)).tolist()
    # The choice matched has no value for an applicant without a match: a range never keeps them.
    _state, rows = _rows(applicants, "match_rank_min=1")
    assert rows.tolist() == np.flatnonzero(data.applicant_totals()["match"] >= 0).tolist()


def test_filters_combine_with_choices_and_the_name_search(applicants, data):
    a = data.population.applicants
    group = a.group_names.index("us_md")
    _state, rows = _rows(applicants, "q=APPLICANT 1&group=us_md&outcome=matched")
    expected = [
        i
        for i in range(a.size)
        if "applicant 1" in a.name(i).lower() and a.group[i] == group and data.applicant_totals()["match"][i] >= 0
    ]
    assert rows.tolist() == expected
    assert rows.size > 0


def test_the_name_columns_of_the_other_side_filter_too(applicants, programs, data):
    totals = data.applicant_totals()
    _state, rows = _rows(applicants, "matched_to=program 3")
    assert rows.tolist() == np.flatnonzero(totals["match"] == 2).tolist()  # Program 3 only: 8 programs
    _state, rows = _rows(programs, "fill_status=unfilled")
    assert rows.tolist() == np.flatnonzero(data.program_totals()["filled"] < data.population.programs.capacity).tolist()


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(low=st.floats(-3, 3), width=st.floats(0, 4), interviews=st.integers(0, 12))
def test_the_statistics_are_those_of_the_rows_that_pass(applicants, data, low, width, interviews):
    _, rows = _rows(applicants, f"strength_min={low!r}&strength_max={low + width!r}&interviews_min={interviews}")
    strength = data.population.applicants.strength
    keep = (strength >= low) & (strength <= low + width) & (data.applicant_totals()["interviews"] >= interviews)
    assert rows.tolist() == np.flatnonzero(keep).tolist()
    stats = {stat.column.key: stat for stat in column_stats(applicants, rows)}
    if keep.any():
        assert stats["strength"].low == pytest.approx(strength[keep].min())
        assert stats["strength"].mean == pytest.approx(strength[keep].mean())
        assert stats["strength"].high == pytest.approx(strength[keep].max())
        assert stats["strength"].count == keep.sum()
    else:
        assert stats["strength"].mean is None
        assert stats["strength"].texts[:3] == ("\u2013",) * 3
    assert stats["strength"].overall == pytest.approx(strength.mean())


# --- Sorting, statistics and shading ----------------------------------------------------------------------------------


def test_sorting_keeps_ties_in_row_order_and_reverses_them_descending(applicants, data):
    state, rows = _rows(applicants, "sort=interviews")
    interviews = data.applicant_totals()["interviews"]
    ascending = sort_rows(applicants, state, rows)
    assert ascending.tolist() == sorted(range(60), key=lambda i: (interviews[i], i))
    state, rows = _rows(applicants, "sort=interviews&order=desc")
    assert sort_rows(applicants, state, rows).tolist() == ascending[::-1].tolist()


def test_generated_names_sort_in_their_natural_order(applicants):
    state, rows = _rows(applicants, "sort=name")
    assert sort_rows(applicants, state, rows).tolist() == list(range(60))  # Applicant 2 before Applicant 10


def test_each_column_is_shaded_on_its_own_scale(applicants, data):
    _, rows = _rows(applicants, "")
    stats = column_stats(applicants, rows)
    shades = shade_steps(stats, rows)
    strength = data.population.applicants.strength
    assert shades[int(strength.argmin())]["strength"] == "shade-1"
    assert shades[int(strength.argmax())]["strength"] == f"shade-{SHADE_STEPS}"
    assert {shade["strength"] for shade in shades} == {f"shade-{step}" for step in range(1, SHADE_STEPS + 1)}
    assert "match_rank" not in shades[0]  # not a shaded column
    # A column whose rows all have the same value is not shaded.
    _, rows = _rows(applicants, "interviews_min=2&interviews_max=2")
    assert all("interviews" not in shade for shade in shade_steps(column_stats(applicants, rows), rows))


def test_the_filters_in_force_read_as_words_with_the_link_that_removes_each(applicants):
    query = QueryDict("q=Applicant&strength_min=0.5&interviews_max=3&group=us_md&group=us_do&sort=strength&page=2")
    state = parse_query(applicants, query)
    filters = {item["label"]: item["query"] for item in active_filters(applicants, state, query)}
    assert list(filters) == [
        "Name contains “Applicant”",
        "Group: us_md, us_do",
        "Strength at least 0.5",
        "Interviews at most 3",
    ]
    assert filters["Strength at least 0.5"] == "q=Applicant&interviews_max=3&group=us_md&group=us_do&sort=strength"
    assert clear_query(query) == "sort=strength"


# --- The pages --------------------------------------------------------------------------------------------------------


def test_the_list_filters_on_the_server_and_says_how_many_pass(auth_client, finished_run, data):
    body = _text(auth_client.get(_url(finished_run), {"group": "us_md", "page_size": 25}))
    count = int(
        (np.array(data.population.applicants.group) == data.population.applicants.group_names.index("us_md")).sum()
    )
    assert f"{count} of 60 applicants match the filters" in body
    assert 'aria-live="polite"' in body
    assert "Group: us_md" in body
    assert 'aria-label="Remove the filter: Group: us_md"' in body
    assert "Column statistics" in body
    assert "Mean of all" in body  # filtered: the statistics compare with every row
    assert body.count('<a class="link" href="/simulations/') >= 1
    assert re.search(r'<input type="checkbox" class="checkbox checkbox-sm" name="group" value="us_md" checked>', body)


def test_the_form_works_without_javascript(auth_client, finished_run):
    body = auth_client.get(_url(finished_run)).content.decode()
    form = body[body.index('<form id="table-filters"') :]
    form = form[: form.index("</form>")]
    assert 'method="get"' in form
    assert f'action="{_url(finished_run)}"' in form
    assert 'type="submit"' in form
    assert 'hx-get="' in form
    assert 'hx-push-url="true"' in form
    assert "<script" not in form  # the Content Security Policy
    assert "onchange" not in form


def test_an_htmx_request_gets_the_rows_and_the_parts_that_change(auth_client, finished_run):
    response = auth_client.get(_url(finished_run), {"q": "Applicant 1", "strength_min": "0"}, **HTMX)
    body = response.content.decode()
    assert "HX-Request" in response["Vary"]
    assert "<html" not in body
    assert 'id="table-filters"' not in body
    assert '<div id="table-results"' in body
    for target in ("filter-count", "table-count", "table-chips", "table-stats"):
        assert f'id="{target}" hx-swap-oob="innerHTML"' in body
    # Going back asks for the whole page: the block htmx restores is in it, with the form.
    full = auth_client.get(
        _url(finished_run), {"q": "x"}, HTTP_HX_REQUEST="true", HTTP_HX_HISTORY_RESTORE_REQUEST="true"
    )
    assert 'id="table-block" hx-history-elt hx-history="false"' in full.content.decode()
    assert "<html" in full.content.decode()


def test_bad_input_is_reported_on_the_page_and_escaped(auth_client, finished_run):
    response = auth_client.get(
        _url(finished_run),
        {"strength_min": "<b>x</b>", "q": '"><script>alert(1)</script>', "page": "x", "page_size": "y", "sort": "z"},
    )
    assert response.status_code == 200
    body = response.content.decode()
    assert "<script>alert(1)" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "Left out of the filters:" in body
    assert "Strength from: “&lt;b&gt;x&lt;/b&gt;” is not a number." in body
    assert "No applicant passes these filters." in body


def test_the_programs_list_filters_by_tier_positions_and_fill(auth_client, finished_run, data):
    capacity = data.population.programs.capacity
    body = _text(auth_client.get(_url(finished_run, "programs"), {"capacity_min": int(np.median(capacity))}))
    count = int((capacity >= np.median(capacity)).sum())
    assert f"{count} of 8 programs match" in body
    assert "Fill rate (%)" in body
    assert "All positions filled" in body
    body = _text(auth_client.get(_url(finished_run, "programs"), {"fill_status": ["full", "unfilled"]}))
    assert "All 8 programs" in body  # both values: no filter


def test_the_list_shows_the_shading_switch_and_its_legend(auth_client, finished_run):
    body = auth_client.get(_url(finished_run)).content.decode()
    assert "data-display-shading" in body
    assert 'class="shade-legend' in body
    assert 'popovertarget="help-action-table-shading"' in body
    assert re.search(r'<td class="text-right tabular-nums shade-[1-5]">', body)


def test_another_users_run_stays_hidden(client, other_user, finished_run):
    client.force_login(other_user)
    assert client.get(_url(finished_run), {"q": "a"}, **HTMX).status_code == 404


# --- Downloading the filtered rows ------------------------------------------------------------------------------------


def _csv(lines) -> list[list[str]]:
    return list(csv.reader("".join(lines).splitlines()))


def _download(run, name: str) -> str:
    return reverse("nrmps:run_download", kwargs={"pk": run.simulation_id, "number": run.number, "name": name})


def test_the_csv_has_the_rows_that_pass_in_the_lists_order(applicants, data):
    state = parse_query(applicants, QueryDict("strength_min=-0.5&outcome=matched&outcome=unmatched&sort=strength"))
    rows = sort_rows(applicants, state, filter_rows(applicants, state))
    table = _csv(csv_lines(applicants, rows))
    a = data.population.applicants
    header = table[0]
    assert header[:6] == ["number", "name", "group", "outcome", "first_choice", "matched_to"]
    assert header[6:8] == ["strength", "percentile"]
    assert [f"attr_{key}" for key in a.keys] == [h for h in header if h.startswith("attr_")]
    assert [f"weight_{key}" for key in a.weight_keys] == [h for h in header if h.startswith("weight_")]
    body = [dict(zip(header, line, strict=True)) for line in table[1:]]
    assert [int(line["number"]) - 1 for line in body] == rows.tolist()
    strengths = [float(line["strength"]) for line in body]
    assert strengths == sorted(strengths)
    assert strengths == a.strength[rows].tolist()  # exactly, not rounded
    totals = data.applicant_totals()
    for line, i in zip(body, rows.tolist(), strict=True):
        assert line["name"] == a.name(i)
        assert line["group"] == a.group_names[a.group[i]]
        assert line["interviews"] == str(int(totals["interviews"][i]))
        matched = totals["match"][i] >= 0
        assert line["outcome"] == ("matched" if matched else "unmatched")
        assert line["match_rank"] == (str(int(totals["match_rank"][i])) if matched else "")
        assert line["matched_to"] == (data.population.programs.name(int(totals["match"][i])) if matched else "")


def test_the_download_takes_the_lists_query_without_its_page(auth_client, finished_run, data):
    query = {"q": "Applicant 1", "sort": "name", "order": "desc", "page": "2", "page_size": "25"}
    body = auth_client.get(_url(finished_run), query).content.decode()
    link = re.search(r'<a class="link" href="([^"]+)">Download these (\d+) rows \(CSV\)</a>', body)
    assert link is not None
    href = link.group(1).replace("&amp;", "&")
    assert href == f"{_download(finished_run, 'applicants_table.csv')}?q=Applicant+1&sort=name&order=desc"
    assert download_query(QueryDict("page=3&page_size=25")) == ""
    response = auth_client.get(href)
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response["Content-Disposition"].endswith('-run-1-applicants_table.csv"')
    lines = _csv(chunk.decode() for chunk in response.streaming_content)
    names = [line[1] for line in lines[1:]]
    assert len(names) == int(link.group(2))  # every page, not only the one shown
    assert all("applicant 1" in name.lower() for name in names)
    assert names == sorted(names, reverse=True)
    # The partial answer to a filter brings the link up to date.
    partial = auth_client.get(_url(finished_run), {"q": "Applicant 2"}, **HTMX).content.decode()
    assert '<span id="table-download" hx-swap-oob="innerHTML">' in partial
    assert "applicants_table.csv?q=Applicant+2" in partial


def test_a_column_with_one_value_is_in_the_csv_but_not_a_filter(auth_client, finished_run, programs):
    assert [choice.key for choice in programs.choices] == ["tier", "fill_status"]
    body = auth_client.get(_url(finished_run, "programs")).content.decode()
    assert 'name="tier"' not in body  # every program is in the one tier: nothing to choose
    assert "Download all 8 rows (CSV)" in body
    response = auth_client.get(_download(finished_run, "programs_table.csv"), {"tier": "all", "fill_status": "full"})
    lines = _csv(chunk.decode() for chunk in response.streaming_content)
    header = lines[0]
    assert header[:5] == ["number", "name", "tier", "fill_status", "first_choice"]
    assert {line[2] for line in lines[1:]} == {"all"}
    assert {line[3] for line in lines[1:]} == {"full"}
    assert "fill" in header


def test_a_list_without_rows_offers_no_download(auth_client, finished_run):
    body = auth_client.get(_url(finished_run), {"q": "nobody at all"}).content.decode()
    assert "table_csv" not in body
    assert "_table.csv" not in body


# --- The saved examples ----------------------------------------------------------------------------------------------


EXAMPLE = "nrmp-like-market"


def _example(page: str = "applicants") -> str:
    return reverse(f"nrmps:example_{page}", kwargs={"slug": EXAMPLE})


@pytest.mark.parametrize("page", ["applicants", "programs"])
def test_an_examples_lists_filter_without_the_database_and_stay_light(client, django_assert_num_queries, page):
    query = {"q": "1", "percentile_min": "50", "page_size": "500", "sort": "fidelity", "order": "desc"}
    with django_assert_num_queries(0):
        response = client.get(_example(page), query)
        partial = client.get(_example(page), query, **HTMX)
    body = response.content.decode()
    assert response.status_code == 200
    assert partial.status_code == 200
    assert '<meta name="robots" content="noindex">' in body
    assert body.split("<tbody>")[-1].count("<tr") <= 100
    assert 'method="post"' not in body
    assert "match the filters" in body
    assert "/simulations/" not in body


def test_a_visitor_downloads_an_examples_filtered_list(client):
    url = reverse("nrmps:example_download", kwargs={"slug": EXAMPLE, "name": "programs_table.csv"})
    response = client.get(url, {"percentile_min": "90", "sort": "quality", "order": "desc"})
    assert response.status_code == 200
    assert response["X-Robots-Tag"] == "noindex"
    lines = _csv(chunk.decode() for chunk in response.streaming_content)
    qualities = [float(line[lines[0].index("quality")]) for line in lines[1:]]
    assert qualities == sorted(qualities, reverse=True)
    assert all(float(line[lines[0].index("percentile")]) >= 90 for line in lines[1:])
    body = client.get(_example("programs"), {"percentile_min": "90"}).content.decode()
    assert f'href="/examples/{EXAMPLE}/download/programs_table.csv?percentile_min=90"' in body


def test_an_examples_search_finds_what_its_list_shows(client):
    saved = saved_run(EXAMPLE)
    a = saved.data.population.applicants
    body = _text(client.get(_example(), {"q": a.name(41)}))
    matching = sum(a.name(41).lower() in a.name(i).lower() for i in range(a.size))
    assert f"{matching} of {a.size:,} applicants match" in body
    assert f">{a.name(41)}</a>" in body
