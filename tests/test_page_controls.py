"""Page controls that went missing once: the View > Debug panes, and Save Prompt on each Static Sets card."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "web" / "static" / "css" / "studio.css").read_text(encoding="utf-8")
JS = (ROOT / "web" / "static" / "js" / "studio_v2.js").read_text(encoding="utf-8")


def _rule(selector: str) -> str:
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert m, selector
    return m.group(1)


def test_debug_panes_are_hidden_until_view_debug_is_on():
    # the BiDir removal took these rules with it: the payload panes then always showed and View > Debug did nothing
    assert "display: none" in _rule(".v2-inline-debug-pane")
    assert "display: flex" in _rule("body.studio-debug-on .v2-inline-debug-pane")
    assert 'document.body.classList.toggle("studio-debug-on", on)' in JS


def test_each_static_set_has_its_own_save_prompt():
    start = JS.index("async function loadV2Locations()")
    body = JS[start: JS.index("function initV2Locations()", start)]
    assert body.count('"💾 Save Prompt"') >= 2                      # the button, and its label after a save
    assert 'btnSavePrompt.addEventListener("click", () => saveThisSet(btnSavePrompt, promptMsg))' in body
    assert 'btnSave.addEventListener("click", () => saveThisSet(btnSave, msg))' in body    # Save Set: the same save
    assert 'descTa.addEventListener("input", markPromptEdited)' in body


def test_a_refused_shot_list_says_why_and_offers_step_09():
    """Generate / Sync & Rebuild 'did nothing': the server refused (the Continuity Book is not approved) and the note went to
    the toolbar title, which a reload of the list overwrites."""
    start = JS.index("function initV2ShotList()")
    body = JS[start: JS.index("function initV2BlenderIntegrations()", start)]
    assert '_v2ShotListNote("Could not start the shot list: " + why)' in body
    assert "/approve the continuity book/i.test(why)" in body and "if (go) activateStep(9);" in body
    note = JS[JS.index("function _v2ShotListNote("): start]
    assert 'note.setAttribute("role", "alert")' in note


def test_the_save_sits_beside_the_picture_and_not_on_the_contact_sheet():
    save = (ROOT / "web" / "static" / "js" / "media_save_as.js").read_text(encoding="utf-8")
    assert 'host.classList.toggle("studio-media-save-host--side", !hidden)' in save
    assert 'if (el.closest(".cp-host")) return true;' in save                 # Step 18 contact sheet and the other centrepieces
    assert "fills &&" in save                                                # a parent is reused only when the picture fills it
    assert re.search(r"\.studio-media-save-host--side \{[^}]*padding-right: 30px", CSS)


def test_every_scene_in_all_scenes_view_has_update_scene_ai():
    """'there is an update scene (ai) button but there is none seen': it was only in the one-scene editor."""
    start = JS.index("function renderV2Screenplay()")
    body = JS[start: JS.index("async function loadV2Screenplay()", start)]
    assert 'aiBtn.textContent = "✨ Update Scene (AI)";' in body and 'const box = $("v2SpInstructions");' in body


def test_each_step_guide_names_the_step_its_button_goes_to():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "&amp;amp;" not in html
    for m in re.finditer(r'<section[^>]*class="step-panel[^"]*"[^>]*data-step="(\d+)"', html):
        body = html[m.end(): html.find("</section>", m.end())]
        dock = [d.strip() for d in re.findall(r'class="btn-dock-next[^"]*"[^>]*>Approve &(?:amp;)? Next: ([^<➔]+)', body)]
        for g in re.findall(r"<strong>Approve &(?:amp;)? Next: ([^<]+)</strong>", body):
            assert not dock or g.replace("&amp;", "&").strip() == dock[0].replace("&amp;", "&"), (m.group(1), g, dock)
