// Site-wide behaviour: toasts, the confirmation dialog, busy forms (data-busy), HTMX error reporting, sliders, the
// market counts' ratios, the unsaved-changes guard, selects that submit their form, the live filters of the result
// lists, and the display settings (theme, chart patterns and table shading).
// Loaded on every page after htmx. Text is always inserted with textContent, never as HTML. There are no inline
// event handlers (onchange="..."): the Content Security Policy would block them, so behaviour lives here.
(function () {
  "use strict";

  const ALERT_CLASSES = { success: "alert-success", info: "alert-info", warning: "alert-warning", error: "alert-error" };

  // --- Toasts -------------------------------------------------------------------------------------------------
  function dismissLater(alert, level) {
    window.setTimeout(() => alert.remove(), level === "error" ? 10000 : 5000);
  }

  function showToast(level, text) {
    const region = document.getElementById("toasts");
    if (!region || !text) return;
    const alert = document.createElement("div");
    alert.className = `alert ${ALERT_CLASSES[level] || "alert-info"} shadow`;
    alert.setAttribute("role", level === "error" ? "alert" : "status");
    const span = document.createElement("span");
    span.textContent = text;
    alert.appendChild(span);
    region.appendChild(alert);
    dismissLater(alert, level);
  }
  window.showToast = showToast;

  // --- Confirmation dialog --------------------------------------------------------------------------------------
  function confirmAction(message, onConfirm) {
    const dialog = document.getElementById("confirm-dialog");
    if (!dialog || typeof dialog.showModal !== "function") {
      if (window.confirm(message)) onConfirm();
      return;
    }
    dialog.querySelector("[data-confirm-message]").textContent = message;
    const ok = dialog.querySelector("[data-confirm-ok]");
    const cancel = dialog.querySelector("[data-confirm-cancel]");
    const finish = (confirmed) => {
      ok.onclick = null;
      cancel.onclick = null;
      dialog.close();
      if (confirmed) onConfirm();
    };
    ok.onclick = () => finish(true);
    cancel.onclick = () => finish(false);
    dialog.showModal();
    cancel.focus(); // the safe choice has the focus
  }

  // Ordinary forms opt in with data-confirm="question".
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.dataset.confirm || form.dataset.confirmed) return;
    event.preventDefault();
    confirmAction(form.dataset.confirm, () => {
      form.dataset.confirmed = "1";
      form.requestSubmit(); // runs the submit handlers before it returns
      delete form.dataset.confirmed; // the next submission asks again, also on a page the back button restores
    });
  });

  // Ordinary forms with data-busy show their loading indicator while they submit, as HTMX does for its requests, and
  // ignore a second submission, so a double click cannot start two runs. Coming back to the page (the back button
  // restores it from the cache) makes the form usable again.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-busy") || event.defaultPrevented) return;
    if (form.classList.contains("htmx-request")) {
      event.preventDefault();
      return;
    }
    form.classList.add("htmx-request");
    form.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", () => {
    document.querySelectorAll("form[data-busy].htmx-request").forEach((form) => {
      form.classList.remove("htmx-request");
      form.removeAttribute("aria-busy");
    });
  });

  document.addEventListener("DOMContentLoaded", () => {
    // Messages rendered by the server (after a redirect) disappear on their own too.
    document.querySelectorAll("#toasts .alert").forEach((alert) => {
      dismissLater(alert, alert.classList.contains("alert-error") ? "error" : "info");
    });

    const body = document.body;
    // HTMX actions with hx-confirm use the same dialog.
    body.addEventListener("htmx:confirm", (event) => {
      if (!event.detail.question) return;
      event.preventDefault();
      confirmAction(event.detail.question, () => event.detail.issueRequest(true));
    });
    // The server sends {"toast": {"level": ..., "text": ...}} in the HX-Trigger header.
    body.addEventListener("toast", (event) => showToast(event.detail.level, event.detail.text));
    // HTMX does not swap error responses; say something instead of failing silently.
    body.addEventListener("htmx:responseError", (event) => {
      const status = event.detail.xhr ? event.detail.xhr.status : "";
      if (status === 429) {
        showToast("error", "Too many requests. Please wait a little and try again.");
        return;
      }
      showToast("error", `The server could not complete that action (error ${status}). It has been logged; please try again.`);
    });
    body.addEventListener("htmx:sendError", () => {
      showToast("error", "Could not reach the server. Check your connection and try again.");
    });
  });

  // --- Sliders ------------------------------------------------------------------------------------------------------
  // Number inputs with data-slider="step" (bounded parameters, nrmps.params_forms.slider_step) get a range slider
  // below them. The number input stays the labelled, keyboard-accessible control; the slider is a pointer
  // convenience, hidden from assistive technology.
  function addSliders(root) {
    root.querySelectorAll("fieldset.fieldset input[type=number][data-slider]:not([data-slider-ready])").forEach((input) => {
      input.dataset.sliderReady = "1";
      const range = document.createElement("input");
      range.type = "range";
      range.className = "range range-xs range-primary w-full mt-2";
      range.min = input.min;
      range.max = input.max;
      range.step = input.dataset.slider;
      range.value = input.value === "" ? input.min : input.value;
      range.tabIndex = -1;
      range.setAttribute("aria-hidden", "true");
      range.addEventListener("input", () => {
        input.value = range.value;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });
      input.addEventListener("input", () => {
        if (input.value !== "") range.value = input.value;
      });
      input.insertAdjacentElement("afterend", range);
    });
  }
  document.addEventListener("DOMContentLoaded", () => addSliders(document));
  document.addEventListener("htmx:afterSettle", (event) => addSliders(event.target));

  // --- Market counts --------------------------------------------------------------------------------------------
  // The Market section of the parameter form shows what its three counts give (applicants per position, positions
  // per program, pairs) and updates it as they are typed. Not with an uploaded side ([data-static]): the file sets
  // that side's numbers.
  function countOf(form, name) {
    const input = form.elements.namedItem(`market__${name}`);
    const value = input && "value" in input && input.value !== "" ? Number(input.value) : NaN;
    return Number.isFinite(value) && value > 0 ? value : NaN;
  }
  function showDerived(note) {
    const form = note.closest("form");
    if (!form) return;
    const n = countOf(form, "n_applicants");
    const m = countOf(form, "n_programs");
    const p = countOf(form, "n_positions");
    const values = { tightness: [n / p, 2], size: [p / m, 1], pairs: [n * m, 0] };
    note.querySelectorAll("[data-derived]").forEach((element) => {
      const [value, digits] = values[element.dataset.derived] || [NaN, 0];
      element.textContent = Number.isFinite(value)
        ? value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })
        : "–";
    });
  }
  function watchMarket(root) {
    root.querySelectorAll("[data-market-derived]:not([data-static]):not([data-market-ready])").forEach((note) => {
      note.dataset.marketReady = "1";
      const form = note.closest("form");
      if (!form) return;
      form.addEventListener("input", (event) => {
        const name = event.target instanceof HTMLInputElement ? event.target.name : "";
        if (name.startsWith("market__")) showDerived(note);
      });
      showDerived(note);
    });
  }
  document.addEventListener("DOMContentLoaded", () => watchMarket(document));
  document.addEventListener("htmx:afterSettle", (event) => watchMarket(event.target));

  // --- Unsaved changes ------------------------------------------------------------------------------------------
  // A form with data-dirty-guard shows its [data-dirty-indicator] once edited, and the browser asks before the page
  // is left with the changes unsaved. A form submission that leaves the page ends the guard.
  let leaving = false;
  function markDirty(event) {
    const form = event.target instanceof Element ? event.target.closest("form[data-dirty-guard]") : null;
    if (!form || form.dataset.dirty) return;
    // A control placed in the form that belongs to another one (form="...", the group templates) changes nothing here.
    if (event.target.form && event.target.form !== form) return;
    form.dataset.dirty = "1";
    form.querySelectorAll("[data-dirty-indicator]").forEach((element) => {
      element.hidden = false;
    });
  }
  document.addEventListener("input", markDirty);
  document.addEventListener("change", markDirty);
  // Registered after the confirmation handler: a submission it holds back, or one HTMX sends, does not leave.
  document.addEventListener("submit", (event) => {
    if (!event.defaultPrevented) leaving = true;
  });
  window.addEventListener("pageshow", () => {
    leaving = false; // the back button restored the page: it is not being left any more
  });
  window.addEventListener("beforeunload", (event) => {
    if (leaving || !document.querySelector("form[data-dirty-guard][data-dirty]")) return;
    event.preventDefault();
    event.returnValue = "";
  });

  // --- Selects that submit their form (rows per page) -------------------------------------------------------------
  document.addEventListener("change", (event) => {
    const select = event.target instanceof Element ? event.target.closest("select[data-autosubmit]") : null;
    if (select && select.form) select.form.submit();
  });

  // --- Live filters (a run's applicants and programs lists) ------------------------------------------------------
  // A form with data-live-filters (templates/nrmps/runs/_table_tools.html) is an HTMX GET form: its rows update on
  // "change" (boxes, the rows per page, a field left or Entered) and, while typing, on "filters-typed", sent here a
  // moment after the last key. Without JavaScript it is a plain GET form.
  const TYPING_DELAY = 350;
  let typingTimer = null;
  document.addEventListener("input", (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !["search", "text", "number"].includes(input.type)) return;
    const form = input.form;
    if (!form || !form.hasAttribute("data-live-filters") || !window.htmx) return;
    window.clearTimeout(typingTimer);
    typingTimer = window.setTimeout(() => window.htmx.trigger(form, "filters-typed"), TYPING_DELAY);
  });

  // The address shows only what is set: empty fields and defaults (data-default) stay out of it.
  document.addEventListener("htmx:configRequest", (event) => {
    const form = event.detail.elt;
    const data = event.detail.formData;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-live-filters") || !data) return;
    const defaults = {};
    Array.from(form.elements).forEach((field) => {
      if (field.name && field.dataset.default !== undefined) defaults[field.name] = field.dataset.default;
    });
    new Set(Array.from(data.keys())).forEach((name) => {
      if (data.getAll(name).every((value) => value === "" || value === defaults[name])) data.delete(name);
    });
  });

  // History: a change of the filters is a new entry, so Back returns to the previous filters; typing changes the
  // entry it started (one entry per search, not one per key), and a request that leaves the address as it is (a
  // field left after typing) adds none.
  let typedEntry = null; // the address of the entry the current search was typed into
  document.addEventListener("htmx:beforeHistoryUpdate", (event) => {
    const update = event.detail.history;
    if (!update || !document.getElementById("table-filters")) return;
    const config = event.detail.requestConfig;
    const typed = Boolean(config && config.triggeringEvent && config.triggeringEvent.type === "filters-typed");
    const current = window.location.pathname + window.location.search;
    if (update.path === current || (typed && typedEntry === current)) update.type = "replace";
    if (update.path !== current) typedEntry = typed ? update.path : null;
  });
  window.addEventListener("popstate", () => {
    typedEntry = null;
  });

  // A filter in force (a link that removes it) and "Clear all filters" empty their fields and update the rows; the
  // links still work without JavaScript.
  document.addEventListener("click", (event) => {
    const link = event.target instanceof Element ? event.target.closest("a[data-clear-filter], a[data-clear-filters]") : null;
    const form = document.getElementById("table-filters");
    if (!link || !form || !window.htmx || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    const names = link.hasAttribute("data-clear-filters") ? null : link.dataset.clearFilter.split(" ");
    Array.from(form.elements).forEach((field) => {
      if (!(field instanceof HTMLInputElement) || field.form !== form || field.type === "hidden") return;
      if (names && !names.includes(field.name)) return;
      if (field.type === "checkbox") field.checked = false;
      else field.value = "";
    });
    window.clearTimeout(typingTimer);
    window.htmx.trigger(form, "change");
    const search = document.getElementById("filter-q");
    if (search) search.focus();
  });

  // After a page link, the reader continues in the table: its scrolling region takes the focus.
  document.addEventListener("htmx:afterSwap", (event) => {
    const config = event.detail.requestConfig;
    const element = config ? config.elt : null;
    if (!(element instanceof Element) || !element.closest("nav")) return;
    const region = document.querySelector("#table-results .table-scroll");
    if (region) region.focus({ preventScroll: true });
  });

  // --- List editors (formsets) ---------------------------------------------------------------------------------
  // Alpine component for the parameter tables: "Add row" copies the formset's empty form, numbered with the next
  // index, and raises TOTAL_FORMS; the server validates everything, so this is only a convenience.
  window.formsetRows = function (prefix) {
    return {
      get total() {
        return document.getElementById(`id_${prefix}-TOTAL_FORMS`);
      },
      get full() {
        const max = document.getElementById(`id_${prefix}-MAX_NUM_FORMS`);
        return Boolean(this.total && max && Number(this.total.value) >= Number(max.value));
      },
      add() {
        if (!this.total || this.full) return;
        const index = Number(this.total.value);
        const html = this.$refs.empty.innerHTML.replaceAll("__prefix__", String(index));
        this.$refs.rows.insertAdjacentHTML("beforeend", html);
        this.total.value = String(index + 1);
        const added = this.$refs.rows.lastElementChild;
        const first = added && added.querySelector("input, select");
        if (first) first.focus();
      },
    };
  };

  // --- Display settings -----------------------------------------------------------------------------------------
  // The theme: "system" (no data-theme; daisyUI follows the system), "light" or "dark". A saved theme is applied
  // before first paint by a small script in <head>. "Patterns as well as colours" sets data-chart-patterns ("on" or
  // "off"; without a choice, the system's "more contrast" preference decides), which static/js/nrmp-charts.js
  // follows. "Shade values" (beside a result list, and in this menu) sets data-table-shading ("on" or "off"; off
  // without a choice), which styles.css follows; the script in <head> applies it before first paint too. All three
  // are kept in localStorage; where storage is unavailable (private mode) they last for the page.
  const root = document.documentElement;

  function remember(key, value) {
    try {
      if (value === null) window.localStorage.removeItem(key);
      else window.localStorage.setItem(key, value);
    } catch (error) {
      // Storage unavailable: the setting still applies to this page.
    }
  }

  function recalled(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  const savedPatterns = recalled("chart-patterns");
  if (savedPatterns === "on" || savedPatterns === "off") root.dataset.chartPatterns = savedPatterns;
  const savedShading = recalled("table-shading");
  if (savedShading === "on" || savedShading === "off") root.dataset.tableShading = savedShading;

  function showDisplaySettings() {
    const theme = root.dataset.theme || "system";
    document.querySelectorAll("input[data-display-theme]").forEach((input) => {
      input.checked = input.value === theme;
    });
    const choice = root.dataset.chartPatterns;
    const patterns = choice === "on" || (choice !== "off" && window.matchMedia("(prefers-contrast: more)").matches);
    document.querySelectorAll("input[data-display-patterns]").forEach((input) => {
      input.checked = patterns;
    });
    const shading = root.dataset.tableShading === "on";
    document.querySelectorAll("input[data-display-shading]").forEach((input) => {
      input.checked = shading;
    });
  }
  showDisplaySettings();

  document.addEventListener("change", (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement)) return;
    if (input.matches("[data-display-theme]")) {
      if (input.value === "system") delete root.dataset.theme;
      else root.dataset.theme = input.value;
      remember("theme", input.value === "system" ? null : input.value);
    } else if (input.matches("[data-display-patterns]")) {
      root.dataset.chartPatterns = input.checked ? "on" : "off";
      remember("chart-patterns", root.dataset.chartPatterns);
    } else if (input.matches("[data-display-shading]")) {
      root.dataset.tableShading = input.checked ? "on" : "off";
      remember("table-shading", root.dataset.tableShading);
      showDisplaySettings(); // the switch beside the list and the one in the menu agree
    }
  });
  // Swapped-in content (a list's rows, a restored list) shows the settings too.
  document.addEventListener("htmx:afterSettle", showDisplaySettings);
})();
