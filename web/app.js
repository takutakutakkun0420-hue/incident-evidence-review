(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const names = {
    supported: "Hypothesis supported",
    insufficient: "Insufficient evidence",
    no_impact: "No observed impact",
  };
  const hypotheses = {
    rollout_regression: "Rollout regression",
    identity_denial: "Workload identity denial",
    pool_exhaustion: "Connection pool exhaustion",
    undetermined: "Cause undetermined",
    healthy: "Healthy within the observation window",
  };
  const decisions = {
    pending: "Pending review",
    accepted: "Assessment accepted",
    more_evidence: "More evidence requested",
  };
  const list = $("case-list");
  const index = $("case-index");
  const detail = $("case-detail");
  const modalMedia = window.matchMedia("(max-width: 760px)");
  const cache = new Map();
  let cases = [];
  let active = null;
  let canPersist = true;
  let lastNavigation = null;
  let citationRows = new Map();

  function node(tag, className, content) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (content !== undefined) element.textContent = content;
    return element;
  }

  function utc(value, includeDate = false) {
    const parsed = new Date(value);
    if (!value || !Number.isFinite(parsed.getTime())) return "Unknown time";
    const iso = parsed.toISOString();
    return includeDate ? iso.slice(0, 10) + " " + iso.slice(11, 19) : iso.slice(11, 19);
  }

  function field(name, value) {
    const span = node("span");
    span.append(node("b", "", name), document.createTextNode(value || "Unknown"));
    return span;
  }

  function statusPanel(heading, message = "") {
    detail.hidden = true;
    const panel = $("status-panel");
    panel.replaceChildren(node("h1", "", heading));
    if (message) panel.append(node("p", "", message));
    panel.hidden = false;
  }

  function caseReview(caseId) {
    if (cache.has(caseId)) return cache.get(caseId);
    let review = { decision: "pending", note: "" };
    try {
      const stored = JSON.parse(localStorage.getItem("incident-review.v1/" + caseId) || "null");
      if (stored && Object.hasOwn(decisions, stored.decision)) {
        review = { decision: stored.decision, note: String(stored.note || "").slice(0, 1000) };
      }
    } catch {
      canPersist = false;
    }
    cache.set(caseId, review);
    return review;
  }

  function reviewHelp() {
    $("review-help").textContent = canPersist
      ? "Your decision stays in this browser. Export it with the evidence and system assessment."
      : "Browser storage is unavailable. Export this tab’s review to keep your decision.";
  }

  function saveReview() {
    if (!active) return;
    const caseId = active.case.id;
    const review = { decision: $("review-decision").value, note: $("review-note").value };
    cache.set(caseId, review);
    if (canPersist) {
      try {
        localStorage.setItem("incident-review.v1/" + caseId, JSON.stringify(review));
      } catch {
        canPersist = false;
      }
    }
    reviewHelp();
    $("action-feedback").textContent = "";
  }

  function sortedRecords(item) {
    return [...item.evidence].sort((a, b) =>
      Date.parse(a.at) - Date.parse(b.at) || String(a.id).localeCompare(String(b.id), "en", { numeric: true }));
  }

  function recordFields(row) {
    const primary = ["id", "at", "source", "service", "summary"];
    return Object.entries(row).filter(([key]) => !primary.includes(key));
  }

  function displayValue(value) {
    return typeof value === "string" ? value : JSON.stringify(value);
  }

  function sourceLabel(source) {
    const text = String(source || "").replace(/_/g, " ");
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function evidenceRef(id) {
    const button = node("button", "ref", id);
    button.type = "button";
    button.setAttribute("aria-label", "Go to evidence " + id);
    button.addEventListener("click", () => {
      const target = citationRows.get(id);
      if (!target) return;
      for (const record of citationRows.values()) record.classList.remove("ref-focus");
      target.classList.add("ref-focus");
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "center", behavior: "instant" });
    });
    return button;
  }

  function renderEvidence(item, analysis) {
    const references = new Set(analysis.evidence_ids);
    const records = sortedRecords(item);
    const timeline = $("evidence-list");
    timeline.replaceChildren();
    citationRows = new Map();
    const spansDays = new Set(records.map((row) => utc(row.at, true).slice(0, 10))).size > 1;
    for (const row of records) {
      const cited = references.has(row.id);
      const li = node("li", "evidence-row" + (cited ? " cited" : ""));
      li.tabIndex = -1;
      const timeBlock = node("div", "time-block");
      const timestamp = node("time", "", utc(row.at));
      timestamp.dateTime = row.at;
      timestamp.title = utc(row.at, true) + " UTC";
      if (spansDays) timeBlock.append(node("span", "evidence-id", utc(row.at, true).slice(0, 10)));
      timeBlock.append(timestamp, node("span", "evidence-id", row.id));
      const body = node("div");
      const meta = node("div", "evidence-meta");
      meta.append(node("strong", "", sourceLabel(row.source)), node("span", "evidence-service", row.service));
      if (cited) meta.append(node("span", "cited-tag", "Cited"));
      body.append(meta, node("p", "", row.summary));
      const fields = recordFields(row);
      if (fields.length) {
        const details = node("details", "record-fields");
        const values = node("dl");
        for (const [key, value] of fields) {
          values.append(node("dt", "", key), node("dd", "", displayValue(value)));
        }
        details.append(node("summary", "", "Record fields"), values);
        body.append(details);
      }
      li.append(timeBlock, body);
      timeline.append(li);
      citationRows.set(row.id, li);
    }
    if (!records.length) timeline.append(node("li", "empty-list", "No evidence records in this case."));
    $("evidence-count").textContent = records.length + (records.length === 1 ? " record" : " records");

    const citations = $("case-citations");
    citations.replaceChildren();
    const actualRefs = [...references].filter(id => citationRows.has(id));
    if (!actualRefs.length) return;
    citations.append(node("span", "", "Evidence"));
    for (const id of actualRefs) citations.append(evidenceRef(id));
  }

  function showGapResult() {
    const result = $("gap-result");
    result.replaceChildren();
    result.hidden = true;
    const id = $("gap-record").value;
    if (!active || !id || !Object.hasOwn(active.counterfactuals || {}, id)) return;
    const hypothetical = active.counterfactuals[id];
    const comparison = node("div", "gap-comparison");
    function outcomeBox(label, analysis) {
      const box = node("div", "gap-outcome");
      box.append(node("span", "", label),
        node("strong", "", names[analysis.disposition] || analysis.disposition),
        node("small", "", hypotheses[analysis.hypothesis] || analysis.hypothesis));
      return box;
    }
    comparison.append(outcomeBox("Original case", active.analysis),
      outcomeBox("Without " + id, hypothetical));
    const refs = node("div", "cites gap-cites");
    refs.append(node("span", "", "Citations after removal"));
    const remaining = (hypothetical.evidence_ids || []).filter(ref => ref !== id && citationRows.has(ref));
    if (remaining.length) {
      for (const ref of remaining) refs.append(evidenceRef(ref));
    } else refs.append(node("span", "no-refs", "None"));
    result.append(comparison, refs);
    result.hidden = false;
  }

  function renderGap(entry) {
    const select = $("gap-record");
    select.replaceChildren();
    const prompt = node("option", "", "Choose a record…");
    prompt.value = "";
    select.append(prompt);
    for (const row of sortedRecords(entry.case)) {
      if (!Object.hasOwn(entry.counterfactuals || {}, row.id)) continue;
      const option = node("option", "", row.id + " · " + sourceLabel(row.source));
      option.value = row.id;
      select.append(option);
    }
    select.value = "";
    $("gap-panel").hidden = select.options.length < 2;
    showGapResult();
  }

  function renderDraftAudit(entry) {
    const section = $("draft-audit");
    const versions = $("draft-versions");
    section.open = false;
    versions.replaceChildren();
    const audit = entry.draft_audit;
    section.hidden = !audit || !audit.v1 || !audit.v2;
    if (section.hidden) return;
    for (const version of ["v1", "v2"]) {
      const draft = audit[version];
      const card = node("section", "audit-version");
      const header = node("div", "audit-heading");
      const accepted = draft.accepted === true;
      header.append(node("h3", "", "Prompt " + version),
        node("span", "gate-result " + (accepted ? "accepted" : "rejected"),
          accepted ? "Gate accepted" : "Gate rejected"));
      card.append(header, node("p", "audit-label", "Proposed disposition"),
        node("strong", "audit-disposition", names[draft.disposition] || draft.disposition));
      if (!accepted && draft.disposition !== entry.analysis.disposition) {
        const local = names[entry.analysis.disposition] || entry.analysis.disposition;
        card.append(node("p", "audit-conflict", "Local assessment: " + local + "."));
      }
      card.append(node("p", "audit-label", "Question for the reviewer"),
        node("p", "audit-question", draft.review_question));
      const observations = Array.isArray(draft.observations) ? draft.observations : [];
      if (observations.length) {
        const evidence = node("details", "audit-observations");
        evidence.append(node("summary", "", "Draft observations (" + observations.length + ")"));
        const list = node("ul");
        for (const observation of observations) {
          const li = node("li");
          const id = observation.evidence_id;
          li.append(citationRows.has(id) ? evidenceRef(id) : node("span", "evidence-id", id),
            document.createTextNode(" " + observation.interpretation));
          list.append(li);
        }
        evidence.append(list);
        card.append(evidence);
      }
      versions.append(card);
    }
  }

  function showCase(entry) {
    const item = entry.case;
    const analysis = entry.analysis;
    active = entry;
    $("status-panel").hidden = true;
    detail.hidden = false;
    document.title = item.title + " · Incident Evidence Review";
    $("case-meta").replaceChildren(node("span", "case-file", "Case file"),
      node("span", "meta-divider", "/"), node("span", "case-id", item.id));
    $("case-title").textContent = item.title;
    $("case-brief").textContent = item.brief;
    $("case-context").replaceChildren(field("Service", item.service), field("Region", item.region),
      field("Opened", utc(item.opened_at, true) + " UTC"));
    const finding = document.querySelector(".finding-card");
    finding.className = "finding-card";
    if (Object.hasOwn(names, analysis.disposition)) finding.classList.add(analysis.disposition);
    $("case-outcome").textContent = names[analysis.disposition] || "Unknown outcome";
    $("case-hypothesis").textContent = hypotheses[analysis.hypothesis] || analysis.hypothesis;
    $("case-summary").textContent = analysis.summary;
    $("case-next-step").textContent = analysis.next_step;
    $("case-rationale").textContent = analysis.rationale;
    document.querySelector(".rationale-panel").open = false;
    renderEvidence(item, analysis);
    renderGap(entry);
    renderDraftAudit(entry);
    const review = caseReview(item.id);
    $("review-decision").value = review.decision;
    $("review-note").value = review.note;
    $("action-feedback").textContent = "";
    reviewHelp();
    markSelected();
  }

  function markSelected() {
    for (const button of list.querySelectorAll("button[data-id]")) {
      if (active && button.dataset.id === active.case.id) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    }
  }

  function setDrawer(open, returnFocus = true) {
    open = open && modalMedia.matches;
    index.classList.toggle("open", open);
    $("open-index").setAttribute("aria-expanded", String(open));
    $("drawer-shade").hidden = !open;
    document.body.style.overflow = open ? "hidden" : "";
    $("reading-pane").inert = open;
    if (open) {
      index.setAttribute("role", "dialog");
      index.setAttribute("aria-modal", "true");
      lastNavigation = document.activeElement;
      $("case-search").focus();
    } else {
      index.removeAttribute("role");
      index.removeAttribute("aria-modal");
      if (returnFocus && lastNavigation && modalMedia.matches) lastNavigation.focus();
      lastNavigation = null;
    }
  }

  function renderIndex(preferredId) {
    const query = $("case-search").value.trim().toLowerCase();
    const disposition = $("case-filter").value;
    const matched = cases.filter(({ case: item, analysis }) => {
      return (!disposition || analysis.disposition === disposition)
        && [item.title, item.id, item.service].some(value => String(value).toLowerCase().includes(query));
    });
    list.replaceChildren();
    $("case-count").textContent = matched.length === cases.length
      ? String(cases.length) : matched.length + "/" + cases.length;
    for (const entry of matched) {
      const item = entry.case;
      const result = entry.analysis.disposition;
      const button = node("button", "case-option");
      button.type = "button";
      button.dataset.id = item.id;
      const top = node("span", "case-option-top");
      const dot = node("span", "dot");
      if (Object.hasOwn(names, result)) dot.classList.add(result);
      dot.title = names[result] || "Unknown outcome";
      const spoken = node("span", "sr-only", (names[result] || "Unknown outcome") + ". ");
      top.append(dot, spoken, document.createTextNode(item.service));
      button.append(top, node("strong", "", item.title));
      button.addEventListener("click", () => {
        showCase(entry);
        const wasMobile = index.classList.contains("open");
        setDrawer(false, false);
        if (wasMobile) $("reading-pane").focus({ preventScroll: true });
        window.scrollTo(0, 0);
      });
      list.append(button);
    }
    if (!matched.length) {
      active = null;
      document.title = "Incident Evidence Review";
      list.append(node("p", "empty-list", cases.length ? "No matching cases." : "No cases available."));
      statusPanel(cases.length ? "No matching cases" : "No cases available",
        cases.length ? "Try a different search or outcome in the case index." : "The dataset contains no incident records.");
      return;
    }
    const next = matched.find(entry => entry.case.id === preferredId)
      || matched.find(entry => entry === active) || matched[0];
    if (next === active) markSelected();
    else showCase(next);
  }

  function md(value) {
    return String(value || "").replace(/\s+/g, " ").trim().replace(/([\\`*_{}\[\]()#+!|<>])/g, "\\$1");
  }

  function handoffText() {
    if (!active) return "";
    const item = active.case;
    const analysis = active.analysis;
    const review = caseReview(item.id);
    const evidence = sortedRecords(item).map(row => {
      const line = "- " + [md(row.id), md(utc(row.at, true) + " UTC"), md(row.source), md(row.service), md(row.summary)].join(" | ");
      const fields = recordFields(row).map(([key, value]) => md(key) + "=" + md(displayValue(value)));
      return fields.length ? line + "\n  - " + fields.join(", ") : line;
    });
    return [
      "# " + md(item.title),
      "Synthetic incident case · " + md(item.id),
      "Service: " + md(item.service) + " · Region: " + md(item.region),
      md(item.brief),
      "## System assessment",
      "**Outcome:** " + md(names[analysis.disposition]),
      "**Hypothesis:** " + md(hypotheses[analysis.hypothesis] || analysis.hypothesis),
      md(analysis.summary),
      "**Rationale:** " + md(analysis.rationale),
      "**Cited records:** " + (analysis.evidence_ids.map(md).join(", ") || "None"),
      "**Next verification:** " + md(analysis.next_step),
      "## Evidence timeline",
      evidence.join("\n") || "No records.",
      "## Human review",
      "**Decision:** " + md(decisions[review.decision]),
      "**Note:** " + (md(review.note) || "No note recorded."),
    ].join("\n\n") + "\n";
  }

  async function copyHandoff() {
    const text = handoffText();
    if (!text) return;
    const caseId = active.case.id;
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch {
      const field = node("textarea", "sr-only");
      field.value = text;
      document.body.append(field);
      field.select();
      try { copied = document.execCommand("copy"); } catch { copied = false; }
      field.remove();
      $("copy-report").focus();
    }
    if (active && active.case.id === caseId) {
      $("action-feedback").textContent = copied ? "Handoff copied." : "Clipboard unavailable. Use Download Markdown.";
    }
  }

  function downloadHandoff() {
    if (!active) return;
    const blob = new Blob([handoffText()], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = node("a");
    link.href = url;
    link.download = String(active.case.id).replace(/[^a-zA-Z0-9._-]/g, "-") + "-handoff.md";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    $("action-feedback").textContent = "Markdown prepared.";
  }

  $("gap-record").addEventListener("change", showGapResult);
  $("case-search").addEventListener("input", () => renderIndex());
  $("case-filter").addEventListener("change", () => renderIndex());
  $("open-index").addEventListener("click", () => setDrawer(true));
  $("close-index").addEventListener("click", () => setDrawer(false));
  $("drawer-shade").addEventListener("click", () => setDrawer(false));
  modalMedia.addEventListener("change", () => setDrawer(false, false));
  $("review-decision").addEventListener("change", saveReview);
  $("review-note").addEventListener("input", saveReview);
  $("copy-report").addEventListener("click", copyHandoff);
  $("download-report").addEventListener("click", downloadHandoff);
  index.addEventListener("keydown", event => {
    if (!index.classList.contains("open")) return;
    if (event.key === "Escape") { event.preventDefault(); setDrawer(false); }
    if (event.key === "Tab") {
      const items = [...index.querySelectorAll("button:not([hidden]),input,select")];
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });

  async function boot() {
    let data = window.INCIDENT_DEMO;
    if (!data) {
      const response = await fetch("/api/cases", { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error("Unable to read cases");
      data = await response.json();
    }
    if (!Array.isArray(data.cases)) throw new Error("Invalid dataset");
    cases = data.cases.filter(entry => entry && entry.case && entry.analysis
      && Array.isArray(entry.case.evidence) && Array.isArray(entry.analysis.evidence_ids));
    const initial = cases.find(entry => entry.case.id === "checkout-rollout")
      || cases.find(entry => entry.analysis.hypothesis === "rollout_regression" && entry.analysis.disposition === "supported");
    if (initial) cases = [initial, ...cases.filter(entry => entry !== initial)];
    renderIndex(initial && initial.case.id);
  }

  boot().catch(() => {
    statusPanel("Case data unavailable", "Restart the local server or open the standalone preview.");
    $("case-count").textContent = "—";
  });
})();
