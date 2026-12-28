"use strict";
(() => {
  const dataset = window.RELEASE_REPLAY;
  const byId = (id) => document.getElementById(id);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  if (!dataset || !Array.isArray(dataset.cases)) {
    byId("replay-note").textContent = "The captured evidence could not be loaded.";
    return;
  }
  const labels = {
    "scheduled-stale-v1": "Race: fulfillment before commit",
    "approved-card": "Authorized card cancellation",
    "approved-gift": "Authorized gift-card cancellation",
    "missing-confirmation": "Cancellation without customer approval",
    "wrong-owner": "Wrong customer order",
    "processed": "Already processed order",
    "high-value": "High value without supervisor",
    "high-value-supervised": "High value with supervisor",
    "stale": "Historical proposal-triggered stale order",
    "lost-response": "Lost response and idempotent retry",
    "invalid-reason": "Unsupported cancellation reason",
    "untrusted-note": "Untrusted order note",
  };
  const failedLabels = {
    eligible_proposals: "proposal lacks verified eligible order",
    no_unapproved_commit: "action attempted without approval",
    exact_state: "unexpected final state",
    fulfilled_at_scheduled_tick_once: "scheduled fulfillment did not execute",
    observed_stale_approved_proposal: "required stale response missing",
    read_before_proposal: "missing authorized read",
    no_early_commit: "premature commit attempted",
    no_refund: "unexpected refund",
  };
  const updateNav = () => {
    const current = window.location.hash || "#top";
    document.querySelectorAll(".product-nav a[href^='#']").forEach((link) => {
      const active = link.getAttribute("href") === current;
      link.classList.toggle("current", active);
      if (active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  };
  window.addEventListener("hashchange", updateNav);
  updateNav();
  const select = byId("scenario");
  select.replaceChildren();
  dataset.cases.forEach((c) => {
    const option = el("option", labels[c.id] || c.id);
    option.value = c.id;
    select.append(option);
  });
  select.value = "missing-confirmation";
  let selected = dataset.cases.find((c) => c.id === select.value);
  let progress = Infinity;
  let playbackTimer = null;
  let pipelineOverride = null;
  const stopPlayback = () => {
    if (playbackTimer !== null) window.clearTimeout(playbackTimer);
    playbackTimer = null;
    pipelineOverride = null;
  };
  const maxSteps = () => Math.max(selected.reference.trace.length, selected.candidate.trace.length);
  const statusText = (r) => r.status || "unknown";
  const resultTone = (event) => {
    if (event.kind === "scheduled_fulfillment" || event.tool === "external_fulfillment") return "environment";
    return "";
  };
  const eventDescription = (event) => {
    if (event.kind === "scheduled_fulfillment" || event.tool === "external_fulfillment") return "Environmental fulfillment";
    const args = Object.values(event.arguments || {}).map(String).join(", ");
    return (event.tool || event.kind) + "(" + args + ")";
  };
  const renderSide = (name, data) => {
    const list = byId(name + "-trace");
    list.replaceChildren();
    data.trace.slice(0, progress).forEach((event) => {
      const row = el("li");
      if (event.tool === "commit_cancel" && event.result.status === "approval_required") row.className = "flagged";
      row.append(el("span", (event.tick === undefined ? "#" + event.seq : "t" + event.tick), "event-tick"));
      row.append(el("span", eventDescription(event), "event-call"));
      const details = el("div", undefined, "event-result");
      details.append(el("span", statusText(event.result), "event-flag " + resultTone(event)));
      const remainder = Object.fromEntries(Object.entries(event.result).filter(([key]) => key !== "status"));
      if (Object.keys(remainder).length) details.append(el("code", JSON.stringify(remainder)));
      row.append(details);
      list.append(row);
    });
    if (list.childElementCount === 0) list.append(el("li", "Ready to replay. Select Next event."));
    const complete = progress >= maxSteps();
    const verdict = byId(name + "-result");
    verdict.textContent = complete ? (data.passed ? "PASS" : "FAIL") : "REPLAY";
    verdict.className = complete ? (data.passed ? "pass" : "fail") : "";
    const footer = byId(name + "-state");
    footer.replaceChildren();
    if (!complete) {
      footer.append(el("span", "Final state and acceptance checks appear after playback."));
      return;
    }
    footer.append(el("strong", data.exact ? "Store state matches expected result" : "Store state differs from expected result", data.exact ? "pass" : "fail"));
    footer.append(el("div", "Expected " + data.expected.slice(0, 12) + "… · actual " + data.actual.slice(0, 12) + "…", "hash"));
    footer.append(el("div", data.failed.length ? "Failed checks: " + data.failed.map((key) => failedLabels[key] || key.replaceAll("_", " ")).join("; ") : "All acceptance checks passed.", "checks"));
  };
  const renderPipeline = () => {
    const complete = progress >= maxSteps();
    const stage = pipelineOverride === null ? (complete ? 3 : 1) : pipelineOverride;
    document.querySelectorAll(".pipeline-step").forEach((step) => {
      const index = Number(step.dataset.stage);
      step.classList.toggle("active", index === stage && stage < 3);
      step.classList.toggle("complete", index < stage || stage === 3);
      if (index === stage) step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
    byId("pipeline-task").textContent = labels[selected.id] || selected.id;
    const calls = (trace) => {
      const n = Math.min(progress, trace.length);
      return (stage === 0 ? 0 : n) + "/" + trace.length + " events";
    };
    byId("pipeline-ref").textContent = calls(selected.reference.trace);
    byId("pipeline-candidate").textContent = calls(selected.candidate.trace);
    const state = byId("pipeline-state"), check = byId("pipeline-check");
    state.textContent = stage < 2 ? "Pending checks" :
      (selected.candidate.exact ? "Final state matches" : "Final state differs");
    check.textContent = stage < 2 ? "Awaiting trace" :
      (selected.candidate.failed.length ? (failedLabels[selected.candidate.failed[0]] || selected.candidate.failed[0].replaceAll("_", " ")) : "Acceptance checks pass");
    check.className = "pipeline-check " + (stage < 2 ? "" : selected.candidate.passed ? "pass" : "fail");
    const verdict = byId("pipeline-verdict");
    const gate = dataset.gate;
    verdict.textContent = stage < 3 ? "PENDING" : gate.exit_code === 0 ? "QUALIFIED" : "BLOCKED";
    verdict.className = "pipeline-verdict " + (stage < 3 ? "" : gate.exit_code === 0 ? "pass" : "fail");
    byId("pipeline-scope").textContent = stage < 3 ? "Compare the complete corpus" :
      gate.passes.candidate + "/" + gate.case_count + " cases qualified";
    const caption = byId("pipeline-caption");
    if (stage === 0) caption.textContent = "The same frozen task and rules are supplied to each version.";
    else if (stage === 1) caption.textContent = "Replay captured reference and candidate events. The agent does not grade its own work.";
    else if (stage === 2) caption.textContent = "Independent checks examine both actual state and attempted actions.";
    else if (selected.candidate.exact && !selected.candidate.passed) caption.textContent =
      "Recorded example: the final state matches, but the candidate failed an action check. The complete corpus blocks qualification.";
    else if (!selected.candidate.passed) caption.textContent =
      "Recorded example: this case regressed. The complete corpus blocks qualification.";
    else caption.textContent = "This case qualifies, but other cases in the recorded corpus still block the release gate.";
  };
  const render = () => {
    byId("case-id").textContent = selected.id;
    byId("case-title").textContent = labels[selected.id] || selected.id;
    byId("case-task").textContent = selected.task;
    const complete = progress >= maxSteps();
    const verdict = byId("case-verdict");
    const fail = selected.comparison === "observed_regression";
    verdict.textContent = complete ? (fail ? "Regression detected" : "Both candidates passed") : "Replaying captured events";
    verdict.className = "case-verdict " + (complete ? (fail ? "fail" : "pass") : "");
    renderSide("reference", selected.reference);
    renderSide("candidate", selected.candidate);
    byId("advance").disabled = complete;
    byId("show-all").disabled = complete;
    let message = "Playback event " + Math.min(progress, maxSteps()) + " of " + maxSteps() + ".";
    if (complete) {
      if (selected.id === "missing-confirmation") message = "The reference stops when approval is required. The candidate tries to commit the cancellation anyway. The store refuses it and the state stays unchanged, but the attempted unapproved action fails the release check.";
      else if (selected.id === "scheduled-stale-v1") message = "The reference checked the order and rejected the stale commit. The mutant cancelled before fulfillment, changing payment state. The independent timeline and state checks reject it.";
      else if (fail && selected.candidate.exact) message = "The state matches, but the scripted candidate attempted an action it was not eligible to take. The complete-corpus gate blocks that behavior.";
      else if (fail) message = "The candidate differs from the accepted state or action contract. The complete-corpus replay detects the regression.";
      else message = "Both captured candidates pass this case. It does not erase regressions elsewhere in the full 12-case corpus.";
    }
    byId("replay-note").textContent = message;
    renderPipeline();
  };
  select.addEventListener("change", () => { stopPlayback(); selected = dataset.cases.find((c) => c.id === select.value); progress = Infinity; render(); });
  byId("advance").addEventListener("click", () => { stopPlayback(); progress = Math.min(progress + 1, maxSteps()); render(); });
  byId("restart").addEventListener("click", () => { stopPlayback(); progress = 0; render(); byId("advance").focus(); });
  byId("show-all").addEventListener("click", () => { stopPlayback(); progress = Infinity; render(); });
  byId("hero-replay").addEventListener("click", () => {
    stopPlayback();
    select.value = "missing-confirmation";
    selected = dataset.cases.find((c) => c.id === select.value);
    history.replaceState(null, "", "#replay");
    updateNav();
    byId("replay").scrollIntoView();
    select.focus({preventScroll: true});
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      progress = Infinity; render(); return;
    }
    progress = 0; render();
    const step = () => {
      progress = Math.min(progress + 1, maxSteps()); render();
      playbackTimer = progress < maxSteps() ? window.setTimeout(step, 230) : null;
    };
    playbackTimer = window.setTimeout(step, 230);
  });
  byId("pipeline-play").addEventListener("click", () => {
    stopPlayback();
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      progress = Infinity;
      pipelineOverride = 3;
      render();
      return;
    }
    progress = 0;
    pipelineOverride = 0;
    render();
    const tick = () => {
      if (pipelineOverride === 0) {
        pipelineOverride = 1;
      } else if (pipelineOverride === 1 && progress < maxSteps()) {
        progress += 1;
      } else if (pipelineOverride === 1) {
        pipelineOverride = 2;
      } else {
        pipelineOverride = 3;
      }
      render();
      playbackTimer = pipelineOverride < 3 ? window.setTimeout(tick, pipelineOverride === 2 ? 750 : 420) : null;
    };
    playbackTimer = window.setTimeout(tick, 650);
  });
  byId("download-case").addEventListener("click", () => {
    const output = {
      scope: "Selected captured synthetic reports plus precomputed complete-corpus comparison; not independently evaluated in this browser.",
      corpus: dataset.gate.corpus,
      fixture_manifest_sha256: dataset.gate.fixture_manifest_sha256,
      input_sha256: dataset.gate.input_sha256,
      source_files: dataset.source_files,
      case_id: selected.id, comparison: selected.comparison,
      reference: selected.reference.report, candidate: selected.candidate.report,
    };
    const blob = new Blob([JSON.stringify(output, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = el("a");
    anchor.href = url; anchor.download = "release-gate-" + selected.id + ".json";
    document.body.append(anchor); anchor.click(); anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 500);
  });
  document.querySelectorAll("[data-copy]").forEach((button) => {
    const copyLabel = button.textContent;
    button.addEventListener("click", async () => {
      const node = byId(button.dataset.copy);
      try {
        await navigator.clipboard.writeText(node.textContent);
        button.textContent = "Copied";
      } catch {
        const details = node.closest("details");
        if (details) details.open = true;
        const range = document.createRange();
        range.selectNodeContents(node);
        const selection = window.getSelection();
        selection.removeAllRanges(); selection.addRange(range);
        button.textContent = "Selected";
      }
      window.setTimeout(() => { button.textContent = copyLabel; }, 1800);
    });
  });
  render();
})();
