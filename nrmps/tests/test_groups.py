"""Applicant groups: what they are for on the parameter page, the group templates, and the Applicant groups tab."""

import math

import numpy as np
import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from nrmps import help_registry
from nrmps.examples import EXAMPLES, saved_run
from nrmps.groups import (
    ALL,
    SMALL_GROUP,
    group_funnel_chart,
    group_outcomes_chart,
    group_rows,
    key_numbers,
    match_rate_range,
)
from nrmps.guide import render_page
from nrmps.models import RunArtifact, Simulation
from nrmps.params import SimulationParams, load_params
from nrmps.params_forms import post_data
from nrmps.presets import GROUP_TEMPLATES, group_template_params
from nrmps.previews import group_lines
from nrmps.runs import RunData, run_now
from nrmps.tests.conftest import SMALL_PARAMS

pytestmark = pytest.mark.django_db

TWO_GROUPS = [
    {"name": "strong", "share": 0.5, "strength_mean": 1.0, "applications_mean": 6},
    {"name": "weak", "share": 0.5, "strength_mean": -1.0, "applications_mean": 3},
]


def _manage(sim) -> str:
    return reverse("nrmps:simulation_manage", kwargs={"pk": sim.pk})


def _groups_url(run) -> str:
    return reverse("nrmps:run_groups", kwargs={"pk": run.simulation_id, "number": run.number})


def _run(user, changes: dict) -> RunData:
    """Run the small market with `changes` merged into its parameters and return the run's data."""
    data = SimulationParams().to_json_data()
    for section, values in {**SMALL_PARAMS, **changes}.items():
        data[section] = values if not isinstance(values, dict) else dict(data.get(section, {})) | values
    sim = Simulation.objects.create(owner=user, name="Groups", params=load_params(data).to_json_data())
    run = run_now(sim, user)
    assert run.status == "succeeded", run.error
    return RunData(run)


# --- The numbers ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("slug", list(EXAMPLES))
def test_the_rows_agree_with_the_engines_own_numbers_by_group(slug):
    data = saved_run(slug).data
    rows = group_rows(data)
    engine = data.run.metrics["outcomes"]["by_group"]
    assert [row["name"] for row in rows] == [group["name"] for group in engine] + [ALL]
    for row, group in zip(rows, engine, strict=False):
        assert row["applicants"] == group["applicants"]
        assert row["certified"] == group["certified"]
        assert row["match_rate"] == pytest.approx(group["match_rate"])
        assert row["mean_matched_rank"] == pytest.approx(group["mean_matched_rank"])
        assert row["interviews"] == pytest.approx(group["interviews_mean"])


def test_the_rows_count_every_stage_from_the_stored_decisions(user):
    data = _run(user, {"applicants": {"groups": TWO_GROUPS}, "signals": {"tiers": [{"name": "gold", "count": 2}]}})
    rows = group_rows(data)
    record, applicants = data.stages, data.population.applicants
    totals = data.applicant_totals()
    groups, total = rows[:-1], rows[-1]
    assert total["name"] == ALL
    assert total["applicants"] == applicants.size
    assert sum(row["applicants"] for row in groups) == total["applicants"]
    assert sum(row["matched"] for row in groups) == total["matched"] == int((record.match_program >= 0).sum())
    for g, row in enumerate(groups):
        members = applicants.group == g
        assert row["share"] == pytest.approx(members.mean())
        assert row["strength"] == pytest.approx(applicants.strength[members].mean())
        assert row["applications"] == pytest.approx(totals["applications"][members].mean())
        assert row["signals"] == pytest.approx(totals["signals"][members].mean())
        invitations = np.bincount(record.i[record.invite_wave > 0], minlength=applicants.size)
        assert row["invitations"] == pytest.approx(invitations[members].mean())
        assert row["ranked"] == pytest.approx(totals["list_length"][members].mean())
        assert row["no_interview"] == int((totals["interviews"][members] == 0).sum())
        assert row["certified"] == row["matched"] + row["unmatched"]
        assert row["matched_share"] == pytest.approx(row["matched"] / row["applicants"])
        assert 0 <= row["first_choice_share"] <= 1
        assert 0 <= row["matched_quality"] <= 100
    # The settings show: the strong group applies to more programs and matches more often than the weak one.
    strong, weak = groups
    assert strong["applications"] > weak["applications"]
    assert strong["match_rate"] > weak["match_rate"]


def test_runs_from_before_the_match_have_no_group_outcomes(finished_run):
    finished_run.artifacts.filter(kind=RunArtifact.Kind.STAGES).delete()
    data = RunData(finished_run)
    assert group_rows(data) is None
    assert group_outcomes_chart(data) is None
    assert group_funnel_chart(data) is None


