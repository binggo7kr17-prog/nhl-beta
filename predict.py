"""Only regular-season, prior-day observations may advance the private state."""

import gzip, json, math, os, re, unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import numpy as np
import requests
from cryptography.fernet import Fernet
from scipy.stats import skellam
import features as f

MODEL = json.loads((Path(__file__).resolve().parent / "data/model.json").read_text())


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


def encrypt_state(state, key):
    raw = gzip.compress(json.dumps(state, separators=(",", ":")).encode("utf-8"))
    return Fernet(key.strip().encode("utf-8")).encrypt(raw)


def decrypt_state(token, key):
    raw = Fernet(key.strip().encode("utf-8")).decrypt(token)
    return json.loads(gzip.decompress(raw).decode("utf-8"))


def _atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def load_state(root=Path(".")):
    root = Path(root)
    enc_path = root / "data/state.enc"
    gz_path = root / "data/state.gz"
    key = os.environ.get("NHL_STATE_KEY", "").strip()
    if key and enc_path.exists():
        return decrypt_state(enc_path.read_bytes(), key)
    if gz_path.exists():
        return json.loads(gzip.decompress(gz_path.read_bytes()).decode("utf-8"))
    if enc_path.exists():
        raise ValueError("NHL_STATE_KEY missing for encrypted state")
    raise FileNotFoundError("No NHL state file found")


def save_state(state, root=Path(".")):
    root = Path(root)
    enc_path = root / "data/state.enc"
    gz_path = root / "data/state.gz"
    key = os.environ.get("NHL_STATE_KEY", "").strip()
    if key:
        _atomic_write(enc_path, encrypt_state(state, key))
    if gz_path.exists() or not key:
        _atomic_write(
            gz_path,
            gzip.compress(json.dumps(state, separators=(",", ":")).encode("utf-8")),
        )


def squad(s, t):
    ten, tot, pg, po = s["teams"].get(t, [[], {}, 0, 0])
    obj = f.Team()
    obj.ten.extend(ten)
    obj.totals.update({k: np.array(v, float) for k, v in tot.items()})
    obj.ppg = pg
    obj.ppo = po
    return obj


def _shot_xg(play, prev_shot_t, prev_team, t_abs):
    d = play.get("details") or {}
    x, y = d.get("xCoord"), d.get("yCoord")
    if x is None or y is None:
        return 0.05 if play.get("typeDescKey") != "missed-shot" else 0.022
    dx = max(0.0, 89.0 - abs(float(x)))
    dy = abs(float(y))
    dist = math.hypot(dx, dy)
    angle = math.degrees(math.atan2(dy, max(dx, 0.5)))
    st = (d.get("shotType") or "wrist").lower()
    if not d.get("goalieInNetId"):
        return 0.42 if dist < 60 else 0.18
    # Calibrated logistic xG matching MoneyPuck league-average scale from NHL PBP shots
    logit = -0.87 - 0.055 * dist - 0.014 * angle
    if st in ("tip-in", "deflected"):
        logit += 0.42
    elif st == "wrap-around":
        logit -= 0.15
    elif st == "backhand":
        logit += 0.05
    elif st == "slap":
        logit -= 0.12
    elif st == "snap":
        logit += 0.08
    if (
        prev_team == d.get("eventOwnerTeamId")
        and prev_shot_t is not None
        and 0 < (t_abs - prev_shot_t) <= 3
    ):
        logit += 0.85
    if play.get("typeDescKey") == "missed-shot":
        logit -= 0.35
    return 1.0 / (1.0 + math.exp(-logit))


def _valid_sit(code):
    return (
        isinstance(code, str)
        and len(code) == 4
        and code.isdigit()
        and code[1] in "3456"
        and code[2] in "3456"
    )


