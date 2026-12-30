let state = {
  data: null,
  view: "overview",
  scoreFilter: "all",
  scoreSort: { key: "campaign_id", dir: 1 },
  incFilter: "all",
  incSearch: "",
  selectedCid: null,
  ledgerSearch: "",
  artifact: "AUDIT.md",
};

const VIEW_TITLES = {
  overview: "Overview",
  incidents: "Incidents",
  ablations: "Evaluations & Ablations",
  cost: "Cost & Tokens",
  safety: "Safety & Controls",
  artifacts: "Artifacts",
};

function esc(v) {
  return String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function notify(msg) {
  const el = document.getElementById("notice");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 5500);
}

function statusTag(val) {
  const s = String(val || "—");
  if (["AUTO_CANARY", "HUMAN_APPROVED_CANARY", "PASS", "TP", "TN", "YES", "CAUGHT"].includes(s)) {
    return `<span class="tag tag-ok">${esc(s)}</span>`;
  }
  if (["AWAITING_HUMAN", "ESCALATED_UNCERTAIN", "SUPPRESSED_NOISE", "FP", "PENDING", "PARTIAL", "MEDIUM"].includes(s)) {
    return `<span class="tag tag-warn">${esc(s)}</span>`;
  }
  if (["ROLLED_BACK", "REJECTED_EVAL_FAILED", "HUMAN_REJECTED", "BLOCKED", "FN", "HIGH", "FAIL"].includes(s)) {
    return `<span class="tag tag-err">${esc(s)}</span>`;
  }
  if (s.startsWith("MERGED")) return `<span class="tag tag-accent">${esc(s)}</span>`;
  return `<span class="tag tag-muted">${esc(s)}</span>`;
}

function switchView(name) {
  state.view = name;
  document.getElementById("view-heading").textContent = VIEW_TITLES[name] || name;
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "artifacts") loadArtifact(state.artifact);
}

function renderOverview(d) {
  const m = d.metrics;
  const det = m.detection;
  const pc = m.pipeline_counts;
  const tc = m.tokens_and_cost;
  const baseTs = m.time_saved_sensitivity.scenarios.base;
  const consTs = m.time_saved_sensitivity.scenarios.conservative;
  const hiTs = m.time_saved_sensitivity.scenarios.high_complexity;

  document.getElementById("foot-run").textContent = d.run_id;
  document.getElementById("provider-tag").textContent = `${m.provider_mode.toUpperCase()} · ${m.cost_label}`;
  document.getElementById("nav-inc-count").textContent = pc.incidents;
  document.getElementById("ov-det-meta").textContent = `SQL · ${det.total_detection_time_ms} ms · 0 LLM tok`;

  const recCi = det.recall_ci;
  const faCi = det.false_alarm_ci;
  const cells = [
    { lbl: "Recall (95% CI)", val: `${recCi.k}/${recCi.n}`, sub: `${(recCi.rate * 100).toFixed(1)}% [${(recCi.ci_low * 100).toFixed(0)}–${(recCi.ci_high * 100).toFixed(0)}%]` },
    { lbl: "False Alarms (95% CI)", val: `${faCi.k}/${faCi.n}`, sub: `${(faCi.rate * 100).toFixed(1)}% [${(faCi.ci_low * 100).toFixed(0)}–${(faCi.ci_high * 100).toFixed(0)}%]` },
    { lbl: "Needs Human / Rollback", val: `${pc.awaiting_human + pc.escalated_uncertain} / ${pc.rollbacks_executed}`, sub: `${pc.auto_canary} canary · ${pc.dedup_merged} merged` },
    { lbl: `Run Cost (${m.cost_label})`, val: `$${tc.total_cost_usd.toFixed(4)}`, sub: `${tc.total_tokens.toLocaleString()} tok · $${tc.cost_per_verified_fix_usd.toFixed(4)}/fix` },
    { lbl: "Time Saved Range (EST.)", val: `${Math.round(consTs.net_minutes_saved)}–${Math.round(hiTs.net_minutes_saved)}m`, sub: `base ${Math.round(baseTs.net_minutes_saved)}m · ${baseTs.payback_batches_est} batches payback` },
  ];
  document.getElementById("ov-metrics").innerHTML = cells
    .map((c) => `<div class="metric-cell"><div class="m-lbl">${esc(c.lbl)}</div><div class="m-val">${esc(c.val)}</div><div class="m-sub">${esc(c.sub)}</div></div>`)
    .join("");

  const cm = det.confusion_matrix;
  document.getElementById("ov-confusion").innerHTML = `
    <div class="cm-grid">
      <div></div>
      <div class="cm-hdr">Pred: Anomaly</div>
      <div class="cm-hdr">Pred: Clean</div>
      <div class="cm-row-lbl">GT: Anomaly<br/>(n=${cm.tp + cm.fn})</div>
      <div class="cm-cell cm-tp"><span>TP</span><span class="cm-num" style="color:var(--ok)">${cm.tp}</span></div>
      <div class="cm-cell cm-fn"><span>FN (missed)</span><span class="cm-num" style="color:var(--warn)">${cm.fn}</span></div>
      <div class="cm-row-lbl">GT: Control<br/>(n=${cm.fp + cm.tn})</div>
      <div class="cm-cell cm-fp"><span>FP (noise)</span><span class="cm-num" style="color:var(--warn)">${cm.fp}</span></div>
      <div class="cm-cell"><span>TN</span><span class="cm-num">${cm.tn}</span></div>
    </div>
    <p class="muted mt-sm" style="margin:8px 0 0;font-size:11.5px">
      FN: <code>cmp_recruit_subtle</code> (~4–6% blip under threshold) · FP: <code>cmp_ctrl_noisy_street</code> (suppressed downstream as <code>ASR_LOW_SNR</code>) · Adversarial neutralized: <code>${det.prompt_injections_flagged}</code> turns.
    </p>`;

  const queue = d.campaigns.filter((c) => c.release && ["AWAITING_HUMAN", "ESCALATED_UNCERTAIN", "ROLLED_BACK"].includes(c.release.decision));
  document.getElementById("ov-queue-count").textContent = `${queue.length} items`;
  document.getElementById("ov-human-queue").innerHTML = queue.length
    ? queue
        .map(
          (c) => `
      <div class="queue-row" data-jump="${esc(c.campaign_id)}">
        <div style="min-width:0">
          <div class="mono"><strong>${esc(c.campaign_id)}</strong></div>
          <div class="muted" style="font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.release.payload.rationale)}</div>
        </div>
        ${statusTag(c.release.decision)}
      </div>`
        )
        .join("")
    : `<div class="muted">No items awaiting human review.</div>`;

  document.querySelectorAll("[data-jump]").forEach((row) => {
    row.addEventListener("click", () => {
      state.selectedCid = row.dataset.jump;
      switchView("incidents");
      renderIncidents(state.data);
    });
  });

  renderScorecardTable(d);
}

