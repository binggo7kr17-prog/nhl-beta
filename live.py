import os, sqlite3, json, math, sys
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import faceoff as df
import predict as p

ET = ZoneInfo("America/New_York")


def now():
    return datetime.now(timezone.utc).isoformat()


def dt(t):
    return datetime.fromisoformat(t)


def minutes(a, b):
    return (dt(a) - dt(b)).total_seconds() / 60


def db(root):
    c = sqlite3.connect(root / "data/nhl_live.db")
    c.executescript("""
 create table if not exists games(id int primary key,day text,body text);
 create table if not exists quotes(id int,m text,line real,ts text,body text,primary key(id,m,line,ts));
 create table if not exists picks(id int,strategy text,body text,primary key(id,strategy));
 create table if not exists results(id int,strategy text,body text,primary key(id,strategy));
 create table if not exists quota(month text primary key,used int);
 """)
    return c


def games(c):
    return [
        json.loads(x[0]) for x in c.execute("select body from games order by day,id")
    ]


def save(c, g):
    c.execute(
        "insert or replace into games values(?,?,?)", (g["id"], g["day"], json.dumps(g))
    )


def cards(day):
    rw = {}
    dfo = {}
    try:
        for r in p.get(
            "https://www.rotowire.com/hockey/tables/projected-goalies.php", date=day
        ):
            code = lambda a: dict(
                TB="TBL",
                NJ="NJD",
                LA="LAK",
                SJ="SJS",
                MON="MTL",
                WAS="WSH",
                VEG="VGK",
                UTA="UTA",
            ).get(a, a)
            a, h = code(r["visitteam"]), code(r["hometeam"])
            for k, t in [("home", h), ("visit", a)]:
                rw[a, h, t] = (
                    r[k + "Player"],
                    r[k + "Status"],
                    None,
                    "RotoWire observed",
                )
    except Exception:
        pass
    if not rw or any(v[1] != "Confirmed" for v in rw.values()):
        try:
            r = p.requests.get(
                "https://www.dailyfaceoff.com/starting-goalies/" + day, timeout=10
            )
            r.raise_for_status()
            for a, h, t, n, s, ts, _ in df.parse(r.text, day)[0]:
                dfo[a, h, t] = (n, s, ts, "Daily Faceoff")
        except Exception:
            pass
    return rw, dfo


def confirm(g, feeds, t):
    stamps = []
    for side in ["home", "away"]:
        k = g["away"], g["home"], g[side]
        old = g.setdefault("goalies", {}).get(side, {})
        a, b = [f.get(k) for f in feeds]
        row = (
            a
            if a and a[1] == "Confirmed"
            else b
            if b and b[1] == "Confirmed"
            else a or b
        )
        name, status, ts, src = row or ("", "TBD", None, "")
        if not name or (ts and dt(ts) > dt(t)):
            status = "TBD"
        if status == "Confirmed":
            if old.get("name") == name and old.get("status") == "Confirmed":
                ts = old["ts"]
            ts = ts or t
            stamps.append(ts)
        else:
            ts = None
        g["goalies"][side] = dict(name=name, status=status, ts=ts, source=src)
    g["both_confirmed_utc"] = max(stamps, key=dt) if len(stamps) == 2 else None


