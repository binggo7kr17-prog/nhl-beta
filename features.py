from collections import deque, defaultdict, Counter
import numpy as np, requests, re, time, random, unicodedata, threading
from lxml import html

local = threading.local()
WINDOWS = (0, 10, 20)
RATES = ("xgf60", "xga60", "gf60", "ga60", "sf60", "sa60")


def ratio(n, d):
    return n / d if d else np.nan


def team_features(hist):
    data = np.array(hist, dtype=float).reshape(-1, 20)
    out = {"gp": len(hist)}
    for n in WINDOWS:
        key = f"ewma{n}_" if n else "season_"
        rows = data[-n:]
        weights = (
            ((n - 1) / (n + 1)) ** np.arange(len(rows) - 1, -1, -1)
            if n
            else np.ones(len(rows))
        )
        sums = weights @ rows
        for prefix, start in [("all_", 0), ("5v5_", 7)]:
            sec, *vals = sums[start : start + 7]
            for k, v in zip(RATES, vals):
                out[key + prefix + k] = ratio(3600 * v, sec)
            out[key + prefix + "xgf_pct"] = ratio(vals[0], vals[0] + vals[1])
        out[key + "pp_xgf60"] = ratio(3600 * sums[15], sums[14])
        out[key + "pk_xga60"] = ratio(3600 * sums[17], sums[16])
        for k, v in zip(("p1_gf", "p1_ga"), sums[18:]):
            out[key + k] = ratio(v, weights.sum())
    return out


def goalie_features(pid, log, starts, prior, league):
    # sufficient stats: shots, GA, seconds, estimated GSAx, appearances
    hist = np.array(log.get(pid, []), dtype=float).reshape(-1, 5)
    prev = prior.get(pid, np.zeros(5))
    base = (prev + 10 * league) / (prev[-1] + 10)
    share = ratio(starts.count(pid), len(starts))
    out = dict(
        gp=len(hist),
        start_share=share,
        is_backup_goalie=float(share < 0.5) if starts else np.nan,
    )
    for key, stats in [
        ("prior", base),
        ("season", hist.sum(axis=0)),
        ("last15", hist[-15:].sum(axis=0)),
        ("eb", hist.sum(axis=0) + 10 * base),
    ]:
        sa, ga, secs, gsax, gp = stats
        out[key + "_sv"] = 1 - ratio(ga, sa)
        out[key + "_gaa"] = ratio(ga * 3600, secs)
        out[key + "_gsax_gp"] = ratio(gsax, gp)
    return out


def project(starts, log, prior, league):
    # No starting lineup timestamps. Use only observed starts in the previous 10 team games.
    dist = Counter(starts[-10:] or [None])
    preds = [goalie_features(pid, log, starts, prior, league) for pid in dist]
    result = {}
    for name in preds[0]:
        pairs = [
            (v[name], w) for v, w in zip(preds, dist.values()) if np.isfinite(v[name])
        ]
        result["projected_" + name] = (
            sum(v * w for v, w in pairs) / sum(w for _, w in pairs) if pairs else np.nan
        )
    return result


class Team:
    def __init__(self):
        self.ten = deque(maxlen=10)
        self.totals = defaultdict(lambda: np.zeros(4))
        self.ppg = self.ppo = 0

    def add(self, lineup, pg, po):
        self.ten.append(lineup)
        self.ppg += pg
        self.ppo += po
        for name, (pos, toi, pp, g, a, sog) in lineup.items():
            self.totals[name] += (1, g, a, sog)

    def before(self, active):
        # The only current-game input is membership, including dressed 0:00 players.
        rec = defaultdict(list)
        for game in self.ten:
            for name, vals in game.items():
                rec[name].append(vals)
        mean = {
            k: (sum(v[1] for v in a) / len(a), sum(v[2] for v in a) / len(a))
            for k, a in rec.items()
        }
        d = {k for k, x in rec.items() if x[-1][0] == "D"}
        f = set(rec) - d

        def rank(pool):
            return sorted(pool, key=lambda k: (-mean[k][0], k))

        bypoints = sorted(f, key=lambda k: (-sum(self.totals[k][1:3]), -mean[k][0], k))
        starters = {k for k, l in rec.items() if len(l) >= 3} | set(
            rank(f)[:12] + rank(d)[:6]
        )
        top = set(rank(f)[:2] + bypoints[:2] + rank(d)[:1])
        out = starters - active
        val = np.zeros(5)
        for k in sorted(out):
            val[:2] += np.array(mean[k]) / 60
            n, g, a, s = self.totals[k]
            # Half actual goals, half SOG at a fixed .10 conversion. Discount assists.
            val[3 if k in d else 2] += (0.5 * g + 0.5 * a + 0.05 * s) / n
        val[4] = bool(out & top)
        return val, (self.ppg + 4) / (self.ppo + 20)


