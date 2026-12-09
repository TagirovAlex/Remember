/* Remember - app shell behaviour: mobile navigation, theme switching,
   reminder schedule groups and report period controls. */

(function () {
  "use strict";

  var THEME_ALIASES = { light: "ops", dark: "signal" };
  var THEME_NAMES = {
    ops: "Ops-журнал · светлая",
    paper: "Тихая бумага · светлая",
    signal: "Приборная панель · тёмная",
  };

  function canonicalTheme(theme) {
    return THEME_ALIASES[theme] || theme || "ops";
  }

  function themeMode(theme) {
    return canonicalTheme(theme) === "signal" ? "dark" : "light";
  }

  function applyTheme(theme) {
    var next = canonicalTheme(theme);
    document.documentElement.dataset.theme = next;

    document.querySelectorAll("[data-theme-option]").forEach(function (button) {
      var active = button.dataset.themeOption === next;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });

    document.querySelectorAll("[data-theme-mode]").forEach(function (button) {
      var active = button.dataset.themeMode === themeMode(next);
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });

    document.querySelectorAll("[data-theme-select]").forEach(function (select) {
      select.value = next;
    });

    document.querySelectorAll("[data-theme-current]").forEach(function (node) {
      node.textContent = THEME_NAMES[next] || next;
    });
  }

  async function saveTheme(theme) {
    var next = canonicalTheme(theme);
    var previous = canonicalTheme(document.documentElement.dataset.theme);
    var body = new FormData();
    body.append("theme", next);
    try {
      var response = await fetch("/theme", {
        method: "POST",
        body: body,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        applyTheme(previous);
        return false;
      }
      applyTheme(next);
      return true;
    } catch (error) {
      applyTheme(previous);
      return false;
    }
  }

  function initThemePickers() {
    document.querySelectorAll("[data-theme-select]").forEach(function (select) {
      select.addEventListener("change", function () {
        saveTheme(select.value);
      });
    });

    document.querySelectorAll("[data-theme-option]").forEach(function (button) {
      button.addEventListener("click", function () {
        saveTheme(button.dataset.themeOption);
      });
    });

    document.querySelectorAll("[data-theme-mode]").forEach(function (button) {
      button.addEventListener("click", function () {
        var current = canonicalTheme(document.documentElement.dataset.theme);
        if (button.dataset.themeMode === "dark") {
          saveTheme("signal");
        } else {
          saveTheme(current === "signal" ? "ops" : current);
        }
      });
    });
  }

  function initThemeMenu() {
    var menu = document.querySelector("[data-theme-menu]");
    if (!menu) return;
    var trigger = menu.querySelector("[data-theme-menu-trigger]");
    var list = menu.querySelector("[data-theme-menu-list]");
    if (!trigger || !list) return;

    function setOpen(open) {
      list.hidden = !open;
      trigger.setAttribute("aria-expanded", open ? "true" : "false");
    }

    trigger.addEventListener("click", function (event) {
      event.stopPropagation();
      setOpen(list.hidden);
    });

    document.addEventListener("click", function (event) {
      if (!menu.contains(event.target)) setOpen(false);
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setOpen(false);
    });

    list.querySelectorAll("[data-theme-option]").forEach(function (option) {
      option.addEventListener("click", function () {
        setOpen(false);
      });
    });
  }

  function initNavigation() {
    var toggles = Array.prototype.slice.call(
      document.querySelectorAll("[data-nav-toggle]")
    );
    var sidebar = document.querySelector("[data-sidebar]");
    var scrim = document.querySelector("[data-nav-close]");
    if (!toggles.length || !sidebar) return;

    function setOpen(open) {
      document.body.classList.toggle("nav-open", open);
      sidebar.classList.toggle("is-open", open);
      toggles.forEach(function (toggle) {
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      });
    }

    toggles.forEach(function (toggle) {
      toggle.addEventListener("click", function () {
        setOpen(!document.body.classList.contains("nav-open"));
      });
    });

    if (scrim) {
      scrim.addEventListener("click", function () {
        setOpen(false);
      });
    }

    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        if (window.matchMedia("(max-width: 900px)").matches) setOpen(false);
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setOpen(false);
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth > 900) setOpen(false);
    });
  }

  function initConfirmations() {
    var dialog = document.querySelector("[data-confirm-dialog]");
    if (!dialog) return;

    var title = dialog.querySelector("[data-confirm-title]");
    var message = dialog.querySelector("[data-confirm-message]");
    var accept = dialog.querySelector("[data-confirm-accept]");
    var cancel = dialog.querySelector("[data-confirm-cancel]");
    var pending = null;

    function close() {
      pending = null;
      if (typeof dialog.close === "function") dialog.close();
    }

    function submitPending() {
      var next = pending;
      close();
      if (!next) return;
      next.form.dataset.confirmed = "1";
      if (typeof next.form.requestSubmit === "function") {
        next.form.requestSubmit(next.trigger || undefined);
      } else {
        next.form.submit();
      }
    }

    function show(form, trigger, source) {
      if (dialog.open) return;
      pending = { form: form, trigger: trigger };
      title.textContent = source.dataset.confirmTitle || "Подтвердить действие";
      message.textContent = source.dataset.confirm || "Вы уверены?";
      accept.textContent = source.dataset.confirmOk || "Удалить";

      if (typeof dialog.showModal === "function") {
        dialog.showModal();
        cancel.focus();
      } else if (window.confirm(title.textContent + "\n\n" + message.textContent)) {
        submitPending();
      } else {
        pending = null;
      }
    }

    cancel.addEventListener("click", close);
    accept.addEventListener("click", submitPending);
    dialog.addEventListener("cancel", function (event) {
      event.preventDefault();
      close();
    });
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) close();
    });

    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (form.dataset.confirmed === "1") {
          delete form.dataset.confirmed;
          return;
        }
        event.preventDefault();
        show(form, null, form);
      });
    });

    document.querySelectorAll("button[data-confirm], input[type='submit'][data-confirm]").forEach(function (button) {
      button.addEventListener("click", function (event) {
        if (!button.form) return;
        event.preventDefault();
        show(button.form, button, button);
      });
    });
  }

  function initClickableRows() {
    document.querySelectorAll("tr[data-href]").forEach(function (row) {
      row.addEventListener("click", function (event) {
        if (event.defaultPrevented || event.button !== 0) return;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (event.target.closest("a, button, input, select, textarea, label, form")) return;

        var selection = window.getSelection && window.getSelection();
        if (selection && selection.type === "Range") return;

        window.location.href = row.dataset.href;
      });
    });
  }

  function initReminderSchedule() {
    var form = document.querySelector("[data-recurrence-form]");
    if (!form) return;
    var select = form.querySelector("[data-recurrence-select]");
    if (!select) return;

    function sync() {
      var recurrence = select.value;
      form.querySelectorAll("[data-recurrence-group]").forEach(function (group) {
        var groups = (group.dataset.recurrenceGroup || "").split(/\s+/);
        var visible =
          groups.indexOf(recurrence) !== -1 ||
          (groups.indexOf("series") !== -1 && recurrence !== "once");
        group.hidden = !visible;
      });
    }

    select.addEventListener("change", sync);
    sync();
  }

  function setReportMode(mode) {
    var form = document.getElementById("report-form");
    if (!form) return;

    var custom = mode === "custom_period";
    var action = document.getElementById("action-field");
    if (action) action.value = custom ? "custom_period" : "current_month";

    form.querySelectorAll("[data-report-mode]").forEach(function (button) {
      var active = button.dataset.reportMode === (custom ? "custom_period" : "current_month");
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });

    form.querySelectorAll("[data-report-period]").forEach(function (panel) {
      var active = panel.dataset.reportPeriod === (custom ? "custom_period" : "current_month");
      panel.hidden = !active;
      panel.querySelectorAll("input").forEach(function (input) {
        input.disabled = !active;
      });
    });
  }

  /* Kept as globals so the page can mark the two controls in its markup. */
  window.showCurrent = function () {
    setReportMode("current_month");
  };

  window.showCustom = function () {
    setReportMode("custom_period");
  };

  function initReports() {
    var form = document.getElementById("report-form");
    if (!form) return;

    form.querySelectorAll("[data-report-action]").forEach(function (button) {
      button.addEventListener("click", function () {
        if (button.dataset.reportAction === "showCustom") {
          window.showCustom();
        } else {
          window.showCurrent();
        }
      });
    });

    setReportMode(form.dataset.mode || "current_month");
  }

  document.addEventListener("DOMContentLoaded", function () {
    initNavigation();
    initThemePickers();
    initThemeMenu();
    initConfirmations();
    initClickableRows();
    initReminderSchedule();
    initReports();
  });
})();
