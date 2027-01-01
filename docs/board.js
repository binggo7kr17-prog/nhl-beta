const $ = (id) => document.getElementById(id);
const esc = (x) =>
  String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");

let dec = localStorage.nhlOdds === "DEC";
const ADMIN_KEY = "dl_nhl_admin";
function resolveAdminMode() {
  try {
    const q = new URLSearchParams(location.search).get("admin");
    if (q === "1") {
      localStorage.setItem(ADMIN_KEY, "1");
    } else if (q === "0") {
      localStorage.removeItem(ADMIN_KEY);
    }
    return localStorage.getItem(ADMIN_KEY) === "1";
  } catch {
    return false;
  }
}
const isAdmin = resolveAdminMode();
function syncAdminControls() {
  const show = Boolean(isAdmin);
  if ($("reddit")) $("reddit").hidden = !show;
  if ($("copy")) $("copy").hidden = !show;
}
syncAdminControls();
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
const STRAT_TITLES = [
  "Full Game Puck Line",
  "1st Period Standard",
  "1st Period Steam",
];
const STRAT_META = ["MAIN-1 · V4-Full", "MAIN-2 · V2-A", "WATCH · V2-A"];
const INFO = [
  "Steam aligned · Edge ≥ 5 pp",
  "Non-B2B · Edge ≥ 3 pp",
  "Steam aligned · Edge ≥ 3 pp",
];
const CODES = ["MAIN-1", "MAIN-2", "WATCH"];
const MARKETS = ["Puck Line ±1.5", "1st Period ±0.5", "1st Period ±0.5"];
const MKT_LABEL = { FG_PL: "Puck Line ±1.5", P1_ML: "1st Period ±0.5" };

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

function ago(t) {
  if (!t) return "Syncing";
  const ms = Date.now() - new Date(t).getTime();
  if (!Number.isFinite(ms)) return "Updated";
  const mins = Math.max(0, Math.floor(ms / 60000));
  if (mins < 1) return "Updated just now";
  if (mins < 60) return "Updated " + mins + "m ago";
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return "Updated " + hrs + "h ago";
  return "Updated " + Math.floor(hrs / 24) + "d ago";
}

function minsToStart(g) {
  if (!g?.start) return null;
  const ms = new Date(g.start).getTime() - Date.now();
  return Number.isFinite(ms) ? ms / 60000 : null;
}

function marketStatus(g, mKey, q, gamePicks) {
  if (gamePicks.some((x) => x.m === mKey)) {
    return { label: "Official", cls: "official" };
  }
  const left = minsToStart(g);
  if (g.done || (left != null && left <= 0)) {
    return { label: "Closed", cls: "closed" };
  }
  if (!g.both_confirmed_utc) {
    return { label: "Awaiting Goalies", cls: "wait" };
  }
  if (!q) {
    return { label: "Awaiting Odds", cls: "wait" };
  }
  if (q.prob != null) {
    const cut = mKey === "FG_PL" ? 5 : 3;
    if (left != null && left <= 40) {
      return { label: "Passed", cls: "passed" };
    }
    if (q.edge != null && q.edge < cut) {
      return { label: "Below Threshold", cls: "below" };
    }
  }
  return { label: "Monitoring", cls: "monitoring" };
}

function gameStatus(g, gamePicks) {
  if (gamePicks.length > 0) {
    return { label: "Official", cls: "official" };
  }
  const left = minsToStart(g);
  if (g.done || (left != null && left <= 0)) {
    return { label: "Closed", cls: "closed" };
  }
  if (!g.both_confirmed_utc) {
    return { label: "Awaiting Goalies", cls: "wait" };
  }
  const hasQuotes = Boolean(g.board && Object.keys(g.board).length);
  if (!hasQuotes) {
    return { label: "Awaiting Odds", cls: "wait" };
  }
  const evaluated = ["FG_PL", "P1_ML"]
    .map((k) => [k, g.board?.[k]])
    .filter(([, q]) => q?.prob != null);
  if (evaluated.length) {
    if (left != null && left <= 40) {
      return { label: "Passed", cls: "passed" };
    }
    const meetsAny = evaluated.some(([k, q]) => {
      const cut = k === "FG_PL" ? 5 : 3;
      return q.edge != null && q.edge >= cut;
    });
    if (!meetsAny) {
      return { label: "Below Threshold", cls: "below" };
    }
  }
  return { label: "Monitoring", cls: "monitoring" };
}

