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
const clock = (t, z) =>
  new Date(t).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: z,
  });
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
function head(g) {
  return (
    '<div class="tag">' +
    g.day +
    " · " +
    clock(g.start, "America/New_York") +
    " ET · " +
    clock(g.start) +
    " local</div><h2>" +
    pair(g) +
    "</h2>" +
    ["away", "home"]
      .map((k) => {
        let a = g.goalies?.[k];
        return (
          "<div><small>" +
          esc(g[k]) +
          " · " +
          esc(a?.name || "Goalie") +
          " · " +
          esc(a?.status || "TBD") +
          (a?.ts
            ? " · " + new Date(a.ts).toISOString().slice(11, 19) + " UTC"
            : "") +
          "</small></div>"
        );
      })
      .join("")
  );
}
function line(x) {
  return (
    '<div class="split"><div class="flex"><b>' +
    label(x) +
    "</b><em>" +
    fmt(x.price) +
    "</em></div>" +
    row(
      "Fair probability",
      x.prob == null ? "—" : (100 * x.prob).toFixed(2) + "%",
    ) +
    row("Edge · cutoff", num(x.edge, " pp") + " · " + fmt(x.cutoff)) +
    row(
      "Steam " + (x.steam > 0 ? "↑" : x.steam < 0 ? "↓" : "→"),
      num(x.steam, " pp"),
    ) +
    "<small>Pinnacle · " +
    new Date(x.ts).toISOString().slice(11, 19) +
    " UTC</small></div>"
  );
}
function card(x) {
  return (
    '<article><div class="flex"><span class="tag ' +
    (x.tier === "WATCH" ? "watch" : "") +
    '">' +
    (x.tier === "WATCH" ? "WATCH · High-Variance" : "MAIN") +
    " · " +
    esc(x.strategy) +
    '</span><b class="' +
    (x.status === "LOST" ? "neg" : "pos") +
    '">' +
    esc(x.status) +
    "</b></div>" +
    head(x) +
    line(x) +
    (x.status === "OPEN"
      ? ""
      : row("Units · CLV", num(x.units, "U") + " · " + num(x.clv, " pp"))) +
    "</article>"
  );
}
function render() {
  let done = D.picks.filter((x) => x.status !== "OPEN"),
    today = D.picks.filter((x) => x.day === D.day),
    [rec, roi, u, c] = stats(done);
  $("day").textContent = D.day + " ET / NHL · 01";
  $("odds").textContent = dec ? "US / [DEC]" : "[US] / DEC";
  $("kpi").innerHTML = [
    "Today's Games",
    "Official Picks",
    "Live Record (W-L-P)",
    "ROI / Units",
    "Avg CLV",
  ]
    .map(
      (k, i) =>
        '<div class="panel"><small>' +
        k +
        "</small><b>" +
        [D.games.length, today.length, rec, roi + " / " + u, c][i] +
        "</b></div>",
    )
    .join("");
  $("monitor").innerHTML =
    '<div class="tag">Automation · ' +
    esc(S.provider) +
    "</div>" +
    esc(S.updated ? new Date(S.updated).toLocaleString() : "Pending") +
    " · " +
    S.games +
    " games / " +
    S.confirmed +
    " confirmed / " +
    S.issued +
    " issued / " +
    S.settled +
    " settled<br>Last sync · " +
    esc(S.error) +
    "<br>Flat 1U per strategy. Totals include WATCH and overlapping signals. Times are ET unless marked.";
  let day = $("date").value,
    m = $("market").value,
    s = $("strategy").value;
  ["date", "strategy", "sort"].forEach((k) => ($(k).hidden = tab === 1));
  let picks = (tab === 2 ? done : D.picks)
    .filter(
      (x) =>
        (!day || x.day === day) &&
        (!m || x.m === m) &&
        (!s || x.strategy === s),
    )
    .sort((a, b) =>
      $("sort").value === "Time"
        ? a.start.localeCompare(b.start)
        : b.edge - a.edge,
    );
  $("share").hidden = tab !== 2 || !picks.length || !day;
  let items =
    tab === 1
      ? D.games.map(
          (g) =>
            "<article>" +
            head(g) +
            ["FG_PL", "P1_ML"]
              .filter((k) => !m || m === k)
              .map((k) => {
                let fair = Object.entries(g.model?.[k] || {})
                  .map(([ln, pr]) =>
                    row(
                      esc(g.home) + " " + num(Number(ln), "", 1),
                      (pr * 100).toFixed(2) + "% / " + fmt(1 / pr),
                    ),
                  )
                  .join("");
                let v = g.board?.[k],
                  a = D.picks.filter((x) => x.id === g.id && x.m === k);
                return (
                  '<div class="split tag">' +
                  k +
                  " · " +
                  (a.some((x) => x.tier === "MAIN")
                    ? "PICK"
                    : a.length
                      ? "WATCH"
                      : "PASS") +
                  "</div>" +
                  fair +
                  (v
                    ? line(v) +
                      row(
                        "Other side",
                        esc(v.sign === 1 ? g.away : g.home) +
                          " " +
                          num(-v.point, "", 1) +
                          " · " +
                          fmt(v.sign === 1 ? v.b : v.a) +
                          (v.prob == null
                            ? ""
                            : " / " + (100 - 100 * v.prob).toFixed(2) + "%"),
                      )
                    : "<small>Awaiting two-way price</small>")
                );
              })
              .join("") +
            "</article>",
        )
      : picks.map(card);
  $("view").innerHTML =
    (items.length
      ? '<div class="grid">' + items.join("") + "</div>"
      : '<div class="panel empty"><svg width="75" height="50" viewBox="0 0 75 50"><rect x="3" y="4" width="68" height="40" rx="16" fill="none" stroke="#40576c"/><path d="M37 4V44" stroke="#40576c"/><circle cx="37" cy="24" r="9" fill="none" stroke="#52e4b2"/></svg><h2>' +
        ["No official picks yet", "No games listed", "No settled picks"][tab] +
        "</h2>" +
        (tab === 0
          ? "Publication requires two confirmed goalies and a fresh Pinnacle quote."
          : "Check the selected slate and filters.") +
        "</div>") +
    (tab === 2
      ? table(
          "Results by strategy",
          ["FG_PL Steam", "P1_ML Non-B2B", "P1_ML Steam"],
          done,
          (x) => x.strategy,
        ) +
        table(
          "Monthly P&L",
          [...new Set(done.map((x) => x.day.slice(0, 7)))],
          done,
          (x) => x.day.slice(0, 7),
        )
      : "");
  $("share").onclick = () => share(day, picks);
}
function share(day, xs) {
  let lines = [
    "DELTALINE LAB   /   NHL BETA",
    day + "    " + stats(xs).join("  ·  ") + " Avg CLV",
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
  a.download = "NHL-" + $("date").value + ".png";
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
document.querySelectorAll(".tabs button").forEach(
  (x, i, all) =>
    (x.onclick = () => {
      tab = i;
      all.forEach((y) => y.classList.toggle("on", x === y));
      $("date").value =
        i === 2
          ? D.picks.find((x) => x.status !== "OPEN")?.day || D.day
          : D.day;
      render();
    }),
);
document.querySelectorAll("input,select").forEach((x) => (x.onchange = render));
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
    $("date").value = d.day;
    render();
  })
  .catch(() => {
    $("view").textContent = "Board unavailable. Please retry.";
  });