def nhl_game_stats(pb):
    """Build per-side [all, 5on5, 5on4, 4on5] stats purely from official NHL play-by-play."""
    hid = pb["homeTeam"]["id"]
    aid = pb["awayTeam"]["id"]
    by_per = defaultdict(list)
    for play in pb.get("plays", []):
        pd = play.get("periodDescriptor") or {}
        if pd.get("periodType") == "SO":
            continue
        by_per[int(pd.get("number", 1))].append(play)

    all_sec = 0.0
    s55_sec = 0.0
    h54_sec = 0.0
    a54_sec = 0.0
    # [xG, goals, SOG]
    acc = {
        (side, sit): [0.0, 0.0, 0.0]
        for side in ("home", "away")
        for sit in ("all", "5on5", "5on4", "4on5")
    }

    for pnum, plist in sorted(by_per.items()):
        pmax = (
            1200
            if pnum <= 3
            else max((f.seconds(p.get("timeInPeriod")) for p in plist), default=0)
        )
        cur_t = 0
        cur_code = "1551"
        prev_shot_t = None
        prev_team = None
        for play in plist:
            t = f.seconds(play.get("timeInPeriod"))
            code = play.get("situationCode")
            dt = max(0, t - cur_t)
            if dt:
                all_sec += dt
                if cur_code == "1551":
                    s55_sec += dt
                elif cur_code == "1451":
                    h54_sec += dt
                elif cur_code == "1541":
                    a54_sec += dt
            cur_t = t
            if _valid_sit(code):
                cur_code = code

            tk = play.get("typeDescKey")
            if tk in ("goal", "shot-on-goal", "missed-shot"):
                d = play.get("details") or {}
                tid = d.get("eventOwnerTeamId")
                side = "home" if tid == hid else "away" if tid == aid else None
                if not side:
                    continue
                t_abs = (pnum - 1) * 1200 + t
                xg = _shot_xg(play, prev_shot_t, prev_team, t_abs)
                is_g = 1.0 if tk == "goal" else 0.0
                is_s = 1.0 if tk in ("goal", "shot-on-goal") else 0.0

                a_all = acc[(side, "all")]
                a_all[0] += xg
                a_all[1] += is_g
                a_all[2] += is_s

                if cur_code == "1551":
                    a_55 = acc[(side, "5on5")]
                    a_55[0] += xg
                    a_55[1] += is_g
                    a_55[2] += is_s
                elif cur_code == "1451":
                    sit = "5on4" if side == "home" else "4on5"
                    a_st = acc[(side, sit)]
                    a_st[0] += xg
                    a_st[1] += is_g
                    a_st[2] += is_s
                elif cur_code == "1541":
                    sit = "5on4" if side == "away" else "4on5"
                    a_st = acc[(side, sit)]
                    a_st[0] += xg
                    a_st[1] += is_g
                    a_st[2] += is_s

                prev_shot_t = t_abs
                prev_team = tid

        if pmax > cur_t:
            dt = pmax - cur_t
            all_sec += dt
            if cur_code == "1551":
                s55_sec += dt
            elif cur_code == "1451":
                h54_sec += dt
            elif cur_code == "1541":
                a54_sec += dt

    out = {}
    for side, opp, pp_sec, pk_sec in [
        ("home", "away", h54_sec, a54_sec),
        ("away", "home", a54_sec, h54_sec),
    ]:
        out[side] = {
            "all": [
                all_sec,
                acc[(side, "all")][0],
                acc[(opp, "all")][0],
                acc[(side, "all")][1],
                acc[(opp, "all")][1],
                acc[(side, "all")][2],
                acc[(opp, "all")][2],
            ],
            "5on5": [
                s55_sec,
                acc[(side, "5on5")][0],
                acc[(opp, "5on5")][0],
                acc[(side, "5on5")][1],
                acc[(opp, "5on5")][1],
                acc[(side, "5on5")][2],
                acc[(opp, "5on5")][2],
            ],
            "5on4": [
                pp_sec,
                acc[(side, "5on4")][0],
                acc[(opp, "4on5")][0],
                acc[(side, "5on4")][1],
                acc[(opp, "4on5")][1],
                acc[(side, "5on4")][2],
                acc[(opp, "4on5")][2],
            ],
            "4on5": [
                pk_sec,
                acc[(side, "4on5")][0],
                acc[(opp, "5on4")][0],
                acc[(side, "4on5")][1],
                acc[(opp, "5on4")][1],
                acc[(side, "4on5")][2],
                acc[(opp, "5on4")][2],
            ],
        }
    return out


def _game_officials_and_pp(i):
    try:
        _, r1, r2, hp, ho, ap, ao, _ = f.game_summary(i)
        return r1, r2, hp, ho, ap, ao
    except Exception:
        rr = game(i, "right-rail")
        refs = [
            r["fullName"]["default"]
            for r in (rr.get("gameInfo") or {}).get("referees", [])
            if (r.get("fullName") or {}).get("default")
        ]
        r1, r2 = (refs + [None, None])[:2]
        hp = ho = ap = ao = 0
        for row in rr.get("teamGameStats", []):
            if row.get("category") == "powerPlay":
                h_parts = str(row.get("homeValue", "0/0")).split("/")
                a_parts = str(row.get("awayValue", "0/0")).split("/")
                if len(h_parts) == 2 and len(a_parts) == 2:
                    hp, ho = int(h_parts[0]), int(h_parts[1])
                    ap, ao = int(a_parts[0]), int(a_parts[1])
        return r1, r2, hp, ho, ap, ao