function stats(xs) {
  const valid = xs.filter((x) => x.status !== "VOID" && x.status !== "OPEN");
  const count = (s) => valid.filter((x) => x.status === s).length;
  const w = count("WON");
  const l = count("LOST");
  const p = count("PUSH");
  const graded = w + l + p;
  const decided = w + l;
  const u = valid.reduce((a, x) => a + (Number(x.units) || 0), 0);
  const c = valid.filter((x) => Number.isFinite(x.clv));
  const roiVal = graded ? (100 * u) / graded : null;
  const clvVal = c.length ? c.reduce((a, x) => a + x.clv, 0) / c.length : null;
  const wrTxt = decided ? ((100 * w) / decided).toFixed(1) + "%" : "—";
  return {
    wlp: w + "-" + l + "-" + p,
    winRate: wrTxt,
    roi: num(roiVal, "%"),
    units: num(u, "U"),
    clv: num(clvVal, " pp"),
    roiVal,
    unitsVal: u,
    clvVal,
    tracked: c.length,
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
  const showDate = full && ["WON", "LOST", "PUSH", "VOID"].includes(g.status);
  const tsMeta = full && info?.ts && Number.isFinite(Date.parse(info.ts))
    ? " · " + (showDate ? when(info.ts, { month: "short", day: "numeric" }) + " · " : "") + clock(info.ts)
    : "";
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
    esc(STRAT_TITLES[i]) +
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
    STRAT_META[i] +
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
    '</span><b class="' +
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
  const title = MKT_LABEL[key] || key;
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
    '<section class="sec" aria-label="Today NHL Market Board">' +
    '<div class="sec-head">' +
    "<h2>Market Board</h2>" +
    "<span>Pinnacle · " +
    dateText(D.day) +
    " · Both goalies confirmed in " +
    confirmedCnt +
    " of " +
    sorted.length +
    " games · " +
    quotedCnt +
    " Quoted</span>" +
    "</div>" +
    '<div class="cols">' +
    "<span>Puck Drop</span>" +
    "<span>Matchup &amp; Goalies</span>" +
    "<span>Puck Line ±1.5</span>" +
    "<span>1st Period ±0.5</span>" +
    '<span style="text-align:right">Status / Edge</span>' +
    "</div>" +
    '<div class="match-list">' +
    (filtered
      .map((g) => {
        const gamePicks = D.picks.filter((x) => x.id === g.id);
        const st = gameStatus(g, gamePicks);
        const edge = bestEdge(g);

        const evalRows = ["FG_PL", "P1_ML"]
          .map((k) => {
            const q = g.board?.[k];
            if (!q || q.prob == null) return "";
            const mst = marketStatus(g, k, q, gamePicks);
            const selText = esc(q.team) + " " + num(q.point, "", 1);
            const fairOdds = q.prob > 0 && q.prob < 1 ? fmt(1 / q.prob) : "—";
            return (
              "<tr>" +
              '<td class="eval-sel">' +
              selText +
              '<span class="eval-mkt">' +
              esc(MKT_LABEL[k]) +
              "</span></td>" +
              '<td data-label="Market Odds">' +
              fmt(q.price) +
              "</td>" +
              '<td data-label="Model Prob">' +
              (q.prob * 100).toFixed(1) +
              "%</td>" +
              '<td data-label="Fair Odds">' +
              fairOdds +
              "</td>" +
              '<td data-label="Edge" class="' +
              color(q.edge) +
              '">' +
              num(q.edge, " pp") +
              "</td>" +
              '<td><span class="pill ' +
              mst.cls +
              '">' +
              esc(mst.label) +
              "</span></td>" +
              "</tr>"
            );
          })
          .filter(Boolean)
          .join("");

        const evalBlock = evalRows
          ? '<div class="model-extras"><table class="eval-tbl" aria-label="Evaluated Selection Metrics"><thead><tr>' +
            "<th>Selection</th><th>Market Odds</th><th>Model Prob</th><th>Fair Odds</th><th>Edge</th><th>Status</th>" +
            "</tr></thead><tbody>" +
            evalRows +
            "</tbody></table></div>"
          : "";

        return (
          '<div class="match-row ' +
          (st.cls === "official" ? "has-pick" : "") +
          '">' +
          '<div class="time-cell">' +
          "<time>" +
          clock(g.start) +
          "</time>" +
          '<span class="time-tag">' +
          (g.done ? "FINAL" : st.cls === "closed" ? "LIVE / CLOSED" : "PRE-GAME") +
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
          st.cls +
          '">' +
          esc(st.label) +
          "</span>" +
          (edge != null
            ? '<span class="state-edge">Best ' + num(edge, " pp") + "</span>"
            : '<span class="state-note">' +
              esc(
                st.cls === "wait"
                  ? "Pre-release gate"
                  : st.cls === "monitoring"
                    ? "10–40m window"
                    : "—",
              ) +
              "</span>") +
          "</div>" +
          evalBlock +
          "</div>"
        );
      })
      .join("") ||
      '<div style="padding:18px 8px;color:var(--muted);font-size:12.5px">No games match the current filter.</div>') +
    "</div></section>"
  );
}

