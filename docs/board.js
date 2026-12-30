const $ = (id) => document.getElementById(id);
const esc = (x) =>
  String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");

let dec = localStorage.nhlOdds === "DEC";
let tab = 0;
let D = null;
let S = null;
let receipt = "";
let day = "";
let market = "";
let strategy = "";
let order = "";
let boardFilter = "";
let days = [];

const ZONE = "America/New_York";
const NAMES = ["FG_PL Steam", "P1_ML Non-B2B", "P1_ML Steam"];
const INFO = [
  "V4-Full · Steam aligned · Edge ≥ 5 pp",
  "V2-A · Non-B2B · Edge ≥ 3 pp",
  "V2-A · Steam aligned · Edge ≥ 3 pp",
];
const CODES = ["MAIN-1", "MAIN-2", "WATCH"];
const MARKETS = ["FG_PL ±1.5", "P1_ML ±0.5", "P1_ML ±0.5"];

const num = (v, s = "", k = 2) =>
  v == null || !Number.isFinite(v) ? "—" : (v > 0 ? "+" : "") + v.toFixed(k) + s;

function fmt(v) {
  if (v == null || !Number.isFinite(v) || v <= 1) return "—";
  if (dec) return v.toFixed(3);
  return v >= 2
    ? "+" + Math.round((v - 1) * 100)
    : "-" + Math.round(100 / (v - 1));
}

function label(x) {
  return (x.m === "P1_ML" ? "[1P] " : "") + esc(x.team) + " " + num(x.point, "", 1);
}

const pair = (x) => esc(x.away) + " @ " + esc(x.home);
const row = (a, b) =>
  '<div class="row"><span>' + a + '</span><b class="num">' + b + "</b></div>";
const color = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");
const ruleIdx = (x) => NAMES.indexOf(x.strategy);

function when(v, opts) {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("en-US", { timeZone: ZONE, ...opts }).format(d);
}

const dateText = (d) =>
  d ? when(d + "T12:00:00Z", { month: "short", day: "numeric", year: "numeric" }) : "—";
const clock = (t) => when(t, { hour: "numeric", minute: "2-digit" }) + " ET";
const stamp = (t) =>
  when(t, { month: "short", day: "numeric", year: "numeric" }) +
  " · " +
  clock(t);
const shortStamp = (t) =>
  when(t, { month: "short", day: "numeric" }) + " · " + clock(t);

function stats(xs) {
  const valid = xs.filter((x) => x.status !== "VOID" && x.status !== "OPEN");
  const count = (s) => valid.filter((x) => x.status === s).length;
  const w = count("WON");
  const l = count("LOST");
  const p = count("PUSH");
  const graded = w + l + p;
  const u = valid.reduce((a, x) => a + (Number(x.units) || 0), 0);
  const c = valid.filter((x) => x.clv != null);
  const roiVal = graded ? (100 * u) / graded : null;
  const clvVal = c.length ? c.reduce((a, x) => a + x.clv, 0) / c.length : null;
  return {
    wlp: w + "-" + l + "-" + p,
    roi: num(roiVal, "%"),
    units: num(u, "U"),
    clv: num(clvVal, " pp"),
    roiVal,
    unitsVal: u,
    clvVal,
    graded,
  };
}

function goalieTag(status) {
  if (status === "Confirmed") return ["Confirmed", "is-conf"];
  if (status === "Expected" || status === "Likely" || status === "Projected") {
    return ["Projected", "is-proj"];
  }
  return ["TBD", "is-tbd"];
}

function goalieRow(g, k, full = false) {
  const info = g.goalies?.[k];
  const [badgeText, badgeCls] = goalieTag(info?.status);
  const isHome = k === "home";
  const tsMeta = full && info?.ts ? " · " + clock(info.ts) : "";
  return (
    '<div class="team-line">' +
    '<span class="team-abbr ' +
    (isHome ? "is-home" : "") +
    '">' +
    esc(g[k]) +
    "</span>" +
    '<span class="goalie-name">' +
    esc(info?.name || "Starter TBD") +
    "</span>" +
    '<span class="g-badge ' +
    badgeCls +
    '">' +
    esc(badgeText) +
    esc(tsMeta) +
    "</span>" +
    "</div>"
  );
}