def refkey(x):
    return re.sub("[^a-z]", "", unicodedata.normalize("NFKD", x.lower())).replace(
        "thomasjohnluxmore", "tjluxmore"
    )


def clean(td):
    return " ".join(td.text_content().split())


def seconds(s):
    if not s:
        return 0
    a, b = s.split(":")
    return int(a) * 60 + int(b)


def nhl_report(gid, kind):
    if not hasattr(local, "web"):
        local.web = requests.Session()
    year = gid // 1000000
    url = f"https://www.nhl.com/scores/htmlreports/{year}{year + 1}/{kind}{gid % 1000000:06d}.HTM"
    for i in range(5):
        time.sleep(0.2)
        try:
            r = local.web.get(url, timeout=18)
            if r.status_code == 429:
                time.sleep(max(30, float(r.headers.get("retry-after", 0))))
            r.raise_for_status()
            return html.fromstring(r.content)
        except requests.RequestException:
            if i == 4 or ("r" in locals() and r.status_code == 404):
                raise
            time.sleep(2**i + random.random())


def event_summary(gid):
    doc = nhl_report(gid, "ES")
    out = []
    for tr in doc.xpath("//tr[count(td)=25]"):
        a = [clean(td) for td in tr.xpath("./td")]
        if a[1] == "G" or not a[0]:
            continue
        if a[1] not in ("L", "D", "C", "R", "F"):
            raise ValueError(a)
        # Team Summary header identifies visitor or home independent of roster size.
        header = tr.xpath("preceding::td[contains(@class,'sectionheading')][1]")
        side = "away" if "visitor" in header[0].get("class") else "home"
        name = re.sub("[^A-Z]", "", unicodedata.normalize("NFKD", a[2].upper()))
        if name == "PETTERSSONELIAS" and a[1] == "D":
            name += "_D"
        out.append(
            (
                gid,
                side,
                name,
                a[1],
                seconds(a[9]),
                seconds(a[12]),
                *[int(a[k] or 0) for k in (3, 4, 15)],
            )
        )
    if (
        min(Counter(x[1] for x in out).values(), default=0) < 14
        or len(set(x[1] for x in out)) != 2
    ):
        raise ValueError(Counter(x[1] for x in out))
    return out


def game_summary(gid):
    doc = nhl_report(gid, "GS")
    refs = doc.xpath(
        "//tr[td[1][normalize-space(.)='Referee']]/following-sibling::tr[1]/td[1]"
    )
    ref = [
        re.sub(r"^#\d+\s*", "", clean(x))
        for x in refs[0].xpath(".//td[not(.//td)]")
        if clean(x)
    ]
    pp = [
        clean(x).split("/")[0]
        for x in doc.xpath(
            "//td[starts-with(normalize-space(.),'Power Plays (Goals-')]/following-sibling::td[1]"
        )
        if "/" in clean(x)
    ]
    if not ref or len(pp) != 2:
        raise ValueError((ref, pp))
    return (
        gid,
        *(ref + [None, None])[:2],
        *[int(z) for p in pp[::-1] for z in p.split("-")],
        len(ref),
    )


METRICS = [
    "missing_total_toi",
    "missing_pp_toi",
    "missing_fwd_value",
    "missing_def_value",
    "missing_top_skater_flag",
]