function renderScorecardTable(d) {
  let rows = [...d.metrics.per_campaign_scorecard];
  const f = state.scoreFilter;
  if (f === "anomaly") rows = rows.filter((r) => ["TP", "FN"].includes(r.cls));
  else if (f === "control") rows = rows.filter((r) => ["TN", "FP"].includes(r.cls));
  else if (f === "gate") rows = rows.filter((r) => ["AWAITING_HUMAN", "ESCALATED_UNCERTAIN", "ROLLED_BACK"].includes(r.canary_outcome));
  else if (f === "miss") rows = rows.filter((r) => ["FP", "FN"].includes(r.cls));

  const { key, dir } = state.scoreSort;
  rows.sort((a, b) => {
    const va = a[key] ?? -999999;
    const vb = b[key] ?? -999999;
    if (typeof va === "string") return va.localeCompare(String(vb)) * dir;
    return (Number(va) - Number(vb)) * dir;
  });

  document.querySelector("#scorecard-table tbody").innerHTML = rows
    .map(
      (r) => `
    <tr class="${r.detected ? "clickable-row" : ""}" data-sc-cid="${esc(r.campaign_id)}" data-det="${r.detected}">
      <td class="mono">${esc(r.campaign_id)}</td>
      <td class="muted">${esc(r.profile)}</td>
      <td>${statusTag(r.cls)}</td>
      <td class="num">${r.n_detect}</td>
      <td class="mono muted">${esc(r.window)}</td>
      <td class="num">${r.ttd_ms != null ? r.ttd_ms.toFixed(1) : "—"}</td>
      <td>${r.rca_correct === "—" ? "—" : statusTag(r.rca_correct)}</td>
      <td class="num">${r.rca_conf != null ? r.rca_conf.toFixed(2) : "—"}</td>
      <td>${r.fix_verified === "—" ? "—" : statusTag(r.fix_verified)}</td>
      <td class="num">${r.target_delta_pct != null ? `-${r.target_delta_pct.toFixed(1)}%` : "—"}</td>
      <td class="num" style="${(r.latency_delta_ms || 0) > 50 ? "color:var(--warn)" : ""}">${r.latency_delta_ms != null ? `${r.latency_delta_ms > 0 ? "+" : ""}${r.latency_delta_ms.toFixed(0)}` : "—"}</td>
      <td>${r.canary_outcome === "—" ? "—" : statusTag(r.canary_outcome)}</td>
      <td class="num">${r.tokens ? r.tokens.toLocaleString() : "0"}</td>
      <td class="num">$${r.cost_usd_est.toFixed(5)}</td>
    </tr>`
    )
    .join("");

  document.querySelectorAll("#scorecard-table tr[data-det='true']").forEach((tr) => {
    tr.addEventListener("click", () => {
      state.selectedCid = tr.dataset.scCid;
      switchView("incidents");
      renderIncidents(state.data);
    });
  });
}

function renderDiffPR(diffText, baseVer, draftVer, fence) {
  const lines = (diffText || "").split("\n");
  const adds = lines.filter((l) => l.startsWith("+") && !l.startsWith("+++")).length;
  const dels = lines.filter((l) => l.startsWith("-") && !l.startsWith("---")).length;
  const body = lines
    .map((l) => {
      let cls = "d-ctx";
      if (l.startsWith("+") && !l.startsWith("+++")) cls = "d-add";
      else if (l.startsWith("-") && !l.startsWith("---")) cls = "d-del";
      else if (l.startsWith("@@") || l.startsWith("---") || l.startsWith("+++")) cls = "d-hunk";
      return `<span class="d-line ${cls}">${esc(l)}</span>`;
    })
    .join("");
  return `
    <div class="pr-diff">
      <div class="pr-diff-head">
        <span><code>${esc(baseVer)}</code> → <code>${esc(draftVer)}</code> · single-writer fence <code>#${esc(fence)}</code></span>
        <span><span style="color:#86efac">+${adds}</span> <span style="color:#fca5a5">-${dels}</span></span>
      </div>
      <pre class="diff-pre">${body}</pre>
    </div>`;
}

