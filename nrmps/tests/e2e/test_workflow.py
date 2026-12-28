"""The workflow in a real browser: HTMX runs and uploads, the stepper, dialogs and the Alpine list editors."""

import re
from pathlib import Path

import pytest
from django.conf import settings
from playwright.sync_api import expect

from nrmps.models import PopulationUpload, Simulation
from nrmps.tests.conftest import PASSWORD

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _confirm(page):
    """Accept the site's confirmation dialog."""
    page.get_by_role("dialog").get_by_role("button", name="Continue").click()


def _stage(page, label: str):
    return page.locator("#pipeline li", has_text=label)


def test_a_new_simulation_runs_from_the_page(logged_in_page, live):
    page = logged_in_page
    page.goto(f"{live}/simulations/new/")
    page.fill("#id_name", "Browser run")
    page.get_by_role("button", name="Create", exact=True).click()
    page.wait_for_url(re.compile(r"/simulations/\d+/$"))
    expect(page.locator("#toasts")).to_contain_text("Simulation created")
    expect(_stage(page, "Pre-interview")).to_contain_text("Ready")

    page.locator("#run-panel").get_by_role("button", name="Run", exact=True).click()
    expect(page.locator("#toasts")).to_contain_text("Run 1 finished.")
    expect(_stage(page, "Population")).to_contain_text("Done")
    expect(_stage(page, "Pre-interview")).to_contain_text("Done")
    page.locator("#run-panel").get_by_role("link", name="Results", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("Run 1")
    assert Simulation.objects.get(name="Browser run").runs.get().status == "succeeded"


def test_changing_noise_makes_only_the_pre_interview_stage_stale(logged_in_page, live, simulation, finished_run):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    page.get_by_label("Applicant pre-interview noise").fill("1.1")
    page.locator("#parameters").get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#toasts")).to_contain_text("Parameters saved.")
    expect(_stage(page, "Population")).to_contain_text("Done")
    expect(_stage(page, "Pre-interview")).to_contain_text("Out of date")
    expect(page.locator("#pipeline")).to_contain_text("Changed since run 1: information (noise).")


def test_list_editor_adds_a_row_and_saves_it(logged_in_page, live, simulation):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    editor = page.locator("#list-applicants__attributes")
    expect(editor.locator("tbody tr")).to_have_count(3)
    editor.get_by_role("button", name="Add row").click()
    expect(editor.locator("tbody tr")).to_have_count(4)
    editor.get_by_label("Attribute, new row").fill("step_2")
    expect(editor.get_by_label("Correlation with strength, new row")).to_have_value("0.5")  # schema default
    page.locator("#parameters").get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#toasts")).to_contain_text("Parameters saved.")
    keys = [a.key for a in Simulation.objects.get(pk=simulation.pk).get_params().applicants.attributes]
    assert keys == ["board_scores", "research", "honors", "step_2"]


def test_uploading_the_sample_file(logged_in_page, live, simulation):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    sample = Path(settings.BASE_DIR) / "static" / "samples" / "applicants_sample.csv"
    card = page.locator("#population-applicants")
    card.get_by_label("Applicants CSV file").set_input_files(str(sample))
    card.get_by_role("button", name="Upload CSV").click()
    expect(page.locator("#toasts")).to_contain_text("Loaded 12 applicants from the file.")
    expect(page.locator("#population-applicants")).to_contain_text("applicants_sample.csv")
    assert PopulationUpload.objects.get().rows == 12


def test_cancelling_the_dialog_changes_nothing(logged_in_page, live, simulation):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    page.get_by_role("button", name="Delete simulation").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Delete the simulation “Test simulation”")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    assert Simulation.objects.filter(pk=simulation.pk).exists()


def test_a_server_error_is_reported_instead_of_ignored(logged_in_page, live, simulation):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    page.route("**/runs/", lambda route: route.fulfill(status=500, body="boom"))
    page.locator("#run-panel").get_by_role("button", name="Run", exact=True).click()
    expect(page.locator("#toasts .alert-error")).to_contain_text("error 500")


def test_display_settings_persist(logged_in_page, live):
    """The theme (the system's, light or dark) and patterns in charts are kept across pages (plan step 5.1)."""
    page = logged_in_page
    page.emulate_media(color_scheme="light")
    page.goto(f"{live}/simulations/")
    page.get_by_role("button", name="Display settings").click()
    settings = page.get_by_role("dialog", name="Display settings")
    expect(settings.get_by_role("radio", name="Same as the system")).to_be_checked()
    settings.get_by_role("radio", name="Dark").check()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    settings.get_by_role("checkbox", name="Patterns as well as colours").check()
    expect(page.locator("html")).to_have_attribute("data-chart-patterns", "on")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("html")).to_have_attribute("data-chart-patterns", "on")
    page.get_by_role("button", name="Display settings").click()
    expect(settings.get_by_role("radio", name="Dark")).to_be_checked()
    settings.get_by_role("radio", name="Same as the system").check()
    expect(page.locator("html")).not_to_have_attribute("data-theme", "dark")
    page.keyboard.press("Escape")
    expect(settings).to_be_hidden()
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") is None


