"""End-to-end offline replay through actual schedule, feed and settlement adapters."""

from unittest.mock import patch
import live as l
import tempfile, json, shutil
from pathlib import Path


def test_sync():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "data").mkdir()
        shutil.copytree("docs", root / "docs")
        clock = lambda minute: f"2026-12-30T20:{minute:02d}:00+00:00"

        def api(path, **params):
            if "schedule/" in path:
                return dict(
                    gameWeek=[
                        dict(
                            date=path.split("/")[-1],
                            games=[
                                dict(
                                    id=999,
                                    gameType=2,
                                    gameState="FINAL" if n == 59 else "PRE",
                                    gameScheduleState="OK",
                                    season=20262027,
                                    startTimeUTC=clock(59),
                                    homeTeam=dict(abbrev="TOR"),
                                    awayTeam=dict(abbrev="EDM"),
                                )
                            ],
                        )
                    ]
                )
            if "rotowire" in path:
                st = "Confirmed" if n >= 21 else "Likely"
                return [
                    dict(
                        hometeam="TOR",
                        visitteam="EDM",
                        homeStatus=st,
                        visitStatus=st,
                        homePlayer="Test Home",
                        visitPlayer="Test Away",
                    )
                ]
            if "api.prop-line" in path:
                h, a = "Toronto Maple Leafs", "Edmonton Oilers"
                line = -0.5 if "period" in params else -1.5
                outcomes = [
                    dict(name=x, price=y, point=z, book_updated_at=clock(n - 1))
                    for x, y, z in [
                        (h, 140 if n < 22 else 100 if n < 50 else -125, line),
                        (a, 100, -line),
                    ]
                ]
                return [
                    dict(
                        home_team=h,
                        away_team=a,
                        commence_time=clock(59),
                        bookmakers=[
                            dict(
                                key="pinnacle",
                                markets=[
                                    dict(
                                        key="spreads",
                                        period=params.get("period"),
                                        outcomes=outcomes,
                                    )
                                ],
                            )
                        ],
                    )
                ]
            if path.endswith("boxscore"):
                return dict(
                    gameState="FINAL", homeTeam=dict(score=4), awayTeam=dict(score=2)
                )
            if path.endswith("landing"):
                return dict(
                    summary=dict(
                        scoring=[dict(periodDescriptor=dict(number=1), goals=[])]
                    )
                )
            raise ValueError()

        with (
            patch.dict(l.os.environ, PROPLINE_API_KEY="offline"),
            patch.object(l.p, "get", api),
            patch.object(l.p.requests, "get", side_effect=ValueError),
            patch.object(
                l.p,
                "predict",
                return_value=({"FG_PL": {-1.5: 0.71}, "P1_ML": {-0.5: 0.63}}, True),
            ),
            patch.object(l.p, "update", return_value=True),
            patch.object(l, "now", lambda: clock(n)),
        ):
            for n in [10, 20, 21, 30, 31, 55, 59, 59]:
                l.run(root)
                d = json.loads((root / "docs/data/nhl_public.json").read_text())
                assert len(d["picks"]) == (0 if n < 30 else 3), d
            assert all(x["ts"] == clock(30) and x["clv"] > 0 for x in d["picks"])
            assert sorted(x["status"] for x in d["picks"]) == ["LOST", "LOST", "WON"]
    print("PASS offline schedule to settlement")


if __name__ == "__main__":
    test_sync()