def odds(c, games, day, errors):
    out = {}
    key = os.environ.get("PROPLINE_API_KEY")
    if not key:
        errors.add("PropLine key missing")
        if not os.environ.get("ODDS_API_KEY"):
            return out, "Offline"

    def extract(events, market, source):
        if isinstance(events, dict):
            events = events.get("data", events.get("events", [events]))
        for e in events:
            for g in games:
                if (df.team(e["home_team"]), df.team(e["away_team"])) != (
                    g["home"],
                    g["away"],
                ) or abs(minutes(e["commence_time"], g["start"])) > 20:
                    continue
                for bk in e["bookmakers"]:
                    if bk["key"] != "pinnacle":
                        continue
                    for mk in bk["markets"]:
                        if mk["key"] not in ["spreads", "spreads_p1"]:
                            continue
                        period = mk.get("period") or (
                            "p1" if mk["key"] == "spreads_p1" else "fg"
                        )
                        m = {"fg": "FG_PL", "p1": "P1_ML"}.get(period)
                        if not m or market and m != market:
                            continue
                        o = mk["outcomes"]
                        if len(o) != 2:
                            continue
                        a, b = sorted(o, key=lambda x: x["name"] != e["home_team"])
                        if a["name"] != e["home_team"] or b["name"] != e["away_team"]:
                            continue
                        line = float(a["point"])
                        if line != -float(b["point"]) or abs(line) != (
                            0.5 if m == "P1_ML" else 1.5
                        ):
                            continue

                        def dec(x):
                            v = float(x["price"])
                            return (
                                1 + v / 100
                                if v >= 100
                                else 1 - 100 / v
                                if v <= -100
                                else v
                            )

                        if any(
                            x.get("suspended")
                            or x.get("active") is False
                            or (
                                x.get("last_seen_at")
                                and mk.get("last_update")
                                and dt(x["last_seen_at"]) < dt(mk["last_update"])
                            )
                            for x in (a, b)
                        ):
                            continue
                        ticks = [
                            x.get("book_updated_at")
                            or x.get("last_update")
                            or (mk.get("last_update") if source == "Fallback" else None)
                            for x in (a, b)
                        ]
                        if not all(ticks):
                            continue
                        q = dict(
                            m=m,
                            line=line,
                            a=dec(a),
                            b=dec(b),
                            ticks=ticks,
                            source=source,
                        )
                        out.setdefault((g["id"], m, line), q)

    for m in ["FG_PL", "P1_ML"]:
        if not key:
            break
        try:
            params = dict(apiKey=key, markets="spreads", bookmakers="pinnacle")
            if m == "P1_ML":
                params.update(period="p1")
            extract(
                p.get(
                    "https://api.prop-line.com/v1/sports/icehockey_nhl/odds", **params
                ),
                m,
                "PropLine",
            )
        except Exception:
            errors.add("PropLine request failed")
    missing = [g for g in games if len(set(m for i, m, _ in out if i == g["id"])) < 2]
    fallback = os.environ.get("ODDS_API_KEY")
    if missing:
        errors.add("Partial Pinnacle coverage")
    if missing and fallback:
        base = "https://api.the-odds-api.com/v4/sports/icehockey_nhl/events"
        try:
            for e in p.get(base, apiKey=fallback):
                if not any(
                    g["home"] == df.team(e["home_team"])
                    and g["away"] == df.team(e["away_team"])
                    for g in missing
                ):
                    continue
                c.execute("insert or ignore into quota values(?,0)", (day[:7],))
                if not c.execute(
                    "update quota set used=used+2 where month=? and used<=498",
                    (day[:7],),
                ).rowcount:
                    break
                c.commit()
                extract(
                    p.get(
                        base + "/" + str(e["id"]) + "/odds",
                        apiKey=fallback,
                        bookmakers="pinnacle",
                        markets="spreads,spreads_p1",
                        oddsFormat="decimal",
                    ),
                    None,
                    "Fallback",
                )
        except Exception:
            errors.add("Fallback failed")
    return out, "Fallback" if any(
        x["source"] == "Fallback" for x in out.values()
    ) else "PropLine"