def test_the_setup_form_previews_edits_syncs_sliders_and_flags_unsaved_changes(logged_in_page, live, simulation):
    """Plan step 4.2: the preview follows the form, sliders follow their inputs, and unsaved edits are flagged."""
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    indicator = page.locator("[data-dirty-indicator]")
    expect(indicator).to_be_hidden()
    preview = page.locator("#params-preview")
    expect(preview).to_contain_text("Positions per program")

    # The Market section says what its three counts give, as they are typed.
    market = page.locator("[data-market-derived]")
    expect(market).to_contain_text("1.20 applicants per position, 6.3 positions per program")  # 60, 8 and 50
    sizes = page.locator("#market-sizes")
    sizes.scroll_into_view_if_needed()
    expect(sizes.locator("[data-chart] :is(canvas, svg)")).to_have_count(1)
    expect(sizes).to_contain_text("8 programs share 50 positions")
    page.get_by_role("spinbutton", name="Applicants", exact=True).fill("4321")
    expect(preview).to_contain_text("4,321")
    expect(indicator).to_be_visible()
    expect(market).to_contain_text("86.42 applicants per position")
    expect(preview).to_contain_text("so at most 1% of applicants can match")
    page.get_by_role("spinbutton", name="Positions", exact=True).fill("4000")
    expect(market).to_contain_text("1.08 applicants per position, 500.0 positions per program on average, 34,568")
    expect(preview).not_to_contain_text("applicants can match")
    # The chart of program sizes follows, drawn again for the new counts.
    expect(sizes).to_contain_text("8 programs share 4,000 positions")
    sizes.scroll_into_view_if_needed()
    expect(sizes.locator("[data-chart] :is(canvas, svg)")).to_have_count(1)

    number = page.get_by_label("Applicant agreement", exact=True)
    slider = number.locator("xpath=following-sibling::input[@type='range']")
    expect(slider).to_have_attribute("aria-hidden", "true")
    number.fill("0.25")
    expect(slider).to_have_value("0.25")
    slider.evaluate("(range) => { range.value = '0.4'; range.dispatchEvent(new Event('input', {bubbles: true})); }")
    expect(number).to_have_value("0.4")

    page.locator("#parameters").get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#toasts")).to_contain_text("Parameters saved.")
    expect(page.locator("[data-dirty-indicator]")).to_be_hidden()
    params = Simulation.objects.get(pk=simulation.pk).get_params()
    assert (params.market.n_applicants, params.n_positions(), params.prefs.applicant_pref_correlation) == (
        4321,
        4000,
        0.4,
    )


def test_a_preset_can_be_applied_after_confirming(logged_in_page, live, simulation):
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    page.get_by_text("Presets and parameter files").click()
    page.get_by_label("Start again from a preset").select_option("classroom")
    page.get_by_role("button", name="Apply preset", exact=True).click()
    _confirm(page)
    expect(page.locator("#toasts")).to_contain_text("Applied the preset “Small classroom market”")
    assert Simulation.objects.get(pk=simulation.pk).get_params().market.n_applicants == 60