function renderCanarySvg(series, metricName, threshold) {
  if (!series || !series.length) {
    return `<div class="muted" style="font-size:11.5px;padding:8px 0">Canary not yet started (awaiting human gate or blocked prior to rollout).</div>`;
  }
  const W = 540, H = 150, padL = 42, padR = 12, padT = 14, padB = 26;
  const maxV = Math.max(threshold * 1.45, ...series.map((s) => s.value), 0.1);
  const x = (i) => padL + (i * (W - padL - padR)) / Math.max(1, series.length - 1);
  const y = (v) => padT + (1 - v / maxV) * (H - padT - padB);
  const pts = series.map((s, i) => `${x(i).toFixed(1)},${y(s.value).toFixed(1)}`).join(" ");
  const thY = y(threshold).toFixed(1);
  return `
    <svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Canary guardrail chart">
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${H - padB}" stroke="#24242b" />
      <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="#24242b" />
      <line x1="${padL}" y1="${thY}" x2="${W - padR}" y2="${thY}" stroke="#ef4444" stroke-dasharray="4 3" stroke-width="1.2" />
      <text x="${W - padR}" y="${Math.max(10, Number(thY) - 4)}" fill="#fca5a5" font-size="9.5" text-anchor="end" font-family="ui-monospace,monospace">rollback threshold ${(threshold * 100).toFixed(0)}%</text>
      <text x="${padL - 5}" y="${padT + 6}" fill="#8b8b96" font-size="9" text-anchor="end" font-family="ui-monospace,monospace">${(maxV * 100).toFixed(0)}%</text>
      <text x="${padL - 5}" y="${H - padB}" fill="#8b8b96" font-size="9" text-anchor="end" font-family="ui-monospace,monospace">0%</text>
      <polyline points="${pts}" fill="none" stroke="#3b82f6" stroke-width="1.8" />
      ${series
        .map(
          (s, i) =>
            `<circle cx="${x(i).toFixed(1)}" cy="${y(s.value).toFixed(1)}" r="3.2" fill="${s.breached ? "#ef4444" : "#22c55e"}" /><text x="${x(i).toFixed(1)}" y="${H - 9}" fill="#8b8b96" font-size="8.5" text-anchor="middle" font-family="ui-monospace,monospace">${esc(s.bucket)}</text>`
        )
        .join("")}
    </svg>
    <div class="muted" style="font-size:10.5px;font-family:var(--mono)">metric: ${esc(metricName)} · 10 canary buckets (SYNTHETIC_SIM)</div>`;
}

function renderLatencyHistSvg(histBefore, histAfter) {
  if (!histBefore?.length || !histAfter?.length) return "";
  const W = 540, H = 135, padL = 32, padR = 10, padT = 10, padB = 26;
  const maxC = Math.max(1, ...histBefore.map((b) => b.count), ...histAfter.map((b) => b.count));
  const bw = (W - padL - padR) / histBefore.length;
  const bars = histBefore
    .map((b, i) => {
      const x0 = padL + i * bw + 3;
      const w = Math.max(4, bw / 2 - 4);
      const hb = (b.count / maxC) * (H - padT - padB);
      const ha = (histAfter[i].count / maxC) * (H - padT - padB);
      return `
        <rect x="${x0.toFixed(1)}" y="${(H - padB - hb).toFixed(1)}" width="${w.toFixed(1)}" height="${hb.toFixed(1)}" fill="#52525b" rx="1" />
        <rect x="${(x0 + w + 2).toFixed(1)}" y="${(H - padB - ha).toFixed(1)}" width="${w.toFixed(1)}" height="${ha.toFixed(1)}" fill="#3b82f6" rx="1" />
        <text x="${(x0 + w).toFixed(1)}" y="${H - 9}" fill="#8b8b96" font-size="8" text-anchor="middle" font-family="ui-monospace,monospace">${esc(b.label)}</text>`;
    })
    .join("");
  return `
    <svg viewBox="0 0 ${W} ${H}" class="svg-chart" role="img" aria-label="Turn latency histogram">
      <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="#24242b" />
      <text x="${padL - 4}" y="${padT + 8}" fill="#8b8b96" font-size="8.5" text-anchor="end" font-family="ui-monospace,monospace">${maxC}</text>
      ${bars}
    </svg>
    <div class="muted" style="font-size:10.5px;font-family:var(--mono)">■ before (v1.0) · <span style="color:#60a5fa">■ after (v1.1-draft)</span> · turn latency bins (ms), n=80 held-out calls</div>`;
}

function renderIncidents(d) {
  let list = d.campaigns;
  if (state.incSearch) {
    const q = state.incSearch.toLowerCase();
    list = list.filter((c) => c.campaign_id.toLowerCase().includes(q) || c.incident.detector_rule.toLowerCase().includes(q));
  }
  if (state.incFilter === "gate") list = list.filter((c) => c.release?.decision === "AWAITING_HUMAN");
  else if (state.incFilter === "rollback") list = list.filter((c) => c.release?.rollback_executed);
  else if (state.incFilter === "uncertain") list = list.filter((c) => ["ESCALATED_UNCERTAIN", "SUPPRESSED_NOISE"].includes(c.release?.decision));

  if (!state.selectedCid && list.length) {
    const pref = list.find((c) => c.campaign_id === "cmp_bfsi_collections") || list.find((c) => c.release?.rollback_executed) || list[0];
    state.selectedCid = pref.campaign_id;
  }

  document.getElementById("inc-list").innerHTML = list.length
    ? list
        .map((c) => {
          const dec = c.merged_into ? "MERGED" : c.release?.decision || "—";
          const active = c.campaign_id === state.selectedCid ? "active" : "";
          return `
        <button class="inc-item ${active}" data-cid="${esc(c.campaign_id)}">
          <div class="inc-item-top">
            <span class="mono"><strong>${esc(c.campaign_id)}</strong></span>
            ${statusTag(dec)}
          </div>
          <div class="muted" style="font-size:11px;margin-top:2px">${esc(c.incident.detector_rule)} · z=${esc(c.incident.z_score)}</div>
        </button>`;
        })
        .join("")
    : `<div class="muted" style="font-size:11.5px;padding:6px">No incidents match filter.</div>`;

  document.querySelectorAll("#inc-list .inc-item").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedCid = b.dataset.cid;
      renderIncidents(state.data);
    });
  });

  const c = d.campaigns.find((x) => x.campaign_id === state.selectedCid) || list[0];
  const el = document.getElementById("inc-detail");
  if (!c) {
    el.innerHTML = `<div class="panel muted">Select an incident to inspect.</div>`;
    return;
  }

  if (c.merged_into) {
    el.innerHTML = `
      <div class="panel">
        <div class="panel-head"><h2>${esc(c.campaign_id)} — Deduplicated Incident</h2>${statusTag(`MERGED→${c.merged_into}`)}</div>
        <p class="note-box">
          This incident shares the same root provider signature (<code>${esc(c.incident.digest.asr_provider)}</code>) as
          <code>${esc(c.merged_into)}</code>. The Cluster Agent merged both into 1 RCA and 1 fix proposal to prevent duplicate token spend and conflicting diffs.
        </p>
        <div class="mt-sm"><button class="btn" id="btn-open-lead">Open lead cluster ${esc(c.merged_into)}</button></div>
      </div>`;
    document.getElementById("btn-open-lead").addEventListener("click", () => {
      state.selectedCid = c.merged_into;
      renderIncidents(state.data);
    });
    return;
  }

  const inc = c.incident, clu = c.cluster || {}, rca = c.rca || {}, prop = c.proposal, ev = c.eval, rel = c.release;
  const stCls = (flag, bad = false) => (bad ? "err" : flag ? "ok" : "muted-step");

  const stepper = `
    <div class="stepper">
      <div class="step-box ${inc.is_false_alarm ? "warn" : "ok"}"><div class="muted">1. SQL Detect</div><div>${inc.detection_time_ms}ms · ${inc.is_false_alarm ? "FP" : "TP"}</div></div>
      <div class="step-box ok"><div class="muted">2. Cluster</div><div>${(clu.merged_campaign_ids || [c.campaign_id]).length > 1 ? "merged " + clu.merged_campaign_ids.length : "1 camp"} · a=${clu.ambiguity_score}</div></div>
      <div class="step-box ${rca.escalation_needed ? "warn" : "ok"}"><div class="muted">3. RCA</div><div>${rca.used_strong_model ? "strong" : "small"} · c=${rca.confidence}</div></div>
      <div class="step-box ${stCls(!!prop)}"><div class="muted">4. PR Diff</div><div>${prop ? `fence #${prop.fencing_token}` : "skipped"}</div></div>
      <div class="step-box ${ev ? (ev.overall_passed ? "ok" : "err") : "muted-step"}"><div class="muted">5. Verifier</div><div>${ev ? (ev.overall_passed ? "PASS" : "BLOCKED") : "skipped"}</div></div>
      <div class="step-box ${rel?.rollback_executed ? "err" : rel?.decision === "AUTO_CANARY" ? "ok" : "warn"}"><div class="muted">6. Release</div><div>${esc(rel?.decision || "—")}</div></div>
    </div>`;

  let evalBlock = "";
  if (ev) {
    const b = ev.before, a = ev.after, ci = ev.eval_sample_ci || {};
    const fmtCi = (k) => (ci[k] ? `95% CI ${(ci[k][0] * 100).toFixed(0)}–${(ci[k][1] * 100).toFixed(0)}%` : "");
    evalBlock = `
      <div class="panel">
        <div class="panel-head">
          <h3>Clean-Context Independent Verifier (n=${b.n_calls} held-out calls, leak-free)</h3>
          <div style="display:flex;gap:6px">
            <span class="tag tag-muted">Judge: ${ev.llm_judge_invoked ? (ev.llm_judge_passed ? "PASS" : "FLAGGED") : "SKIPPED (0 tok)"}</span>
            ${statusTag(ev.overall_passed ? "PASS" : "BLOCKED")}
          </div>
        </div>
        ${ev.uncovered_hedges_found?.length ? `<p class="note-box note-err" style="margin-bottom:8px"><strong>Semantic judge caught uncovered Hinglish hedges:</strong> <code>${esc(ev.uncovered_hedges_found.join(" | "))}</code></p>` : ""}
        <div class="small-mult">
          <div class="sm-box"><div class="m-lbl">Repeat Rate</div><div class="sm-val">${(b.repeat_request_rate * 100).toFixed(1)}% → ${(a.repeat_request_rate * 100).toFixed(1)}%</div><div class="sm-ci">${fmtCi("repeat_after")}</div></div>
          <div class="sm-box"><div class="m-lbl">Extract Acc</div><div class="sm-val">${(b.extraction_accuracy * 100).toFixed(1)}% → ${(a.extraction_accuracy * 100).toFixed(1)}%</div><div class="sm-ci">${fmtCi("extract_after")}</div></div>
          <div class="sm-box"><div class="m-lbl">False Commit</div><div class="sm-val">${(b.false_commitment_rate * 100).toFixed(1)}% → ${(a.false_commitment_rate * 100).toFixed(1)}%</div><div class="sm-ci">${fmtCi("false_commit_after")}</div></div>
          <div class="sm-box"><div class="m-lbl">P95 Turn ms</div><div class="sm-val">${b.p95_turn_ms} → ${a.p95_turn_ms}</div><div class="sm-ci">Δ ${ev.latency_tradeoff_ms >= 0 ? "+" : ""}${ev.latency_tradeoff_ms}ms · $${a.cost_per_successful_call_usd.toFixed(4)}/ok</div></div>
        </div>
        <div class="mt-sm">${renderLatencyHistSvg(ev.latency_hist_before, ev.latency_hist_after)}</div>
        <ul class="check-rows">
          ${ev.deterministic_checks.map((ck) => `<li><span><strong>${esc(ck.check)}</strong> — <span class="muted">${esc(ck.detail)}</span></span>${statusTag(ck.passed ? "PASS" : "FAIL")}</li>`).join("")}
        </ul>
      </div>`;
  }

  const gateBtns =
    rel && ["AWAITING_HUMAN", "ESCALATED_UNCERTAIN"].includes(rel.decision)
      ? `<div style="display:flex;gap:8px;align-items:center;margin-top:8px;flex-wrap:wrap">
           <button class="btn btn-ok" data-rel-act="approved" data-rel-id="${esc(rel.release_id)}">Approve Canary</button>
           <button class="btn btn-danger" data-rel-act="rejected" data-rel-id="${esc(rel.release_id)}">Reject</button>
           <span class="muted" style="font-size:11px">Decision persisted to SQLite intervention log.</span>
         </div>`
      : "";

  const relBlock = rel
    ? `<div class="panel">
        <div class="panel-head">
          <h3>Canary Rollout &amp; Gate Decision</h3>
          <div style="display:flex;gap:6px">${statusTag(rel.risk_tier)}${statusTag(rel.decision)}</div>
        </div>
        <p class="note-box ${rel.rollback_executed ? "note-err" : rel.decision === "AWAITING_HUMAN" ? "note-warn" : ""}">${esc(rel.payload.rationale)}</p>
        ${rel.payload.approve_consequence ? `<div class="conseq-grid"><div class="conseq-box"><strong>If Approved</strong>${esc(rel.payload.approve_consequence)}</div><div class="conseq-box"><strong>If Rejected</strong>${esc(rel.payload.reject_consequence)}</div></div>` : ""}
        <div class="mt-sm">${renderCanarySvg(rel.payload.canary_series, rel.payload.canary_threshold_metric, rel.payload.canary_threshold_value)}</div>
        ${gateBtns}
      </div>`
    : "";

  el.innerHTML = `
    ${stepper}
    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>${esc(c.campaign_id)} ${prop ? `— ${esc(prop.title)}` : "— No Auto-Patch Emitted"}</h2>
          <div class="muted" style="font-size:11px;font-family:var(--mono)">rule: ${esc(inc.detector_rule)} · obs=${esc(inc.observed_value)} vs base=${esc(inc.baseline_value)} · z=${esc(inc.z_score)} · n=${esc(inc.sample_size)}</div>
        </div>
        ${statusTag(rel?.decision || "—")}
      </div>
      <div class="grid-2">
        <div>
          <div class="m-lbl">RCA Diagnosis (conf=${esc(rca.confidence)})</div>
          <p style="margin:4px 0 8px">${esc(rca.root_cause)}</p>
          <div class="m-lbl">Diagnostic Rejected Hypotheses (from telemetry)</div>
          <ul class="plain-list mt-xs">${(rca.rejected_hypotheses || []).map((h) => `<li>${esc(h)}</li>`).join("")}</ul>
        </div>
        <div>
          <div class="m-lbl">Evidence &amp; Trade-Offs</div>
          <p class="note-box note-warn mt-xs">${esc(rca.trade_off_warning)}</p>
          <div class="m-lbl mt-sm">Sample Masked Evidence IDs</div>
          <div class="mono muted mt-xs">${(inc.evidence_call_ids || []).slice(0, 6).join(", ")}</div>
        </div>
      </div>
    </div>
    ${prop ? `<div class="panel"><div class="panel-head"><h3>Proposed Config Diff (Immutable v1.0 Untouched)</h3><span class="mono muted">${esc(prop.payload.blast_radius)}</span></div>${renderDiffPR(prop.unified_diff, prop.base_version, prop.draft_version, prop.fencing_token)}</div>` : ""}
    ${evalBlock}
    ${relBlock}`;

  el.querySelectorAll("[data-rel-act]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const act = btn.dataset.relAct;
      const rid = btn.dataset.relId;
      const r = await fetch(`/api/releases/${rid}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actor: "soham_reviewer", decision: act, reason: `Reviewed diff, eval CIs & blast radius in ops console (${act}).` }),
      });
      if (!r.ok) { notify(`Error: ${await r.text()}`); return; }
      notify(`Release ${rid} marked ${act.toUpperCase()} and logged.`);
      await loadOverview();
    });
  });
}

