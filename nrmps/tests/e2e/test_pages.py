"""Every page fits a 390 px phone screen and has no serious accessibility violations (plan step 1.4: UX-9, UX-19)."""

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import expect

from nrmps.guide import guide_pages

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

PUBLIC = [
    "/",
    "/contact/",
    "/privacy/",
    "/terms/",
    "/login/",
    "/signup/",
    "/demo/",
    # Every page of the guide (plan step 4.7: a new page is checked without editing this list).
    *(f"/help/{page.slug}/" if page.slug != "index" else "/help/" for page in guide_pages()),
    "/help/search/?q=interview",
    "/account/password/reset/",
    "/account/password/reset/sent/",
    # The saved example runs (nrmps.examples): every kind of page of the small one, and the larger one's fullest.
    "/examples/",
    "/examples/small-classroom-market/",
    "/examples/small-classroom-market/population/",
    "/examples/small-classroom-market/before-interviews/",
    "/examples/small-classroom-market/applications/",
    "/examples/small-classroom-market/match/",
    "/examples/small-classroom-market/groups/",
    "/examples/small-classroom-market/applicants/",
    "/examples/small-classroom-market/programs/",
    "/examples/small-classroom-market/applicants/1/",
    "/examples/small-classroom-market/programs/1/?view=pre",
    "/examples/nrmp-like-market/",
    "/examples/nrmp-like-market/match/",
    "/examples/nrmp-like-market/groups/",
    "/examples/nrmp-like-market/applicants/",
]
PRIVATE = [
    "/simulations/",
    "/simulations/new/",
    "/demo/",
    "/simulations/{pk}/",
    "/simulations/{pk}/runs/1/",
    "/simulations/{pk}/runs/1/population/",
    "/simulations/{pk}/runs/1/before-interviews/",
    "/simulations/{pk}/runs/1/applications/",
    "/simulations/{pk}/runs/1/match/",
    "/simulations/{pk}/runs/1/groups/",
    "/simulations/{pk}/runs/1/applicants/",
    "/simulations/{pk}/runs/1/programs/",
    "/simulations/{pk}/runs/1/applicants/1/",
    "/simulations/{pk}/runs/1/programs/1/",
    "/account/",
    "/account/edit/",
    "/account/delete/",
    "/account/password/",
]
PHONE = {"width": 390, "height": 844}


def _overflow(page) -> int:
    """Return how many pixels the page is wider than the viewport."""
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def _serious_violations(page) -> list[str]:
    results = Axe().run(page)
    return [
        f"{v['id']} ({v['impact']}): {v['help']} [{len(v['nodes'])} nodes: "
        f"{'; '.join(' '.join(map(str, node['target'])) for node in v['nodes'][:3])}]"
        for v in results.response["violations"]
        if v["impact"] in {"serious", "critical"}
    ]


@pytest.fixture
def worked_simulation(simulation, finished_run):
    """Return a simulation with one finished run."""
    return simulation


@pytest.mark.parametrize("path", PUBLIC)
def test_public_pages_fit_a_phone(page, live, path):
    page.set_viewport_size(PHONE)
    page.goto(live + path)
    assert _overflow(page) <= 0


@pytest.mark.parametrize("path", PRIVATE)
def test_private_pages_fit_a_phone(logged_in_page, live, worked_simulation, path):
    page = logged_in_page
    page.set_viewport_size(PHONE)
    page.goto(live + path.format(pk=worked_simulation.pk))
    assert _overflow(page) <= 0


@pytest.mark.parametrize("path", PUBLIC)
def test_public_pages_have_no_serious_accessibility_violations(page, live, path):
    page.goto(live + path)
    assert _serious_violations(page) == []


@pytest.mark.parametrize("path", PRIVATE)
def test_private_pages_have_no_serious_accessibility_violations(logged_in_page, live, worked_simulation, path):
    page = logged_in_page
    page.goto(live + path.format(pk=worked_simulation.pk))
    assert _serious_violations(page) == []