function pickCard(x) {
  const i = Math.max(0, ruleIdx(x));
  const isWatch = i === 2;
  const statusCls = String(x.status || "OPEN").toLowerCase();
  const steamArrow = x.steam > 0 ? "↑" : x.steam < 0 ? "↓" : "→";
  return (
    '<article class="pick-card ' +
    (isWatch ? "watchcard" : "") +
    '">' +
    '<div class="pick-top">' +
    '<span class="pick-code ' +
    (isWatch ? "watch-txt" : "ice") +
    '">' +
    CODES[i] +
    " · " +
    esc(x.strategy) +
    "</span>" +
    '<span class="pill ' +
    statusCls +
    '">' +
    esc(x.status) +
    "</span>" +
    "</div>" +
    "<div>" +
    '<h3 class="pick-match">' +
    pair(x) +
    "</h3>" +
    '<div class="pick-sub">' +
    stamp(x.start) +
    " · " +
    (i === 0 ? "V4-Full" : "V2-A") +
    (isWatch ? " · High variance" : "") +
    "</div>" +
    "</div>" +
    '<div class="teams-col">' +
    goalieRow(x, "away", true) +
    goalieRow(x, "home", true) +
    "</div>" +
    '<div class="pick-hero">' +
    '<span class="pick-hero-sel">' +
    label(x) +
    "</span>" +
    '<span class="pick-hero-price">' +
    fmt(x.price) +
    "</span>" +
    "</div>" +
    '<div class="pick-metrics">' +
    '<div class="metric-box"><span>Fair Prob</span><b>' +
    (x.prob == null ? "—" : (x.prob * 100).toFixed(2) + "%") +
    "</b></div>" +
    '<div class="metric-box"><span>Edge / Cutoff</span><b>' +
    num(x.edge, " pp") +
    " / " +
    fmt(x.cutoff) +
    "</b></div>" +
    '<div class="metric-box"><span>Steam ' +
    steamArrow +
    "</span><b>" +
    num(x.steam, " pp") +
    "</b></div>" +
    '<div class="metric-box"><span>' +
    (x.status === "OPEN" ? "Status" : "Units / CLV") +
    "</span><b class=\"" +
    (x.status === "OPEN" ? "ice" : color(x.units)) +
    '">' +
    (x.status === "OPEN"
      ? "Open · 1U"
      : num(x.units, "U") + " / " + num(x.clv, " pp")) +
    "</b></div>" +
    "</div>" +
    '<div class="pick-foot">Pinnacle · Issued ' +
    stamp(x.ts || x.entry_ts) +
    "</div>" +
    "</article>"
  );
}

function marketQuotes(g, key) {
  const q = g.board?.[key];
  const title = key === "FG_PL" ? "FG PL ±1.5" : "P1 ML ±0.5";
  if (!q) {
    return (
      '<div class="prices-col">' +
      '<span class="mobile-mkt">' +
      title +
      "</span>" +
      '<div class="quote-line is-empty">—</div>' +
      '<div class="quote-line is-empty">—</div>' +
      "</div>"
    );
  }
  const rows = [
    { side: g.away, pt: -q.line, px: q.b },
    { side: g.home, pt: q.line, px: q.a },
  ];
  return (
    '<div class="prices-col">' +
    '<span class="mobile-mkt">' +
    title +
    "</span>" +
    rows
      .map(
        (r) =>
          '<div class="quote-line">' +
          '<span class="quote-side"><span class="mobile-abbr">' +
          esc(r.side) +
          "</span>" +
          num(r.pt, "", 1) +
          "</span>" +
          '<span class="quote-price">' +
          fmt(r.px) +
          "</span>" +
          "</div>",
      )
      .join("") +
    "</div>"
  );
}

function bestEdge(g) {
  let top = null;
  for (const k of ["FG_PL", "P1_ML"]) {
    const e = g.board?.[k]?.edge;
    if (e != null && (top == null || e > top)) top = e;
  }
  return top;
}