def test_the_key_numbers_name_the_groups_at_both_ends():
    rows = group_rows(saved_run("nrmp-like-market").data)
    high, low = match_rate_range(rows)
    assert high["match_rate"] >= max(row["match_rate"] for row in rows[:-1])
    assert low["match_rate"] <= min(row["match_rate"] for row in rows[:-1])
    numbers = key_numbers(rows)
    assert numbers[0] == ("Groups", "5", "1,000 applicants")
    assert numbers[1][2] == high["name"]
    assert numbers[2][2] == low["name"]
    assert numbers[3][1] == f"{(high['match_rate'] - low['match_rate']) * 100:.1f} pts"


def test_one_group_has_its_match_rate_and_says_so(user):
    data = _run(user, {"applicants": {"groups": [{"name": "all", "share": 1.0}]}})
    rows = group_rows(data)
    assert [label for label, _value, _note in key_numbers(rows)] == ["Groups", "Match rate"]
    assert group_outcomes_chart(data)["summary"].startswith("All applicants are in one group, all.")


# --- The charts -------------------------------------------------------------------------------------------------------


def test_the_outcomes_chart_splits_every_group_into_three_parts():
    data = saved_run("nrmp-like-market").data
    chart = group_outcomes_chart(data)
    rows = group_rows(data)[:-1]
    payload = chart["payload"]
    assert payload["labels"] == [row["name"] for row in rows]
    parts = [series["counts"] for series in payload["series"]]
    assert [sum(column) for column in zip(*parts, strict=True)] == [row["applicants"] for row in rows]
    assert [series["role"] for series in payload["series"]] == ["matched", "strong", "neutral"]
    assert {row["format"] for row in payload["extra"]} == {"share", "mean"}
    high, low = match_rate_range(group_rows(data))
    assert f"{high['name']} matched most often" in chart["summary"]
    assert f"{low['name']} least often" in chart["summary"]


def test_a_small_group_is_flagged_as_chance():
    chart = group_outcomes_chart(saved_run("small-classroom-market").data)  # 60 applicants in five groups
    assert f"A group of fewer than {SMALL_GROUP} applicants" in chart["summary"]
    assert "can be far off by chance alone" in chart["summary"]


def test_the_funnel_shows_signals_and_programs_ranked_only_when_they_tell_something(user):
    plain = group_funnel_chart(saved_run("nrmp-like-market").data)
    assert [series["name"] for series in plain["payload"]["series"]] == ["Applications", "Invitations", "Interviews"]
    assert plain["summary"].startswith("Applications per applicant range from")
    changes = {
        "applicants": {"groups": TWO_GROUPS},
        "signals": {"tiers": [{"name": "gold", "count": 2}]},
        "rol": {"applicant_policy": "top_k", "applicant_top_k": 1},
    }
    chart = group_funnel_chart(_run(user, changes))
    names = [series["name"] for series in chart["payload"]["series"]]
    assert names == ["Applications", "Signals", "Invitations", "Interviews", "Programs ranked"]
    assert all(
        value is None or math.isfinite(value) for series in chart["payload"]["series"] for value in series["values"]
    )
    assert "Signals per applicant" in chart["summary"]


def test_the_charts_are_in_the_catalog_with_their_tab():
    for key in ("group_outcomes", "group_funnel"):
        entry = help_registry.CHARTS[key]
        assert entry.tab == "groups"
        assert entry.title.endswith("?")
        assert entry.what
        assert entry.how
    assert "groups" in help_registry.CHART_PLACES


# --- The tab ----------------------------------------------------------------------------------------------------------


def test_the_groups_tab_shows_each_group_through_every_stage(auth_client, finished_run):
    response = auth_client.get(_groups_url(finished_run))
    assert response.status_code == 200
    body = response.content.decode()
    assert "Run 1: applicant groups" in body
    assert 'aria-current="page">Applicant groups</a>' in body
    for key in ("group_outcomes", "group_funnel"):
        assert f'data-payload="{help_registry.chart_anchor(key)}"' in body
    applicants = reverse("nrmps:run_applicants", kwargs={"pk": finished_run.simulation_id, "number": 1})
    for row in group_rows(RunData(finished_run))[:-1]:
        assert f'href="{applicants}?group={row["name"]}"' in body
    for key in help_registry.PAGES["run_groups"].columns:
        if key == "groups.signals":  # a column only when signals were sent
            assert 'popovertarget="help-column-groups-signals"' not in body
            continue
        assert f'popovertarget="help-column-{key.replace(".", "-").replace("_", "-")}"' in body
    assert "What each group was set to" in body
    assert "Strength: its middle applicant is stronger than about" in body
    assert f'href="{_manage(finished_run.simulation)}#list-applicants__groups"' in body