def _draw_every_chart(page, count: int) -> None:
    """Scroll each chart into view (they are drawn when they come near the screen) and wait until it is drawn."""
    charts = page.locator("[data-chart]")
    assert charts.count() == count
    for k in range(count):
        charts.nth(k).scroll_into_view_if_needed()
        expect(charts.nth(k).locator("canvas").first).to_be_attached()
    assert page.locator("[data-chart-failed]").count() == 0


@pytest.mark.parametrize(
    ("tab", "count"),
    [("", 1), ("population/", 3), ("before-interviews/", 6), ("applications/", 3), ("match/", 5), ("groups/", 2)],
)
def test_the_run_tabs_draw_every_chart_without_script_errors(logged_in_page, live, worked_simulation, tab, count):
    """ECharts draws each chart as it comes into view (plan steps 3.8, 5.1), and again after the theme changes."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/{tab}")
    _draw_every_chart(page, count)
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    page.wait_for_timeout(200)
    assert page.locator("[data-chart] canvas").count() >= count
    # ECharts leaves the page's own label alone: each chart is named by its caption, the catalog's question.
    labels = page.locator("[data-chart]").evaluate_all("els => els.map((el) => el.getAttribute('aria-label') || '')")
    assert all(label.endswith("?") for label in labels), labels
    assert errors == []
    page.set_viewport_size(PHONE)
    page.wait_for_timeout(200)
    assert _overflow(page) <= 0


# The Match tab's charts as drawn: the heatmap's cells (the "Not matched" column, then the program fifths), its fixed
# scale, whether its column labels fit their columns, and the stacked bars' parts.
MATCH_CHARTS = """() => {
  const chartOf = (payload) => window.echarts.getInstanceByDom(document.querySelector(`[data-payload="${payload}"]`));
  const heat = chartOf("chart-sorting").getOption();
  const grid = heat.grid[0];
  const band = (chartOf("chart-sorting").getWidth() - grid.left - grid.right) / heat.xAxis[0].data.length;
  const context = document.createElement("canvas").getContext("2d");
  context.font = `${heat.xAxis[0].axisLabel.fontSize}px ${heat.textStyle.fontFamily}`;
  const lines = heat.xAxis[0].data.flatMap((label) => label.split("\\n"));
  const strength = chartOf("chart-match-by-strength").getOption();
  const whole = strength.series[0].data.map((_v, k) => strength.series.reduce((sum, s) => sum + s.data[k], 0));
  return {
    cells: heat.series.map((series) => series.data.length),
    scale: heat.visualMap.map((map) => [map.min, map.max]),
    rows: heat.series.flatMap((series) => series.data).reduce((sum, cell) => sum + cell.value[2], 0),
    labelsFit: Math.max(...lines.map((line) => context.measureText(line).width)) < band,
    nameLines: heat.xAxis[0].name.split("\\n").length,
    parts: strength.series.map((series) => series.name),
    whole: whole.every((sum) => Math.abs(sum - 1) < 1e-9),
    top: strength.grid[0].top,
    choices: chartOf("chart-matched-choice").getOption().series[0].data.length,
    fill: chartOf("chart-program-fill").getOption().series.map((series) => series.name),
    lists: chartOf("chart-list-length").getOption().series.map((series) => series.name),
  };
}"""


def test_the_match_tab_draws_who_matched_where(logged_in_page, live, worked_simulation):
    """The Match tab's charts (plan step 5.3): the heatmap of strength against program quality on a fixed scale, the
    choices, and the stacked bars, whose parts add up to the whole. At phone width the heatmap's labels still fit
    their columns, its axis name takes two lines and the legend of three gets a second line."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/match/")
    _draw_every_chart(page, 5)
    drawn = page.evaluate(MATCH_CHARTS)
    assert drawn["rows"] == pytest.approx(5)  # each of the five rows adds up to 100%
    assert drawn | {"rows": 5} == {
        "cells": [5, 25],
        "scale": [[0, 1], [0, 1]],
        "rows": 5,
        "labelsFit": True,
        "nameLines": 1,
        "parts": ["Matched", "Not matched", "No rank order list"],
        "whole": True,
        "top": 36,
        "choices": 11,
        "fill": ["Filled", "Unfilled"],
        "lists": ["Matched", "Not matched"],
    }
    page.evaluate("document.documentElement.dataset.chartPatterns = 'on'")  # patterns: on the bars, not the heatmap
    page.wait_for_timeout(200)
    assert page.locator("[data-chart-failed]").count() == 0
    page.evaluate("document.documentElement.dataset.chartPatterns = 'off'")
    page.set_viewport_size(PHONE)
    page.wait_for_timeout(300)
    narrow = page.evaluate(MATCH_CHARTS)
    assert (narrow["labelsFit"], narrow["nameLines"], narrow["top"]) == (True, 2, 60)
    assert narrow["cells"] == [5, 25]
    assert page.locator("[data-chart-failed]").count() == 0
    assert _overflow(page) <= 0
    assert errors == []


