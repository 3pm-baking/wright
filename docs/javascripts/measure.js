// wright docs measurement (GA4, consent-gated).
// Loaded only on production builds; the build gate lives in overrides/main.html.
// Consent flow: default denied (set at build time) -> stored consent applied
// here -> banner for undecided visitors. DNT is respected: no banner, no events.
(function () {
  "use strict";

  var script =
    document.currentScript ||
    document.querySelector("script[data-ga-id]");
  var gaId = script ? script.getAttribute("data-ga-id") : null;
  if (!gaId || !window.gtag) return;

  var STORAGE_KEY = "wright-consent";

  // Content group rules come from overrides/main.html (source: mkdocs.yml
  // extra.ga.content_groups). A page path matches the first rule it equals
  // or falls under (prefix followed by "/"). Homepage ("") is "home".
  var rules = [];
  for (var i = 1; script.getAttribute("data-" + i + "-prefix"); i++) {
    rules.push({
      prefix: script.getAttribute("data-" + i + "-prefix"),
      group: script.getAttribute("data-" + i + "-group")
    });
  }

  function resolveContentGroup() {
    var path = location.pathname
      .replace(/^\/+/, "")
      .replace(/index\.html$/, "")
      .replace(/\/+$/, "");
    if (path === "") return "docs-home";
    for (var i = 0; i < rules.length; i++) {
      var prefix = rules[i].prefix;
      if (path === prefix || path.indexOf(prefix + "/") === 0) {
        return rules[i].group;
      }
    }
    return "other";
  }

  // Stored consent (or DNT) applied before the first hit is sent.
  var decision = doNotTrack() ? "denied" : storedConsent();
  if (decision) {
    gtag("consent", "update", {
      analytics_storage: decision,
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });
  }

  // One page view per document, always carrying its content group.
  gtag("set", { content_group: resolveContentGroup() });
  gtag("event", "page_view");
  function storedConsent() {
    try {
      return localStorage.getItem(STORAGE_KEY);
    } catch (e) {
      return null;
    }
  }

  function doNotTrack() {
    return (
      navigator.doNotTrack === "1" ||
      navigator.msDoNotTrack === "1" ||
      window.doNotTrack === "1"
    );
  }

  function grant(value) {
    try {
      localStorage.setItem(STORAGE_KEY, value);
    } catch (e) {
      /* private mode: keep working, just don't persist */
    }
    gtag("consent", "update", {
      analytics_storage: value,
      ad_storage: "denied",
      ad_user_data: "denied",
      ad_personalization: "denied"
    });
  }

  // One-time consent banner for undecided visitors.
  if (!decision && !doNotTrack()) {
    document.addEventListener("DOMContentLoaded", function () {
      if (storedConsent()) return;
      var bar = document.createElement("div");
      bar.setAttribute("role", "region");
      bar.setAttribute("aria-label", "Analytics consent");
      bar.style.cssText =
        "position:fixed;left:16px;right:16px;bottom:16px;z-index:9999;" +
        "display:flex;gap:16px;align-items:center;justify-content:space-between;" +
        "padding:12px 16px;border-radius:8px;background:#1e252b;color:#fff;" +
        "font-size:0.8rem;box-shadow:0 2px 8px rgba(0,0,0,0.3)";
      bar.innerHTML =
        '<span style="min-width:0">This site measures page visits with ' +
        "respectful, cookie-light analytics. OK?</span>" +
        '<span style="display:flex;gap:8px;flex-shrink:0">' +
        '<button type="button" data-choice="granted" style="padding:6px 12px;' +
        'border-radius:6px;border:0;background:#4caf50;color:#fff;cursor:pointer">OK</button>' +
        '<button type="button" data-choice="denied" style="padding:6px 12px;' +
        'border-radius:6px;border:1px solid #666;background:transparent;' +
        'color:#fff;cursor:pointer">No thanks</button></span>';
      bar.addEventListener("click", function (event) {
        var choice = event.target.getAttribute("data-choice");
        if (!choice) return;
        grant(choice);
        bar.remove();
      });
      document.body.appendChild(bar);
    });
  }

  // Engagement events (only meaningful once consent allows cookies, but safe
  // to send under consent mode in all states).
  document.addEventListener("copy", function () {
    var selection = window.getSelection();
    if (
      selection &&
      selection.anchorNode &&
      selection.anchorNode.parentNode &&
      selection.anchorNode.parentNode.closest &&
      selection.anchorNode.parentNode.closest("pre, code")
    ) {
      gtag("event", "copy_code", { ga_source: "docs" });
    }
  });

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[href]");
    if (!link) return;
    var href = link.getAttribute("href");
    var cta = link.getAttribute("data-cta");
    if (cta) {
      gtag("event", "cta_click", {
        cta_id: cta,
        cta_location: link.getAttribute("data-cta-location") || "unknown"
      });
    }
    if (/https:\/\/(github\.com|pypi\.org)/.test(href)) {
      gtag("event", "outbound_click", { outbound_url: href });
    }
  });
})();
