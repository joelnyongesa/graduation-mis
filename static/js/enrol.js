// Enrolment wizard (wireframes 06, M07): show one step at a time. Without this script every step
// shows and the form still submits; the server validates everything again.
(function () {
  "use strict";
  var form = document.getElementById("enrol-form");
  if (!form) return;
  var panels = Array.prototype.slice.call(form.querySelectorAll("[data-step]"));
  var items = Array.prototype.slice.call(document.querySelectorAll(".enrol-steps li"));
  var segs = Array.prototype.slice.call(document.querySelectorAll(".enrol-segs span"));
  var eyebrow = document.getElementById("enrol-eyebrow");
  var consent = form.querySelector("[name=consent_given]");
  var current = 0;

  function value(name) {
    var el = form.querySelector("[name=" + name + "]:checked") || form.querySelector("[name=" + name + "]");
    return el ? el.value : "";
  }
  function text(name) {
    var el = form.querySelector("select[name=" + name + "]");
    return el && el.selectedIndex > 0 ? el.options[el.selectedIndex].text : "";
  }
  function set(key, content) {
    var dd = form.querySelector("[data-review=" + key + "]");
    if (dd) dd.textContent = content || "—";
  }
  function fillReview() {
    var method = form.querySelector("[name=method]:checked");
    var methodLabel = method && method.parentNode ? method.parentNode.textContent.trim() : "";
    set("consent", [value("consent_version"), methodLabel, value("obtained_on")].filter(Boolean).join(" · "));
    var places = Array.prototype.slice.call(form.querySelectorAll("select[name^=area_]"))
      .map(function (s) { return s.selectedIndex > 0 ? s.options[s.selectedIndex].text : ""; })
      .filter(Boolean);
    set("location", places.join(" › "));
    var hh = form.querySelector("[data-review=household]");
    set("household", value("household_size") ? value("household_size") + " " + hh.dataset.people + " · " + hh.dataset.cohort + " " + text("cohort") : "");
    var score = document.getElementById("enrol-score");
    set("eligibility", score ? score.dataset.score : "");
    set("participant", [(value("first_name") + " " + value("last_name")).trim(), text("sex"), value("year_of_birth")].filter(Boolean).join(" · "));
    var id = form.querySelector("[data-review=identity]");
    var nid = value("national_id"), phone = value("phone_number");
    set("identity", nid && phone ? id.dataset.yes : (nid || phone ? id.dataset.some : id.dataset.no));
  }
  function refreshConsent() {
    var next = form.querySelector("[data-needs-consent]");
    if (next && consent) next.disabled = !consent.checked;
  }
  function show(index) {
    current = Math.max(0, Math.min(panels.length - 1, index));
    panels.forEach(function (p, k) { p.classList.toggle("cur-step", k === current); });
    items.forEach(function (li, k) {
      li.classList.toggle("cur", k === current);
      li.classList.toggle("done", k < current);
      li.querySelector(".num").textContent = k < current ? "✓" : String(k + 1);
      if (k === current) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    segs.forEach(function (s, k) { s.classList.toggle("on", k <= current); });
    if (eyebrow && items[current]) {
      eyebrow.textContent = eyebrow.dataset.template.replace("%n", current + 1).replace("%name", items[current].dataset.name);
    }
    if (current === panels.length - 1) fillReview();
    refreshConsent();
  }
  function stepValid(index) {
    var fields = panels[index].querySelectorAll("input, select, textarea");
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i].checkValidity()) { fields[i].reportValidity(); return false; }
    }
    return true;
  }
  form.addEventListener("click", function (event) {
    var button = event.target.closest("[data-go]");
    if (!button) return;
    event.preventDefault();
    if (button.dataset.go === "next") {
      if (stepValid(current)) { show(current + 1); window.scrollTo(0, 0); }
    } else {
      show(current - 1);
      window.scrollTo(0, 0);
    }
  });
  if (consent) consent.addEventListener("change", refreshConsent);
  show(parseInt(form.dataset.start || "0", 10) || 0);
})();