def test_new_simulation_page_has_no_serious_accessibility_violations(logged_in_page, live, simulation):
    """The page of a brand-new simulation (nothing run yet)."""
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    assert _serious_violations(page) == []
    page.set_viewport_size(PHONE)
    assert _overflow(page) <= 0


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/login/",
        "/simulations/{pk}/",
        "/simulations/{pk}/runs/1/",
        "/simulations/{pk}/runs/1/before-interviews/",
        "/simulations/{pk}/runs/1/applications/",
        "/simulations/{pk}/runs/1/match/",
        "/simulations/{pk}/runs/1/groups/",
        "/simulations/{pk}/runs/1/applicants/1/",
    ],
)
def test_dark_theme_has_no_serious_accessibility_violations(logged_in_page, live, worked_simulation, path):
    page = logged_in_page
    page.emulate_media(color_scheme="dark")
    page.goto(live + path.format(pk=worked_simulation.pk))
    assert _serious_violations(page) == []


@pytest.mark.parametrize("side", ["applicants", "programs"])
def test_an_agents_page_draws_its_applications_as_a_network(logged_in_page, live, worked_simulation, side):
    """sigma.js draws one agent's applications by stage (plan step 5.1) and ECharts their funnel, again after the theme
    changes."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/{side}/1/")
    _draw_every_chart(page, 2)
    network = page.locator('[data-chart="ego"]')
    assert network.get_attribute("aria-label", timeout=1000).endswith("?")
    assert page.get_by_role("list", name="Key", exact=True).get_by_role("listitem").count() == 6
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    page.wait_for_timeout(200)
    expect(network.locator("canvas").first).to_be_attached()
    assert page.locator("[data-chart-failed]").count() == 0
    assert errors == []


# A program's funnel: its nodes, which way it runs, and how its drop-offs with applications are filled (a plain colour,
# or the fifths' colours as a linear gradient).
FUNNEL = """() => {
  const series = window.echarts.getInstanceByDom(document.querySelector('[data-chart="funnel"]')).getOption().series[0];
  const drops = series.data.filter((node) => !node.name.includes("|") && !node.name.startsWith("spacer:"));
  const fills = drops.filter((node) => node.label.formatter().match(/[1-9]/)).map((node) => (
    typeof node.itemStyle.color === "string" ? "plain" : node.itemStyle.color.type));
  return {nodes: series.data.length, orient: series.orient, fills: [...new Set(fills)]};
}"""


# A chart's node labels as drawn (ECharts' own geometry): how many, which fall outside the chart, which overlap another.
CHART_LABELS = """(selector) => {
  const chart = window.echarts.getInstanceByDom(document.querySelector(selector));
  const data = chart.getModel().getSeriesByIndex(0).getData();
  const rects = [];
  for (let i = 0; i < data.count(); i += 1) {
    const label = data.getItemGraphicEl(i)?.getTextContent();
    if (!label || label.ignore || label.invisible) continue;
    const r = label.getBoundingRect().clone();
    r.applyTransform(label.getComputedTransform());
    if (r.width >= 1) rects.push({name: data.getName(i), x: r.x, y: r.y, w: r.width, h: r.height});
  }
  const [W, H] = [chart.getWidth(), chart.getHeight()];
  const out = rects.filter((r) => r.x < -0.5 || r.y < -0.5 || r.x + r.w > W + 0.5 || r.y + r.h > H + 0.5);
  const overlaps = [];
  rects.forEach((a, i) => rects.slice(i + 1).forEach((b) => {
    if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h) overlaps.push([a.name, b.name]);
  }));
  return {labels: rects.length, out: out.map((r) => r.name), overlaps};
}"""
CLEAN_FUNNEL_LABELS = {"labels": 9, "out": [], "overlaps": []}  # a label for each stage and each drop-off


def test_colour_by_strength_splits_a_programs_funnel(logged_in_page, live, worked_simulation):
    """The switch on a program's page starts on and splits its funnel by the strength fifth of its applicants, wide
    and at phone width (where it runs top to bottom), and the choice is shared with the applicants' flow. At phone
    width the labels, with the switch on or off, stay inside the chart and apart."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/applications/")  # on from the start here too
    for switch in page.get_by_role("switch", name="Colour by strength").all():  # the flow's and the interviews'
        expect(switch).to_be_checked()
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/programs/1/")
    funnel = page.locator('[data-chart="funnel"]')
    funnel.scroll_into_view_if_needed()
    expect(funnel.locator("canvas").first).to_be_attached()
    expect(page.get_by_role("switch", name="Colour by strength")).to_be_checked()
    expect(page.locator('[data-chart-switch-key="bands"]')).to_be_visible()
    # Each of the five stages in five fifths, and the four drop-offs, each after a transparent spacer.
    assert page.evaluate(FUNNEL) == {"nodes": 33, "orient": "horizontal", "fills": ["linear"]}
    assert funnel.get_attribute("data-chart-failed") is None
    page.set_viewport_size(PHONE)
    page.wait_for_timeout(300)
    assert page.evaluate(FUNNEL) == {"nodes": 33, "orient": "vertical", "fills": ["linear"]}
    assert funnel.get_attribute("data-chart-failed") is None
    assert page.evaluate(CHART_LABELS, '[data-chart="funnel"]') == CLEAN_FUNNEL_LABELS
    assert _overflow(page) <= 0
    page.get_by_role("switch", name="Colour by strength").uncheck()  # off, at phone width: the same label layout
    assert page.evaluate(FUNNEL)["orient"] == "vertical"
    assert page.evaluate(FUNNEL)["nodes"] == 9  # five stages and four drop-offs
    assert page.evaluate(CHART_LABELS, '[data-chart="funnel"]') == CLEAN_FUNNEL_LABELS
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/applications/")  # the same switch, remembered off
    for switch in page.get_by_role("switch", name="Colour by strength").all():
        expect(switch).not_to_be_checked()
    assert errors == []


