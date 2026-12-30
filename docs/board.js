const $ = (id) => document.getElementById(id),
  esc = (x) =>
    String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
let dec = localStorage.nhlOdds === "DEC",
  tab = 0,
  D,
  S,
  receipt;
const num = (v, s = "", k = 2) =>
  v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(k) + s;
const fmt = (v) =>
  v == null
    ? "—"
    : dec
      ? v.toFixed(3)
      : v >= 2
        ? "+" + Math.round((v - 1) * 100)
        : "-" + Math.round(100 / (v - 1));
const label = (x) =>
  (x.m === "P1_ML" ? "[1P] " : "") + esc(x.team) + " " + num(x.point, "", 1);
const pair = (x) => esc(x.away) + " @ " + esc(x.home);
const row = (a, b) =>
  '<div class="row"><span>' + a + '</span><b class="num">' + b + "</b></div>";
function stats(xs) {
  const count = (s) => xs.filter((x) => x.status === s).length,
    w = count("WON"),
    l = count("LOST"),
    p = count("PUSH"),
    u = xs.reduce((a, x) => a + x.units, 0),
    c = xs.filter((x) => x.clv != null);
  return [
    w + "-" + l + "-" + p,
    num(w + l + p ? (100 * u) / (w + l + p) : null, "%"),
    num(u, "U"),
    num(c.length ? c.reduce((a, x) => a + x.clv, 0) / c.length : null, " pp"),
  ];
}
function table(title, groups, items, get) {
  let cols = [title, "W-L-P", "ROI", "Units", "Avg CLV"];
  return (
    "<h2>" +
    title +
    "</h2><table><thead><tr>" +
    cols.map((t) => "<th>" + t + "</th>").join("") +
    "</tr></thead><tbody>" +
    groups
      .map(
        (k) =>
          "<tr>" +
          [k, ...stats(items.filter((x) => get(x) === k))]
            .map(
              (t, i) => '<td data-title="' + cols[i] + '">' + esc(t) + "</td>",
            )
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table>"
  );
}
const zone = "America/New_York";
const when = (v, opts) =>
  new Intl.DateTimeFormat("en-US", { timeZone: zone, ...opts }).format(
    new Date(v),
  );
const dateText = (d) =>
  when(d + "T12:00:00Z", { month: "short", day: "numeric", year: "numeric" });
const clock = (t) => when(t, { hour: "numeric", minute: "2-digit" }) + " ET";
const stamp = (t) =>
  when(t, { month: "short", day: "numeric", year: "numeric" }) +
  " · " +
  clock(t);
let day,
  market = "",
  strategy = "",
  order = "",
  days;
const names = ["FG_PL Steam", "P1_ML Non-B2B", "P1_ML Steam"];
const info = [
  "Steam aligned · Edge ≥ 5 pp",
  "Non-B2B · Edge ≥ 3 pp",
  "Steam aligned · Edge ≥ 3 pp",
];
const codes = ["MAIN-1", "MAIN-2", "WATCH"];
const markets = ["FG_PL ±1.5", "P1_ML ±0.5", "P1_ML ±0.5"];
const rules = (x) => names.indexOf(x.strategy);
const color = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");
function goalie(g, k, full = false) {
  let a = g.goalies?.[k],
    yes = a?.status === "Confirmed";
  return `<div class="team"><b>${esc(g[k])}</b><i class="${yes ? "" : "pending"}"></i><small>${esc(a?.name || "TBD")}</small><em class="${yes ? "yes" : ""}">${esc(a?.status || "TBD")}${full && a?.ts ? " · " + clock(a.ts) : ""}</em></div>`;
}
function card(x) {
  let i = rules(x);
  return `<article class="${i === 2 ? "watchcard" : ""}"><div class="flex"><strong class="${i === 2 ? "watch" : "ice"}">${codes[i]} · ${esc(x.strategy)}</strong><span class="pill ${color(x.units)}">${esc(x.status)}</span></div>
 <h2>${pair(x)}</h2><small>${stamp(x.start)} · ${i === 0 ? "V4-Full" : "V2-A"}${i === 2 ? " · High variance" : ""}</small>
 ${goalie(x, "away", true) + goalie(x, "home", true)}<div class="big flex"><b>${label(x)}</b><b>${fmt(x.price)}</b></div>
 ${row("Fair probability", x.prob == null ? "—" : (x.prob * 100).toFixed(2) + "%") + row("Edge / cutoff", num(x.edge, " pp") + " / " + fmt(x.cutoff)) + row("Steam " + (x.steam > 0 ? "↑" : x.steam < 0 ? "↓" : "→"), num(x.steam, " pp")) + (x.status === "OPEN" ? "" : row("Units / CLV", num(x.units, "U") + " / " + num(x.clv, " pp")))}
 <small>Pinnacle · Issued ${stamp(x.ts)}</small></article>`;
}
function prices(g, k) {
  let q = g.board?.[k],
    fg = k === "FG_PL";
  return (
    '<div class="prices"><div class="mobile">' +
    (fg ? "FG PL ±1.5" : "P1 ML ±0.5") +
    "</div>" +
    ["away", "home"]
      .map(
        (side, j) =>
          `<div class="quote"><span class="mobile">${esc(g[side])}</span>${q ? num(j ? q.line : -q.line, "", 1) : "—"}<b>${fmt(j ? q?.a : q?.b)}</b></div>`,
      )
      .join("") +
    "</div>"
  );
}
function board() {
  let games = D.games.slice().sort((a, b) => a.start.localeCompare(b.start));
  return `<section class="board"><div class="board-title flex"><h2>Market Board · ${games.length}</h2><small>Pinnacle · ${dateText(D.day)}</small></div>
 <div class="cols"><span>Puck drop</span><span>Matchup / Goalies</span><span>FG PL ±1.5</span><span>P1 ML ±0.5</span><span>Model</span></div>${
   games
     .map((g) => {
       let a = D.picks.filter((x) => x.id === g.id),
         signal = a.some((x) => x.tier === "MAIN")
           ? "PICK"
           : a.length
             ? "WATCH"
             : "PASS";
       let state = g.done
         ? "Final"
         : Object.keys(g.model || {}).length
           ? "Priced"
           : g.both_confirmed_utc
             ? "Pending"
             : "Wait · G";
       let extras = ["FG_PL", "P1_ML"]
         .map((k) => {
           let q = g.board?.[k],
             fair = Object.entries(g.model?.[k] || {})
               .map(([ln, pr]) =>
                 row(
                   esc(g.home) + " " + num(+ln, "", 1),
                   (pr * 100).toFixed(2) + "% / " + fmt(1 / pr),
                 ),
               )
               .join("");
           return fair || q?.prob != null
             ? "<div><strong>" +
                 k +
                 "</strong>" +
                 fair +
                 (q?.prob != null
                   ? row(
                       label(q) + " · Edge / cutoff",
                       num(q.edge, " pp") + " / " + fmt(q.cutoff),
                     )
                   : "") +
                 "</div>"
             : "";
         })
         .join("");
       return `<div class="match"><time>${clock(g.start)}</time><div class="teams">${goalie(g, "away") + goalie(g, "home")}</div>${prices(g, "FG_PL") + prices(g, "P1_ML")}<div class="state"><span class="pill ${signal.toLowerCase()}">${signal}</span><small>${state}</small></div>${extras ? '<div style="grid-column:1/-1">' + extras + "</div>" : ""}</div>`;
     })
     .join("") || '<div class="hint">No games scheduled.</div>'
 }</section>`;
}
function group(values, current, select) {
  let el = document.createElement("div");
  el.className = "group";
  values.forEach(([v, title]) => {
    let b = document.createElement("button");
    b.textContent = title;
    b.className = v === current ? "on" : "";
    b.onclick = () => {
      select(v);
      render();
    };
    el.append(b);
  });
  $("filters").append(el);
}
function render() {
  let done = D.picks.filter((x) => x.status !== "OPEN"),
    today = D.picks.filter((x) => x.day === D.day),
    [rec, roi, u, c] = stats(done);
  $("sync").textContent = S.updated
    ? "Updated " + stamp(S.updated)
    : "Sync pending";
  $("health").classList.toggle("warn", S.error !== "OK");
  $("monitor").innerHTML =
    row("Feed", esc(S.provider)) +
    row("Confirmed", S.confirmed + " / " + S.games) +
    row("Issued / settled", S.issued + " / " + S.settled) +
    "<p>" +
    esc(S.error) +
    "</p>";
  $("odds").classList.toggle("dec", dec);
  $("kpi").innerHTML = [
    "Today's games",
    "Official picks",
    "Record · W-L-P",
    "ROI / Units",
    "Avg CLV",
  ]
    .map(
      (k, i) =>
        "<div><small>" +
        k +
        '</small><b class="' +
        (i === 1 ? "ice" : i > 2 ? color(parseFloat([roi, c][i - 3])) : "") +
        '">' +
        [D.games.length, today.length, rec, roi + " / " + u, c][i] +
        "</b></div>",
    )
    .join("");
  $("score").innerHTML =
    '<small class="metric-key">W-L-P &nbsp; / &nbsp; ROI &nbsp; / &nbsp; Units &nbsp; / &nbsp; Avg CLV</small>' +
    names
      .map((k, i) => {
        let [w, r, u, c] = stats(done.filter((x) => x.strategy === k));
        return `<div class="strategy"><span class="meta ${i === 2 ? "watch" : ""}">${codes[i]}</span><strong>${markets[i]}</strong><small>${info[i]}</small><div class="num flex"><span>${w}</span><span>${r}</span><span>${u}</span><span>${c}</span></div></div>`;
      })
      .join("");
  $("filters").replaceChildren();
  let marketTab = tab === 1;
  $("step").style.display = marketTab ? "none" : "flex";
  $("date").textContent = dateText(day);
  let i = days.indexOf(day);
  $("step").firstElementChild.disabled = i <= 0;
  $("step").lastElementChild.disabled = i === days.length - 1;
  let base = (tab === 2 ? done : D.picks).filter((x) => x.day === day);
  if (!marketTab && base.length) {
    group(
      [
        ["", "All markets"],
        ["FG_PL", "FG PL"],
        ["P1_ML", "P1 ML"],
      ],
      market,
      (v) => (market = v),
    );
    group(
      [["", "All"], ...names.map((n, i) => [n, codes[i]])],
      strategy,
      (v) => (strategy = v),
    );
    group(
      [
        ["", "Time"],
        ["edge", "Edge"],
      ],
      order,
      (v) => (order = v),
    );
  }
  let matches = (x) =>
    (!market || market === x.m) && (!strategy || strategy === x.strategy);
  let picks = base
    .filter(matches)
    .sort((a, b) => (order ? b.edge - a.edge : a.start.localeCompare(b.start)));
  let html = marketTab
    ? board()
    : picks.length
      ? '<div class="grid">' + picks.map(card).join("") + "</div>"
      : '<div class="hint">' +
        (base.length
          ? "No plays match these filters."
          : tab === 2
            ? "No settled plays on this date."
            : day === D.day
              ? "No official plays yet — waiting on confirmed goalies &amp; fresh Pinnacle lines"
              : "No plays for this date.") +
        "</div>";
  if (!tab && day === D.day) html += board();
  if (tab === 2)
    html += [
      '<section class="ledger">',
      table("Results by strategy", names, done, (x) => x.strategy),
      '</section><section class="ledger">',
      table(
        "Monthly P&L",
        [...new Set(done.map((x) => x.day.slice(0, 7)))],
        done,
        (x) => x.day.slice(0, 7),
      ),
      "</section>",
    ].join("");
  $("view").innerHTML = html;
  const results = done.filter((x) => x.day === day && matches(x));
  $("summary").textContent = results.length
    ? dateText(day) + " · " + results.length + " settled"
    : "Available after settlement";
  $("share").disabled = $("reddit").disabled = !results.length;
  $("share").onclick = () => share(day, results);
  $("reddit").onclick = () => {
    share(day, results);
    $("copy").click();
  };
}
function share(day, xs) {
  let lines = [
    "DELTALINE LAB   /   NHL BETA",
    dateText(day) + "    " + stats(xs).join("  ·  ") + " Avg CLV",
  ];
  for (let x of xs)
    lines.push(
      pair(x) + "   /   " + x.strategy,
      label(x) +
        "   " +
        fmt(x.price) +
        "   " +
        x.status +
        "   " +
        num(x.units, "U") +
        "   CLV " +
        num(x.clv, " pp"),
    );
  receipt = lines.join("\n\n");
  let a = $("canvas"),
    ctx = a.getContext("2d");
  ctx.font = "bold 30px system-ui";
  a.width = Math.min(
    1550,
    Math.max(
      940,
      ...lines.map((t) => Math.ceil(ctx.measureText(t).width) + 108),
    ),
  );
  a.height = 100 + lines.length * 58;
  ctx.fillStyle = "#0b0f14";
  ctx.fillRect(0, 0, a.width, a.height);
  lines.forEach((t, i) => {
    let size = 32;
    do {
      ctx.font = "bold " + size-- + "px system-ui";
    } while (ctx.measureText(t).width > a.width - 96 && size > 10);
    ctx.fillStyle =
      i === 0
        ? "#52e4b2"
        : t.includes("LOST")
          ? "#ff8498"
          : i % 2
            ? "#ecf5ff"
            : "#9baec3";
    ctx.fillText(t, 48, 74 + i * 58, a.width - 96);
  });
  $("copy").textContent = "Copy for Reddit";
  $("modal").showModal();
}
$("png").onclick = () => {
  let a = document.createElement("a");
  a.href = $("canvas").toDataURL();
  a.download = "NHL-" + day + ".png";
  a.click();
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(receipt);
    $("copy").textContent = "Copied";
  } catch {
    prompt("Copy results", receipt);
  }
};
$("close").onclick = () => $("modal").close();
$("odds").onclick = () => {
  dec = !dec;
  localStorage.nhlOdds = dec ? "DEC" : "US";
  render();
};

$("health").onclick = () => $("diag").showModal();
$("dismiss").onclick = () => $("diag").close();
function move(d) {
  day = d;
  market = strategy = "";
  render();
}
$("date").onclick = () => move(D.day);
$("step").firstElementChild.onclick = () => move(days[days.indexOf(day) - 1]);
$("step").lastElementChild.onclick = () => move(days[days.indexOf(day) + 1]);
$("scores").open = window.innerWidth > 800;
document.querySelectorAll(".tabs button").forEach(
  (b, i, all) =>
    (b.onclick = () => {
      tab = i;
      all.forEach((x) => x.classList.toggle("on", b === x));
      move(
        i === 2
          ? D.picks
              .filter((x) => x.status !== "OPEN")
              .map((x) => x.day)
              .sort()
              .pop() || D.day
          : D.day,
      );
    }),
);
Promise.all(
  ["public", "status"].map((k) =>
    fetch("data/nhl_" + k + ".json", { cache: "no-store" }).then((x) =>
      x.json(),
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
  .catch(() => {
    $("view").textContent = "Board unavailable. Please retry.";
  });