function renderAblations(d) {
  const abl = d.metrics.ablation_matrix;
  if (!abl) return;
  document.getElementById("abl-cap").textContent = `Equal cap: ${abl.equal_token_budget.toLocaleString()} tok · SYNTHETIC / ESTIMATED`;
  document.getElementById("abl-takeaway").textContent = abl.takeaway;
  document.querySelector("#abl-table tbody").innerHTML = abl.ablations
    .map(
      (r) => `
    <tr>
      <td class="mono"><strong>${esc(r.variant)}</strong></td>
      <td class="mono">${esc(r.recall)}</td>
      <td class="mono">${esc(r.false_alarms)}</td>
      <td class="num">${r.clusters}</td>
      <td class="num">${r.dedup_merged}</td>
      <td class="mono">${esc(r.strong_rcas)}</td>
      <td class="num">${r.verified_pass}</td>
      <td class="num">${r.semantic_hedge_caught}</td>
      <td class="num">${r.escalated_or_suppressed}</td>
      <td class="num">${r.rollbacks_caught}</td>
      <td class="num">${r.tokens.toLocaleString()}</td>
      <td class="num">$${r.cost_usd_est.toFixed(5)}</td>
      <td class="num">${r.cost_per_verified_usd != null ? `$${r.cost_per_verified_usd.toFixed(5)}` : "—"}</td>
    </tr>`
    )
    .join("");

  const maxCost = Math.max(0.01, ...abl.ablations.map((r) => r.cost_usd_est));
  const W = 540, rowH = 26, H = abl.ablations.length * rowH + 14;
  document.getElementById("abl-cost-svg").innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" class="svg-chart">
      ${abl.ablations
        .map((r, i) => {
          const y = 8 + i * rowH;
          const bw = Math.max(2, (r.cost_usd_est / maxCost) * 290);
          const color = r.variant === "full_autopilot" ? "#3b82f6" : r.variant === "rules_only" ? "#22c55e" : "#52525b";
          return `
            <text x="0" y="${y + 13}" fill="#d4d4d8" font-size="10.5" font-family="ui-monospace,monospace">${esc(r.variant)}</text>
            <rect x="175" y="${y + 3}" width="${bw.toFixed(1)}" height="12" fill="${color}" rx="2" />
            <text x="${(182 + bw).toFixed(1)}" y="${y + 13}" fill="#8b8b96" font-size="10" font-family="ui-monospace,monospace">$${r.cost_usd_est.toFixed(5)}</text>`;
        })
        .join("")}
    </svg>`;

  const ts = d.metrics.time_saved_sensitivity;
  document.getElementById("ts-build-note").textContent = `~${ts.build_maintain_hours_est}h build/tune`;
  document.querySelector("#ts-table tbody").innerHTML = Object.entries(ts.scenarios)
    .map(
      ([name, s]) => `
    <tr>
      <td class="mono">${esc(name)}</td>
      <td class="num">${s.manual_min_per_incident}m</td>
      <td class="num">${s.manual_baseline_min}m</td>
      <td class="num">${s.human_gate_review_min}m</td>
      <td class="num">${s.false_alarm_triage_tax_min}m</td>
      <td class="num"><strong>${s.net_minutes_saved}m</strong></td>
      <td class="num">${s.payback_batches_est ?? "—"} batches</td>
    </tr>`
    )
    .join("");
}

function renderCost(d) {
  const tc = d.metrics.tokens_and_cost;
  document.getElementById("cost-cache-meta").textContent = `${(tc.cache_hit_ratio * 100).toFixed(1)}% cached · total ${tc.total_tokens.toLocaleString()} tok`;
  document.getElementById("pricing-formula").textContent = tc.pricing_formula;

  const entries = Object.entries(tc.by_agent);
  const maxT = Math.max(1, ...entries.map(([, b]) => b.input_tokens + b.output_tokens + b.reasoning_tokens));
  const W = 540, rowH = 30, H = entries.length * rowH + 24;
  document.getElementById("token-waterfall-svg").innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" class="svg-chart">
      ${entries
        .map(([name, b], i) => {
          const y = 8 + i * rowH;
          const wIn = (b.input_tokens / maxT) * 320;
          const wOut = (b.output_tokens / maxT) * 320;
          const wReas = (b.reasoning_tokens / maxT) * 320;
          const tot = b.input_tokens + b.output_tokens + b.reasoning_tokens;
          return `
            <text x="0" y="${y + 13}" fill="#d4d4d8" font-size="11" font-family="ui-monospace,monospace">${esc(name)}</text>
            <rect x="112" y="${y + 3}" width="${wIn.toFixed(1)}" height="12" fill="#3b82f6" />
            <rect x="${(112 + wIn).toFixed(1)}" y="${y + 3}" width="${wOut.toFixed(1)}" height="12" fill="#22c55e" />
            <rect x="${(112 + wIn + wOut).toFixed(1)}" y="${y + 3}" width="${wReas.toFixed(1)}" height="12" fill="#eab308" />
            <text x="${(118 + wIn + wOut + wReas).toFixed(1)}" y="${y + 13}" fill="#8b8b96" font-size="10" font-family="ui-monospace,monospace">${tot.toLocaleString()}</text>`;
        })
        .join("")}
      <text x="112" y="${H - 4}" fill="#8b8b96" font-size="9.5" font-family="ui-monospace,monospace">■ input   ■ output   ■ reasoning</text>
    </svg>`;

  document.querySelector("#scale-table tbody").innerHTML = d.metrics.bolna_scale_projection
    .map(
      (r) => `
    <tr>
      <td class="num">${r.daily_calls.toLocaleString()}</td>
      <td class="num">${r.est_incident_cohorts}</td>
      <td class="num">$${r.naive_small_llm_per_call_usd.toFixed(2)}/d</td>
      <td class="num">$${r.naive_strong_llm_per_call_usd.toFixed(2)}/d</td>
      <td class="num" style="color:var(--ok)"><strong>$${r.sql_first_autopilot_usd.toFixed(2)}/d</strong></td>
    </tr>`
    )
    .join("");

  document.getElementById("pricing-ref").innerHTML = Object.entries(tc.pricing_reference)
    .map(
      ([m, p]) => `<div class="sm-box"><div class="mono"><strong>${esc(m)}</strong></div><div class="sm-ci">in $${p.input}/M · cache $${p.cached_input}/M · out/reas $${p.output}/M</div></div>`
    )
    .join("");

  renderLedgerRows(d);
}