def test_the_groups_tab_is_one_of_the_run_tabs(auth_client, finished_run):
    body = auth_client.get(reverse("nrmps:run_detail", kwargs={"pk": finished_run.simulation_id, "number": 1}))
    assert f'href="{_groups_url(finished_run)}"' in body.content.decode()
    match = auth_client.get(reverse("nrmps:run_match", kwargs={"pk": finished_run.simulation_id, "number": 1}))
    assert f'href="{_groups_url(finished_run)}"' in match.content.decode()  # from "Who matched"


def test_the_groups_tab_is_the_owners_and_needs_a_match(client, auth_client, other_user, finished_run):
    client.force_login(other_user)
    assert client.get(_groups_url(finished_run)).status_code == 404
    finished_run.artifacts.filter(kind=RunArtifact.Kind.STAGES).delete()
    assert auth_client.get(_groups_url(finished_run)).status_code == 404


def test_uploaded_applicants_have_no_settings_to_describe(auth_client, finished_run):
    finished_run.population_source = {"applicants": "uploaded (file.csv)", "programs": "generated"}
    finished_run.save(update_fields=["population_source"])
    body = auth_client.get(_groups_url(finished_run)).content.decode()
    assert "Every stage by group" in body
    assert "What each group was set to" not in body


@pytest.mark.parametrize("slug", list(EXAMPLES))
def test_an_examples_groups_tab_is_public_read_only_and_indexed(client, django_assert_num_queries, slug):
    with django_assert_num_queries(0):
        response = client.get(reverse("nrmps:example_groups", kwargs={"slug": slug}))
    body = response.content.decode()
    assert response.status_code == 200
    assert f"{EXAMPLES[slug].name}: applicant groups" in body
    assert f'href="/examples/{slug}/applicants/?group=us_md"' in body
    assert "/simulations/" not in body.split("<main")[1].split("</main>")[0]
    assert '<meta name="robots" content="noindex">' not in body
    assert f'/examples/{slug}/groups/">' in body.split('rel="canonical"')[1].split("\n")[0]


def test_the_applicants_list_shows_one_group(auth_client, finished_run):
    url = reverse("nrmps:run_applicants", kwargs={"pk": finished_run.simulation_id, "number": 1})
    applicants = RunData(finished_run).population.applicants
    name = applicants.group_names[1]
    response = auth_client.get(url, {"group": name, "page_size": 500})
    rows = response.context["rows"]
    assert len(rows) == int((applicants.group == 1).sum())
    assert {row["group"] for row in rows} == {name}
    assert f'aria-label="Remove the filter: Group: {name}"' in response.content.decode()
    # An unknown group shows everyone, and says why.
    everyone = auth_client.get(url, {"group": "nobody", "page_size": 500})
    assert len(everyone.context["rows"]) == applicants.size
    assert "group" not in everyone.context["query"].choices
    assert "Group: there is no \u201cnobody\u201d." in everyone.content.decode()


# --- The parameter page -----------------------------------------------------------------------------------------------


def test_the_parameter_page_explains_the_groups_and_offers_templates(auth_client, simulation):
    body = auth_client.get(_manage(simulation)).content.decode()
    assert "Programs never see a group itself" in body
    assert 'id="group-summary"' in body
    assert "What these groups give" in body
    assert 'form="group-template"' in body
    assert 'id="group-template"' in body
    for template in GROUP_TEMPLATES.values():
        assert template.title in body
    assert 'popovertarget="help-action-group-template"' in body


def test_the_preview_sends_the_groups_in_words_with_it(auth_client, simulation):
    params = load_params(SMALL_PARAMS)
    data = post_data(params)
    data["applicants__groups-0-applications_mean"] = "5"
    body = auth_client.post(reverse("nrmps:params_preview", kwargs={"pk": simulation.pk}), data).content.decode()
    assert 'id="group-summary" class="mt-3" aria-live="polite" hx-swap-oob="true"' in body
    assert "Applications: 5 on average." in body


def test_a_template_replaces_the_groups_and_keeps_everything_else(auth_client, simulation):
    before = simulation.get_params()
    response = auth_client.post(_manage(simulation), {"form_id": "group_template", "template": "application_volume"})
    assert response.status_code == 302
    assert response.url.endswith("#list-applicants__groups")
    simulation.refresh_from_db()
    after = simulation.get_params()
    assert [group.name for group in after.applicants.groups] == ["apps_15", "apps_60"]
    assert after.to_json_data() | {"applicants": None} == before.to_json_data() | {"applicants": None}
    assert after.applicants.attributes == before.applicants.attributes


