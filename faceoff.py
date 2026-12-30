from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
import re, json, unicodedata

UTC = timezone.utc
PACIFIC = ZoneInfo("America/Los_Angeles")
TEAMS = {
    "anaheimducks": "ANA",
    "arizonacoyotes": "ARI",
    "bostonbruins": "BOS",
    "buffalosabres": "BUF",
    "carolinahurricanes": "CAR",
    "columbusbluejackets": "CBJ",
    "calgaryflames": "CGY",
    "chicagoblackhawks": "CHI",
    "coloradoavalanche": "COL",
    "dallasstars": "DAL",
    "detroitredwings": "DET",
    "edmontonoilers": "EDM",
    "floridapanthers": "FLA",
    "losangeleskings": "LAK",
    "minnesotawild": "MIN",
    "montrealcanadiens": "MTL",
    "newjerseydevils": "NJD",
    "nashvillepredators": "NSH",
    "newyorkislanders": "NYI",
    "newyorkrangers": "NYR",
    "ottawasenators": "OTT",
    "philadelphiaflyers": "PHI",
    "pittsburghpenguins": "PIT",
    "seattlekraken": "SEA",
    "sanjosesharks": "SJS",
    "stlouisblues": "STL",
    "tampabaylightning": "TBL",
    "torontomapleleafs": "TOR",
    "utahhockeyclub": "UTA",
    "utahmammoth": "UTA",
    "vancouvercanucks": "VAN",
    "vegasgoldenknights": "VGK",
    "winnipegjets": "WPG",
    "washingtoncapitals": "WSH",
    "ana": "ANA",
    "ari": "ARI",
    "bos": "BOS",
    "buf": "BUF",
    "car": "CAR",
    "cbj": "CBJ",
    "cgy": "CGY",
    "chi": "CHI",
    "col": "COL",
    "dal": "DAL",
    "det": "DET",
    "edm": "EDM",
    "fla": "FLA",
    "lak": "LAK",
    "min": "MIN",
    "mtl": "MTL",
    "njd": "NJD",
    "nsh": "NSH",
    "nyi": "NYI",
    "nyr": "NYR",
    "ott": "OTT",
    "phi": "PHI",
    "pit": "PIT",
    "sea": "SEA",
    "sjs": "SJS",
    "stl": "STL",
    "tbl": "TBL",
    "tor": "TOR",
    "uta": "UTA",
    "van": "VAN",
    "vgk": "VGK",
    "wpg": "WPG",
    "wsh": "WSH",
    "utah": "UTA",
    "utahhc": "UTA",
    "montralcanadiens": "MTL",
}
STATUS = (
    "Confirmed",
    "Likely",
    "Unconfirmed",
    "Expected",
    "Probable",
    "Projected",
    "Possible",
    "Unknown",
)


def norm(x):
    return re.sub(
        "[^a-z0-9]",
        "",
        unicodedata.normalize("NFKD", str(x))
        .encode("ascii", "ignore")
        .decode()
        .lower(),
    )


def team(x):
    if isinstance(x, dict):
        for k in (
            "abbreviation",
            "abbrev",
            "shortName",
            "name",
            "fullName",
            "teamName",
            "code",
            "slug",
        ):
            t = team(x.get(k, ""))
            if t:
                return t
        return team(str(x.get("city", "")) + " " + str(x.get("nickname", "")))
    return TEAMS.get(norm(x))


def timestamp(s, day):
    if not s:
        return None
    s = str(s).strip()
    iso = re.search(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)", s
    )
    if iso:
        dt = datetime.fromisoformat(iso[0])
    else:
        m = re.search(r"(\d{1,2}:\d\d)\s*([ap]m)\s*(P[DS]T)\b", s, re.I)
        if not m:
            return None
        date = day
        prior = s[: m.start()].strip("@, ")
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%B %d", "%b %d"):
            try:
                dt = datetime.strptime(prior, fmt)
                date = dt.replace(year=int(day[:4])).date().isoformat()
                break
            except ValueError:
                pass
        local = datetime.strptime(date + " " + m[1] + " " + m[2], "%Y-%m-%d %I:%M %p")
        dt = next(
            (
                v
                for fold in [0, 1]
                if (v := local.replace(tzinfo=PACIFIC, fold=fold)).tzname()
                == m[3].upper()
                and v.astimezone(UTC).astimezone(PACIFIC).replace(tzinfo=None) == local
            ),
            None,
        )
        if not dt:
            return None
        # Minute-only values are rounded up to avoid entering before publication.
        dt = dt.astimezone(UTC) + timedelta(minutes=1)
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class HTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.script = None
        self.data = []
        self.next = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.script = dict(attrs).get("id", "other")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.script = None

    def handle_data(self, value):
        if self.script == "__NEXT_DATA__":
            self.next.append(value)
        elif self.script is None and value.strip():
            self.data.append(value.strip())


def json_cards(obj, day):
    def walk(x):
        if isinstance(x, dict):
            yield x
            for child in x.values():
                yield from walk(child)
        elif isinstance(x, list):
            for child in x:
                yield from walk(child)

    rows = {}
    for x in walk(obj):
        away, home = [team(x.get(k + "Team") or x.get(k)) for k in ("away", "home")]
        if not home or not away:
            continue
        for side, t in [("away", away), ("home", home)]:
            a = (
                x.get(side + "Goalie")
                or x.get(side + "StartingGoalie")
                or x.get(side)
                or {}
            )
            if not isinstance(a, dict):
                continue
            p = a.get("player") or a.get("goalie") or a
            if not isinstance(p, dict):
                continue
            name = (
                p.get("fullName")
                or p.get("name")
                or (
                    str(p.get("firstName", "")) + " " + str(p.get("lastName", ""))
                ).strip()
            )
            state = str(
                a.get("status")
                or a.get("confirmationStatus")
                or x.get(side + "GoalieStatus", "")
            ).title()
            if not name or state not in STATUS:
                continue
            ts = (
                timestamp(
                    a.get("confirmedAt")
                    or a.get("confirmationTime")
                    or a.get("confirmationDate")
                    or x.get(side + "GoalieConfirmedAt"),
                    day,
                )
                if state == "Confirmed"
                else None
            )
            if state == "Confirmed" and not ts:
                continue
            rows[away, home, t] = (away, home, t, name, state, ts, "next")
    return rows


def parse(body, day):
    h = HTML()
    h.feed(body)
    rows = {}
    if h.next:
        try:
            rows = json_cards(json.loads("".join(h.next)), day)
        except (ValueError, TypeError):
            pass
    lines = [s.strip() for s in "\n".join(h.data).splitlines() if s.strip()]
    expected = None
    events = []
    for i, line in enumerate(lines):
        count = re.fullmatch(r"(\d+) of (\d+) confirmed", line, re.I)
        if count:
            expected = int(count[2])
        if " at " in line:
            away, home = map(team, line.split(" at ", 1))
            if away and home:
                events.append((i, away, home))
    for j, (start, away, home) in enumerate(events):
        end = events[j + 1][0] if j + 1 < len(events) else len(lines)
        block = lines[start + 1 : end]
        states = [i for i, l in enumerate(block) if l.title() in STATUS]
        if len(states) != 2:
            continue
        for t, i in zip((away, home), states):
            if not i:
                continue
            status = block[i].title()
            value = block[i - 1]
            stamp = (
                timestamp(" ".join(block[i + 1 : i + 3]).split("Show More")[0], day)
                if status == "Confirmed"
                else None
            )
            rows.setdefault(
                (away, home, t), (away, home, t, value, status, stamp, "body")
            )
    return list(rows.values()), expected