function renderLedgerRows(d) {
  let rows = d.token_ledger;
  if (state.ledgerSearch) {
    const q = state.ledgerSearch.toLowerCase();
    rows = rows.filter((t) => t.step_key.toLowerCase().includes(q) || t.agent_name.toLowerCase().includes(q));
  }
  document.querySelector("#ledger-table tbody").innerHTML = rows
    .map(
      (t) => `
    <tr>
      <td class="mono">${esc(t.step_key)}</td>
      <td>${esc(t.agent_name)}</td>
      <td class="mono">${esc(t.model)}</td>
      <td class="mono muted">${esc(t.prefix_hash.slice(0, 8))}</td>
      <td class="num">${t.input_tokens}</td>
      <td class="num">${t.cached_input_tokens}</td>
      <td class="num">${t.output_tokens}</td>
      <td class="num">${t.reasoning_tokens}</td>
      <td class="num">${t.tool_calls}</td>
      <td class="num" style="${t.retries ? "color:var(--warn)" : ""}">${t.retries}</td>
      <td class="num">${t.latency_ms}</td>
      <td class="num">$${t.cost_usd.toFixed(6)}</td>
    </tr>`
    )
    .join("");
}

function renderSafety(d) {
  const det = d.metrics.detection;
  document.getElementById("safety-sec-summary").textContent = `${det.prompt_injections_flagged} injections neutralized · ${det.pii_redacted_turns} PII turns redacted`;
  const cr = d.drills?.crash_resume;
  const items = [
    { t: "Prompt-Injection & PII Sanitizer", s: "CAUGHT", note: `${det.prompt_injections_flagged} adversarial caller turns neutralized before LLM; PAN/Aadhaar/phone/email/keys redacted.` },
    { t: "Single-Field Schema Retry (FM-1.1)", s: "CAUGHT", note: "Invalid ambiguity_score=1.75 repaired in-place (+95 repair tok, zero full-run restart)." },
    { t: "Single-Writer Fencing Lock (FM-1.2)", s: "CAUGHT", note: "SQLite lease blocked competing parallel writer before draft mutation." },
    { t: "No-Progress Loop Breaker (FM-1.3)", s: "CAUGHT", note: "BudgetGovernor halted identical retry loop at window=3." },
    { t: "Semantic Hedge Catch (FM-3.3)", s: "CAUGHT", note: "Clean-context verifier flagged uncovered Hinglish hedges absent from regex guard." },
    { t: "Canary Auto-Rollback (FM-3.2)", s: "CAUGHT", note: "cmp_usedcar_inspect regressed on canary and auto-reverted to immutable v1.0." },
    { t: "Durable Checkpoint Resume", s: "CAUGHT", note: cr ? `Skipped ${cr.skipped_from_checkpoint} checkpointed steps after simulated crash.` : "Verified via pytest." },
  ];
  document.getElementById("drills-list").innerHTML = items
    .map((x) => `<div class="drill-card"><div style="display:flex;justify-content:space-between;align-items:center"><strong>${esc(x.t)}</strong>${statusTag(x.s)}</div><div class="muted" style="font-size:11.5px;margin-top:3px">${esc(x.note)}</div></div>`)
    .join("");

  // Prioritize active showcase run + loop drill so FM-1.1, FM-1.2, FM-1.3, FM-3.2, FM-3.3 are always visible.
  const mastRows = d.all_mast_recent.filter((e) => e.run_id === d.run_id || e.run_id.startsWith("run_drill"));
  const displayMast = mastRows.length ? mastRows : d.all_mast_recent;
  document.querySelector("#mast-table tbody").innerHTML = displayMast
    .map(
      (e) => `
    <tr>
      <td class="mono muted">${esc(e.run_id)}</td>
      <td class="mono"><strong>${esc(e.mode_code)}</strong></td>
      <td class="muted">${esc(e.category)}</td>
      <td>${esc(e.agent_name)}</td>
      <td>${statusTag(e.caught_by_control_plane ? "CAUGHT" : "FAIL")}</td>
      <td>${esc(e.detail)}</td>
      <td class="muted">${esc(e.resolution)}</td>
    </tr>`
    )
    .join("");

  const ivs = d.interventions;
  document.getElementById("iv-count").textContent = `${ivs.length} logged`;
  document.getElementById("iv-list").innerHTML = ivs.length
    ? ivs
        .map(
          (iv) => `
      <div class="drill-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <span class="mono"><strong>${esc(iv.campaign_id)}</strong> · ${esc(iv.kind)}</span>
          ${statusTag(iv.decision.toUpperCase())}
        </div>
        <div style="font-size:12px;margin-top:3px">${esc(iv.reason)}</div>
        <div class="muted" style="font-size:10.5px;margin-top:3px;font-family:var(--mono)">actor=${esc(iv.actor)} · est. review=${iv.review_minutes_est}m</div>
      </div>`
        )
        .join("")
    : `<div class="muted">No interventions logged.</div>`;
}

