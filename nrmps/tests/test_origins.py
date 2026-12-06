"""Where a simulation's parameters came from (a preset or a file) and what has changed since (nrmps.origins)."""

import io
import json

import pytest
from django.urls import reverse

from nrmps.models import SavedPreset, Simulation
from nrmps.origins import FILE, PRESET, matching_preset, origin_record, origin_status, param_differences
from nrmps.params import SimulationParams
from nrmps.params_forms import post_data
from nrmps.presets import USER_PREFIX, preset_params
from nrmps.runs import run_now

pytestmark = pytest.mark.django_db


def _manage(sim) -> str:
    return reverse("nrmps:simulation_manage", kwargs={"pk": sim.pk})


def _changed(params: SimulationParams, **changes) -> SimulationParams:
    data = params.to_json_data()
    for path, value in changes.items():
        section, name = path.split("__")
        data[section][name] = value
    return SimulationParams.model_validate(data)


# --- The record and the differences ---------------------------------------------------------------------------------


def test_a_record_keeps_the_parameters_without_the_seed():
    record = origin_record(PRESET, "Small classroom market", preset_params("classroom", seed=7), "classroom")
    assert (record["kind"], record["key"], record["title"]) == (PRESET, "classroom", "Small classroom market")
    assert "seed" not in record["params"]["run"]
    assert len(origin_record(FILE, "x" * 300, SimulationParams())["title"]) == 100


def test_the_differences_leave_out_the_seed_when_asked():
    a = preset_params("nrmp_like", seed=1)
    b = _changed(a.with_seed(2), market__n_applicants=400, market__n_positions=400)
    rows = param_differences(a, b, seed=False)
    assert [row["path"] for row in rows] == ["market.n_applicants", "market.n_positions"]
    assert (rows[0]["a"], rows[0]["b"], rows[0]["anchor"]) == ("1000", "400", "id_market__n_applicants")
    assert param_differences(a, b)[0]["path"] == "run.seed"


def test_a_built_in_preset_is_recognised_without_a_record():
    assert matching_preset(preset_params("classroom", seed=99)) == "classroom"
    assert matching_preset(_changed(preset_params("classroom"), market__n_applicants=61)) is None
    status = origin_status({}, preset_params("classroom", seed=3))
    assert status is not None
    assert (status.title, status.recorded, status.changes, status.resettable) == (
        "Small classroom market",
        False,
        [],
        False,
    )
    assert origin_status({}, _changed(preset_params("classroom"), market__n_applicants=61)) is None


def test_the_status_lists_the_changes_and_which_are_not_saved():
    base = preset_params("nrmp_like", seed=5)
    record = origin_record(PRESET, "NRMP-like market", base, "nrmp_like")
    saved = _changed(base, market__n_applicants=400)
    edited = _changed(saved, market__n_programs=139)
    status = origin_status(record, saved, edited)
    assert status is not None
    assert [(row["title"], row["unsaved"]) for row in status.changes] == [
        ("Applicants", False),
        ("Programs", True),
    ]
    assert (status.unsaved, status.resettable, status.is_preset) == (1, True, True)
    unchanged = origin_status(record, base.with_seed(8))
    assert unchanged is not None
    assert (unchanged.changes, unchanged.unsaved) == ([], 0)


def test_a_record_whose_parameters_no_longer_load_still_names_its_origin():
    record = {"kind": PRESET, "key": "gone", "title": "Old preset", "params": {"market": {"n_applicants": -5}}}
    status = origin_status(record, SimulationParams())
    assert status is not None
    assert (status.title, status.changes, status.resettable) == ("Old preset", [], False)


# --- Recording the origin --------------------------------------------------------------------------------------------


def test_a_new_simulation_records_its_preset(auth_client):
    auth_client.post(reverse("nrmps:simulation_create"), {"name": "Class", "preset": "classroom"})
    sim = Simulation.objects.get(name="Class")
    origin = (sim.origin["kind"], sim.origin["key"], sim.origin["title"])
    assert origin == (PRESET, "classroom", "Small classroom market")
    page = auth_client.get(_manage(sim)).content.decode()
    assert 'id="params-origin"' in page
    assert "Small classroom market</span>" in page
    assert '<option value="classroom" selected>' in page
    assert "Save these parameters as a preset" in page


def test_applying_a_preset_records_it_and_the_page_keeps_showing_it(auth_client, simulation):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "perfect_information"})
    simulation.refresh_from_db()
    assert simulation.origin["key"] == "perfect_information"
    page = auth_client.get(_manage(simulation)).content.decode()
    assert '<option value="perfect_information" selected>' in page
    assert "Perfect information</span>" in page
    assert "unchanged" in page
    assert "Reset to the preset</button>" not in page


