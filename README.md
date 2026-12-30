# DeltaLine Lab · NHL BETA · Free Bonus

독립 공개 보드 / Separate NHL ledger, no NBA credentials, no OddsPapi requests.
Regular season 2026–27 only. Picks are timestamped simulations at published Pinnacle prices. No bet placement.

## 운영 / Setup

1. Settings → Secrets and variables → Actions → New repository secret 에 NHL 전용 `PROPLINE_API_KEY`, 선택 폴백 `ODDS_API_KEY`, 비공개 HTTPS GET 링크 `NHL_STATE_URL` 및 `NHL_CSV_URL`을 등록한다. Never reuse the NBA key. Never commit private inputs. Pricing and display rights must cover public use.
2. Settings → Pages → Source → GitHub Actions를 선택한다. Actions → NHL live → Run workflow (main). Allow workflow writes to main and deployments to github-pages. The workflow commits only the public SQLite ledger and the two JSON files, then deploys docs when Pages is enabled.
3. https://binggo7kr17-prog.github.io/nhl-beta/ 를 deltalinelab.com의 /nhl/로 프록시하거나 docs를 하위 폴더로 동기화한다. Keep the trailing slash for relative assets. Direct feeds are `data/nhl_public.json` and `data/nhl_status.json` under that URL. No custom-domain takeover is required.

## 비공개 모델 상태 / Private input contract

- Local maintainer runs `python -B export.py` only in the original research workspace. This freezes the December 2026 fold (training through Nov 30) with unchanged imputation, scaling, ridge and EN calibration. The checked-in model needs no retraining. The local private seed `data/state.gz` covers games through 2026-12-28. Provide a protected link to this gzip JSON via NHL_STATE_URL. Update that link's contents regularly with the newest state. GitHub runners read it without uploading any derived data to that storage.
- 허가된 MoneyPuck 팀별 경기 CSV를 합쳐 NHL_CSV_URL에 비공개로 제공한다. 로컬은 `data/teams.csv`를 사용한다. One row per gameId, team_code (NHL abbreviation, or team), situation (all, 5on5, 5on4, 4on5). Include iceTime in seconds, xGoalsFor, xGoalsAgainst, goalsFor, goalsAgainst, shotsOnGoalFor, shotsOnGoalAgainst. Include all regular games from the day after the seed through yesterday ET. No current-game performance enters inputs. If the seed already ends yesterday, no CSV is needed that day.
- Local mode without NHL_STATE_URL advances state.gz after successful catch-up. With a remote seed, old gaps are replayed on each new runner, so keep the seed current. Missing, late or incompatible data blocks dependent predictions. The season rollover requires a new validated export. No substitutes from the public ledger.
- NHL schedule, gamecenter, official ES/GS reports, [MoneyPuck](https://moneypuck.com/data.htm), RotoWire and Daily Faceoff are separate inputs. RotoWire lacks publication time, so we use UTC first observed confirmed and never backdate it. DFO can be inaccessible or change its markup. Missing confirmed starter identity blocks both markets. V4 also needs pregame skaters and two officials, which can arrive too late. The published lineup may still change.
- [PropLine](https://prop-line.com/docs) spreads with period p1 and full game. [Fallback](https://the-odds-api.com/sports-odds-data/betting-markets.html) spreads and spreads_p1, budgeted at two credits per event request up to 500 per calendar month. Pinnacle only. Coverage, timestamp availability and free-tier access are provider-dependent. On fallback, a market timestamp applies to the two sides of that market snapshot when individual times are absent.
- The first observed same-line pair is the opening. Entry requires both side updates strictly after confirmation and 10–40 minutes remaining. Steam is the selected side's no-vig probability change. Cutoff is the minimum quote satisfying the edge with the opposite price fixed. CLV is closing minus entry no-vig probability in percentage points. The final pair in the last ten minutes before scheduled start is used, otherwise CLV is null. Scheduled jobs can be delayed or skipped. PPD/CNCL events are void. No retrospective picks.
- MAIN V4-Full FG_PL ±1.5 steam 5 pp. MAIN V2-A P1_ML ±0.5 non-B2B 3 pp. WATCH V2-A P1_ML ±0.5 steam 3 pp. 1U per strategy. Combined totals count overlaps and WATCH. VOID excluded. Open picks are immutable. SQLite is **public**. No private data files belong under docs.
- UTC cron opens at 12:17, polls at 10 or 5 minute intervals during game windows, then checks late finals. Verify Actions and public timestamps routinely. Free schedules do not guarantee exact execution times.

## Local / 테스트

Python 3.12+ in this directory. Use environment variables only.

```sh
python -m pip install -r requirements.txt playwright
python -m playwright install chromium
python test_sync.py
python test_live.py
python live.py
python -m http.server 8000 --directory docs
```

Windows UI tests use installed Chrome. Both tests isolate mock records in temporary directories. The production command writes real data only. `python live.py --init` initializes empty public outputs on first setup. No historical research bets are imported.