function renderTable(id, title, groups, items, get, col1Label = title) {
  const cols = [col1Label, "W-L-P", "ROI", "Units", "Avg CLV"];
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
    '<section class="sec">' +
    '<div class="sec-head"><h2 id="' +
    id +
    '">' +
    esc(title) +
    "</h2></div>" +
    '<div class="tbl-wrap" tabindex="0" role="region" aria-labelledby="' +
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

  // Compact header status trigger & footer timestamp
  $("sync").textContent = S.updated
    ? ago(S.updated) + " · ET"
    : "Syncing…";
  $("footSyncTs").textContent = S.updated
    ? stamp(S.updated) + " (" + ago(S.updated) + ")"
    : "Pending";
  const isWarn = S.error && S.error !== "OK";
  $("health").classList.toggle("warn", Boolean(isWarn));
  $("footDiag").classList.toggle("warn", Boolean(isWarn));

  // Top 1-line Slate Summary Banner (1:1 NBA structure)
  $("slateInfo").innerHTML =
    '<span class="sb-date">Today\'s Slate (' +
    esc(dateText(D.day)) +
    ")</span>" +
    '<span class="sb-sep">·</span>' +
    '<span class="sb-counts"><b>' +
    D.games.length +
    "</b> games scheduled · Both goalies confirmed in <b>" +
    confirmedGames +
    " of " +
    D.games.length +
    "</b> games" +
    (S.updated ? " · " + esc(ago(S.updated)) : "") +
    "</span>";

  $("monitor").innerHTML =
    row("Last Sync (ET)", S.updated ? stamp(S.updated) : "Pending") +
    row("Quote Source", esc(S.provider || "—")) +
    row("Confirmed Pairs", S.confirmed + " / " + S.games) +
    row("Issued / Settled", S.issued + " / " + S.settled) +
    '<div class="diag-msg">' +
    esc(S.error || "OK") +
    "</div>";

  $("odds").classList.toggle("dec", dec);

  // 4-Column KPI Strip (1:1 NBA Dashboard)
  const kpis = [
    {
      lbl: "Record",
      badge: "Early Sample",
      val: overall.wlp,
      sub: overall.graded + " Settled · Win Rate " + overall.winRate,
      cls: "",
      cardCls: "",
    },
    {
      lbl: "Official Picks",
      val: String(todayPicks.length),
      sub: todayPicks.length
        ? dateText(D.day) + " · Published Pre-Puck"
        : "Waiting on Goalie & Line Gates",
      cls: "ice",
      cardCls: "",
    },
    {
      lbl: "ROI / Net Units",
      val: overall.roi + " / " + overall.units,
      sub: "Flat 1U Stakes · All Strategies",
      cls: color(overall.unitsVal),
      cardCls:
        overall.unitsVal > 0 ? "kpi-pos" : overall.unitsVal < 0 ? "kpi-neg" : "",
    },
    {
      lbl: "Average CLV",
      note: overall.tracked + "/" + overall.graded + " tracked",
      val: overall.clv,
      sub: "vs Pinnacle Closing Lines",
      cls: color(overall.clvVal),
      cardCls:
        overall.clvVal > 0 ? "kpi-pos" : overall.clvVal < 0 ? "kpi-neg" : "",
    },
  ];

  $("kpi").innerHTML = kpis
    .map(
      (k) =>
        '<div class="kpi ' +
        k.cardCls +
        '">' +
        '<div class="l">' +
        esc(k.lbl) +
        (k.badge ? '<span class="sample-badge">' + esc(k.badge) + "</span>" : "") +
        (k.note ? '<span class="clv-coverage">' + esc(k.note) + "</span>" : "") +
        "</div>" +
        '<div class="v"><b class="' +
        k.cls +
        '">' +
        esc(k.val) +
        "</b></div>" +
        '<div class="s">' +
        esc(k.sub) +
        "</div>" +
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
        '<span class="strat-mkt">' +
        STRAT_TITLES[i] +
        "</span>" +
        '<span class="strat-meta">' +
        STRAT_META[i] +
        "</span>" +
        "</div>" +
        '<span class="strat-rule">' +
        MARKETS[i] +
        " · " +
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
        ["FG_PL", "Puck Line"],
        ["P1_ML", "1st Period"],
      ],
      market,
      (v) => (market = v),
    );
    addFilterGroup(
      [["", "All"], ...NAMES.map((n, i) => [n, STRAT_TITLES[i]])],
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
        '<section class="sec"><div class="sec-head"><h2>Official Picks · ' +
        picks.length +
        "</h2><span>" +
        dateText(day) +
        " · Timestamped Pre-Game</span></div>" +
        '<div class="picks-grid">' +
        picks.map(pickCard).join("") +
        "</div></section>";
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
        '<span class="status-strip-r">Both goalies confirmed in ' +
        confirmedGames +
        " of " +
        D.games.length +
        " games · 10–40m Gate</span>" +
        "</div>";
    }
    if (day === D.day) {
      html += renderBoard(D.games);
    }
  } else {
    if (picks.length) {
      html +=
        '<section class="sec"><div class="sec-head"><h2>Settled Plays · ' +
        picks.length +
        "</h2><span>" +
        dateText(day) +
        "</span></div>" +
        '<div class="picks-grid">' +
        picks.map(pickCard).join("") +
        "</div></section>";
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
      "Strategy",
    );
    html += renderTable(
      "tbl-monthly",
      "Monthly P&L",
      months,
      done,
      (x) => x.day.slice(0, 7),
      "Month",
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
  syncAdminControls();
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
  const rr = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

function drawFlaskLogo(targetCtx, dx, dy, sz) {
  const oc = document.createElement("canvas");
  oc.width = 128;
  oc.height = 128;
  const octx = oc.getContext("2d");
  if (!octx) return;
  octx.scale(2, 2);
  octx.strokeStyle = "#F7FAFF";
  octx.lineWidth = 5.2;
  octx.lineCap = "round";
  octx.beginPath();
  octx.moveTo(21.2, 8.4);
  octx.lineTo(42.8, 8.4);
  octx.stroke();
  octx.lineCap = "butt";
  octx.lineJoin = "round";
  octx.beginPath();
  octx.moveTo(25.6, 9.5);
  octx.lineTo(25.6, 20.5);
  octx.lineTo(7.4, 51.6);
  octx.quadraticCurveTo(6.2, 55.2, 9.5, 55.2);
  octx.lineTo(54.5, 55.2);
  octx.quadraticCurveTo(57.8, 55.2, 56.6, 51.6);
  octx.lineTo(38.4, 20.5);
  octx.lineTo(38.4, 9.5);
  octx.stroke();
  octx.globalCompositeOperation = "destination-out";
  octx.strokeStyle = "#000000";
  octx.lineWidth = 10.2;
  octx.lineCap = "square";
  octx.lineJoin = "miter";
  octx.beginPath();
  octx.moveTo(16.8, 56.4);
  octx.lineTo(30.6, 37.2);
  octx.lineTo(36.8, 42.8);
  octx.lineTo(54.6, 19.2);
  octx.stroke();
  octx.globalCompositeOperation = "source-over";
  octx.strokeStyle = "#12C993";
  octx.lineWidth = 5.2;
  octx.lineCap = "butt";
  octx.lineJoin = "miter";
  octx.beginPath();
  octx.moveTo(16.8, 56.4);
  octx.lineTo(30.6, 37.2);
  octx.lineTo(36.8, 42.8);
  octx.lineTo(54.6, 19.2);
  octx.stroke();
  targetCtx.drawImage(oc, dx, dy, sz, sz);
}

function openShare(targetDay, xs) {
  const st = buildReceipt(targetDay, xs);
  const canvas = $("canvas");
  const ctx = canvas.getContext("2d");

  const W = 1040;
  const rowH = 74;
  const H = 306 + xs.length * rowH + 68;
  canvas.width = W;
  canvas.height = H;

  // Clean dark surface matching DeltaLine receipt aesthetic (#0c1322 -> #060911)
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, "#0c1322");
  bg.addColorStop(0.55, "#080d18");
  bg.addColorStop(1, "#060911");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  // Subtle NHL cyan top ambient glow (no diagonal ribbons or heavy overlays)
  const topGlow = ctx.createRadialGradient(W * 0.5, 16, 20, W * 0.5, 16, 460);
  topGlow.addColorStop(0, "rgba(34, 211, 238, 0.09)");
  topGlow.addColorStop(1, "rgba(6, 9, 17, 0)");
  ctx.fillStyle = topGlow;
  ctx.fillRect(0, 0, W, H);

  // Outer card frame (#293041)
  drawRoundedRect(ctx, 16, 16, W - 32, H - 32, 20);
  ctx.strokeStyle = "#293041";
  ctx.lineWidth = 1.5;
  ctx.stroke();

  // Subtle NHL cyan top accent highlight inside frame edge
  const accentBar = ctx.createLinearGradient(56, 0, W - 56, 0);
  accentBar.addColorStop(0, "rgba(34, 211, 238, 0)");
  accentBar.addColorStop(0.25, "rgba(34, 211, 238, 0.65)");
  accentBar.addColorStop(0.5, "#22D3EE");
  accentBar.addColorStop(0.75, "rgba(34, 211, 238, 0.65)");
  accentBar.addColorStop(1, "rgba(34, 211, 238, 0)");
  ctx.beginPath();
  ctx.moveTo(56, 17);
  ctx.lineTo(W - 56, 17);
  ctx.strokeStyle = accentBar;
  ctx.lineWidth = 2.5;
  ctx.stroke();

  // Header brand: Flask icon + DELTALINE LAB
  drawFlaskLogo(ctx, 44, 38, 36);
  ctx.fillStyle = "#f8fafc";
  ctx.font = "900 26px Inter, -apple-system, sans-serif";
  ctx.fillText("DELTALINE", 92, 65);
  const dlW = ctx.measureText("DELTALINE ").width;
  ctx.fillStyle = "#12C993";
  ctx.font = "900 26px Inter, -apple-system, sans-serif";
  ctx.fillText("LAB", 92 + dlW, 65);

  // Right badge pill (properly clamped pill radius)
  drawRoundedRect(ctx, W - 220, 38, 176, 36, 18);
  ctx.fillStyle = "rgba(12, 19, 34, 0.92)";
  ctx.fill();
  ctx.strokeStyle = "rgba(34, 211, 238, 0.42)";
  ctx.lineWidth = 1.25;
  ctx.stroke();
  ctx.fillStyle = "#67e8f9";
  ctx.font = "800 13.5px Inter, -apple-system, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("NHL BETA · RECAP", W - 132, 60.5);
  ctx.textAlign = "left";

  ctx.fillStyle = "#8b9bb4";
  ctx.font = "700 14.5px Inter, -apple-system, sans-serif";
  ctx.fillText(dateText(targetDay) + " · PINNACLE PRE-GAME LEDGER", 44, 106);

  const boxW = (W - 88 - 36) / 4;
  const kpiData = [
    ["RECORD", st.wlp, "#f8fafc"],
    ["NET UNITS", st.units, st.unitsVal > 0 ? "#34d399" : st.unitsVal < 0 ? "#fb7185" : "#cbd5e1"],
    ["ROI", st.roi, st.roiVal > 0 ? "#34d399" : st.roiVal < 0 ? "#fb7185" : "#cbd5e1"],
    ["AVERAGE CLV", st.clv, st.clvVal > 0 ? "#34d399" : st.clvVal < 0 ? "#fb7185" : "#cbd5e1"],
  ];

  kpiData.forEach(([lbl, val, col], i) => {
    const bx = 44 + i * (boxW + 12);
    drawRoundedRect(ctx, bx, 128, boxW, 86, 14);
    ctx.fillStyle = "rgba(12, 19, 34, 0.86)";
    ctx.fill();
    ctx.strokeStyle = "#293041";
    ctx.lineWidth = 1.2;
    ctx.stroke();

    ctx.fillStyle = "#8b9bb4";
    ctx.font = "700 12px Inter, -apple-system, sans-serif";
    ctx.fillText(lbl, bx + 18, 155);
    ctx.fillStyle = col;
    ctx.font = "800 28px Inter, -apple-system, sans-serif";
    ctx.fillText(val, bx + 18, 195);
  });

  // Dashed receipt perforation divider
  ctx.save();
  ctx.setLineDash([6, 6]);
  ctx.beginPath();
  ctx.moveTo(44, 238);
  ctx.lineTo(W - 44, 238);
  ctx.strokeStyle = "#293041";
  ctx.lineWidth = 1.2;
  ctx.stroke();
  ctx.restore();

  xs.forEach((x, idx) => {
    const y = 258 + idx * rowH;
    const isWin = x.status === "WON";
    const isLoss = x.status === "LOST";
    const accent = isWin ? "#34d399" : isLoss ? "#fb7185" : "#94a3b8";

    drawRoundedRect(ctx, 44, y, W - 88, 60, 10);
    ctx.fillStyle = "rgba(12, 19, 34, 0.78)";
    ctx.fill();
    ctx.strokeStyle = "#293041";
    ctx.lineWidth = 1;
    ctx.stroke();

    drawRoundedRect(ctx, 44, y, 4, 60, 2);
    ctx.fillStyle = accent;
    ctx.fill();

    drawRoundedRect(ctx, 60, y + 16, 68, 28, 14);
    ctx.fillStyle = isWin
      ? "rgba(16, 185, 129, 0.2)"
      : isLoss
        ? "rgba(244, 63, 94, 0.2)"
        : "rgba(148, 163, 184, 0.16)";
    ctx.fill();
    ctx.fillStyle = accent;
    ctx.font = "800 12px Inter, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(x.status, 94, y + 34.5);
    ctx.textAlign = "left";

    ctx.fillStyle = "#f8fafc";
    ctx.font = "800 18px Inter, -apple-system, sans-serif";
    ctx.fillText(label(x) + "  ·  " + pair(x), 144, y + 30);
    ctx.fillStyle = "#8b9bb4";
    ctx.font = "600 13px Inter, -apple-system, sans-serif";
    ctx.fillText(x.strategy + " · CLV " + num(x.clv, " pp"), 144, y + 49);

    ctx.textAlign = "right";
    ctx.fillStyle = "#67e8f9";
    ctx.font = "800 18px Inter, -apple-system, sans-serif";
    ctx.fillText(fmt(x.price), W - 160, y + 36);
    ctx.fillStyle = accent;
    ctx.font = "800 19px Inter, -apple-system, sans-serif";
    ctx.fillText(num(x.units, "U"), W - 62, y + 36);
    ctx.textAlign = "left";
  });

  // Footer divider + metadata
  ctx.beginPath();
  ctx.moveTo(44, H - 62);
  ctx.lineTo(W - 44, H - 62);
  ctx.strokeStyle = "#293041";
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.fillStyle = "#8b9bb4";
  ctx.font = "700 12.5px Inter, -apple-system, sans-serif";
  ctx.fillText(
    "✓ TIMESTAMPED PRE-GAME  ·  FLAT 1U  ·  NOT A SPORTSBOOK",
    44,
    H - 34,
  );
  ctx.textAlign = "right";
  ctx.fillStyle = "#f8fafc";
  ctx.font = "900 14px Inter, -apple-system, sans-serif";
  ctx.fillText("deltalinelab.com", W - 44, H - 34);
  ctx.textAlign = "left";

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

$("scores").open = true;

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

const _bust = Date.now();
Promise.all(
  ["public", "status"].map((k) =>
    fetch("data/nhl_" + k + ".json?v=" + _bust, { cache: "no-store" }).then(
      (r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      },
    ),
  ),
)
  .then(([d, s]) => {
    D = d;
    S = s;
    day = d.day;
    days = [...new Set([day, ...d.picks.map((x) => x.day)])].sort();
    render();
  })
  .catch((err) => {
    console.error("NHL board load failed:", err);
    $("view").innerHTML =
      '<div class="status-strip"><span class="status-strip-l">Board data unavailable. Please refresh in a moment.</span></div>';
  });