def observe(c, g, q, ts, model, non):
    left = minutes(g["start"], ts)
    if (
        left <= 0
        or not all(math.isfinite(v) and v > 1 for v in (q["a"], q["b"]))
        or len(q["ticks"]) != 2
        or any(dt(t) > dt(ts) for t in q["ticks"])
    ):
        return
    m, line = q["m"], q["line"]
    k = (g["id"], m, line)
    fair = q["b"] / (q["b"] + q["a"])
    q = dict(q, ts=ts, fair=fair, phase="close" if left <= 10 else "pre")
    prev = c.execute(
        "select body from quotes where id=? and m=? and line=? order by ts limit 1", k
    ).fetchone()
    if not prev:
        q["phase"] = "open"
    c.execute("insert or ignore into quotes values(?,?,?,?,?)", (*k, ts, json.dumps(q)))
    op = json.loads(prev[0]) if prev else q
    prob = model.get(m, {}).get(line)
    sign = 1 if prob is None or prob >= fair else -1
    team = g["home" if sign == 1 else "away"]
    price = q["a" if sign == 1 else "b"]
    edge = 100 * abs(prob - fair) if prob is not None else None
    steam = sign * 100 * (fair - op["fair"])
    cut = 5 if m == "FG_PL" else 3
    win = None if prob is None else prob if sign == 1 else 1 - prob
    threshold = (
        None
        if win is None or win <= cut / 100
        else (q["b" if sign == 1 else "a"]) * (1 / (win - cut / 100) - 1)
    )
    row = dict(
        q,
        team=team,
        point=line * sign,
        price=price,
        prob=win,
        edge=edge,
        steam=steam,
        cutoff=threshold,
        sign=sign,
        opening=op["ts"],
        status="PASS",
    )
    both = g.get("both_confirmed_utc")
    rules = ["FG_PL Steam"] if m == "FG_PL" and steam > 1e-8 else []
    if m == "P1_ML":
        if non:
            rules.append("P1_ML Non-B2B")
        if steam > 1e-8:
            rules.append("P1_ML Steam")
    if (
        both
        and 10 <= left <= 40
        and all(dt(t) > dt(both) for t in q["ticks"])
        and edge is not None
        and edge >= cut
        and all(v["status"] == "Confirmed" for v in g["goalies"].values())
    ):
        for rule in rules:
            pick = dict(
                row,
                **{
                    k: g[k]
                    for k in (
                        "home",
                        "away",
                        "start",
                        "day",
                        "id",
                        "goalies",
                        "both_confirmed_utc",
                    )
                },
                strategy=rule,
                tier="WATCH" if rule == "P1_ML Steam" else "MAIN",
                entry_ts=ts,
            )
            pick["status"] = "OPEN"
            c.execute(
                "insert or ignore into picks values(?,?,?)",
                (k[0], rule, json.dumps(pick)),
            )
            row["status"] = "WATCH" if rules == ["P1_ML Steam"] else "PICK"
    g.setdefault("board", {})[m] = row


def settle(c, g, score):
    for strategy, raw in c.execute(
        "select strategy,body from picks where id=?", (g["id"],)
    ).fetchall():
        x = json.loads(raw)
        m = x["m"]
        z = c.execute(
            "select body from quotes where id=? and m=? and line=? and ts>? and ts<? order by ts desc limit 1",
            (g["id"], m, x["line"], x["ts"], x["start"]),
        ).fetchone()
        close = json.loads(z[0]) if z else None
        diff = (score[m] * x["sign"] + x["point"]) if score else 0
        status = (
            "VOID"
            if not score
            else "WON"
            if diff > 0
            else "LOST"
            if diff < 0
            else "PUSH"
        )
        clv = (
            x["sign"] * 100 * (close["fair"] - x["fair"])
            if close and close["phase"] == "close" and score
            else None
        )
        r = dict(
            status=status,
            units=x["price"] - 1 if diff > 0 else -1 if diff < 0 else 0,
            clv=clv,
            closing=close,
        )
        c.execute(
            "insert or ignore into results values(?,?,?)",
            (g["id"], strategy, json.dumps(r)),
        )
    g["done"] = True


def publish(root, c, day, t, provider, errors):
    picks = [
        dict(json.loads(x), **json.loads(r or "{}"))
        for x, r in c.execute(
            "select picks.body,results.body from picks left join results using(id,strategy) order by id desc"
        )
    ]
    today = [g for g in games(c) if g["day"] == day]
    active = [x for x in picks if x["day"] == day]
    status = dict(
        updated=t,
        provider=provider,
        games=len(today),
        confirmed=sum(bool(g.get("both_confirmed_utc")) for g in today),
        issued=len(active),
        settled=sum(x["status"] != "OPEN" for x in active),
        error=" · ".join(sorted(errors)) or "OK",
    )
    for k, v in [
        ("public", dict(day=day, games=today, picks=picks)),
        ("status", status),
    ]:
        (root / f"docs/data/nhl_{k}.json").write_text(
            json.dumps(v, ensure_ascii=False, allow_nan=False), encoding="utf8"
        )
    c.commit()