def test_a_template_that_needs_signals_says_so(auth_client, simulation):
    response = auth_client.post(_manage(simulation), {"form_id": "group_template", "template": "signal_users"})
    text = " ".join(str(message) for message in get_messages(response.wsgi_request))
    assert "add signal tiers in the Signals section" in text


def test_an_unknown_template_changes_nothing(auth_client, simulation):
    before = dict(simulation.params)
    response = auth_client.post(_manage(simulation), {"form_id": "group_template", "template": "nonsense"}, follow=True)
    assert "Choose one of the group templates." in response.content.decode()
    simulation.refresh_from_db()
    assert simulation.params == before


def test_another_users_simulation_takes_no_template(client, other_user, simulation):
    client.force_login(other_user)
    response = client.post(_manage(simulation), {"form_id": "group_template", "template": "one_group"})
    assert response.status_code == 404


@pytest.mark.parametrize("key", list(GROUP_TEMPLATES))
def test_every_template_is_valid_and_answers_a_question(key):
    template = GROUP_TEMPLATES[key]
    params = group_template_params(key, SimulationParams())
    groups = params.applicants.groups
    assert math.isclose(sum(group.share for group in groups), 1.0)
    assert template.question.endswith("?")
    assert template.description.endswith(".")
    assert all(group.name in template.summary for group in groups)
    # Signals only matter with tiers, which a template that relies on them says it needs.
    differ = len({group.n_signals for group in groups}) > 1
    assert differ == template.needs_signals
    assert (params.warnings() != []) == template.needs_signals


def test_the_first_template_is_the_default_groups():
    params = group_template_params("nrmp_types", SimulationParams())
    assert params.applicants.groups == SimulationParams().applicants.groups


# --- The groups in words and the warnings ----------------------------------------------------------------------------


def test_the_groups_in_words():
    lines = group_lines(SimulationParams())
    assert [line.name for line in lines] == ["us_md", "us_do", "us_img", "non_us_img", "other"]
    assert [line.applicants for line in lines] == [440, 180, 90, 250, 40]
    # Stronger groups stand higher; the words give the mixture's percentile of the group's middle applicant.
    percentiles = [int(line.strength.split("about ")[1].split("%")[0]) for line in lines]
    assert percentiles == [68, 64, 26, 19, 38]
    assert lines[0].applications == "30 on average (the overall mean)"
    assert lines[0].signals == "none (no signal tiers are set)"
    assert lines[0].settings.startswith("Strength: its middle applicant is stronger than about")
    one = group_lines(load_params({"applicants": {"groups": [{"name": "all", "share": 1.0}]}}))
    assert one[0].strength.startswith("one normal distribution for every applicant")


@pytest.mark.parametrize(
    ("n_signals", "words"),
    [
        (None, "all 8 (3 gold, 5 silver)"),
        (0, "none"),
        (3, "3 of the 8 (3 gold, 5 silver), filling the tiers in order"),
        (20, "all 8 (3 gold, 5 silver)"),
    ],
)
def test_the_signals_in_words(n_signals, words):
    tiers = [{"name": "gold", "count": 3}, {"name": "silver", "count": 5}]
    group = {"name": "all", "share": 1.0, "n_signals": n_signals}
    params = load_params({"applicants": {"groups": [group]}, "signals": {"tiers": tiers}})
    assert group_lines(params)[0].signals == words


def test_the_applications_in_words():
    groups = [{"name": "many", "share": 1.0, "applications_mean": 500}]
    params = load_params({"applicants": {"groups": groups}})
    assert group_lines(params)[0].applications == "500 on average, at most the 142 programs there are"
    everyone = load_params({"applicants": {"groups": groups}, "apps": {"strategy": "all"}})
    assert group_lines(everyone)[0].applications.startswith("every program")


def test_settings_that_do_nothing_are_warned_about():
    signals = load_params({"applicants": {"groups": [{"name": "all", "share": 1.0, "n_signals": 2}]}})
    assert [w.path for w in signals.warnings()] == ["applicants.groups"]
    assert "no signal tiers" in signals.warnings()[0].message
    groups = [{"name": "all", "share": 1.0, "applications_mean": 10}]
    everyone = load_params({"applicants": {"groups": groups}, "apps": {"strategy": "all"}})
    assert any("has no effect" in w.message for w in everyone.warnings())


# --- The guide --------------------------------------------------------------------------------------------------------


def test_the_guide_explains_groups_with_the_templates():
    model = str(render_page("model").html)
    assert 'id="applicant-groups"' in model
    for template in GROUP_TEMPLATES.values():
        assert template.title in model
    assert "Couples" in model
    assert "2026 Main Residency Match By the Numbers" in model
    results = str(render_page("results").html)
    assert 'id="applicant-groups"' in results
    assert 'href="/help/model/#applicant-groups"' in results