def test_a_group_template_replaces_the_groups_and_the_summary_follows_edits(logged_in_page, live, simulation):
    """The groups' table explains itself, a template fills it after confirming, and the summary follows the table."""
    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    editor = page.locator("#list-applicants__groups")
    editor.scroll_into_view_if_needed()
    expect(editor).to_contain_text("Programs never see a group itself")
    summary = page.locator("#group-summary")
    expect(summary).to_contain_text("What these groups give")
    # Choosing a template is not an edit of the parameters.
    page.get_by_label("Start from a group template").select_option("application_volume")
    expect(page.locator("[data-dirty-indicator]")).to_be_hidden()
    page.get_by_role("button", name="Use template", exact=True).click()
    _confirm(page)
    expect(page.locator("#toasts")).to_contain_text("The applicant groups now come from the template")
    groups = Simulation.objects.get(pk=simulation.pk).get_params().applicants.groups
    assert [(g.name, g.applications_mean) for g in groups] == [("apps_15", 15), ("apps_60", 60)]
    summary = page.locator("#group-summary")
    expect(summary).to_contain_text("apps_15")
    expect(summary).to_contain_text("Applications: 15 on average")
    # The summary follows the table as it is edited, before it is saved.
    page.locator("#list-applicants__groups").get_by_label("Applications (mean), row 1").fill("20")
    expect(page.locator("#group-summary")).to_contain_text("Applications: 20 on average")
    expect(page.locator("[data-dirty-indicator]")).to_be_visible()


def test_the_page_keeps_showing_the_preset_and_what_was_changed(logged_in_page, live, simulation):
    """The line under the Parameters heading names the preset, follows edits live and can reset them."""
    from axe_playwright_python.sync_playwright import Axe

    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/")
    page.get_by_text("Presets and parameter files").click()
    page.get_by_label("Start again from a preset").select_option("perfect_information")
    page.get_by_role("button", name="Apply preset", exact=True).click()
    _confirm(page)
    origin = page.locator("#params-origin")
    expect(origin).to_contain_text("Perfect information")
    expect(origin).to_contain_text("unchanged")
    expect(page.get_by_label("Start again from a preset")).to_have_value("perfect_information")

    page.locator("#id_market__n_applicants").fill("900")
    expect(origin).to_contain_text("1 change")
    expect(origin).to_contain_text("1000 → 900")
    expect(origin).to_contain_text("not saved")
    expect(page.locator("#params-preview")).to_contain_text("Preset: Perfect information, 1 change")
    serious = [v["id"] for v in Axe().run(page).response["violations"] if v["impact"] in {"serious", "critical"}]
    assert serious == []

    origin.get_by_role("button", name="Reset to the preset", exact=True).click()
    _confirm(page)
    expect(page.locator("#toasts")).to_contain_text("Reset the parameters to the preset “Perfect information”")
    expect(page.locator("#params-origin")).to_contain_text("unchanged")
    assert Simulation.objects.get(pk=simulation.pk).get_params().market.n_applicants == 1000


def test_help_popovers_and_the_help_panel_work_by_keyboard(logged_in_page, live, simulation, finished_run):
    """Plan step 4.3: "?" opens its popover (Escape closes it), and Help opens the page's panel."""
    from axe_playwright_python.sync_playwright import Axe

    page = logged_in_page
    page.goto(f"{live}/simulations/{simulation.pk}/runs/1/applicants/")
    button = page.get_by_role("button", name="Help: Strength")
    popover = page.locator("#help-column-applicants-strength")
    expect(popover).to_be_hidden()
    button.focus()
    page.keyboard.press("Enter")
    expect(popover).to_be_visible()
    expect(popover).to_contain_text("Latent strength on the z-scale")
    serious = [v["id"] for v in Axe().run(page).response["violations"] if v["impact"] in {"serious", "critical"}]
    assert serious == []
    page.keyboard.press("Escape")
    expect(popover).to_be_hidden()

    page.get_by_role("button", name="Help", exact=True).click()
    panel = page.get_by_role("dialog", name="The applicants of a run")
    expect(panel).to_be_visible()
    expect(panel).to_contain_text("Ranked first by")
    panel.get_by_role("button", name="Close").click()
    expect(panel).to_be_hidden()


def test_the_demo_runs_and_opens_its_results(logged_in_page, live):
    """Plan step 4.5: Try a demo creates a simulation, runs it and shows the results."""
    page = logged_in_page
    page.goto(f"{live}/")
    page.get_by_role("link", name="Try a demo").click()
    page.get_by_label("Small classroom market").check()
    page.get_by_role("button", name="Run the demo").click()
    page.wait_for_url(re.compile(r"/simulations/\d+/runs/1/$"))
    expect(page.get_by_role("heading", level=1)).to_contain_text("Run 1")
    expect(page.locator("main")).to_contain_text("Checks passed")
    assert Simulation.objects.get(name="Demo: Small classroom market").runs.get().status == "succeeded"