FLOW_NODES = """() => {
  const chart = window.echarts.getInstanceByDom(document.querySelector('[data-chart="flow"]'));
  return chart.getOption().series[0].data.length;
}"""

# How the "No interview" drop-off is filled (a plain colour, or the fifths' colours as a linear gradient whose stops
# end at 1), and what hovering highlights.
FLOW_DROP = """() => {
  const series = window.echarts.getInstanceByDom(document.querySelector('[data-chart="flow"]')).getOption().series[0];
  const color = series.data.find((node) => node.name === "No interview").itemStyle.color;
  const stops = typeof color === "string" ? [] : color.colorStops;
  return {fill: typeof color === "string" ? "plain" : color.type, end: stops.length ? stops.at(-1).offset : null,
          focus: series.emphasis.focus};
}"""


def test_the_summary_shows_the_flow_split_by_strength_until_turned_off(logged_in_page, live, worked_simulation):
    """The summary's applicants' flow starts split by strength; turning the switch off is remembered, there and on the
    Applications and interviews tab."""
    page = logged_in_page
    summary = f"{live}/simulations/{worked_simulation.pk}/runs/1/"
    page.goto(summary)
    flow = page.locator('[data-chart="flow"]')
    flow.scroll_into_view_if_needed()
    expect(flow.locator("canvas").first).to_be_attached()
    assert page.evaluate(FLOW_NODES) == 19  # five fifths per stage, two drop-offs and their spacers
    expect(page.locator('[data-chart-switch-key="bands"]')).to_be_visible()
    page.get_by_role("switch", name="Colour by strength").uncheck()
    assert page.evaluate(FLOW_NODES) == 5
    page.goto(summary)
    page.locator('[data-chart="flow"]').scroll_into_view_if_needed()
    expect(page.locator('[data-chart="flow"] canvas').first).to_be_attached()
    expect(page.get_by_role("switch", name="Colour by strength")).not_to_be_checked()
    assert page.evaluate(FLOW_NODES) == 5


