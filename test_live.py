from tempfile import TemporaryDirectory
import threading, shutil, json
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright
import live as l


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def fixture(root):
    c = l.db(root)
    t = lambda mm: f"2026-12-30T20:{mm:02d}:00+00:00"
    day = "2026-12-30"
    g = dict(id=1, day=day, start=t(59), away="EDM", home="TOR")
    mock = {
        ("EDM", "TOR", k): ("Test Long Goalie Name " + k, "Confirmed", None, "test")
        for k in ("TOR", "EDM")
    }

    def signal(m, q, ts, tick):
        l.observe(
            c,
            g,
            dict(
                m=m,
                line=-1.5 if m == "FG_PL" else -0.5,
                a=q,
                b=2.0,
                ticks=[t(tick), t(tick)],
                source="Test",
            ),
            t(ts),
            {m: {-1.5: 0.7, -0.5: 0.65}},
            True,
        )

    def count():
        return c.execute("select count(*) from picks").fetchone()[0]

    for m in ("FG_PL", "P1_ML"):
        signal(m, 2.4, 1, 0)
        signal(m, 2.2, 20, 19)
    assert count() == 0
    l.confirm(g, (mock, {}), t(21))
    signal("P1_ML", 2, 22, 21)
    signal("P1_ML", 2, 22, 25)
    assert count() == 0
    for m in ("FG_PL", "P1_ML"):
        signal(m, 2, 30, 29)
        signal(m, 1.9, 31, 30)
        signal(m, 1.8, 57, 56)
    assert count() == 3
    l.settle(c, g, dict(FG_PL=2, P1_ML=0))
    l.save(c, g)
    l.publish(root, c, day, t(59), "Test", set())
    c.close()
    rows = json.loads((root / "docs/data/nhl_public.json").read_text())["picks"]
    for x in rows:
        assert (
            x["entry_ts"] == t(30)
            and x["price"] == 2
            and x["clv"] > 0
            and x["steam"] > 0
        )
        assert x["opening"] <= max(x["ticks"]) <= x["entry_ts"] < x["closing"]["ts"]
        assert x["status"] == ("LOST" if x["m"] == "P1_ML" else "WON")


def test_all():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        (root / "data").mkdir()
        shutil.copytree("docs", root / "docs")
        l.run(root, True)
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Quiet, directory=str(root / "docs"))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        b = pw.chromium.launch(channel="chrome" if l.sys.platform == "win32" else None)
        for populated in [False, True]:
            if populated:
                fixture(root)
            for width in [360, 390, 1440]:
                page = b.new_page(viewport=dict(width=width, height=840))
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on(
                    "console",
                    lambda e: errors.append(e.text) if e.type == "error" else None,
                )
                page.goto("http://127.0.0.1:" + str(server.server_port))
                page.wait_for_selector("#kpi b", timeout=4000)
                assert page.locator("#reddit").is_hidden()
                assert page.locator("#copy").is_hidden()
                assert page.evaluate(
                    "fmt(1.5)==='-200' && fmt(2.5)==='+150' && label({m:'P1_ML',team:'EDM',point:-.5})==='[1P] EDM -0.5' && label({m:'FG_PL',team:'TOR',point:1.5})==='TOR +1.5'"
                )
                page.click("#odds")
                assert page.evaluate("fmt(2)==='2.000'")

                def layout():
                    bad = page.evaluate(
                        """()=>[...document.querySelectorAll('body,main,article,section,.panel,.row,table,button,dialog,.flex,header,nav')].filter(e=>e.clientWidth && (e.scrollWidth>e.clientWidth+1||[...e.children].some((a,i,s)=>s.slice(i+1).some(b=>{if(b.tagName==="DIALOG")return false;let x=a.getBoundingClientRect(),y=b.getBoundingClientRect();return Math.min(x.right,y.right)>Math.max(x.left,y.left)+1&&Math.min(x.bottom,y.bottom)>Math.max(x.top,y.top)+1})))).map(e=>e.tagName+e.className)"""
                    )
                    assert not bad, (width, bad)

                for i in range(3):
                    page.locator(".tabs button").nth(i).click()
                    layout()
                if populated:
                    page.click("#share")
                    assert page.locator("#copy").is_hidden()
                    layout()
                    with page.expect_download() as r:
                        page.click("#png")
                    assert r.value.path().stat().st_size > 1000
                    page.click("#close")
                # Admin toggle verification: ?admin=1 persists via localStorage, ?admin=0 hides again
                page.goto("http://127.0.0.1:" + str(server.server_port) + "/?admin=1")
                page.wait_for_selector("#kpi b", timeout=4000)
                assert page.evaluate("localStorage.getItem('dl_nhl_admin') === '1'")
                assert not page.locator("#reddit").is_hidden()
                layout()
                page.goto("http://127.0.0.1:" + str(server.server_port))
                page.wait_for_selector("#kpi b", timeout=4000)
                assert not page.locator("#reddit").is_hidden()
                page.goto("http://127.0.0.1:" + str(server.server_port) + "/?admin=0")
                page.wait_for_selector("#kpi b", timeout=4000)
                assert page.evaluate("localStorage.getItem('dl_nhl_admin') === null")
                assert page.locator("#reddit").is_hidden()
                assert page.locator("#copy").is_hidden()
                assert not errors, errors
                page.close()
                print(width, populated, "PASS")
        b.close()
        server.shutdown()


if __name__ == "__main__":
    test_all()