function renderBoard(gamesList) {
  const sorted = gamesList
    .slice()
    .sort((a, b) => String(a.start || "").localeCompare(String(b.start || "")));

  const filtered = sorted.filter((g) => {
    if (boardFilter === "confirmed") return Boolean(g.both_confirmed_utc);
    if (boardFilter === "quoted") return Boolean(g.board && Object.keys(g.board).length);
    return true;
  });

  const confirmedCnt = sorted.filter((g) => g.both_confirmed_utc).length;
  const quotedCnt = sorted.filter((g) => g.board && Object.keys(g.board).length).length;

  return (
    '<section class="board-panel" aria-label="Today NHL Market Board">' +
    '<div class="board-head">' +
    '<h2>Market Board <span class="pill pill-ice">' +
    filtered.length +
    " / " +
    sorted.length +
    " GAMES</span></h2>" +
    '<span class="board-head-meta">Pinnacle · ' +
    dateText(D.day) +
    " · " +
    confirmedCnt +
    " Confirmed · " +
    quotedCnt +
    " Quoted</span>" +
    "</div>" +
    '<div class="cols">' +
    "<span>Puck Drop</span>" +
    "<span>Matchup &amp; Goalies</span>" +
    "<span>FG PL ±1.5</span>" +
    "<span>P1 ML ±0.5</span>" +
    '<span style="text-align:right">Edge / Status</span>' +
    "</div>" +
    (filtered
      .map((g) => {
        const gamePicks = D.picks.filter((x) => x.id === g.id);
        const signal = gamePicks.some((x) => x.tier === "MAIN")
          ? "PICK"
          : gamePicks.length
            ? "WATCH"
            : "PASS";
        const hasQuotes = Boolean(g.board && Object.keys(g.board).length);
        const hasModel = Boolean(g.model && Object.keys(g.model).length);
        const stateText = g.done
          ? "Final"
          : hasModel
            ? "Priced"
            : g.both_confirmed_utc
              ? hasQuotes
                ? "Awaiting window"
                : "Wait · Lines"
              : "Wait · Goalies";
        const edge = bestEdge(g);

        const extras = ["FG_PL", "P1_ML"]
          .map((k) => {
            const q = g.board?.[k];
            const fairRows = Object.entries(g.model?.[k] || {})
              .map(([ln, pr]) =>
                row(
                  esc(g.home) + " " + num(+ln, "", 1),
                  (pr * 100).toFixed(2) + "% / " + fmt(1 / pr),
                ),
              )
              .join("");
            if (!fairRows && q?.prob == null) return "";
            return (
              '<div class="extra-box"><strong>' +
              (k === "FG_PL" ? "FG PL ±1.5 MODEL" : "P1 ML ±0.5 MODEL") +
              "</strong>" +
              fairRows +
              (q?.prob != null
                ? row(
                    label(q) + " · Edge / Cutoff",
                    num(q.edge, " pp") + " / " + fmt(q.cutoff),
                  )
                : "") +
              "</div>"
            );
          })
          .filter(Boolean)
          .join("");

        return (
          '<div class="match-row ' +
          (signal !== "PASS" ? "has-pick" : "") +
          '">' +
          '<div class="time-cell">' +
          "<time>" +
          clock(g.start) +
          "</time>" +
          '<span class="time-tag">' +
          (g.done ? "FINAL" : "PRE-GAME") +
          "</span>" +
          "</div>" +
          '<div class="teams-col">' +
          goalieRow(g, "away") +
          goalieRow(g, "home") +
          "</div>" +
          marketQuotes(g, "FG_PL") +
          marketQuotes(g, "P1_ML") +
          '<div class="state-col">' +
          '<span class="pill ' +
          signal.toLowerCase() +
          '">' +
          signal +
          "</span>" +
          (edge != null
            ? '<span class="state-edge">' + num(edge, " pp") + "</span>"
            : '<span class="state-note">' + esc(stateText) + "</span>") +
          "</div>" +
          (extras ? '<div class="model-extras">' + extras + "</div>" : "") +
          "</div>"
        );
      })
      .join("") ||
      '<div style="padding:18px 15px;color:var(--muted);font-size:12.5px">No games match the current filter.</div>') +
    "</section>"
  );
}

