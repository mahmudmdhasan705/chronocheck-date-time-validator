/* Date-Time Validator - front-end script.
 * Sends the text to the Flask backend, which runs the compiled
 * Flex/Bison/C parser, and shows the structured answer.
 * All text from the server is inserted with textContent (never innerHTML). */

(function () {
  "use strict";

  var ENDPOINTS = { date: "/api/validate-date", time: "/api/validate-time" };
  var LABELS = { date: "date", time: "time" };
  var requestCounter = { date: 0, time: 0 };

  /* ---------- tiny DOM helper ---------- */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }

  function fact(label, value, options) {
    options = options || {};
    var box = el("div", "fact" + (options.wide ? " is-wide" : ""));
    box.appendChild(el("dt", "", label));
    var dd = el("dd");
    var main = el("span", options.mono ? "mono" : "", value);
    dd.appendChild(main);
    if (options.sub) { dd.appendChild(el("span", "sub", options.sub)); }
    box.appendChild(dd);
    return box;
  }

  /* ---------- result rendering ---------- */
  function buildProblems(errors) {
    var list = el("ul", "problems");
    errors.forEach(function (error) {
      var item = el("li", "problem");
      item.appendChild(el("p", "problem-title", error.title));
      item.appendChild(el("p", "problem-text", error.message));
      var meta = [];
      if (error.position) { meta.push("Position " + error.position + " of your input"); }
      if (error.parser_message) { meta.push("Parser message: " + error.parser_message); }
      if (meta.length) { item.appendChild(el("p", "problem-meta", meta.join(" \u00b7 "))); }
      list.appendChild(item);
    });
    return list;
  }

  function buildFacts(data) {
    var facts = el("dl", "facts");
    var d = data.details || {};
    var isDate = data.kind === "date";

    facts.appendChild(fact("Validation Status", data.status));
    facts.appendChild(fact(isDate ? "Entered Date" : "Entered Time", data.entered, { mono: true }));

    if (isDate && data.valid) {
      facts.appendChild(fact("Leap Year", d.leap_year ? "YES" : "NO",
        { sub: d.year + " is " + d.leap_reason }));
      facts.appendChild(fact("Month Name", d.month_name));
      facts.appendChild(fact("Days in the Month", String(d.days_in_month)));
      facts.appendChild(fact("Day of the Week", d.day_of_week));
      facts.appendChild(fact("Day of the Year", String(d.day_of_year)));
      facts.appendChild(fact("Total Days in the Year", String(d.days_in_year)));
    }

    if (!isDate) {
      var format = "Could not be detected";
      if (d.format === "12-hour") { format = "12-hour (with AM/PM)"; }
      if (d.format === "24-hour") { format = "24-hour"; }
      facts.appendChild(fact("Detected Time Format", format));
      if (data.valid) {
        facts.appendChild(fact(d.equivalent_format + " Equivalent", d.equivalent, { mono: true }));
      }
    }
    return facts;
  }

  var STAGE_NAMES = [
    ["lexical", "Lexical analysis (Flex)"],
    ["syntax", "Syntax analysis (Bison)"],
    ["semantic", "Semantic analysis (C)"]
  ];
  var STAGE_TEXT = { passed: "Passed", failed: "Failed", skipped: "Not reached", checked: "Checked" };

  function buildAnalysis(data) {
    var details = el("details", "analysis");
    details.appendChild(el("summary", "", "Show compiler analysis"));
    var body = el("div", "analysis-body");

    body.appendChild(el("h4", "", "Stages"));
    var stages = el("ol", "stages");
    STAGE_NAMES.forEach(function (pair) {
      var state = data.stages[pair[0]];
      var item = el("li", "stage " + state);
      item.appendChild(el("strong", "", pair[1]));
      item.appendChild(el("span", "state", STAGE_TEXT[state] || state));
      stages.appendChild(item);
    });
    body.appendChild(stages);

    body.appendChild(el("h4", "", "Input sent to the parser"));
    body.appendChild(el("p", "parser-input", data.parser_input +
      "  (the keyword " + (data.kind === "date" ? "DATE" : "TIME") + " is added automatically)"));

    if (data.tokens.length) {
      body.appendChild(el("h4", "", "Tokens produced by Flex"));
      var wrap = el("div", "table-wrap");
      var table = el("table", "tokens");
      var head = el("tr");
      ["Token", "Text", "Position"].forEach(function (name) { head.appendChild(el("th", "", name)); });
      var thead = el("thead"); thead.appendChild(head); table.appendChild(thead);
      var tbody = el("tbody");
      data.tokens.forEach(function (token) {
        var row = el("tr");
        row.appendChild(el("td", "mono", token.name));
        row.appendChild(el("td", "mono", token.lexeme));
        if (token.added_by_backend) {
          row.appendChild(el("td", "note", "added by app"));
        } else {
          row.appendChild(el("td", "", token.position === null ? "-" : String(token.position)));
        }
        tbody.appendChild(row);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      body.appendChild(wrap);
    }

    details.appendChild(body);
    return details;
  }

  function renderResult(container, data) {
    container.textContent = "";
    var card = el("div", "result-card " + (data.valid ? "is-valid" : "is-invalid"));

    var head = el("div", "result-head");
    head.appendChild(el("span", "badge", data.status));
    head.appendChild(el("p", "result-title",
      data.valid ? "This " + LABELS[data.kind] + " is valid."
                 : "This " + LABELS[data.kind] + " is not valid."));
    card.appendChild(head);

    var body = el("div", "result-body");
    if (!data.valid && data.errors.length) { body.appendChild(buildProblems(data.errors)); }
    body.appendChild(buildFacts(data));
    card.appendChild(body);
    card.appendChild(buildAnalysis(data));
    container.appendChild(card);
  }

  function renderFailure(container, message) {
    container.textContent = "";
    var card = el("div", "result-card is-invalid");
    var head = el("div", "result-head");
    head.appendChild(el("span", "badge", "ERROR"));
    head.appendChild(el("p", "result-title", "The input could not be checked."));
    card.appendChild(head);
    var body = el("div", "result-body");
    body.appendChild(buildProblems([{ title: "Problem", message: message }]));
    card.appendChild(body);
    container.appendChild(card);
  }

  /* ---------- form handling ---------- */
  function setupForm(form) {
    var kind = form.getAttribute("data-kind");
    var input = form.querySelector("input");
    var submit = form.querySelector("button[type=submit]");
    var result = document.getElementById("result-" + kind);

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var ticket = ++requestCounter[kind];
      var body = {};
      body[kind] = input.value;
      submit.disabled = true;

      fetch(ENDPOINTS[kind], {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      })
        .then(function (response) {
          return response.json().then(function (data) { return { ok: response.ok, data: data }; });
        })
        .then(function (reply) {
          if (ticket !== requestCounter[kind]) { return; }   // an older answer
          if (reply.ok) { renderResult(result, reply.data); }
          else { renderFailure(result, reply.data.error || "Unexpected server answer."); }
        })
        .catch(function () {
          if (ticket !== requestCounter[kind]) { return; }
          renderFailure(result, "Could not reach the server. Is the application still running?");
        })
        .then(function () { submit.disabled = false; });
    });

    form.querySelector("[data-action=clear]").addEventListener("click", function () {
      requestCounter[kind]++;
      input.value = "";
      result.textContent = "";
      input.focus();
    });

    Array.prototype.forEach.call(form.querySelectorAll(".chip"), function (chip) {
      chip.addEventListener("click", function () {
        input.value = chip.getAttribute("data-value");
        form.requestSubmit();
        input.focus();
      });
    });
  }

  /* ---------- tabs ---------- */
  function setupTabs() {
    var tabs = Array.prototype.slice.call(document.querySelectorAll("[role=tab]"));

    function select(tab, moveFocus) {
      tabs.forEach(function (other) {
        var active = other === tab;
        other.setAttribute("aria-selected", active ? "true" : "false");
        other.tabIndex = active ? 0 : -1;
        document.getElementById(other.getAttribute("aria-controls")).hidden = !active;
      });
      var name = tab.id.replace("tab-", "");
      if (history.replaceState) { history.replaceState(null, "", "#" + name); }
      if (moveFocus) { tab.focus(); }
      var field = document.getElementById(name + "-input");
      if (field && !moveFocus) { field.focus(); }
    }

    tabs.forEach(function (tab, index) {
      tab.addEventListener("click", function () { select(tab, false); });
      tab.addEventListener("keydown", function (event) {
        var next = null;
        if (event.key === "ArrowRight") { next = tabs[(index + 1) % tabs.length]; }
        if (event.key === "ArrowLeft") { next = tabs[(index - 1 + tabs.length) % tabs.length]; }
        if (next) { event.preventDefault(); select(next, true); }
      });
    });

    if (location.hash === "#time") { select(document.getElementById("tab-time"), true); }
  }

  document.addEventListener("DOMContentLoaded", function () {
    Array.prototype.forEach.call(document.querySelectorAll(".validator-form"), setupForm);
    setupTabs();
  });
})();
