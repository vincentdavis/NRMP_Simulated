// Site-wide behaviour: toasts, the confirmation dialog, busy forms (data-busy), HTMX error reporting, sliders, the
// market counts' ratios, the unsaved-changes guard, selects that submit their form, and the display settings (theme
// and chart patterns).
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
      form.requestSubmit();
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
  // follows. Both are kept in localStorage; where storage is unavailable (private mode) they last for the page.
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
    }
  });
})();