def test_saved_changes_are_listed_and_can_be_reset(auth_client, simulation):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "classroom"})
    simulation.refresh_from_db()
    seed = simulation.get_params().run.seed
    edited = _changed(simulation.get_params(), market__n_applicants=70)
    auth_client.post(_manage(simulation), post_data(edited) | {"form_id": "params"})
    page = auth_client.get(_manage(simulation)).content.decode()
    assert "1 change" in page
    assert 'href="#id_market__n_applicants">Applicants</a>' in page
    assert "60 → 70" in page
    assert "Reset to the preset</button>" in page
    response = auth_client.post(_manage(simulation), {"form_id": "reset_origin"})
    assert response["Location"].endswith("#parameters")
    simulation.refresh_from_db()
    assert simulation.get_params() == preset_params("classroom", seed=seed)


def test_reset_without_an_origin_changes_nothing(auth_client, simulation):
    before = simulation.params
    response = auth_client.post(_manage(simulation), {"form_id": "reset_origin"}, follow=True)
    assert "There is no preset or file to go back to." in response.content.decode()
    simulation.refresh_from_db()
    assert simulation.params == before


def test_a_simulation_with_no_record_is_matched_against_the_presets(auth_client, simulation):
    page = auth_client.get(_manage(simulation)).content.decode()
    assert "Small classroom market</span>" in page  # the fixture's market is the classroom preset's
    simulation.set_params(_changed(simulation.get_params(), market__n_applicants=61))
    simulation.save()
    page = auth_client.get(_manage(simulation)).content.decode()
    assert "No preset recorded" in page


def test_loading_a_file_records_the_file(auth_client, simulation):
    params = preset_params("classroom", seed=4)
    upload = io.BytesIO(json.dumps(params.to_json_data()).encode())
    upload.name = "my-market.json"
    auth_client.post(reverse("nrmps:params_import", kwargs={"pk": simulation.pk}), {"file": upload})
    simulation.refresh_from_db()
    assert (simulation.origin["kind"], simulation.origin["title"]) == (FILE, "my-market.json")
    page = auth_client.get(_manage(simulation)).content.decode()
    assert "my-market.json</span>" in page


def test_saving_a_preset_makes_it_the_origin(auth_client, simulation, user):
    auth_client.post(_manage(simulation), {"form_id": "save_preset", "name": "Mine"})
    saved = SavedPreset.objects.get(owner=user)
    simulation.refresh_from_db()
    assert (simulation.origin["key"], simulation.origin["title"]) == (f"{USER_PREFIX}{saved.pk}", "Mine")
    page = auth_client.get(_manage(simulation)).content.decode()
    assert f'<option value="{USER_PREFIX}{saved.pk}" selected>' in page


def test_a_duplicate_keeps_the_origin(auth_client, simulation):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "classroom"})
    auth_client.post(reverse("nrmps:simulation_duplicate", kwargs={"pk": simulation.pk}))
    copy = Simulation.objects.exclude(pk=simulation.pk).get()
    assert copy.origin["key"] == "classroom"


# --- Live while editing, the list and the runs -----------------------------------------------------------------------


def test_the_preview_sends_the_status_with_the_edits(auth_client, simulation):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "classroom"})
    simulation.refresh_from_db()
    edited = _changed(simulation.get_params(), market__n_programs=9)
    body = auth_client.post(reverse("nrmps:params_preview", kwargs={"pk": simulation.pk}), post_data(edited))
    text = body.content.decode()
    assert 'id="params-origin" class="rounded-box bg-base-200 px-4 py-3 text-sm" hx-swap-oob="true"' in text
    assert "Preset: Small classroom market, 1 change" in text
    assert "1 edit not saved" in text
    assert "not saved</span>" in text
    invalid = post_data(edited) | {"market__n_applicants": "-1"}
    text = auth_client.post(reverse("nrmps:params_preview", kwargs={"pk": simulation.pk}), invalid).content.decode()
    assert 'id="params-origin"' not in text  # the line keeps the last valid state


def test_the_list_names_each_simulation_s_preset(auth_client, simulation):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "classroom"})
    body = auth_client.get(reverse("nrmps:simulation_list")).content.decode()
    assert "Preset: Small classroom market, unchanged" in body


def test_a_run_keeps_its_origin_and_its_page_shows_the_changes(auth_client, simulation, user):
    auth_client.post(_manage(simulation), {"form_id": "preset", "preset": "classroom"})
    simulation.refresh_from_db()
    simulation.set_params(_changed(simulation.get_params(), market__n_applicants=70))
    simulation.save()
    run = run_now(simulation, user)
    assert run.origin["key"] == "classroom"
    page = auth_client.get(reverse("nrmps:run_detail", kwargs={"pk": simulation.pk, "number": run.number}))
    text = page.content.decode()
    assert "Small classroom market</span>, with 1 change:" in text
    assert "60 → 70" in text


def test_an_example_run_names_its_preset(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        page = client.get(reverse("nrmps:example_detail", kwargs={"slug": "nrmp-like-market"}))
    assert page.status_code == 200
    assert "NRMP-like market</span>, unchanged." in page.content.decode()
