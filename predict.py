"""Only regular-season, prior-day observations may advance the private state."""

import csv, io, gzip, json, os, unicodedata, re
from datetime import date, timedelta
from collections import defaultdict, Counter
from pathlib import Path
import requests, numpy as np
from scipy.stats import skellam
import features as f

MODEL = json.loads(Path("data/model.json").read_text())


def get(url, **params):
    r = requests.get(url, params=params, timeout=12)
    r.raise_for_status()
    return r.json()


def nhl(path):
    return get("https://api-web.nhle.com/v1/" + path)


def game(i, k):
    return nhl(f"gamecenter/{i}/{k}")


def schedule(d):
    return [
        g
        for day in nhl("schedule/" + d)["gameWeek"]
        if day["date"] == d
        for g in day["games"]
        if g["gameType"] == 2
    ]


def load_bytes(key, path):
    if os.environ.get(key):
        url = os.environ[key]
        if not url.startswith("https://"):
            raise ValueError()
        r = requests.get(url, timeout=45)
        r.raise_for_status()
        return r.content
    return Path(path).read_bytes()


def squad(s, t):
    ten, tot, pg, po = s["teams"].get(t, [[], {}, 0, 0])
    obj = f.Team()
    obj.ten.extend(ten)
    obj.totals.update({k: np.array(v, float) for k, v in tot.items()})
    obj.ppg = pg
    obj.ppo = po
    return obj


def update(day):
    s = json.loads(gzip.decompress(load_bytes("NHL_STATE_URL", "data/state.gz")))
    d = date.fromisoformat(s["through"]) + timedelta(days=1)
    if d > date.fromisoformat(day):
        raise ValueError()
    mp = {}
    if d < date.fromisoformat(day):
        file = load_bytes("NHL_CSV_URL", "data/teams.csv")
        for r in csv.DictReader(io.StringIO(file.decode("utf-8-sig"))):
            sit = r["situation"]
            if sit in ["all", "5on5", "5on4", "4on5"]:
                mp.setdefault((int(r["gameId"]), r.get("team_code") or r["team"]), {})[
                    sit
                ] = [
                    float(r[k])
                    for k in "iceTime xGoalsFor xGoalsAgainst goalsFor goalsAgainst shotsOnGoalFor shotsOnGoalAgainst".split()
                ]
    while str(d) < day:
        for g in schedule(str(d)):
            if g["gameScheduleState"] in ("PPD", "CNCL"):
                continue
            if g["season"] != s["season"] or g["gameState"] not in ("FINAL", "OFF"):
                raise ValueError()
            i = g["id"]
            box = game(i, "boxscore")
            landing = game(i, "landing")
            first = landing["summary"]["scoring"][0]["goals"]
            _, r1, r2, hp, ho, ap, ao, _ = f.game_summary(i)
            players = f.event_summary(i)
            for k in ["league"] + [f.refkey(x) for x in (r1, r2) if x]:
                ev = [
                    1,
                    ho + ao,
                    box["homeTeam"]["score"] + box["awayTeam"]["score"],
                    len(first),
                    ao - ho,
                ]
                s["refs"][k] = (np.array(s["refs"].get(k, [0] * 5)) + ev).tolist()
            for side, pg, po in [("home", hp, ho), ("away", ap, ao)]:
                t = g[side + "Team"]["abbrev"]
                z = mp[i, t]
                gf = sum(
                    x["teamAbbrev"]["default"] == t
                    if isinstance(x["teamAbbrev"], dict)
                    else x["teamAbbrev"] == t
                    for x in first
                )
                ts = (
                    z["all"]
                    + z["5on5"]
                    + z["5on4"][:2]
                    + z["4on5"][::2][:2]
                    + [gf, len(first) - gf]
                )
                apps = []
                gs = box["playerByGameStats"][side + "Team"]["goalies"]
                for p in gs:
                    sec = f.seconds(p["toi"])
                    ga = p["goalsAgainst"]
                    if sec:
                        apps.append(
                            [
                                p["playerId"],
                                [
                                    p["shotsAgainst"],
                                    ga,
                                    sec,
                                    z["all"][2] * sec / z["all"][0] - ga,
                                    1,
                                ],
                            ]
                        )
                s["history"].append(
                    [
                        str(d),
                        t,
                        ts,
                        next(p["playerId"] for p in gs if p["starter"]),
                        apps,
                    ]
                )
                a = squad(s, t)
                a.add({n: v for _, b, n, *v in players if b == side}, pg, po)
                s["teams"][t] = [
                    list(a.ten),
                    {k: v.tolist() for k, v in a.totals.items()},
                    a.ppg,
                    a.ppo,
                ]
        s["through"] = str(d)
        d += timedelta(days=1)
    if not os.environ.get("NHL_STATE_URL"):
        Path("data/state.gz").write_bytes(gzip.compress(json.dumps(s).encode()))
    return s


def lambdas(m, x):
    w = MODEL[m]
    z = np.array([x[k] for k in w["cols"]], float)
    z = (np.where(np.isnan(z), w["median"], z) - w["mean"]) / w["scale"]
    return [np.exp(a + z @ b) for a, b in w["weights"]]