def _game_skaters(i, pb, box):
    try:
        return f.event_summary(i)
    except Exception:
        roster = {p["playerId"]: p for p in pb.get("rosterSpots", [])}
        out = []
        for side in ("home", "away"):
            pbg = box.get("playerByGameStats", {}).get(side + "Team", {})
            for grp in ("forwards", "defense"):
                for p in pbg.get(grp, []):
                    pid = p["playerId"]
                    spot = roster.get(pid)
                    if spot:
                        nm = key(
                            spot["lastName"]["default"] + spot["firstName"]["default"]
                        )
                        pos = spot.get("positionCode") or p.get("position") or "F"
                    else:
                        nm = key((p.get("name") or {}).get("default", ""))
                        pos = p.get("position") or "F"
                    if not nm or pos == "G":
                        continue
                    if nm == "PETTERSSONELIAS" and pos == "D":
                        nm += "_D"
                    out.append(
                        (
                            i,
                            side,
                            nm,
                            pos,
                            f.seconds(p.get("toi")),
                            0,
                            int(p.get("goals") or 0),
                            int(p.get("assists") or 0),
                            int(p.get("sog") or 0),
                        )
                    )
        return out


def update(day, root=Path(".")):
    s = load_state(root)
    d = date.fromisoformat(s["through"]) + timedelta(days=1)
    if d > date.fromisoformat(day):
        raise ValueError("State date ahead of target day")
    advanced = False
    while str(d) < day:
        for g in schedule(str(d)):
            if g["gameScheduleState"] in ("PPD", "CNCL"):
                continue
            if g["season"] != s["season"] or g["gameState"] not in ("FINAL", "OFF"):
                raise ValueError("Unfinished prior-day game")
            i = g["id"]
            box = game(i, "boxscore")
            landing = game(i, "landing")
            pb = game(i, "play-by-play")
            scoring = (landing.get("summary") or {}).get("scoring", [])
            first = next(
                (
                    x.get("goals", [])
                    for x in scoring
                    if (x.get("periodDescriptor") or {}).get("number") == 1
                ),
                [],
            )
            r1, r2, hp, ho, ap, ao = _game_officials_and_pp(i)
            players = _game_skaters(i, pb, box)
            stats_by_side = nhl_game_stats(pb)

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
                z = stats_by_side[side]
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
                all_sec = max(z["all"][0], 1.0)
                for p in gs:
                    sec = f.seconds(p.get("toi"))
                    ga = int(p.get("goalsAgainst") or 0)
                    if sec:
                        apps.append(
                            [
                                p["playerId"],
                                [
                                    int(p.get("shotsAgainst") or 0),
                                    ga,
                                    sec,
                                    z["all"][2] * sec / all_sec - ga,
                                    1,
                                ],
                            ]
                        )
                starter_id = next(
                    (p["playerId"] for p in gs if p.get("starter")), None
                )
                if starter_id is None and gs:
                    starter_id = max(gs, key=lambda p: f.seconds(p.get("toi")))[
                        "playerId"
                    ]
                s["history"].append(
                    [
                        str(d),
                        t,
                        ts,
                        starter_id,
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
        advanced = True
        d += timedelta(days=1)
    if advanced:
        save_state(s, root)
    return s


def lambdas(m, x):
    w = MODEL[m]
    z = np.array([x[k] for k in w["cols"]], float)
    z = (np.where(~np.isfinite(z), w["median"], z) - w["mean"]) / w["scale"]
    return [float(np.exp(a + z @ b)) for a, b in w["weights"]]


def probs(m, x):
    h, a = lambdas(m, x)
    if m == "P1_ML":
        return {-0.5: float(skellam.sf(0, h, a)), 0.5: float(skellam.sf(-1, h, a))}
    return {
        -1.5: float(skellam.sf(1, h, a) + MODEL["en"] * skellam.pmf(1, h, a)),
        1.5: float(1 - skellam.cdf(-2, h, a) - MODEL["en"] * skellam.pmf(-1, h, a)),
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
