"""The centrepieces at the top of Steps 11, 13, 18 and 19 (web/static/js/centrepieces.js): each step's panel holds its
host, the page loads the script before studio_v2.js, and each step's renderer fills it and clears it with the step."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
V2 = (WEB / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")
CP = (WEB / "static" / "js" / "centrepieces.js").read_text(encoding="utf-8")

HOSTS = {11: ("v2CastLineup", "lineup"), 13: ("v2LocPlates", "plates"),
         18: ("v2KfContact", "contactSheet"), 19: ("v2ClipStrip", "filmStrip")}


def _panel(n: int) -> str:
    start = PAGE.index(f'id="panel-step-{n}"')
    nxt = PAGE.find('class="step-panel', start + 1)
    return PAGE[start: nxt if nxt > 0 else len(PAGE)]


def test_each_step_panel_holds_its_host():
    for n, (host, _) in HOSTS.items():
        assert f'id="{host}" class="cp-host" hidden' in _panel(n), (n, host)


def test_script_and_styles_load():
    assert PAGE.index("/static/js/centrepieces.js") < PAGE.index("/static/js/studio_v2.js")
    assert "/static/css/centrepieces.css" in PAGE
    for _, fn in HOSTS.values():
        assert re.search(rf"\bfunction {fn}\(host,", CP), fn
        assert f"{fn}," in CP.split("window.StudioCentre =", 1)[1]


def test_renderers_fill_and_clear_them():
    for host, fn in HOSTS.values():
        # every host is filled from its step, and emptied (hidden) when the project has none
        assert re.search(rf'StudioCentre\.{fn}\(\$\("{host}"\), \[\]\)', V2), (host, "clear")
        assert len(re.findall(rf'StudioCentre\.{fn}\(\$\("{host}"\)', V2)) >= 2, (host, "fill")


def test_pictures_open_the_cards_they_show():
    # the cards carry the keys the centrepieces look them up by
    assert "card.dataset.castKey = c.name.toLowerCase();" in V2
    assert 'data-cast-key="${CSS.escape(key)}"' in V2
    assert 'data-loc-key="${CSS.escape(key)}"' in V2
    assert '.v2-kf-card[data-shot-id="${CSS.escape(shotId)}"]' in V2
    assert "openCard(_v2ClipCard(s.id))" in V2