def probs(m, x):
    h, a = lambdas(m, x)
    if m == "P1_ML":
        return {-0.5: skellam.sf(0, h, a), 0.5: skellam.sf(-1, h, a)}
    return {
        -1.5: skellam.sf(1, h, a) + MODEL["en"] * skellam.pmf(1, h, a),
        1.5: 1 - skellam.cdf(-2, h, a) - MODEL["en"] * skellam.pmf(-1, h, a),
    }


def key(txt):
    return re.sub("[^A-Z]", "", unicodedata.normalize("NFKD", txt.upper()))


def name(p):
    return " ".join(p[k]["default"] for k in ["firstName", "lastName"])


def predict(s, g):
    if (
        s["through"] >= g["day"]
        or g["day"] <= MODEL["trained"]
        or g["season"] != s["season"]
    ):
        raise ValueError()
    today = date.fromisoformat(g["day"]).toordinal()
    logs = defaultdict(list)
    last = {}
    starts = defaultdict(list)
    ns = Counter()
    hist = defaultdict(list)
    dates = defaultdict(list)
    for day, t, ts, pid, apps in s["history"]:
        assert day < g["day"]
        n = date.fromisoformat(day).toordinal()
        starts[t].append(pid)
        ns[pid] += 1
        hist[t].append(ts)
        dates[t].append(n)
        for k, v in apps:
            logs[k].append(v)
            last[k] = n
    prior = {int(k): np.array(v) for k, v in s["prior"].items()}
    league = np.array(s["league"])
    x = {}
    missing = []
    pp = 0
    pb = game(g["id"], "play-by-play")
    if pb["gameState"] not in ("FUT", "PRE"):
        raise ValueError()
    for side in ("home", "away"):
        t = g[side]
        ds = dates[t]
        rest = today - ds[-1] - 1
        ps = [p for p in pb["rosterSpots"] if p["teamId"] == pb[side + "Team"]["id"]]
        goalies = [p for p in ps if p["positionCode"] == "G"] or nhl(
            "roster/" + t + "/current"
        )["goalies"]
        ids = [
            p["playerId"] if "playerId" in p else p["id"]
            for p in goalies
            if key(name(p)) == key(g["goalies"][side]["name"])
        ]
        if len(ids) != 1:
            raise ValueError()
        pid = ids[0]
        z = f.team_features(hist[t])
        z.update(
            rest_days=rest,
            is_b2b=int(rest == 0),
            is_b2b_away=int(rest == 0 and side == "away"),
            is_3in4=int(len(ds) > 1 and today - ds[-2] <= 3),
        )
        z.update(f.project(starts[t], logs, prior, league))
        st = f.goalie_features(pid, logs, starts[t], prior, league)
        st.update(
            starts=ns[pid],
            goalie_rest_days=today - last[pid] - 1 if pid in last else np.nan,
        )
        z.update({"starter_" + k: v for k, v in st.items()})
        active = set()
        for p in ps:
            if p["positionCode"] == "G":
                continue
            nm = key(p["lastName"]["default"] + p["firstName"]["default"])
            active.add(
                nm
                + ("_D" if nm == "PETTERSSONELIAS" and p["positionCode"] == "D" else "")
            )
        if 16 <= len(active) <= 18:
            v, rate = squad(s, t).before(active)
            missing.append(v)
            pp += rate
            z.update(zip(f.METRICS, v))
        x.update({side + "_" + k: v for k, v in z.items()})
    for k, col in [
        ("rest_diff", "rest_days"),
        ("starter_sv_diff", "starter_eb_sv"),
        ("starter_gsax_diff", "starter_eb_gsax_gp"),
        ("backup_mismatch", "starter_is_backup_goalie"),
    ]:
        x[k] = x["home_" + col] - x["away_" + col]
    x["backup_mismatch"] = abs(x["backup_mismatch"])
    out = {"P1_ML": probs("P1_ML", x)}
    if len(missing) == 2:
        try:
            refs = game(g["id"], "right-rail")["gameInfo"]["referees"]
        except Exception:
            refs = []
        if len(refs) == 2:
            x.update(
                {k + "_diff": v for k, v in zip(f.METRICS, missing[0] - missing[1])}
            )

            def rate(z):
                n, *r = s["refs"].get(f.refkey(z["fullName"]["default"]), [0] * 5)
                l, *p = s["refs"]["league"]
                return (np.array(r) + 30 * np.array(p) / l) / (n + 30)

            rr = np.mean(list(map(rate, refs)), axis=0)
            x.update(
                zip(
                    [
                        "ref_penalties_pg",
                        "ref_total_goals_pg",
                        "ref_p1_goals_pg",
                        "ref_home_pen_diff",
                    ],
                    rr,
                )
            )
            x["ref_pp_interaction"] = rr[0] * pp
            out["FG_PL"] = probs("FG_PL", x)
    return out, not (x["home_is_b2b"] or x["away_is_b2b"])
