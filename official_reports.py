"""Official NHL HTML report adapters (Game Summary & Event Summary)."""

import random
import re
import threading
import time
from collections import Counter

import requests
from lxml import html

from nhl_core import canonical, seconds

local = threading.local()


def clean(td):
    return " ".join(td.text_content().split())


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


def event_summary_with_jerseys(gid):
    """Parse official ES HTML once, returning both skater stat rows and jersey crosswalk."""
    doc = nhl_report(gid, "ES")
    out = []
    jerseys = {"home": {}, "away": {}}
    for tr in doc.xpath("//tr[count(td)=25]"):
        a = [clean(td) for td in tr.xpath("./td")]
        if a[1] == "G" or not a[0]:
            continue
        if a[1] not in ("L", "D", "C", "R", "F"):
            raise ValueError(a)
        header = tr.xpath("preceding::td[contains(@class,'sectionheading')][1]")
        side = "away" if "visitor" in header[0].get("class") else "home"
        name = canonical(a[2], a[1])
        jerseys[side][name] = int(a[0])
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
    return out, jerseys


def event_summary(gid):
    return event_summary_with_jerseys(gid)[0]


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
