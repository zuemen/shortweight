/* Shortweight demo: reads precomputed report JSON (reports/*.json) and the local registry export (registry.json).
   Every number on screen comes from those files; nothing is hard-coded here. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const state = { index: [], registry: null, cache: {}, timers: [] };

  const fmt = (n, d = 2) =>
    n === null || n === undefined ? "Unknown" : Number(n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: 0 });
  const short = (a) => (a ? esc(`${String(a).slice(0, 6)}…${String(a).slice(-4)}`) : "");
  const num = (v) => esc(Number(v));
  const httpsHref = (u) => (/^https:\/\//i.test(String(u ?? "")) ? esc(u) : null);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const st = (s) => `<span class="st st-${esc(s)}">${esc(s)}</span>`;
  const stem = (f) => f.replace(/\.json$/, "");
  const sleep = (ms) => new Promise((r) => state.timers.push(setTimeout(r, ms)));
  const clearTimers = () => { state.timers.forEach(clearTimeout); state.timers = []; };

  async function getJSON(url) {
    if (state.cache[url]) return state.cache[url];
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return (state.cache[url] = await r.json());
  }

  // ---------------------------------------------------------------- routing
  function route() {
    clearTimers();
    const h = location.hash.replace(/^#/, "") || "check";
    const [view, arg] = h.split("/");
    const v = ["check", "report", "registry"].includes(view) ? view : "check";
    document.querySelectorAll(".view").forEach((el) => (el.hidden = el.id !== `view-${v}`));
    document.querySelectorAll(".tabs a").forEach((a) => { if (a.dataset.tab !== v) a.removeAttribute("aria-current"); else a.setAttribute("aria-current", "page"); });
    if (v === "report") renderReport(arg || defaultReport());
    if (v === "registry") renderRegistry(arg);
    if (v === "check") setTag(null);
  }
  const defaultReport = () => {
    const nv = state.index.filter((r) => r.violated > 0).pop() || state.index[0];
    return nv ? stem(nv.file) : "";
  };
  function setTag(block) {
    $("#simTag").textContent = block ? `LOCAL FORK SIMULATION · block ${block}` : "LOCAL FORK SIMULATION";
  }

  // ---------------------------------------------------------------- check
  function reportsFor(addr) {
    const a = (addr || "").trim().toLowerCase();
    return state.index.filter((r) => r.token.toLowerCase() === a);
  }
  function updateMeta() {
    const list = reportsFor($("#addr").value);
    const sel = $("#blockSel");
    sel.innerHTML = list.map((r) => `<option value="${esc(stem(r.file))}">${num(r.forkBlock)}</option>`).join("");
    sel.disabled = list.length === 0;
    const v = $("#addr").value.trim();
    if (list.length) {
      const r = list[list.length - 1];
      sel.value = stem(r.file);
      $("#addrMeta").textContent = `${r.tokenSymbol} · chain 4663 · fork block ${Number(r.forkBlock)}`;
    } else {
      $("#addrMeta").textContent = /^0x[0-9a-fA-F]{40}$/.test(v) ? "Not in the precomputed list" : "";
    }
  }
  async function runCheck(e) {
    e.preventDefault();
    clearTimers();
    const addr = $("#addr").value.trim();
    const list = reportsFor(addr);
    $("#notPre").hidden = true;
    $("#runArea").hidden = true;
    if (!list.length) {
      $("#notPreCmd").textContent =
        `python -I tools/make_config.py ${addr || "<token address>"} TOKEN\n` +
        `SW_CONFIG=config/TOKEN.json forge test --match-test test_fork_check \\\n  --fork-url https://rpc.mainnet.chain.robinhood.com -vv\n` +
        `python -I tools/build_report.py out-reports/TOKEN-<block>.raw.json`;
      $("#notPre").hidden = false;
      return;
    }
    const id = $("#blockSel").value || stem(list[list.length - 1].file);
    const rep = await getJSON(`reports/${id}.json`);
    setTag(rep.forkBlock);
    $("#precomputed").textContent = `Precomputed on fork block ${Number(rep.forkBlock)} (${rep.forkTimestampUtc.replace("T", " ").replace("Z", " UTC")}) . Playing stored results; the fork is not re-run here.`;
    const ol = $("#runList");
    ol.innerHTML = rep.results
      .map((r) => `<li><span class="id">${esc(r.id)}</span><span>${esc(r.title)}</span><span class="res">${st("RUN").replace(">RUN<", ">Running…<")}</span></li>`)
      .join("");
    $("#runArea").hidden = false;
    $("#runDone").hidden = true;
    const items = [...ol.children];
    for (let i = 0; i < items.length; i++) {
      if (!reduced) await sleep(380);
      $(".res", items[i]).innerHTML = st(rep.results[i].status);
    }
    $("#openReport").href = `#report/${id}`;
    $("#runDone").hidden = false;
  }

  // ---------------------------------------------------------------- report
  async function renderReport(id) {
    const host = $("#reportBody");
    if (!id) { host.innerHTML = "<p>No report selected.</p>"; return; }
    let rep;
    try { rep = await getJSON(`reports/${id}.json`); } catch (err) { host.innerHTML = `<p>Report not found: ${esc(id)}</p>`; return; }
    setTag(rep.forkBlock);
    const sym = esc(rep.tokenSymbol);
    const unk = (v, why) => (v === null || v === undefined ? `<span class="st st-UNKNOWN">UNKNOWN</span>` : v);
    const srcOf = (field) => rep.sources.filter((s) => s.field.includes(field)).map((s) => `${s.source}${s.date ? ` (${s.date})` : ""}`).join("; ");

    host.innerHTML = `
      <div class="rep-head">
        <h1>${sym}: pre-listing check against Morpho Blue's token assumptions</h1>
        <p class="sub">Results from a local fork; no mainnet transactions were sent.</p>
        <p class="sub mono">Token <button class="addr-copy" data-copy="${esc(rep.token)}" title="Copy full address">${short(rep.token)}</button>
          · Chain ${num(rep.chainId)} · Fork block ${num(rep.forkBlock)} · ${esc(rep.forkTimestampUtc.replace("T", " ").replace("Z", " UTC"))} · ${esc(rep.reportId)}</p>
      </div>

      <div class="verdict" aria-live="polite">
        <div><div class="k">Assumptions violated</div>
          <div class="v ${rep.violated ? "fail" : ""}">${num(rep.violated)} <small>/ ${num(rep.assumptionsTotal)}</small></div>
          <div class="n">fork block ${num(rep.forkBlock)}</div></div>
        <div><div class="k">Positions paid less than owed <button class="info" data-info="pos" aria-label="Source of position counts">ⓘ</button></div>
          <div class="v ${rep.positionsStuck ? "fail" : ""}">${rep.positionsStuck == null ? "Unknown" : num(rep.positionsStuck)} <small>/ ${rep.positionsTotal == null ? "?" : num(rep.positionsTotal)}</small></div>
          <div class="n">${rep.burnPct !== null ? `issuer burn of ${fmt(rep.burnPct)}% (scenario), smallest withdraw first${rep.replay && rep.replay.positionsShortLargestFirst != null ? `; ${num(rep.replay.positionsShortLargestFirst)} if the largest go first` : ""}` : "no burn function found"}</div>
          <div class="n" id="info-pos" hidden>${esc(srcOf("positions"))}</div></div>
        <div><div class="k">Shortfall</div>
          <div class="v ${rep.shortfall ? "fail" : ""}">${rep.shortfallUsdg != null ? `${fmt(rep.shortfallUsdg, 0)} <small>USDG</small>` : `<small>${rep.burnPct === null ? "Not applicable" : "Unknown"}</small>`}</div>
          <div class="n">${rep.shortfall != null ? `${fmt(rep.shortfall)} ${sym} missing after a ${fmt(rep.burnPct)}% burn (scenario)` : rep.burnPct === null ? "no burn function found" : ""}</div></div>
      </div>

      <h2>Assumptions</h2>
      <p class="section-note">Morpho Blue lists these as assumptions it relies on; A5 and A6 come from the issuer's documents. FAIL = the token breaks the written assumption on this fork. WARN = the capability exists but is not in use.</p>
      <div>${rep.results.map((r) => `
        <details class="asm" ${r.status === "FAIL" ? "open" : ""}>
          <summary><span class="id">${esc(r.id)}</span><span>${esc(r.title)}</span>${st(r.status)}</summary>
          <div class="body">
            <blockquote>“${esc(r.quote)}” ${httpsHref(r.source) ? `<a href="${httpsHref(r.source)}">${esc(r.sourceLabel)}</a>` : esc(r.sourceLabel)}</blockquote>
            ${r.quoteNote ? `<p class="why">${esc(r.quoteNote)}</p>` : ""}
            ${r.evidence ? `<p class="ev">${esc(r.evidence)}</p>` : ""}
            ${r.reason ? `<p class="why">${esc(r.reason)}</p>` : ""}
          </div>
        </details>`).join("")}
      </div>
      ${rep.burnerRoleHolders ? `<p class="section-note">BURNER_ROLE holders on the fork: ${num(rep.burnerRoleHolders)}. Each address is tried once as the caller. Role-holder list hash ${short(rep.roleHoldersHash)} is stored with the check; once a checker attests a different list hash for this token, this check is no longer fresh.</p>` : ""}

      <h2>Withdrawal replay</h2>
      <p class="section-note">Scenario: a role holder burns from Morpho's balance on the fork.</p>
      ${shortfallTable(rep)}
      <div id="replay"></div>

      <h2>Limits, if a market is opened anyway</h2>
      <div class="recs">
        <div class="rec"><div class="k label">What-if supply cap (example inputs)</div>
          <div class="rv">${rep.supplyCapUsdg !== null ? `${fmt(rep.supplyCapUsdg)} USDG` : "Unknown"}</div>
          <div class="f">${rep.supplyCapUsdg !== null ? `${esc(rep.supplyCapFormula)}<br>Q_risk × P = ${fmt(Number(rep.supplyCapInputs.Q_riskTimesP) / 1e6)} USDG · B_aff = ${fmt(Number(rep.supplyCapInputs.B_aff) / 1e6)} USDG · S_aff = ${fmt(Number(rep.supplyCapInputs.S_aff) / 1e6)} USDG · k ≈ ${fmt(rep.supplyCapInputs.k, 4)} · b = ${esc(rep.assumptionValues.b)} · A = ${fmt(rep.assumptionValues.aUsdg)} USDG (user input)` : esc(rep.supplyCapReason)}</div>
          ${capBasisNote(rep)}</div>
        <div class="rec"><div class="k label">Max LLTV for a new market</div>
          <div class="rv">${rep.maxLtvPct !== null ? `${fmt(rep.maxLtvPct)}%` : "Unknown"}</div>
          <div class="f">${rep.maxLtvPct !== null ? `${esc(rep.maxLtvFormula)}<br>E = enabled on Morpho: ${esc(rep.lltvEnabledPct.join(", "))} · current market ${fmt(rep.currentLltvPct)}%` : esc(rep.maxLtvReason)}</div></div>
        ${rep.collateralUsd !== null ? `<div class="rec"><div class="k label">Held by Morpho <button class="info" data-info="usd" aria-label="Source">ⓘ</button></div>
          <div class="rv">≈ ${fmt(rep.holderBalance)} ${sym} · ≈ ${fmt(rep.collateralUsd, 0)} USD <span class="label">est.</span></div>
          <div class="f" id="info-usd" hidden>${esc(srcOf("collateralUsd"))}; 1 USDG treated as 1 USD</div></div>` : ""}
        ${rep.guardDemo ? `<div class="rec"><div class="k label">Guarded market creation (on the fork)</div>
          <div class="rv">${rep.guardDemo.created ? "Created" : "Blocked"}</div>
          <div class="f">GuardedMarketCreator → Morpho createMarket for ${sym} at ${fmt(Number(rep.guardDemo.lltvTried) / 1e16)}% LLTV: ${esc(rep.guardDemo.result)}</div></div>` : ""}
      </div>

      <h2>Limitations and assumptions</h2>
      <ul class="limits">${rep.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}
        <li>Scenario values: x = ${esc(rep.assumptionValues.x)}, b = ${esc(rep.assumptionValues.b)}, A = ${esc(rep.assumptionValues.aUsdg)} USDG. ${esc(rep.assumptionValues.status)}.</li></ul>

      <h2>Sources</h2>
      <div class="tbl-wrap"><table class="sources"><thead><tr><th>Field</th><th>Source</th><th>Date</th></tr></thead>
        <tbody>${rep.sources.map((s) => `<tr><td>${esc(s.field)}</td><td>${esc(s.source)}</td><td class="mono">${esc(s.date || "—")}</td></tr>`).join("")}</tbody></table></div>
      <p class="section-note mono">Report hash (SHA-256) ${esc(rep.reportHash)}</p>

      <div class="write">
        ${rep.registryTx
          ? `<a class="btn btn-primary" href="#registry/${esc(rep.reportHash)}">View registry record</a>
        <p class="section-note">Recorded on ${esc(rep.registryTx.network)} · registry ${short(rep.registryTx.registry)} · tx <span class="mono">${short(rep.registryTx.txHash)}</span></p>`
          : `<p class="section-note">Not recorded in a registry yet.</p>`}
      </div>`;

    host.querySelectorAll("[data-copy]").forEach((b) =>
      b.addEventListener("click", () => navigator.clipboard?.writeText(b.dataset.copy).then(() => (b.textContent = "copied"), () => {})));
    host.querySelectorAll("[data-info]").forEach((b) => b.addEventListener("click", () => { const el = $(`#info-${b.dataset.info}`); el.hidden = !el.hidden; }));
    renderReplay(rep, rep.replay);
  }

  const BASIS_LABEL = { stuck_ledger: "Q_risk = collateral of positions that cannot withdraw", ledger_gap: "Q_risk = tokens missing after the burn (shortfall)" };

  // Shortfall per burn scenario: everything Morpho owes in this token minus its balance after the burn, independent of withdrawal order
  function shortfallTable(rep) {
    if (!rep.replays || !rep.replays.length) return "";
    const sym = esc(rep.tokenSymbol);
    const rows = rep.replays.map((r) => `<tr><td class="mono">${fmt(r.burnPct)}%</td><td class="mono">${num(r.positionsStuck)} / ${num(r.positionsTotal)}</td>
      <td class="mono">${fmt(r.shortfall, 6)} ${sym}</td><td class="mono">${r.shortfallUsdg == null ? "Unknown" : `${fmt(r.shortfallUsdg)} USDG`}</td></tr>`).join("");
    return `<div class="tbl-wrap"><table class="shortfall"><thead><tr><th>Burn</th><th>Positions paid less</th><th>Shortfall</th><th>Shortfall (USDG)</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="section-note">Shortfall = what Morpho owes minus its balance after the burn. It owes collateral back to borrowers${rep.lendingOwed ? ` and ${fmt(rep.lendingOwed)} ${sym} to people who supplied it to lend` : ""}. When the shortfall is above zero, whoever withdraws last is paid less than they are owed. The order of withdrawals decides who that is, not how much is missing. The replay withdraws collateral only, so a small shortfall can fall on lenders and leave every position whole. USDG values use the market oracle price.</p>`;
  }

  // Which term set V_risk, and the cap under the other Q_risk basis (comparison only)
  function capBasisNote(rep) {
    const by = rep.supplyCapByBasis;
    if (!by || rep.supplyCapUsdg === null) return "";
    const basis = rep.supplyCapQBasis;
    const other = Object.keys(by).find((k) => k !== basis);
    const bound = rep.supplyCapBoundBy === "B_aff"
      ? "V_risk is set by B_aff (all USDG borrowed in the affected markets)."
      : rep.supplyCapBoundBy === "Q_risk" ? "V_risk is set by Q_risk × P." : "";
    const o = other ? by[other] : null;
    const cmp = o
      ? `Counted the other way, with ${esc(BASIS_LABEL[other] || other)}, k ≈ ${fmt(o.k, 4)} and the cap would be ${o.supplyCapUsdg !== null ? `${fmt(o.supplyCapUsdg)} USDG` : `Unknown (${esc(o.reason)})`}.`
      : "";
    const fails = rep.guardDemo && !rep.guardDemo.created ? '<div class="f"><b>Not advice to list.</b> This token failed a check, and the guard blocks a new market for it.</div>' : "";
    return `${fails}<div class="f">Basis: ${esc(BASIS_LABEL[basis] || basis)}. ${bound}</div>${cmp ? `<div class="f">${cmp}</div>` : ""}`;
  }

  function renderReplay(rep, rp) {
    clearTimers();
    const host = $("#replay");
    const sym = esc(rep.tokenSymbol);
    if (!rp) {
      host.innerHTML = `<p class="final">All ${rep.positionsTotal == null ? "?" : num(rep.positionsTotal)} positions can withdraw</p>
        <p class="section-note">No balance-reducing function was found, so there is nothing to replay.</p>`;
      return;
    }
    const scen = rep.replays.map((r) => `<button class="btn" data-bps="${num(r.burnPct)}" aria-pressed="${r.burnPct === rp.burnPct}">${fmt(r.burnPct)}%</button>`).join("");
    const max = Math.max(...rp.positions.map((p) => p.collateral));
    host.innerHTML = `
      <div class="scen"><span class="label-inline">Burn scenario</span>${scen}</div>
      <p class="section-note mono">Morpho owes ${fmt(rp.ledger + (rep.lendingOwed || 0))} ${sym} · balance ${fmt(rp.balanceBefore)} → ${fmt(rp.balanceAfterBurn)} after burning ${fmt(rp.burned)} ${sym} · positions withdraw smallest first · shortfall ${fmt(rp.shortfall, 6)} ${sym}${rp.shortfallUsdg == null ? "" : ` (${fmt(rp.shortfallUsdg)} USDG)`}</p>
      <div class="grid" id="cells">${rp.positions.map((p, i) =>
        `<span class="cell" data-i="${i}" style="width:${Math.round(8 + Math.sqrt(Number(p.collateral) / max) * 56)}px" aria-label="Position ${i + 1}, ${fmt(p.collateral)} ${sym}: pending"></span>`).join("")}</div>
      <p class="counter" id="counter" aria-live="polite"></p>
      <p class="final" id="final"></p>
      <div class="controls"><button class="btn" id="rpReplay">Replay</button><button class="btn" id="rpStep">Step</button><button class="btn" id="rpPause">Pause</button></div>
      ${chartSvg(rp)}
`;

    host.querySelectorAll("[data-bps]").forEach((b) => b.addEventListener("click", () => {
      const r = rep.replays.find((x) => String(x.burnPct) === b.dataset.bps);
      renderReplay(rep, r);
    }));

    const cells = [...host.querySelectorAll(".cell")];
    const order = rp.positions.map((p, i) => i);
    const okIdx = order.filter((i) => rp.positions[i].withdrawn);
    const stuckIdx = order.filter((i) => !rp.positions[i].withdrawn);
    // Timing: withdrawable cells share 2.7 s, pause 500 ms, stuck cells share 2.4 s
    const okMs = okIdx.length ? Math.min(80, Math.max(10, 2700 / okIdx.length)) : 0;
    const stMs = stuckIdx.length ? Math.min(400, 2400 / stuckIdx.length) : 0;
    const seq = rp.positions.map((p, i) => i); // withdrawal order is the array order
    let step = 0, paused = false, balance = rp.balanceAfterBurn;

    const finalText = () =>
      rp.positionsStuck
        ? `${Number(rp.positionsStuck)} of ${Number(rp.positionsTotal)} positions cannot withdraw in full · ${fmt(rp.shortfall)} ${rep.tokenSymbol} missing`
        : `All ${Number(rp.positionsTotal)} positions can withdraw${rp.shortfall ? ` · ${fmt(rp.shortfall)} ${rep.tokenSymbol} missing for lenders` : ""}`;
    const paint = (i) => {
      const p = rp.positions[i];
      cells[i].classList.add(p.withdrawn ? "ok" : "stuck");
      cells[i].setAttribute("aria-label", `Position ${i + 1}, ${fmt(p.collateral)} ${rep.tokenSymbol}: ${p.withdrawn ? "withdrawn" : "stuck"}`);
      if (p.withdrawn) balance -= p.collateral;
      $("#counter").textContent = `Morpho balance left: ${fmt(Math.max(balance, 0))} ${rep.tokenSymbol}`;
      setChart(i + 1);
    };
    const reset = () => {
      clearTimers(); step = 0; balance = rp.balanceAfterBurn;
      cells.forEach((c) => c.classList.remove("ok", "stuck"));
      $("#final").textContent = ""; $("#final").classList.remove("fail");
      $("#counter").textContent = `Morpho balance left: ${fmt(balance)} ${rep.tokenSymbol}`;
      setChart(0);
    };
    const finish = () => { $("#final").textContent = finalText(); $("#final").classList.toggle("fail", rp.positionsStuck > 0); };
    const setChart = (k) => {
      let led = rp.ledger + (rep.lendingOwed || 0), bal = rp.balanceAfterBurn;
      for (let j = 0; j < k; j++) if (rp.positions[seq[j]].withdrawn) { led -= rp.positions[seq[j]].collateral; bal -= rp.positions[seq[j]].collateral; }
      const full = Math.max(rp.ledger + (rep.lendingOwed || 0), rp.balanceBefore);
      const w = (v) => `${(Math.max(v, 0) / full) * 100}%`;
      $("#barLedger").style.width = w(led);
      $("#barBal").style.width = w(Math.min(bal, led));
      $("#barGap").style.left = w(Math.min(bal, led));
      $("#barGap").style.width = w(Math.max(led - bal, 0));
      $("#barLedgerV").textContent = `${fmt(led)} ${rep.tokenSymbol}`;
      $("#barBalV").textContent = `${fmt(Math.max(bal, 0))} ${rep.tokenSymbol}`;
      $("#barShort").textContent = led > bal ? `Shortfall ${fmt(led - bal)} ${rep.tokenSymbol} (hatched)` : `No shortfall`;
    };
    async function play() {
      paused = false;
      while (step < seq.length && !paused) {
        const i = seq[step];
        const firstStuck = !rp.positions[i].withdrawn && (step === 0 || rp.positions[seq[step - 1]].withdrawn);
        if (firstStuck) await sleep(500);
        if (paused) return;
        paint(i); step++;
        await sleep(rp.positions[i].withdrawn ? okMs : stMs);
      }
      if (step >= seq.length) finish();
    }
    $("#rpReplay").addEventListener("click", () => { reset(); play(); });
    $("#rpPause").addEventListener("click", () => { paused = true; clearTimers(); });
    $("#rpStep").addEventListener("click", () => { paused = true; clearTimers(); if (step < seq.length) { paint(seq[step]); step++; } if (step >= seq.length) finish(); });

    reset();
    if (reduced) { while (step < seq.length) { paint(seq[step]); step++; } finish(); } else play();
  }

  // Ledger vs actual balance: two bars scaled to the pre-burn ledger, shortfall hatched; both shrink as positions withdraw
  function chartSvg(rp) {
    return `<div class="bars" aria-label="Ledger versus actual balance during the replay">
      <div class="bar-row"><span class="bar-k">Still owed</span><span class="bar-track"><span class="bar-fill ledger" id="barLedger"></span></span><span class="bar-v mono" id="barLedgerV"></span></div>
      <div class="bar-row"><span class="bar-k">Actual balance left</span><span class="bar-track"><span class="bar-fill bal" id="barBal"></span><span class="bar-gap" id="barGap"></span></span><span class="bar-v mono" id="barBalV"></span></div>
      <p class="bar-short mono" id="barShort"></p>
    </div>`;
  }

  // ---------------------------------------------------------------- registry
  // The export stores isFresh as it was when the check was recorded. Time has passed since, so apply the
  // registry's own rule again on every render: fresh only while now - recordedAt <= maxAge.
  function freshNow(r, maxAgeSeconds, nowMs = Date.now()) {
    const age = (nowMs - Date.parse(r.recordedAtUtc)) / 1000;
    return r.isFresh === true && age >= 0 && age <= Number(maxAgeSeconds);
  }
  async function renderRegistry(focusHash) {
    const host = $("#registryBody");
    let reg;
    try { reg = await getJSON("registry.json"); } catch { host.innerHTML = "<p>No registry records yet.</p>"; return; }
    const rows = reg.checks.slice().sort((a, b) => a.recordedAtUtc.localeCompare(b.recordedAtUtc) || a.forkBlock - b.forkBlock);
    host.innerHTML = `
      <h1 class="page-title">Registry</h1>
      <p class="reg-meta mono">ShortweightRegistry ${esc(reg.registry)} · ${esc(reg.network)} · freshness window ${num(Number(reg.maxAgeSeconds) / 86400)} days</p>
      <p class="section-note">${esc(reg.note)}</p>
      <div class="tbl-wrap"><table class="reg">
        <thead><tr><th>Recorded (UTC)</th><th>Token</th><th>Fork block</th><th>Violated</th><th>Paid less</th><th class="hide-sm">Report hash</th><th class="hide-sm">Tx</th><th>Status</th></tr></thead>
        <tbody>${rows.map((r, i) => {
          const prev = rows.slice(0, i).reverse().find((p) => p.token === r.token);
          const ch = (k) => (prev && prev[k] !== r[k] ? "changed" : "");
          return `<tr class="r" tabindex="0" data-i="${Number(i)}">
            <td class="mono">${esc(r.recordedAtUtc.replace("T", " ").replace("Z", ""))}</td><td>${esc(r.tokenSymbol)}</td>
            <td class="mono">${num(r.forkBlock)}</td><td class="mono ${ch("violated")}">${num(r.violated)} / ${num(r.assumptionsTotal)}</td>
            <td class="mono ${ch("positionsStuck")}">${num(r.positionsStuck)} / ${r.positionsTotal == null ? "?" : num(r.positionsTotal)}</td>
            <td class="mono hide-sm">${short(r.reportHash)}</td><td class="mono hide-sm">${short(r.txHash)}</td>
            <td>${freshNow(r, reg.maxAgeSeconds) ? "Fresh" : `<span class="fresh-no">Re-check needed</span>`}</td></tr>
            <tr class="detail" data-d="${Number(i)}" ${focusHash === r.reportHash ? "" : "hidden"}><td colspan="8">
              Supply cap ${r.supplyCapUsdg !== null ? `${fmt(r.supplyCapUsdg)} USDG` : "Unknown"} · Max LLTV ${r.maxLtvPct !== null ? `${fmt(r.maxLtvPct)}%` : "Unknown"}
              · role-holder hash <span class="mono">${short(r.roleHoldersHash)}</span> · <a href="#report/${esc(stem(r.report))}">open report</a>
              ${prev ? "" : " · first record for this token"}</td></tr>`;
        }).join("")}</tbody></table></div>`;
    host.querySelectorAll("tr.r").forEach((tr) => {
      const toggle = () => { const d = host.querySelector(`[data-d="${tr.dataset.i}"]`); d.hidden = !d.hidden; };
      tr.addEventListener("click", toggle);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    });
  }

  // ---------------------------------------------------------------- first screen
  /** Three figures on top of the Check view: who can burn, what one burn leaves missing, and how many open markets are older than the list. */
  async function renderFacts() {
    const id = defaultReport();
    if (!id) return;
    const [hist, rep] = await Promise.all([getJSON("role-history.json"), getJSON(`reports/${id}.json`)]);
    const day = (t) => new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
    const list = hist.changes, last = list[list.length - 1], m = hist.marketsWithLoans, sym = esc(rep.tokenSymbol);
    $("#facts").innerHTML = `
      <div><div class="k">Addresses holding ${sym}'s burn role</div>
        <div class="v">${num(list[0].holders)} → ${num(last.holders)}</div>
        <div class="n">1 on ${esc(day(list[0].at))}, ${num(last.holders)} since ${esc(day(last.at))}</div></div>
      <div><div class="k">Missing if one of them burns ${fmt(rep.burnPct)}%</div>
        <div class="v fail">${fmt(rep.shortfall)} <small>${sym}</small></div>
        <div class="n">${fmt(rep.shortfallUsdg, 0)} USDG that Morpho would owe and not have. Shown on a fork. It has not happened: none of 282,747 burns so far took tokens from Morpho</div></div>
      <div><div class="k">Loan markets opened under the old list</div>
        <div class="v">${num(m.openedWithOneHolder)} <small>/ ${num(m.total)}</small></div>
        <div class="n">opened while 1 address held the role; every token that shares the list, ${esc(day(m.readAtUtc))}</div></div>`;
    $("#facts").hidden = false;
  }

  // ---------------------------------------------------------------- start
  async function start() {
    try { state.index = (await getJSON("reports/index.json")).reports; } catch { state.index = []; }
    $("#addr").addEventListener("input", updateMeta);
    $("#checkForm").addEventListener("submit", runCheck);
    document.querySelectorAll("[data-example]").forEach((b) => b.addEventListener("click", () => {
      const r = state.index.filter((x) => x.tokenSymbol === b.dataset.example).pop();
      if (r) { $("#addr").value = r.token; updateMeta(); }
    }));
    window.addEventListener("hashchange", route);
    route();
    renderFacts().catch(() => {}); // without these files the check below still works
  }
  start();
})();