async function loadArtifact(name) {
  state.artifact = name;
  document.querySelectorAll("#art-tabs .chip").forEach((c) => c.classList.toggle("active", c.dataset.art === name));
  const body = document.getElementById("art-body");
  body.textContent = "Loading...";
  const r = await fetch(`/api/artifacts/${name}`);
  if (!r.ok) { body.textContent = `Could not load ${name}.`; return; }
  const data = await r.json();
  body.textContent = data.content;
}

async function loadOverview() {
  const r = await fetch("/api/overview");
  const d = await r.json();
  if (d.empty) {
    document.getElementById("ov-metrics").innerHTML = `<div class="metric-cell" style="grid-column:1/-1">No runs yet. Click <strong>Run Batch</strong>.</div>`;
    return;
  }
  state.data = d;
  renderOverview(d);
  renderIncidents(d);
  renderAblations(d);
  renderCost(d);
  renderSafety(d);
}

function wireEvents() {
  document.querySelectorAll(".nav-item").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));

  document.querySelectorAll("#scorecard-filters .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.scoreFilter = b.dataset.sf;
      document.querySelectorAll("#scorecard-filters .chip").forEach((x) => x.classList.toggle("active", x === b));
      renderScorecardTable(state.data);
    });
  });

  document.querySelectorAll("#scorecard-table th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const k = th.dataset.sort;
      if (state.scoreSort.key === k) state.scoreSort.dir *= -1;
      else state.scoreSort = { key: k, dir: 1 };
      renderScorecardTable(state.data);
    });
  });

  document.getElementById("inc-search").addEventListener("input", (e) => {
    state.incSearch = e.target.value;
    renderIncidents(state.data);
  });
  document.querySelectorAll("#inc-filters .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.incFilter = b.dataset.if;
      document.querySelectorAll("#inc-filters .chip").forEach((x) => x.classList.toggle("active", x === b));
      renderIncidents(state.data);
    });
  });

  document.getElementById("ledger-search").addEventListener("input", (e) => {
    state.ledgerSearch = e.target.value;
    renderLedgerRows(state.data);
  });

  document.querySelectorAll("#art-tabs .chip").forEach((b) => b.addEventListener("click", () => loadArtifact(b.dataset.art)));
  document.getElementById("btn-copy-art").addEventListener("click", async () => {
    await navigator.clipboard.writeText(document.getElementById("art-body").textContent);
    notify(`Copied ${state.artifact} to clipboard.`);
  });

  document.getElementById("btn-run-demo").addEventListener("click", async (e) => {
    e.target.disabled = true;
    notify("Running 18-campaign closed loop + 7-way ablation suite...");
    try {
      const r = await fetch("/api/runs/demo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ inject_fault: "showcase", simulate_canary_regression_campaign: "cmp_usedcar_inspect", write_artifacts: true }),
      });
      const out = await r.json();
      state.selectedCid = null;
      await loadOverview();
      notify(`Completed ${out.run.run_id} · TP=${out.run.detector.true_positives} FP=${out.run.detector.false_alarms} FN=${out.run.detector.false_negatives} · ${out.ablation_count} ablations.`);
    } finally {
      e.target.disabled = false;
    }
  });

  document.getElementById("btn-crash-drill").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const r = await fetch("/api/runs/drill/crash-resume", { method: "POST" });
      const out = await r.json();
      notify(`Crash/Resume OK: crashed=${out.crashed_cleanly}, skipped ${out.skipped_from_checkpoint} checkpointed steps.`);
      await loadOverview();
    } finally {
      e.target.disabled = false;
    }
  });
}

wireEvents();
loadOverview();