def test_a_visitor_picks_a_demo_logs_in_and_runs_it(page, live, user):
    """Visitors see the demo markets; "Log in to run the demo" keeps the market they picked through logging in."""
    page.goto(f"{live}/")
    page.get_by_role("link", name="Try a demo").click()
    page.get_by_label("Small classroom market").check()
    expect(page.get_by_role("button", name="Run the demo", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Log in to run the demo").click()
    page.fill("#id_username", user.username)
    page.fill("#id_password", PASSWORD)
    page.get_by_role("button", name="Log in", exact=True).click()
    page.wait_for_url(f"{live}/demo/?preset=classroom")
    expect(page.get_by_label("Small classroom market")).to_be_checked()
    page.get_by_role("button", name="Run the demo", exact=True).click()
    page.wait_for_url(re.compile(r"/simulations/\d+/runs/1/$"))
    assert Simulation.objects.get(name="Demo: Small classroom market").runs.get().status == "succeeded"


def test_the_demo_button_shows_its_spinner_only_while_the_demo_runs(logged_in_page, live):
    """The spinner in "Run the demo" takes no room until the form is submitted (it left a gap before the label), then
    shows while the demo runs; the form is marked busy so a second click does not start another demo."""
    page = logged_in_page
    page.goto(f"{live}/demo/")
    button = page.get_by_role("button", name="Run the demo")
    spinner = button.locator(".htmx-indicator")
    expect(spinner).to_be_hidden()
    page.evaluate("window.addEventListener('submit', (event) => event.preventDefault())")  # stay on the page
    button.click()
    expect(spinner).to_be_visible()
    expect(page.locator("form[data-busy]")).to_have_attribute("aria-busy", "true")


def _stay_on_the_page(page, live, simulation):
    """Answer the page's form submissions with nothing (204), so the browser stays, as after its back button."""
    address = f"{live}/simulations/{simulation.pk}/"
    page.goto(address)
    page.route(address, lambda route: route.fulfill(status=204))


def _come_back(page):
    """Restore the page as the back button does from the browser's cache (Playwright's Chromium has it turned off)."""
    page.evaluate('window.dispatchEvent(new PageTransitionEvent("pageshow", {persisted: true}))')


def test_a_confirmed_form_asks_again_after_the_back_button(logged_in_page, live, simulation):
    page = logged_in_page
    _stay_on_the_page(page, live, simulation)
    page.get_by_text("Presets and parameter files").click()
    apply = page.get_by_role("button", name="Apply preset", exact=True)
    for preset in ("classroom", "noisy"):
        page.get_by_label("Start again from a preset").select_option(preset)
        apply.click()
        expect(page.get_by_role("dialog")).to_be_visible()
        with page.expect_request(lambda request: request.method == "POST"):
            _confirm(page)
        _come_back(page)


def test_unsaved_changes_are_guarded_again_after_the_back_button(logged_in_page, live, simulation):
    page = logged_in_page
    _stay_on_the_page(page, live, simulation)
    page.locator("#id_market__n_applicants").fill("70")
    leaves = """() => {
      const event = new Event("beforeunload", {cancelable: true});
      window.dispatchEvent(event);
      return !event.defaultPrevented;
    }"""
    assert not page.evaluate(leaves)
    with page.expect_request(lambda request: request.method == "POST"):
        page.locator("#parameters").get_by_role("button", name="Save", exact=True).click()
    assert page.evaluate(leaves)  # a submitted form may leave
    _come_back(page)
    assert not page.evaluate(leaves)


def test_running_after_the_session_ended_goes_to_the_login_page_and_back(logged_in_page, live, simulation):
    """The login page opens as a page, not inside the Runs panel, and logging in returns to the simulation."""
    page = logged_in_page
    address = f"{live}/simulations/{simulation.pk}/"
    page.goto(address)
    page.context.clear_cookies(name="sessionid")
    page.locator("#run").get_by_role("button", name="Run", exact=False).first.click()
    page.wait_for_url(re.compile(r"/login/\?next="))
    expect(page.locator("#toasts")).to_contain_text("You are not logged in, so that was not done.")
    page.fill("#id_username", "alice")
    page.fill("#id_password", PASSWORD)
    page.get_by_role("button", name="Log in", exact=True).click()
    page.wait_for_url(address)
    assert not simulation.runs.exists()