def test_colour_by_strength_splits_the_applicants_flow_and_is_remembered(logged_in_page, live, worked_simulation):
    """The switch starts on and splits the applicants' flow into strength fifths, drop-offs included, with its key;
    turned off or on, it stays so."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    url = f"{live}/simulations/{worked_simulation.pk}/runs/1/applications/"
    page.goto(url)
    flow = page.locator('[data-chart="flow"]')
    flow.scroll_into_view_if_needed()
    expect(flow.locator("canvas").first).to_be_attached()
    figure = page.locator("figure").filter(has=flow)  # the tab's interviews chart has the same switch
    switch = figure.get_by_role("switch", name="Colour by strength")
    key = figure.locator('[data-chart-switch-key="bands"]')
    expect(switch).to_be_checked()
    expect(key).to_be_visible()
    # Each of the three stages in five fifths, and the two drop-offs, each after a transparent spacer.
    assert page.evaluate(FLOW_NODES) == 19
    assert page.evaluate(FLOW_DROP) == {"fill": "linear", "end": 1, "focus": "trajectory"}
    switch.uncheck()
    expect(key).to_be_hidden()
    assert page.evaluate(FLOW_NODES) == 5  # three stages and two drop-offs
    assert page.evaluate(FLOW_DROP) == {"fill": "plain", "end": None, "focus": "trajectory"}
    page.reload()  # remembered off
    flow = page.locator('[data-chart="flow"]')
    flow.scroll_into_view_if_needed()
    expect(flow.locator("canvas").first).to_be_attached()
    figure = page.locator("figure").filter(has=flow)
    expect(figure.get_by_role("switch", name="Colour by strength")).not_to_be_checked()
    assert page.evaluate(FLOW_NODES) == 5
    figure.get_by_role("switch", name="Colour by strength").check()
    assert page.evaluate(FLOW_NODES) == 19
    assert flow.get_attribute("data-chart-failed") is None
    page.reload()  # drawn with the switch already on (a redraw keeps the old canvas even when the new option fails)
    flow = page.locator('[data-chart="flow"]')
    flow.scroll_into_view_if_needed()
    expect(flow.locator("canvas").first).to_be_attached()
    figure = page.locator("figure").filter(has=flow)
    expect(figure.get_by_role("switch", name="Colour by strength")).to_be_checked()
    assert page.evaluate(FLOW_NODES) == 19
    assert flow.get_attribute("data-chart-failed") is None
    page.evaluate("document.documentElement.dataset.chartPatterns = 'on'")  # patterns: the spacers get none
    page.wait_for_timeout(200)
    assert flow.get_attribute("data-chart-failed") is None
    page.evaluate("document.documentElement.dataset.chartPatterns = 'off'")
    page.set_viewport_size(PHONE)  # narrowing redraws it in its phone layout: labels on two lines, more room on top
    page.wait_for_timeout(300)
    assert page.evaluate(FLOW_NODES) == 19
    assert page.evaluate(FLOW_NODES.replace("data.length", "top")) == 44
    assert _overflow(page) <= 0
    figure.get_by_role("switch", name="Colour by strength").uncheck()
    assert page.evaluate(FLOW_NODES) == 5
    expect(figure.locator('[data-chart-switch-key="bands"]')).to_be_hidden()
    assert errors == []


# The interviews chart as drawn: its series (one, or the five strength fifths stacked) and how much each bar adds up to.
INTERVIEWS = """() => {
  const element = document.querySelector('[data-payload="chart-interviews"]');
  const option = window.echarts.getInstanceByDom(element).getOption();
  const bars = option.series[0].data.map((_v, k) => option.series.reduce((sum, series) => sum + series.data[k], 0));
  return {series: option.series.length, stacked: option.series.every((series) => series.stack === "fifths"),
          total: bars.reduce((sum, bar) => sum + bar, 0),
          colours: new Set(option.series.map((series) => series.itemStyle.color)).size};
}"""


def test_colour_by_strength_splits_the_interviews_and_both_charts_follow_one_switch(
    logged_in_page, live, worked_simulation
):
    """Who gets the interviews: bars of applicants by their number of interviews, which the Colour by strength switch
    (on from the start) stacks by strength fifth. The Applications and interviews tab has two charts with the switch
    (the applicants' flow too): turning one turns both."""
    page = logged_in_page
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live}/simulations/{worked_simulation.pk}/runs/1/applications/")
    _draw_every_chart(page, 3)
    bars = page.locator('[data-payload="chart-interviews"]')
    figure = page.locator("figure").filter(has=bars)
    key = figure.locator('[data-chart-switch-key="bands"]')
    flow_figure = page.locator("figure").filter(has=page.locator('[data-chart="flow"]'))
    split = page.evaluate(INTERVIEWS)
    assert (split["series"], split["stacked"], split["colours"]) == (5, True, 5)
    assert split["total"] == pytest.approx(1)  # the bars are shares of all applicants
    expect(key).to_be_visible()
    assert page.evaluate(FLOW_NODES) == 19
    figure.get_by_role("switch", name="Colour by strength").uncheck()
    expect(key).to_be_hidden()
    plain = page.evaluate(INTERVIEWS)
    assert (plain["series"], plain["stacked"], plain["colours"]) == (1, False, 1)
    assert plain["total"] == pytest.approx(1)  # the fifths added up to the same bars
    # The flow's switch followed, and its chart is no longer split.
    expect(flow_figure.get_by_role("switch", name="Colour by strength")).not_to_be_checked()
    expect(flow_figure.locator('[data-chart-switch-key="bands"]')).to_be_hidden()
    assert page.evaluate(FLOW_NODES) == 5
    figure.get_by_role("switch", name="Colour by strength").check()
    expect(flow_figure.get_by_role("switch", name="Colour by strength")).to_be_checked()
    assert page.evaluate(FLOW_NODES) == 19
    page.evaluate("document.documentElement.dataset.chartPatterns = 'on'")
    page.wait_for_timeout(200)
    assert page.locator("[data-chart-failed]").count() == 0
    page.evaluate("document.documentElement.dataset.chartPatterns = 'off'")
    page.set_viewport_size(PHONE)
    page.wait_for_timeout(300)
    assert page.evaluate(INTERVIEWS)["series"] == 5
    assert _overflow(page) <= 0
    flow_figure.get_by_role("switch", name="Colour by strength").uncheck()  # and back, from the other chart
    expect(figure.get_by_role("switch", name="Colour by strength")).not_to_be_checked()
    assert page.evaluate(INTERVIEWS)["series"] == 1
    expect(key).to_be_hidden()
    assert errors == []
