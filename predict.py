"""NHL v5 live inference and official NHL API state advancement."""

import gzip
import json
import os
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import requests
from cryptography.fernet import Fernet

import nhl_core as core
import official_reports as reports

MODEL = json.loads((Path(__file__).resolve().parent / "data/model.json").read_text(encoding="utf-8"))


def model_for(day):
    """Use frozen December v5 model through 2026-12-31, then transition to next-month v5 weights."""
    if day >= "2027-01-01":
        return MODEL["next"]
    return MODEL["december"]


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


def _game_officials_and_pp(i):
    try:
        _, r1, r2, hp, ho, ap, ao, _ = reports.game_summary(i)
        return [r for r in (r1, r2) if r], {"home": [hp, ho], "away": [ap, ao]}
    except Exception:
        rr = game(i, "right-rail")
        refs = [
            r["fullName"]["default"]
            for r in (rr.get("gameInfo") or {}).get("referees", [])
            if (r.get("fullName") or {}).get("default")
        ]
        hp = ho = ap = ao = 0
        for row in rr.get("teamGameStats", []):
            if row.get("category") == "powerPlay":
                h_parts = str(row.get("homeValue", "0/0")).split("/")
                a_parts = str(row.get("awayValue", "0/0")).split("/")
                if len(h_parts) == 2 and len(a_parts) == 2:
                    hp, ho = int(h_parts[0]), int(h_parts[1])
                    ap, ao = int(a_parts[0]), int(a_parts[1])
        return refs[:2], {"home": [hp, ho], "away": [ap, ao]}


def _game_skaters_by_id(i, pb):
    raw, jerseys = reports.event_summary_with_jerseys(i)
    es = {
        k: {nm: v for _, side, nm, *v in raw if side == k}
        for k in core.SIDES
    }
    try:
        return core.skaters_by_id(pb, es)
    except (KeyError, ValueError):
        return core.skaters_by_id(pb, es, jerseys)


def update(day, root=Path(".")):
    """Advance private v5 state strictly through prior completed ET slates."""
    s = load_state(root)
    d = date.fromisoformat(s["through"]) + timedelta(days=1)
    if d > date.fromisoformat(day):
        raise ValueError("State date ahead of target day")
    advanced = False
    while str(d) < day:
        day_str = str(d)
        slate = [
            g for g in schedule(day_str) if g["gameScheduleState"] not in ("PPD", "CNCL")
        ]
        if not slate:
            s["through"] = day_str
            advanced = True
            d += timedelta(days=1)
            continue
        core.begin_season(s, slate[0]["season"])
        m = model_for(day_str)
        batch = []
        for g in slate:
            if g["season"] != s["season"] or g["gameState"] not in ("FINAL", "OFF"):
                raise ValueError("Unfinished prior-day game")
            i = g["id"]
            pb = game(i, "play-by-play")
            box = game(i, "boxscore")
            if box["gameState"] not in ("FINAL", "OFF"):
                raise ValueError("Unfinished prior-day game")
            refs, power = _game_officials_and_pp(i)
            skaters = _game_skaters_by_id(i, pb)
            starters = {
                side: next(
                    p["playerId"]
                    for p in box["playerByGameStats"][side + "Team"]["goalies"]
                    if p.get("starter")
                )
                for side in core.SIDES
            }
            pre = core.roster_input(pb, starters, refs)
            e = core.events(pb)
            batch.append(core.completed(pre, box, skaters, power, e, m["xg"]))
        core.advance(s, batch)
        advanced = True
        d += timedelta(days=1)
    if advanced:
        save_state(s, root)
    return s


def key(txt):
    return re.sub("[^A-Z]", "", unicodedata.normalize("NFKD", txt.upper()))


def name(p):
    return " ".join(p[k]["default"] for k in ["firstName", "lastName"])


def predict(s, g):
    """Run v5 pregame inference through shared nhl_core functions."""
    pb = game(g["id"], "play-by-play")
    if pb["gameState"] not in ("FUT", "PRE"):
        raise ValueError("pregame only")
    starters = {}
    for side in core.SIDES:
        t = g[side]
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
            raise ValueError(f"Unresolved starter for {side} ({t})")
        starters[side] = int(ids[0])
    try:
        refs = [
            r["fullName"]["default"]
            for r in (game(g["id"], "right-rail").get("gameInfo") or {}).get("referees", [])
            if (r.get("fullName") or {}).get("default")
        ]
    except Exception:
        refs = []
    pre = core.identities(pb, starters, refs if len(refs) == 2 else [])
    m = model_for(pre["day"])
    x = core.features(s, pre)
    out = core.infer(s, pre, m["ridge"])
    return out, not (x["home_is_b2b"] or x["away_is_b2b"])