function renderTable(id, title, groups, items, get) {
  const cols = [title, "W-L-P", "ROI", "Units", "Avg CLV"];
  const bodyRows = groups.length
    ? groups
        .map((k) => {
          const st = stats(items.filter((x) => get(x) === k));
          const vals = [k, st.wlp, st.roi, st.units, st.clv];
          return (
            "<tr>" +
            vals
              .map((t, i) => {
                if (i === 0) return "<th>" + esc(t) + "</th>";
                const cls =
                  i === 2
                    ? color(st.roiVal)
                    : i === 3
                      ? color(st.unitsVal)
                      : i === 4
                        ? color(st.clvVal)
                        : "";
                return (
                  '<td data-title="' +
                  cols[i] +
                  '" class="' +
                  cls +
                  '">' +
                  esc(t) +
                  "</td>"
                );
              })
              .join("") +
            "</tr>"
          );
        })
        .join("")
    : '<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:16px">No settled records yet.</td></tr>';

  return (
    '<section class="ledger-panel">' +
    '<div class="ledger-head"><h2 id="' +
    id +
    '">' +
    esc(title) +
    "</h2></div>" +
    '<div class="table-wrapper" tabindex="0" role="region" aria-labelledby="' +
    id +
    '">' +
    '<table class="data-table">' +
    "<thead><tr>" +
    cols.map((t) => "<th>" + esc(t) + "</th>").join("") +
    "</tr></thead>" +
    "<tbody>" +
    bodyRows +
    "</tbody>" +
    "</table>" +
    "</div>" +
    "</section>"
  );
}

function addFilterGroup(values, current, onSelect) {
  const el = document.createElement("div");
  el.className = "seg-group";
  values.forEach(([v, text]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    b.className = v === current ? "on" : "";
    b.onclick = () => {
      onSelect(v);
      render();
    };
    el.append(b);
  });
  $("filters").append(el);
}

