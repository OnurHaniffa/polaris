// POlaris front-end glue. No framework: Bootstrap + HTMX do the work.
// Later stories add grid keyboard navigation (S2-06) and chart helpers (S3-02).
if (window.Chart && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  Chart.defaults.animation = false;
}
(function () {
  "use strict";

  // Theme toggle (light / dark), remembered per browser.
  document.addEventListener("click", function (event) {
    if (!event.target.closest("[data-pl-theme-toggle]")) return;
    var root = document.documentElement;
    var next = root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-bs-theme", next);
    try { localStorage.setItem("pl-theme", next); } catch (e) { /* private mode: ignore */ }
  });

  // Show any toasts the server rendered (Django messages), including ones HTMX swaps in.
  function showToasts(root) {
    root.querySelectorAll(".toast:not(.show)").forEach(function (el) {
      bootstrap.Toast.getOrCreateInstance(el).show();
    });
  }
  document.addEventListener("DOMContentLoaded", function () { showToasts(document); });
  document.body.addEventListener("htmx:afterSwap", function (event) { showToasts(event.target); });
})();

(function weightGrids() {
  "use strict";

  // ---- 1. keyboard movement ----
  function inputAt(table, rowIndex, colIndex) {
    const row = table.tBodies[0] && table.tBodies[0].rows[rowIndex];
    if (!row) return null;
    const cell = row.cells[colIndex];
    return cell ? cell.querySelector("input.pl-cell__input:not([disabled])") : null;
  }

  document.addEventListener("keydown", function (event) {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.classList.contains("pl-cell__input")) return;
    const td = input.closest("td");
    const tr = td.closest("tr");
    const table = tr.closest("table");
    const row = tr.sectionRowIndex;
    const col = td.cellIndex;
    const len = input.value.length;
    let target = null;
    switch (event.key) {
      case "Enter":
        event.preventDefault();                       // never submit the grid by accident
        target = inputAt(table, event.shiftKey ? row - 1 : row + 1, col);
        if (!target) input.blur();                     // last row: still triggers the cell check
        break;
      case "ArrowDown": target = inputAt(table, row + 1, col); break;
      case "ArrowUp": target = inputAt(table, row - 1, col); break;
      case "ArrowLeft": if (input.selectionStart === 0) target = inputAt(table, row, col - 1); break;
      case "ArrowRight": if (input.selectionEnd === len) target = inputAt(table, row, col + 1); break;
      default: return;
    }
    if (target) {
      event.preventDefault();
      target.focus();
      target.select();
    }
  });

  // ---- 2. save buttons ----
  function refreshSaveButtons() {
    document.querySelectorAll("form.pl-grid-form").forEach(function (form) {
      const invalid = form.querySelector(".pl-cell__input.is-invalid") !== null;
      form.querySelectorAll("[data-pl-save]").forEach(function (button) {
        button.disabled = invalid;
        button.title = invalid ? "Fix the cells marked in red first" : "";
      });
    });
  }

  document.addEventListener("input", function (event) {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.classList.contains("pl-cell__input")) return;
    input.classList.remove("is-invalid");
    const form = input.closest("form.pl-grid-form");
    if (form) form.dataset.dirty = "1";
    refreshSaveButtons();
  });

  // ---- 3. tooltips ----
  function initTooltips() {
    if (!window.bootstrap) return;
    document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
      window.bootstrap.Tooltip.getOrCreateInstance(el);
    });
  }

  document.addEventListener("htmx:afterSwap", function () {
    refreshSaveButtons();
    initTooltips();
  });

  // ---- 4. unsaved changes ----
  document.addEventListener("submit", function (event) {
    if (event.target.matches && event.target.matches("form.pl-grid-form")) {
      event.target.dataset.dirty = "";
    }
  });

  window.addEventListener("beforeunload", function (event) {
    if (document.querySelector('form.pl-grid-form[data-dirty="1"]')) {
      event.preventDefault();
      event.returnValue = "";                         // older browsers need this to show the prompt
    }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { refreshSaveButtons(); initTooltips(); });
  } else {
    refreshSaveButtons();
    initTooltips();
  }
})();