def run(root=Path("."), init=False):
    day = str(datetime.now(ET).date())
    c = db(root)
    errors = set()
    provider = "Idle"
    if init:
        return publish(root, c, day, now(), "Offline", {"Awaiting first sync"})
    try:
        old = {g["id"]: g for g in games(c)}
        slate = p.schedule(day)
        pending = []
        for a in slate:
            i = a["id"]
            g = old.get(
                i,
                dict(
                    id=i,
                    day=day,
                    home=a["homeTeam"]["abbrev"],
                    away=a["awayTeam"]["abbrev"],
                    season=a["season"],
                ),
            )
            if g.get("done"):
                continue
            if (
                a["gameScheduleState"] in ("CNCL", "PPD")
                or g.get("start", a["startTimeUTC"]) != a["startTimeUTC"]
            ):
                g["start"] = g.get("start", a["startTimeUTC"])
                settle(c, g, None)
                save(c, g)
                continue
            g.update(start=a["startTimeUTC"], state=a["gameState"])
            save(c, g)
            if minutes(g["start"], now()) > 0 and g["state"] in ("FUT", "PRE"):
                pending.append(g)
        for g in games(c):
            if g.get("done") or minutes(g["start"], now()) > 0:
                continue
            try:
                box = p.game(g["id"], "boxscore")
                g["state"] = box["gameState"]
                if g["state"] in ("OFF", "FINAL"):
                    goals = p.game(g["id"], "landing")["summary"]["scoring"][0]
                    assert goals["periodDescriptor"]["number"] == 1
                    score = sum(
                        1
                        if (
                            z["teamAbbrev"].get("default")
                            if isinstance(z["teamAbbrev"], dict)
                            else z["teamAbbrev"]
                        )
                        == g["home"]
                        else -1
                        for z in goals["goals"]
                    )
                    settle(
                        c,
                        g,
                        dict(
                            FG_PL=box["homeTeam"]["score"] - box["awayTeam"]["score"],
                            P1_ML=score,
                        ),
                    )
                elif box.get("gameScheduleState") in ("PPD", "CNCL"):
                    settle(c, g, None)
                save(c, g)
            except Exception:
                errors.add("Settlement pending")
        need = [
            g
            for g in pending
            if minutes(g["start"], now()) <= 50
            or len(g.get("board", {})) < 2
            or (g.get("both_confirmed_utc") and not g.get("model"))
        ]
        if pending:
            feeds = cards(day)
            if not any(feeds):
                errors.add("Goalie feed unavailable")
            for g in pending:
                old_pair = g.get("both_confirmed_utc")
                confirm(g, feeds, now())
                if old_pair != g["both_confirmed_utc"]:
                    g.pop("model", None)
                    for v in g.get("board", {}).values():
                        v.update(prob=None, edge=None, cutoff=None)
                    if g not in need:
                        need.append(g)
                save(c, g)
        if need:
            state = None
            has_ready = any(
                g["both_confirmed_utc"] and minutes(g["start"], now()) >= 10
                for g in need
            )
            try:
                state = p.update(day, root=root)
            except Exception:
                if has_ready:
                    errors.add("Private model input missing or behind")
            models = {}
            for g in need:
                if state and g["both_confirmed_utc"]:
                    try:
                        models[g["id"]] = p.predict(state, g)
                        g["model"] = models[g["id"]][0]
                        if "FG_PL" not in models[g["id"]][0]:
                            errors.add("Awaiting roster or officials")
                    except Exception:
                        errors.add("Unverified lineup")
            prices, provider = odds(c, need, day, errors)
            for g in need:
                for (i, m, line), q in prices.items():
                    if i == g["id"]:
                        try:
                            observe(c, g, q, now(), *models.get(i, ({}, False)))
                        except (TypeError, ValueError):
                            errors.add("Invalid quote timestamp")
                save(c, g)
    except Exception as exc:
        errors.add("Sync incomplete " + type(exc).__name__)
    publish(root, c, day, now(), provider, errors)
    c.close()


if __name__ == "__main__":
    run(init="--init" in sys.argv)