let toastTimer;
function showToast(msg) {
  const el = $("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
}

function render() {
  if (!D || !S) return;
  const done = D.picks.filter((x) => x.status !== "OPEN");
  const todayPicks = D.picks.filter((x) => x.day === D.day);
  const overall = stats(done);
  const confirmedGames = D.games.filter((g) => g.both_confirmed_utc).length;

  // Header status dot & diagnostics modal (never leak internal debug strings to main page)
  $("sync").textContent = S.updated ? shortStamp(S.updated) : "Sync pending";
  const isWarn = S.error && S.error !== "OK";
  $("health").classList.toggle("warn", Boolean(isWarn));
  $("footDiag").classList.toggle("warn", Boolean(isWarn));

  $("slateMeta").textContent =
    dateText(D.day) + " · " + D.games.length + " NHL Games";

  $("monitor").innerHTML =
    row("Last Sync (ET)", S.updated ? stamp(S.updated) : "Pending") +
    row("Quote Source", esc(S.provider || "—")) +
    row("Confirmed Pairs", S.confirmed + " / " + S.games) +
    row("Issued / Settled", S.issued + " / " + S.settled) +
    '<div class="diag-msg">' +
    esc(S.error || "OK") +
    "</div>";

  $("odds").classList.toggle("dec", dec);

  // KPI Strip
  const kpis = [
    {
      lbl: "Today's Games",
      val: String(D.games.length),
      sub: confirmedGames + "/" + D.games.length + " Goalies Confirmed",
      cls: "",
      cardCls: "",
    },
    {
      lbl: "Official Picks",
      val: String(todayPicks.length),
      sub: todayPicks.length ? "Published pre-puck" : "Waiting on gates",
      cls: "ice",
      cardCls: "",
    },
    {
      lbl: "Record · W-L-P",
      val: overall.wlp,
      sub: overall.graded + " Graded · Flat 1U",
      cls: "",
      cardCls: "",
    },
    {
      lbl: "ROI / Net Units",
      val: overall.roi + " / " + overall.units,
      sub: "All Strategies · Pre-Game",
      cls: color(overall.unitsVal),
      cardCls:
        overall.unitsVal > 0 ? "is-pos" : overall.unitsVal < 0 ? "is-neg" : "",
    },
    {
      lbl: "Avg CLV",
      val: overall.clv,
      sub: "vs Pinnacle Close",
      cls: color(overall.clvVal),
      cardCls:
        overall.clvVal > 0 ? "is-pos" : overall.clvVal < 0 ? "is-neg" : "",
    },
  ];

  $("kpi").innerHTML = kpis
    .map(
      (k) =>
        '<div class="kpi-card ' +
        k.cardCls +
        '">' +
        '<span class="k-lbl">' +
        k.lbl +
        "</span>" +
        '<b class="' +
        k.cls +
        '">' +
        esc(k.val) +
        "</b>" +
        '<span class="k-sub">' +
        esc(k.sub) +
        "</span>" +
        "</div>",
    )
    .join("");

  // Strategy Scorecard
  $("score").innerHTML =
    '<div class="metric-key">W-L-P · ROI · Units · Avg CLV</div>' +
    NAMES.map((name, i) => {
      const st = stats(done.filter((x) => x.strategy === name));
      return (
        '<div class="strategy-card ' +
        (i === 2 ? "is-watch" : "") +
        '">' +
        '<div class="strat-top">' +
        '<span class="strat-code">' +
        CODES[i] +
        "</span>" +
        '<span class="strat-mkt">' +
        MARKETS[i] +
        "</span>" +
        "</div>" +
        '<span class="strat-rule">' +
        INFO[i] +
        "</span>" +
        '<div class="strat-nums">' +
        "<span>" +
        st.wlp +
        "</span>" +
        '<span class="' +
        color(st.roiVal) +
        '">' +
        st.roi +
        "</span>" +
        '<span class="' +
        color(st.unitsVal) +
        '">' +
        st.units +
        "</span>" +
        '<span class="' +
        color(st.clvVal) +
        '">' +
        st.clv +
        "</span>" +
        "</div>" +
        "</div>"
      );
    }).join("");

  // Date stepper & segmented pill filters
  $("filters").replaceChildren();
  const isMarketTab = tab === 1;
  $("step").style.display = isMarketTab ? "none" : "inline-flex";
  $("date").textContent = dateText(day);
  const idx = days.indexOf(day);
  $("step").firstElementChild.disabled = idx <= 0;
  $("step").lastElementChild.disabled = idx === days.length - 1;

  const base = (tab === 2 ? done : D.picks).filter((x) => x.day === day);
  if (isMarketTab || (tab === 0 && day === D.day && !base.length)) {
    const quotedCnt = D.games.filter(
      (g) => g.board && Object.keys(g.board).length,
    ).length;
    addFilterGroup(
      [
        ["", "All (" + D.games.length + ")"],
        ["confirmed", "Confirmed (" + confirmedGames + ")"],
        ["quoted", "Quoted (" + quotedCnt + ")"],
      ],
      boardFilter,
      (v) => (boardFilter = v),
    );
  } else if (!isMarketTab && base.length) {
    addFilterGroup(
      [
        ["", "All Markets"],
        ["FG_PL", "FG PL"],
        ["P1_ML", "P1 ML"],
      ],
      market,
      (v) => (market = v),
    );
    addFilterGroup(
      [["", "All"], ...NAMES.map((n, i) => [n, CODES[i]])],
      strategy,
      (v) => (strategy = v),
    );
    addFilterGroup(
      [
        ["", "Time"],
        ["edge", "Edge"],
      ],
      order,
      (v) => (order = v),
    );
  }

  const matches = (x) =>
    (!market || market === x.m) && (!strategy || strategy === x.strategy);
  const picks = base
    .filter(matches)
    .sort((a, b) =>
      order ? (b.edge || 0) - (a.edge || 0) : a.start.localeCompare(b.start),
    );

  let html = "";
  if (isMarketTab) {
    html = renderBoard(D.games);
  } else if (tab === 0) {
    if (picks.length) {
      html +=
        '<div class="sec-label-row"><h2>Official Picks · ' +
        picks.length +
        "</h2><span>" +
        dateText(day) +
        " · Timestamped Pre-Game</span></div>" +
        '<div class="picks-grid">' +
        picks.map(pickCard).join("") +
        "</div>";
    } else {
      const msg = base.length
        ? "No plays match the active filters."
        : day === D.day
          ? "No official plays yet — waiting on confirmed goalies &amp; fresh Pinnacle lines"
          : "No official plays were issued on " + dateText(day) + ".";
      html +=
        '<div class="status-strip">' +
        '<span class="status-strip-l"><span class="pulse-dot" aria-hidden="true"></span><span>' +
        msg +
        "</span></span>" +
        '<span class="status-strip-r">' +
        confirmedGames +
        "/" +
        D.games.length +
        " Confirmed · 10–40m Gate</span>" +
        "</div>";
    }
    if (day === D.day) {
      html += renderBoard(D.games);
    }
  } else {
    // Settled Ledger tab
    if (picks.length) {
      html +=
        '<div class="sec-label-row"><h2>Settled Plays · ' +
        picks.length +
        "</h2><span>" +
        dateText(day) +
        "</span></div>" +
        '<div class="picks-grid">' +
        picks.map(pickCard).join("") +
        "</div>";
    } else {
      html +=
        '<div class="status-strip">' +
        '<span class="status-strip-l"><span class="pulse-dot" aria-hidden="true"></span><span>No settled plays on ' +
        dateText(day) +
        ".</span></span>" +
        '<span class="status-strip-r">' +
        done.length +
        " Total Graded</span>" +
        "</div>";
    }
    const months = [...new Set(done.map((x) => x.day.slice(0, 7)))].sort().reverse();
    html += renderTable(
      "tbl-strategy",
      "Results by Strategy",
      NAMES,
      done,
      (x) => x.strategy,
    );
    html += renderTable(
      "tbl-monthly",
      "Monthly P&L",
      months,
      done,
      (x) => x.day.slice(0, 7),
    );
  }

  $("view").innerHTML = html;

  // Share Results controls
  const results = done.filter((x) => x.day === day && matches(x));
  const settledAll = results.length ? results : done.filter((x) => matches(x));
  const shareDay = results.length
    ? day
    : settledAll.length
      ? settledAll[0].day
      : day;
  const shareList = results.length
    ? results
    : settledAll.filter((x) => x.day === shareDay);

  $("summary").textContent = shareList.length
    ? dateText(shareDay) + " · " + shareList.length + " settled"
    : "Available after settlement";
  $("share").disabled = $("reddit").disabled = !shareList.length;
  $("share").onclick = () => openShare(shareDay, shareList);
  $("reddit").onclick = () => {
    buildReceipt(shareDay, shareList);
    copyReceipt();
  };
}

function buildReceipt(targetDay, xs) {
  const st = stats(xs);
  const lines = [
    "DELTALINE LAB  ·  NHL BETA",
    dateText(targetDay) +
      "  |  " +
      st.wlp +
      "  |  ROI " +
      st.roi +
      "  |  " +
      st.units +
      "  |  Avg CLV " +
      st.clv,
  ];
  for (const x of xs) {
    lines.push(
      pair(x) +
        " (" +
        x.strategy +
        "): " +
        label(x) +
        " @ " +
        fmt(x.price) +
        " — " +
        x.status +
        " (" +
        num(x.units, "U") +
        ", CLV " +
        num(x.clv, " pp") +
        ")",
    );
  }
  lines.push("Tracked pre-game vs Pinnacle · deltalinelab.com");
  receipt = lines.join("\n");
  return st;
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function openShare(targetDay, xs) {
  const st = buildReceipt(targetDay, xs);
  const canvas = $("canvas");
  const ctx = canvas.getContext("2d");

  const W = 1040;
  const rowH = 74;
  const H = 290 + xs.length * rowH + 64;
  canvas.width = W;
  canvas.height = H;

  // Background gradient matching DeltaLine Lab
  const bg = ctx.createLinearGradient(0, 0, W, H);
  bg.addColorStop(0, "#0b1324");
  bg.addColorStop(0.55, "#070c16");
  bg.addColorStop(1, "#060911");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  // Subtle top ice-cyan accent bar
  const bar = ctx.createLinearGradient(0, 0, W, 0);
  bar.addColorStop(0, "#22d3ee");
  bar.addColorStop(0.6, "#10b981");
  bar.addColorStop(1, "#22d3ee");
  ctx.fillStyle = bar;
  ctx.fillRect(0, 0, W, 5);

  // Header brand
  ctx.fillStyle = "#f8fafc";
  ctx.font = "800 28px Inter, -apple-system, sans-serif";
  ctx.fillText("DELTALINE", 44, 62);
  const dlW = ctx.measureText("DELTALINE").width;
  ctx.fillStyle = "#10b981";
  ctx.font = "800 22px Inter, -apple-system, sans-serif";
  ctx.fillText("LAB", 44 + dlW + 10, 62);

  // Right pill: NHL BETA
  drawRoundedRect(ctx, W - 210, 34, 166, 36, 8);
  ctx.fillStyle = "rgba(34, 211, 238, 0.14)";
  ctx.fill();
  ctx.strokeStyle = "rgba(34, 211, 238, 0.45)";
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.fillStyle = "#67e8f9";
  ctx.font = "700 15px 'JetBrains Mono', monospace";
  ctx.fillText("NHL BETA · RECAP", W - 196, 57);

  // Date subtitle
  ctx.fillStyle = "#8b9bb4";
  ctx.font = "600 16px 'JetBrains Mono', monospace";
  ctx.fillText(dateText(targetDay) + " · PINNACLE PRE-GAME LEDGER", 44, 96);

  // 4 KPI Boxes
  const boxW = (W - 88 - 36) / 4;
  const kpiData = [
    ["RECORD", st.wlp, "#f8fafc"],
    ["NET UNITS", st.units, st.unitsVal > 0 ? "#34d399" : st.unitsVal < 0 ? "#fb7185" : "#cbd5e1"],
    ["ROI", st.roi, st.roiVal > 0 ? "#34d399" : st.roiVal < 0 ? "#fb7185" : "#cbd5e1"],
    ["AVG CLV", st.clv, st.clvVal > 0 ? "#34d399" : st.clvVal < 0 ? "#fb7185" : "#cbd5e1"],
  ];

  kpiData.forEach(([lbl, val, col], i) => {
    const bx = 44 + i * (boxW + 12);
    drawRoundedRect(ctx, bx, 120, boxW, 86, 10);
    ctx.fillStyle = "#0c1426";
    ctx.fill();
    ctx.strokeStyle = "rgba(148, 163, 184, 0.22)";
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.fillStyle = "#8b9bb4";
    ctx.font = "700 13px 'JetBrains Mono', monospace";
    ctx.fillText(lbl, bx + 16, 148);
    ctx.fillStyle = col;
    ctx.font = "800 28px 'JetBrains Mono', monospace";
    ctx.fillText(val, bx + 16, 188);
  });

  // Divider
  ctx.strokeStyle = "rgba(148, 163, 184, 0.22)";
  ctx.beginPath();
  ctx.moveTo(44, 232);
  ctx.lineTo(W - 44, 232);
  ctx.stroke();

  // Result Rows
  xs.forEach((x, idx) => {
    const y = 250 + idx * rowH;
    const isWin = x.status === "WON";
    const isLoss = x.status === "LOST";
    const accent = isWin ? "#34d399" : isLoss ? "#fb7185" : "#94a3b8";

    drawRoundedRect(ctx, 44, y, W - 88, 60, 8);
    ctx.fillStyle = "#0c1220";
    ctx.fill();
    ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
    ctx.stroke();

    // Left accent bar
    ctx.fillStyle = accent;
    ctx.fillRect(44, y, 4, 60);

    // Status pill
    drawRoundedRect(ctx, 60, y + 16, 68, 28, 5);
    ctx.fillStyle = isWin
      ? "rgba(16, 185, 129, 0.2)"
      : isLoss
        ? "rgba(244, 63, 94, 0.2)"
        : "rgba(148, 163, 184, 0.16)";
    ctx.fill();
    ctx.fillStyle = accent;
    ctx.font = "800 13px 'JetBrains Mono', monospace";
    ctx.fillText(x.status, 72, y + 35);

    // Matchup & Pick
    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 18px Inter, -apple-system, sans-serif";
    ctx.fillText(label(x) + "  ·  " + pair(x), 144, y + 31);
    ctx.fillStyle = "#8b9bb4";
    ctx.font = "600 13px 'JetBrains Mono', monospace";
    ctx.fillText(x.strategy + " · CLV " + num(x.clv, " pp"), 144, y + 50);

    // Right price & units
    ctx.textAlign = "right";
    ctx.fillStyle = "#67e8f9";
    ctx.font = "700 18px 'JetBrains Mono', monospace";
    ctx.fillText(fmt(x.price), W - 160, y + 36);
    ctx.fillStyle = accent;
    ctx.font = "800 19px 'JetBrains Mono', monospace";
    ctx.fillText(num(x.units, "U"), W - 62, y + 36);
    ctx.textAlign = "left";
  });

  // Footer watermark
  ctx.fillStyle = "#64748b";
  ctx.font = "600 14px 'JetBrains Mono', monospace";
  ctx.fillText(
    "DELTALINELAB.COM  ·  TIMESTAMPED PRE-GAME  ·  FLAT 1U  ·  NOT A SPORTSBOOK",
    44,
    H - 24,
  );

  $("copy").textContent = "Copy Reddit";
  $("modal").showModal();
}

async function copyReceipt() {
  if (!receipt) return;
  try {
    await navigator.clipboard.writeText(receipt);
    $("copy").textContent = "Copied";
    showToast("Copied Reddit recap to clipboard");
  } catch {
    prompt("Copy Reddit recap", receipt);
  }
}

$("png").onclick = () => {
  const a = document.createElement("a");
  a.href = $("canvas").toDataURL("image/png");
  a.download = "DeltaLine-NHL-" + day + ".png";
  a.click();
  showToast("Downloaded PNG recap");
};

$("copy").onclick = copyReceipt;
$("close").onclick = () => $("modal").close();

$("odds").onclick = () => {
  dec = !dec;
  localStorage.nhlOdds = dec ? "DEC" : "US";
  render();
};

const openDiag = () => $("diag").showModal();
$("health").onclick = openDiag;
$("footDiag").onclick = openDiag;
$("dismiss").onclick = () => $("diag").close();

// Fallback light-dismiss for Safari (browsers without <dialog closedby="any">)
if (!("closedBy" in HTMLDialogElement.prototype)) {
  const outside = (e, dlg) => {
    const r = dlg.getBoundingClientRect();
    return (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    );
  };
  document.querySelectorAll('dialog[closedby="any"]').forEach((dlg) => {
    let downOutside = false;
    dlg.addEventListener("pointerdown", (e) => {
      downOutside = outside(e, dlg);
    });
    dlg.addEventListener("pointerup", (e) => {
      if (downOutside && outside(e, dlg)) dlg.close();
    });
  });
}

function move(d) {
  day = d;
  market = "";
  strategy = "";
  render();
}

$("date").onclick = () => move(D.day);
$("step").firstElementChild.onclick = () => {
  const i = days.indexOf(day);
  if (i > 0) move(days[i - 1]);
};
$("step").lastElementChild.onclick = () => {
  const i = days.indexOf(day);
  if (i >= 0 && i < days.length - 1) move(days[i + 1]);
};

$("scores").open = window.innerWidth > 760;

document.querySelectorAll(".tabs button").forEach((b, i, all) => {
  b.onclick = () => {
    tab = i;
    all.forEach((x) => {
      const active = x === b;
      x.classList.toggle("on", active);
      x.setAttribute("aria-selected", String(active));
    });
    if (i === 2) {
      const latestSettled =
        D.picks
          .filter((x) => x.status !== "OPEN")
          .map((x) => x.day)
          .sort()
          .pop() || D.day;
      move(latestSettled);
    } else {
      move(D.day);
    }
  };
});

Promise.all(
  ["public", "status"].map((k) =>
    fetch("data/nhl_" + k + ".json", { cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }),
  ),
)
  .then(([d, s]) => {
    D = d;
    S = s;
    day = d.day;
    days = [...new Set([day, ...d.picks.map((x) => x.day)])].sort();
    render();
  })
  .catch(() => {
    $("view").innerHTML =
      '<div class="status-strip"><span class="status-strip-l">Board data unavailable. Please refresh in a moment.</span></div>';
  });