(function gradeGrid() {
  "use strict";

  function inputAt(table, rowIndex, colIndex) {
    const row = table.tBodies[0] && table.tBodies[0].rows[rowIndex];
    if (!row) return null;
    const cell = row.cells[colIndex];
    return cell ? cell.querySelector("input.grade-input:not([disabled])") : null;
  }

  function moveTo(input) {
    if (!input) return false;
    input.focus();
    input.select();
    return true;
  }

  document.addEventListener("focusin", function (event) {
    if (event.target.matches && event.target.matches("input.grade-input")) {
      event.target.select();
    }
  });

  document.addEventListener("keydown", function (event) {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.classList.contains("grade-input")) return;

    const td = input.closest("td");
    const tr = td.closest("tr");
    const table = tr.closest("table");
    const row = tr.sectionRowIndex;
    const col = td.cellIndex;
    const len = input.value.length;
    const allSelected = input.selectionStart === 0 && input.selectionEnd === len;

    let target = null;
    switch (event.key) {
      case "Enter":
        target = inputAt(table, event.shiftKey ? row - 1 : row + 1, col);
        event.preventDefault();
        if (!target) input.blur();          // last row: still save the cell
        break;
      case "ArrowDown":
        target = inputAt(table, row + 1, col);
        break;
      case "ArrowUp":
        target = inputAt(table, row - 1, col);
        break;
      case "ArrowLeft":
        if (allSelected || input.selectionStart === 0) target = inputAt(table, row, col - 1);
        break;
      case "ArrowRight":
        if (allSelected || input.selectionEnd === len) target = inputAt(table, row, col + 1);
        break;
      case "Escape":
        input.value = input.defaultValue;   // undo typing in this cell, nothing is sent
        input.select();
        return;
      default:
        return;
    }
    if (moveTo(target)) event.preventDefault();
  });
})();
// ---------- PO bar chart (S3-02) ----------
window.Polaris = window.Polaris || {};

Polaris.cssVar = function (name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
};

Polaris.poBarChart = function (canvasId, dataId) {
  const canvas = document.getElementById(canvasId);
  const source = document.getElementById(dataId);
  if (!canvas || !source || typeof Chart === "undefined") return null;
  const data = JSON.parse(source.textContent);

  const colourFor = {
    attained: Polaris.cssVar("--pl-attained", "#198754"),
    below: Polaris.cssVar("--pl-below", "#dc3545"),
    none: Polaris.cssVar("--pl-none", "#adb5bd"),
  };

  const thresholdLine = {
    id: "thresholdLine",
    afterDatasetsDraw(chart) {
      const x = chart.scales.x.getPixelForValue(data.threshold);
      const { top, bottom } = chart.chartArea;
      const ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = Polaris.cssVar("--pl-accent", "#d97706");
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, bottom);
      ctx.stroke();
      ctx.restore();
    },
  };

  return new Chart(canvas, {
    type: "bar",
    data: {
      labels: data.labels,
      datasets: [{
        label: "Score",
        data: data.values,
        backgroundColor: data.states.map((s) => colourFor[s]),
        borderRadius: 3,
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      scales: { x: { min: 0, max: 100, ticks: { stepSize: 20 } } },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (items) => `${items[0].label} · ${data.names[items[0].dataIndex]}`,
            label: (item) => (item.raw === null ? "No evidence yet" : item.raw.toFixed(1)),
          },
        },
      },
    },
    plugins: [thresholdLine],
  });
};
// Drag-and-drop for file inputs wrapped in <label data-dropzone> (S6-01). The input stays a
// real, focusable file picker; dropping a file just fills it, so the normal form submit uploads it.
(function dropzones() {
  "use strict";

  function initDropzones(root) {
    root.querySelectorAll("[data-dropzone]").forEach(function (zone) {
      var input = zone.querySelector("input[type=file]");
      var nameEl = zone.querySelector("[data-dropzone-name]");
      if (!input) return;
      var showName = function () {
        if (nameEl) nameEl.textContent = input.files.length ? "Selected: " + input.files[0].name : "";
      };
      ["dragenter", "dragover"].forEach(function (ev) {
        zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("is-dragover"); });
      });
      ["dragleave", "drop"].forEach(function (ev) {
        zone.addEventListener(ev, function () { zone.classList.remove("is-dragover"); });
      });
      zone.addEventListener("drop", function (e) {
        e.preventDefault();
        if (e.dataTransfer.files.length) {
          input.files = e.dataTransfer.files;
          showName();
        }
      });
      input.addEventListener("change", showName);
    });
  }
  document.addEventListener("DOMContentLoaded", function () { initDropzones(document); });
})();


/* ---- S7-05 grade cell history ---- */
document.addEventListener("contextmenu", (event) => {
  const cell = event.target.closest("[data-history-url]");
  if (!cell || !window.htmx) return;
  event.preventDefault();
  htmx.ajax("GET", cell.dataset.historyUrl, { target: "#sheet-modal-content", swap: "innerHTML" })
    .then(() => bootstrap.Modal.getOrCreateInstance(document.getElementById("sheet-modal")).show());
});
