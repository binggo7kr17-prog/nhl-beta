"""Local maintainer only. Reproduce final validated December fold and compact state."""

import sys, inspect, json, gzip
from pathlib import Path

sys.path.insert(0, str(Path.cwd().parent))
import build_nhl_master as m
from scripts import backtest_nhl_v4 as v
from scripts import build_nhl_v4_features as b
from scripts import fetch_dailyfaceoff_confirmations as df
import numpy as np, pandas as pd
from collections import defaultdict
from threadpoolctl import threadpool_limits

src = inspect.getsource(b)
Path("features.py").write_text(
    """from collections import deque,defaultdict,Counter
import numpy as np, requests, re, time, random, unicodedata, threading
from lxml import html
local=threading.local()
WINDOWS=(0,10,20)
RATES=('xgf60','xga60','gf60','ga60','sf60','sa60')
"""
    + "".join(
        inspect.getsource(x) + "\n"
        for x in [
            m.ratio,
            m.team_features,
            m.goalie_features,
            m.project,
            b.Team,
            b.refkey,
            b.clean,
            b.seconds,
            b.nhl_report,
            b.event_summary,
            b.game_summary,
        ]
    )
    + "\nMETRICS="
    + repr(b.METRICS),
    encoding="utf8",
)
Path("faceoff.py").write_text(
    """from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
import re,json,unicodedata
UTC=timezone.utc
PACIFIC=ZoneInfo('America/Los_Angeles')
"""
    + "TEAMS="
    + repr(df.TEAMS)
    + "\nSTATUS="
    + repr(df.STATUS)
    + "\n"
    + "".join(
        inspect.getsource(x) + "\n"
        for x in [df.norm, df.team, df.timestamp, df.HTML, df.json_cards, df.parse]
    ),
    encoding="utf8",
)
g, base = v.master()
g = g.merge(pd.read_parquet(b.FEATURES), on=["game_id", "date_et"])
train = g[g.date_et < "2026-12-01"]
model = {"en": v.v2.v1.calibration(train)["en_rate"], "trained": train.date_et.max()}
with threadpool_limits(limits=1):
    for name, cols, targets in [
        ("P1_ML", base, ["home_p1_goals", "away_p1_goals"]),
        ("FG_PL", base + b.INJ + b.REF, ["home_non_en", "away_non_en"]),
    ]:
        weights = []
        X = train[cols].to_numpy(float)
        for y in targets:
            a, s, r = v.v2.v1.model("A").fit(X, train[y].to_numpy())
            weights.append([r.intercept_, r.coef_.tolist()])
        model[name] = dict(
            cols=cols,
            median=a.statistics_.tolist(),
            mean=s.mean_.tolist(),
            scale=s.scale_.tolist(),
            weights=weights,
        )
Path("data/model.json").write_text(json.dumps(model, allow_nan=False))
games, sk, _ = b.sources()
with b.ro(b.RAW / "nhl_boxscores.db") as c:
    games = games.merge(
        pd.read_sql(
            "select game_id,raw_json,home_starter_id,away_starter_id from boxscores", c
        )
    )
with b.ro(b.RAW / "nhl_moneypuck.db") as c:
    mp = m.read_mp(c)
    prior, league = m.prior_table(c, 2026)
state = dict(
    prior=prior,
    league=league,
    teams={},
    refs={},
    history=[],
    through="2026-12-28",
    season=20262027,
)
for x in games.itertuples():
    event = np.array(
        [
            1,
            x.home_ppo + x.away_ppo,
            x.home_score + x.away_score,
            x.home_p1_goals + x.away_p1_goals,
            x.away_ppo - x.home_ppo,
        ]
    )
    for k in ["league"] + [b.refkey(t) for t in [x.ref1, x.ref2] if pd.notna(t)]:
        state["refs"][k] = state["refs"].get(k, 0) + event
    if x.season != 20262027:
        continue
    for side, (team, ts, pid, apps) in zip(["home", "away"], m.get_results(x, mp)[1]):
        t = state["teams"].setdefault(team, b.Team())
        t.add(sk[x.game_id, side], getattr(x, side + "_ppg"), getattr(x, side + "_ppo"))
        state["history"].append([x.date_et, team, ts, pid, apps])
for k, t in state["teams"].items():
    state["teams"][k] = [list(t.ten), dict(t.totals), t.ppg, t.ppo]
with gzip.open("data/state.gz", "wt") as f:
    json.dump(state, f, default=lambda x: x.tolist())
print(model["trained"], len(state["history"]))
