"""Stages B and C of full_test.txt: films made from a Step 01 input, all local.

  python tests/hollywood/run_film.py <case-id> [<case-id> ...]      (ids from CASES; "all" runs every case not yet finished)

mode "auto"   : the 1-Click Autopilot sequence of studio_v2.js launchV2AutopilotFilm, call for call (no auditors, no approvals
                beyond the ones Autopilot does itself); the step auditors run afterwards, read-only, to grade the result.
mode "guided" : the same work step by step 01..23: each step's action, then its auditor (local LLM, auto-apply), then
                Approve & Next (/api/v2_step_approved), as a person would press the buttons.
Writer: the local LLM (engine "local"); pictures: local GPU; voices: Kokoro; video: auto (local Wan).
Results: tests/hollywood/results/<case>.json (every call, timing, errors, audit findings, artifact counts).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from studio_client import ROOT, ApiError, Studio  # noqa: E402

INPUTS, RES = HERE / "inputs", HERE / "results"
WRITER = {"engine": "local"}

# id: (mode, input file, minutes, look, score mood, kf limit, voice engine)
CASES: dict[str, tuple] = {}


def _add(prefix, mode, rows):
    for key, fname, minutes, look, mood, kf in rows:
        CASES[f"{prefix}_{key}"] = (mode, fname, minutes, look, mood, kf, "kokoro")


_SHORT_OL = [("ol_lighthouse", "ol_lighthouse.txt"), ("ol_robot", "ol_robot_garden.txt"), ("ol_heist", "ol_heist.txt"), ("ol_fox", "ol_snow_fox.txt")]
_SMALL = [("clock", "small_clockmaker.txt"), ("kite", "small_paper_kite.pdf"), ("juniper", "small_juniper.trelby"), ("bee", "small_beekeeper.fdx")]
_LARGE = [("salt", "large_salt_road.txt"), ("diner", "large_starlight_diner.fdx")]
B_SHORT_STYLES, B_MED_STYLES = ["pixar_3d", "live_action", "claymation", "anime"], ["noir", "watercolour", "cyberpunk_3d", "ghibli_2d"]
C_SHORT_STYLES, C_MED_STYLES = ["painted_3d", "vintage_16mm", "comic_ink", "pixar_disney"], ["live_action", "paper_cutout", "arcane_painterly_3d", "claymation"]
MOODS = ["drama", "wonder", "thriller", "playful"]
for mode, pre, ss, ms in (("auto", "B", B_SHORT_STYLES, B_MED_STYLES), ("guided", "C", C_SHORT_STYLES, C_MED_STYLES)):
    _add(pre, mode, [(f"{k}_short", f, 1, ss[i], MOODS[i], 6) for i, (k, f) in enumerate(_SHORT_OL)])
    _add(pre, mode, [(f"{k}_med", f, 5, ms[i], MOODS[i], 8) for i, (k, f) in enumerate(_SHORT_OL)])
    _add(pre, mode, [(f"{k}_short", f, 1, ss[(i + 1) % 4], MOODS[(i + 1) % 4], 6) for i, (k, f) in enumerate(_SMALL)])
    _add(pre, mode, [(f"{k}_med", f, 5, ms[(i + 1) % 4], MOODS[(i + 2) % 4], 8) for i, (k, f) in enumerate(_SMALL)])
    _add(pre, mode, [(f"{k}_feature", f, 90, ("live_action" if i == 0 else "pixar_disney") if mode == "auto" else
                      ("ghibli_2d" if i == 0 else "spiderverse_3d"), "epic" if i == 0 else "comedy", 12) for i, (k, f) in enumerate(_LARGE)])


# the 2-minute check of the compiled keyframes, one-canvas turnarounds, prop plates and end keyframes (2026-12-10):
# the robot story again, every shot rendered
CASES["C_robot_2min"] = ("guided", "ol_robot_garden.txt", 2, "live_action", "wonder", 999, "kokoro")


class Run:
    def __init__(self, case: str):
        self.case = case
        self.mode, self.fname, self.minutes, self.look, self.mood, self.kf, self.voice = CASES[case]
        self.s = Studio()
        self.out = RES / f"{case}.json"
        self.r: dict = {"case": case, "mode": self.mode, "input": self.fname, "minutes": self.minutes, "look": self.look,
                        "mood": self.mood, "kf_limit": self.kf, "voice": self.voice, "calls": [], "audits": {}, "approvals": {},
                        "errors": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.slug = ""
        self.resume_slug = ""

    # ------------------------------------------------------------------------------------------------ bookkeeping
    def save(self):
        RES.mkdir(parents=True, exist_ok=True)
        self.out.write_text(json.dumps(self.r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    def say(self, msg):
        print(f"[{self.case} {time.strftime('%H:%M:%S')}] {msg}", flush=True)

    def call(self, label, path, body=None, *, job=False, render=False, fatal=False, probe=False, **params):
        """probe=True: a check whose "not there yet" (HTTP 400) answer is expected, not an error."""
        t0 = time.time()
        rec = {"label": label, "path": path}
        try:
            if render:
                res = self.s.render_job(path, body or {})
            elif body is None:
                res = self.s.get(path, **params)
            else:
                res = self.s.call(path, body)
            if job:
                lines: list[str] = []
                st = self.s.wait_job(say=lambda ln: lines.append(ln))
                rec["job_tail"] = lines[-25:]
                rec["job_status"] = {k: st.get(k) for k in ("status", "exit_code", "current") if k in st}
                if isinstance(st.get("exit_code"), int) and st["exit_code"] != 0:
                    why = next((ln for ln in reversed(lines) if re.search(r"stopped|could not|was not made", ln, re.I)
                                and "Fix the problem" not in ln), "")
                    raise RuntimeError(f"job failed (exit {st['exit_code']}): {why.strip(' |')}")
            rec.update(ok=True, secs=round(time.time() - t0, 1), result=_trim(res))
            self.say(f"✓ {label} ({rec['secs']}s)")
            return res
        except ApiError as e:
            if probe and getattr(e, "status", None) == 400:
                rec.update(ok=True, secs=round(time.time() - t0, 1), result=f"not there yet: {e}"[:300])
                self.say(f"· {label}: not there yet")
                return None
            rec.update(ok=False, secs=round(time.time() - t0, 1), error=f"{type(e).__name__}: {e}"[:1500])
            self.r["errors"].append({"label": label, "path": path, "error": rec["error"]})
            self.say(f"✗ {label}: {rec['error'][:300]}")
            if fatal:
                raise
            return None
        except Exception as e:  # noqa: BLE001 - every failure is a finding
            rec.update(ok=False, secs=round(time.time() - t0, 1), error=f"{type(e).__name__}: {e}"[:1500])
            self.r["errors"].append({"label": label, "path": path, "error": rec["error"]})
            self.say(f"✗ {label}: {rec['error'][:300]}")
            if fatal:
                raise
            return None
        finally:
            self.r["calls"].append(rec)
            self.save()

    def audit(self, step):
        guided = self.mode == "guided"
        res = self.call(f"audit step {step:02d}", "/api/v2_early_prompt_audit",
                        {"project": self.slug, "step": step, "use_llm": True, "auto_apply": guided, "record_bidirectional": guided})
        if isinstance(res, dict):
            self.r["audits"][str(step)] = {k: res.get(k) for k in ("engine", "issues_count", "fixes_applied", "ambiguous_count", "message",
                                                                    "blind_spots", "scorecard")}
            self.r["audits"][str(step)]["issues"] = [{k: i.get(k) for k in ("severity", "target", "field", "issue", "fixed", "ambiguous")}
                                                     for i in (res.get("issues") or [])][:60]
            self.save()
        return res

    def approve(self, step):
        res = self.call(f"approve step {step:02d}", "/api/v2_step_approved", {"project": self.slug, "step": step})
        if isinstance(res, dict):
            self.r["approvals"][str(step)] = {k: res.get(k) for k in ("updated_steps", "held_back", "preserved")}
        return res

    def gate(self, step):
        """Guided mode: the step's auditor, then Approve & Next."""
        if self.mode == "guided":
            self.audit(step)
            self.approve(step)

    # ------------------------------------------------------------------------------------------------ the film
    def ingest(self):
        src = INPUTS / self.fname
        up_name = f"hw{self.case}{src.suffix}"
        q = urllib.parse.urlencode({"filename": up_name})
        t0 = time.time()
        req = urllib.request.Request(f"{self.s.base}/api/upload?{q}", data=src.read_bytes(), method="POST",
                                     headers={"X-Studio-Token": self.s.token, "Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            up = json.loads(resp.read())
        self.r["calls"].append({"label": "upload", "ok": True, "secs": round(time.time() - t0, 1), "result": up})
        ing = self.call("Step 01 ingest (v2_ingest_book)", "/api/v2_ingest_book", {"filename": up.get("filename", up_name)}, fatal=True)
        self.slug = ing.get("slug") or up.get("project")
        self.r["slug"], self.r["ingest"] = self.slug, _trim(ing)
        self.save()

    def run(self):
        self.say(f"start {self.mode} {self.fname} {self.minutes} min {self.look}")
        t_all = time.time()
        try:
            if self.resume_slug:
                # resume an existing project after Step 13 (its screenplay, book, sets and shot list stay): Step 09
                # is pulled again, then the plates, keyframes, clips and the rest are made with the code as it is now
                self.slug = self.r["slug"] = self.resume_slug
                self.r["resumed_at_step"] = 9
                self.call("Step 09 props pull (resume, fresh)", "/api/v2_props_backdrops_extract",
                          {"project": self.slug, "merge_existing": False, **WRITER})
                # Step 18 keeps saved prompts (an edit is never overwritten); the resumed film takes what the
                # builder makes now with 🔄 Sync Prompt (the earlier run's prompts were the runner's, nobody edited them)
                self.call("Step 18 sync prompts (resume)", "/api/v2_keyframe_sync_prompts",
                          {"project": self.slug, "replace_edited": True})
                self.back_half(None)
                return self._finish(t_all)
            self.ingest()
            self.gate(1)
            ch = self.call("Step 02 chapters", "/api/chapters", project=self.slug) or {}
            chapters = ch.get("chapters") or []
            if not chapters and not (self.r.get("ingest") or {}).get("kind") == "script":
                self.call("Step 02 read & split (v2_ingest_book)", "/api/v2_ingest_book", {"project": self.slug})
            self.gate(2)
            lr = _LOOKS.get(self.look) or {}
            sp = self.call("Step 06 screenplay (check)", "/api/screenplay", probe=True, project=self.slug) or {}
            if not (sp.get("scenes") or []):
                self.call("Steps 03-06 read it in (coverage, beats, screenplay)", "/api/read_it_in",
                          {"project": self.slug, "minutes": self.minutes, **WRITER}, job=True)
            else:
                self.r["screenplay_from_import"] = len(sp.get("scenes") or [])
            for st in (3, 4, 5, 6):
                self.gate(st)
            self.call("Step 07 style + runtime (global_params)", "/api/global_params",
                      {"project": self.slug, "look": self.look, "target_minutes": self.minutes, **lr})
            self.gate(7)
            cb = self.call("Step 08 continuity (check)", "/api/continuity_book", project=self.slug) or {}
            if not ((cb.get("book") or {}).get("characters") or []):
                self.call("Step 08 continuity bootstrap", "/api/continuity_bootstrap", {"project": self.slug})
            # Studio's order: the step's auditor first (its fixes change the book), then the book is approved
            if self.mode == "guided":
                self.audit(8)
            self.call("Step 08 continuity approve", "/api/continuity_approve", {"project": self.slug})
            if self.mode == "guided":
                self.approve(8)
            if self.mode == "guided":
                self.call("Step 09 props pull from script", "/api/v2_props_backdrops_extract", {"project": self.slug, "merge_existing": True, **WRITER})
                self.gate(9)
            self.call("Step 10 cast sync", "/api/characters", project=self.slug)
            self.gate(10)
            self.turnarounds()
            self.gate(11)
            self.sets()
            self.gate(12)
            sl = self.call("Step 13 shot list (check)", "/api/shot_list", project=self.slug) or {}
            if not ((sl.get("list") or {}).get("scenes") or []):
                self.call("Step 13 shot list write", "/api/shot_list", {"project": self.slug, "queue": True, **WRITER}, job=True)
            self.call("Step 13 shot list approve", "/api/shot_list_approve", {"project": self.slug})
            self.gate(13)
            self.back_half(sl if ((sl.get("list") or {}).get("scenes") or []) else None)
        except Exception as e:  # noqa: BLE001
            self.r["fatal"] = f"{type(e).__name__}: {e}"
            self.r["traceback"] = traceback.format_exc()[-3000:]
            self.say(f"FATAL {self.r['fatal'][:300]}")
        return self._finish(t_all)

    def back_half(self, sl):
        """Steps 09 plates and 14-23 (the part a resumed run repeats)."""
        try:
            self.prop_plates(sl)
            self.gate(14)
            self.call("Steps 15-16 voices (redo_audio dialogue)", "/api/redo_audio", {"project": self.slug, "mode": "dialogue", "dialect": "american"})
            self.gate(15)
            self.dialogue()
            self.gate(16)
            self.call("Step 17 foley (silent preset)", "/api/v2_sound_design_render", {"project": self.slug, "kind": "foley", "preset": "silent"})
            self.call("Step 17 score", "/api/v2_sound_design_render", {"project": self.slug, "kind": "score", "mood": self.mood})
            self.gate(17)
            self.keyframes()
            self.gate(18)
            self.videos()
            self.gate(19)
            ls = self.call("Step 20 lip-sync (auto router)", "/api/v2_lipsync_run", {"project": self.slug, "mode": "auto"}, render=True)
            if isinstance(ls, dict):
                self.r["lipsync"] = {k: _trim(ls.get(k)) for k in ("synced", "failed", "skipped", "prompt_driven")}
            self.gate(20)
            self.gate(21)
            self.call("Step 22 audio mix", "/api/v2_audio_mix_render",
                      {"project": self.slug, "dialogue_db": 0, "foley_db": -3, "score_db": -6, "ducking": True})
            self.gate(22)
            self.call("Step 23 master MP4", "/api/v2_export_make", {"project": self.slug, "target": "master_mp4"})
            self.gate(23)
            if self.mode == "auto":                                   # grade the Autopilot film with the auditors, read-only
                for st in range(1, 24):
                    self.audit(st)
        except Exception as e:  # noqa: BLE001
            self.r["fatal"] = f"{type(e).__name__}: {e}"
            self.r["traceback"] = traceback.format_exc()[-3000:]
            self.say(f"FATAL {self.r['fatal'][:300]}")

    def _finish(self, t_all):
        self.r["secs_total"] = round(time.time() - t_all, 1)
        self.r["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if self.slug:
            self.r["artifacts"] = artifacts(self.slug)
        self.save()
        self.say(f"done in {self.r['secs_total'] / 60:.1f} min, {len(self.r['errors'])} error(s)")

    def turnarounds(self):
        td = self.call("Step 11 turnarounds (list)", "/api/v2_turnarounds", project=self.slug) or {}
        for tc in td.get("characters") or []:
            outfits = tc.get("outfits") or []
            of = outfits[0] if outfits else {}
            front = ((of.get("views") or {}).get("front")) or {}
            if front.get("has_image") or not tc.get("name"):
                continue
            self.call(f"Step 11 turnaround {tc['name']}", "/api/v2_turnaround_render",
                      {"project": self.slug, "character": tc["name"], "outfit_id": of.get("id") or "default", "view": "front",
                       "desc": tc.get("desc") or tc.get("description") or "", "wardrobe": of.get("wardrobe") or "", "look": self.look,
                       "engine": "local"})
        # the other views in one canvas from the front view, then the Step 10 expression sheet and the line-up
        for tc in td.get("characters") or []:
            if not tc.get("name"):
                continue
            res = self.call(f"Step 11 views {tc['name']}", "/api/v2_turnaround_views",
                            {"project": self.slug, "character": tc["name"], "engine": "local"}) or {}
            self.r.setdefault("turnaround_views", {})[tc["name"]] = {k: res.get(k) for k in ("status", "figures", "tries")}
            res = self.call(f"Step 10 expressions {tc['name']}", "/api/v2_expression_sheet",
                            {"project": self.slug, "character": tc["name"], "engine": "local"}) or {}
            self.r.setdefault("expression_sheets", {})[tc["name"]] = {k: res.get(k) for k in ("status", "figures", "tries")}
        res = self.call("Step 10 cast line-up", "/api/v2_cast_lineup", {"project": self.slug, "engine": "local"}) or {}
        self.r["cast_lineup"] = {k: res.get(k) for k in ("status", "characters", "figures")}

    def prop_plates(self, sl=None):
        """Step 09 plates for the props and backdrops the film needs: every hero prop, and every prop or backdrop the
        shot list puts in 2 or more shots, that has no plate yet. A story with none renders none."""
        if sl is None:
            sl = self.call("Step 13 shot list (props)", "/api/shot_list", project=self.slug) or {}
        uses = {}
        for sc in (sl.get("list") or {}).get("scenes") or []:
            for sh in sc.get("shots") or []:
                # a prop the shot list puts with the characters (THE SUNFLOWER, THE CROWS) counts as a use too
                for pr in list(sh.get("props") or []) + list(sh.get("characters") or []):
                    k = re.sub(r"^(?:the|a|an)\s+", "", re.sub(r"\s*\([^)]*\)", "", str(pr or "")).strip().lower())
                    if k:
                        uses[k] = uses.get(k, 0) + 1
        pb = self.call("Step 09 props pull (after shot list)", "/api/v2_props_backdrops_extract",
                       {"project": self.slug, "merge_existing": True}) or {}
        def base(name):
            # "overturned pot (lower edge)", "overturned pots", "THE SUNFLOWER (partial)": one object, one plate
            low = re.sub(r"\s*\([^)]*\)", "", name.lower()).strip()
            low = re.sub(r"^(?:the|a|an)\s+", "", low)
            low = re.sub(r"\s+(?:with|on|in|near)\s+.*$", "", low)
            return re.sub(r"s\b", "", low).strip()

        ranked = []
        for it in pb.get("items") or []:
            name = str(it.get("name") or "")
            b = base(name)
            shots = sum(c for k, c in uses.items() if b and (base(k) == b or b in k))
            ranked.append((shots, it, b))
        ranked.sort(key=lambda x: -x[0])                  # the props most shots use first
        n, done = 0, set()
        for shots, it, b in ranked:
            if n >= 8:
                break
            name = str(it.get("name") or "")
            if (it.get("image_url") or not name or b in done or str(it.get("kind") or "") == "backdrop" and shots < 2
                    or not (shots >= 2 or str(it.get("tier") or "") == "hero")):
                continue
            done.add(b)
            self.call(f"Step 09 plate {it.get('record_id') or name}", "/api/v2_prop_backdrop_render",
                      {"project": self.slug, "name": name, "kind": it.get("kind") or "prop", "id": it.get("id") or "",
                       "engine": "local"})
            n += 1
        self.r["prop_plates"] = n

    def sets(self):
        cb = self.call("Step 12 continuity (locations)", "/api/continuity_book", project=self.slug) or {}
        hid = self.call("Step 12 sets hidden", "/api/v2_sets_hidden", project=self.slug) or {}
        existing = hid.get("set_images") or {}
        deleted = {str(x or "").lower() for x in hid.get("deleted") or []}
        seen, n = set(), 0
        for loc in ((cb.get("book") or {}).get("locations") or []):
            if n >= 6:
                break
            name = (loc if isinstance(loc, str) else str(loc.get("name") or "")).strip()
            low = name.lower()
            if not name or low in deleted or low in seen:
                continue
            seen.add(low)
            stem = re.sub(r"[^a-z0-9]+", "_", low).strip("_")
            if existing.get(low) or existing.get(stem):
                continue
            self.call(f"Step 12 set plate {name}", "/api/v2_set_render",
                      {"project": self.slug, "name": name, "view_id": "main", "view_label": "Establishing View",
                       "description": "" if isinstance(loc, str) else str(loc.get("description") or loc.get("token") or ""),
                       "lighting": "" if isinstance(loc, str) else str(loc.get("lighting") or ""), "engine": "local"})
            n += 1

    def pick(self, shots):
        """The shots to render under the cap. Autopilot (B) renders the first N, as the app does. A guided run (C) is
        a director choosing a sample: up to half of it is shots with a spoken line (so lip-sync is exercised), the
        rest the opening shots, in film order."""
        todo = [s for s in shots if not s.get("has_image") and not s.get("locked")]
        if self.mode != "guided":
            return todo[: self.kf]
        talk = self.speaking_ids()
        speaking = [s for s in todo if s.get("id") in talk][: self.kf // 2]
        rest = [s for s in todo if s not in speaking][: self.kf - len(speaking)]
        return [s for s in todo if s in speaking or s in rest]

    def speaking_ids(self) -> set:
        """Shot ids that carry a spoken line in the approved Step 13 shot list (the keyframe list does not say)."""
        f = ROOT / "projects" / self.slug / "steps" / "13_shots" / "shots" / "shotlist.json"
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        return {f"{str(sc.get('id') or '').upper()}-{int(sh.get('n') or i):02d}" for sc in doc.get("scenes") or []
                for i, sh in enumerate(sc.get("shots") or [], start=1) if str(sh.get("dialogue") or "").strip()}

    def scoped_scenes(self):
        kf = self.call("Step 18 keyframes (scope)", "/api/v2_keyframes", project=self.slug) or {}
        shots = [{**sh, "_scene": sc.get("id") or sc.get("scene") or ""} for sc in kf.get("scenes") or [] for sh in sc.get("shots") or []]
        have = [s for s in shots if s.get("has_image") or s.get("locked")]
        new = self.pick(shots)
        return {_norm_scene(s["_scene"] or str(s.get("id", "")).split("-")[0]) for s in have + new}

    def dialogue(self):
        allowed = self.scoped_scenes()
        dl = self.call("Step 16 dialogue (list)", "/api/v2_dialogue", project=self.slug) or {}
        lines = [ln for ln in dl.get("lines") or [] if _norm_scene(ln.get("scene") or str(ln.get("id", "")).split("-")[0]) in allowed]
        self.r["dialogue_lines_total"], self.r["dialogue_lines_scoped"] = len(dl.get("lines") or []), len(lines)
        todo = [ln for ln in lines if not ln.get("has_audio")]
        for i in range(0, len(todo), 4):
            res = self.call(f"Step 16 render lines {i + 1}-{min(i + 4, len(todo))}", "/api/v2_dialogue_render",
                            {"project": self.slug, "dialect": "american", "engine": self.voice, "lines": todo[i:i + 4]})
            for f in (res or {}).get("failed") or []:
                self.r["errors"].append({"label": f"dialogue {f.get('id')}", "error": f.get("error")})

    def keyframes(self):
        kf = self.call("Step 18 keyframes (list)", "/api/v2_keyframes", project=self.slug) or {}
        shots = [sh for sc in kf.get("scenes") or [] for sh in sc.get("shots") or []]
        self.r["shots_total"] = len(shots)
        todo = self.pick(shots)
        talk = self.speaking_ids()
        self.r["rendered_speaking_shots"] = [s.get("id") for s in todo if s.get("id") in talk]
        # every shot laid out in 3D in one Blender run (each render would otherwise start Blender for its own)
        lay = self.call("Step 18 3D shot layouts (Blender)", "/api/v2_shot_layouts",
                        {"project": self.slug, "shots": [sh.get("id") for sh in todo]}, probe=True) or {}
        self.r["layouts"] = {"count": lay.get("count", 0), "skipped": lay.get("skipped") or []}
        for i, sh in enumerate(todo):
            self.call(f"Step 18 keyframe {sh.get('id')} ({i + 1}/{len(todo)})", "/api/v2_keyframe_render",
                      {"project": self.slug, "id": sh.get("id"), "prompt": sh.get("prompt"), "aspect_ratio": "16:9", "engine": "local",
                       "fix_findings": True})

    def videos(self):
        kf = self.call("Step 19 clips (list)", "/api/v2_keyframes", project=self.slug) or {}
        shots = [sh for sc in kf.get("scenes") or [] for sh in sc.get("shots") or [] if sh.get("has_image")]
        todo = [s for s in shots if not s.get("has_video")]
        fallbacks = []
        for i, sh in enumerate(todo):
            res = self.call(f"Step 19 video {sh.get('id')} ({i + 1}/{len(todo)})", "/api/v2_video_render",
                            {"project": self.slug, "id": sh.get("id"), "engine": "auto"}, render=True)
            if isinstance(res, dict) and res.get("fallback_reason"):
                fallbacks.append({"id": sh.get("id"), "reason": res.get("fallback_reason"), "model": res.get("model")})
            if isinstance(res, dict):
                self.r.setdefault("video_models", []).append({"id": sh.get("id"), "model": res.get("model") or res.get("engine"),
                                                              "secs": self.r["calls"][-1].get("secs")})
        self.r["video_fallbacks"] = fallbacks


_LOOKS: dict = {}


def _load_looks():
    """The Step 07 style recipe each look gets from Autopilot (V2_STYLE_RECIPES lives in the page; the server registry holds the same)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import character_types_registry as ctr
    for st in ctr.list_styles():
        _LOOKS[st.get("id")] = {k: st[k] for k in ("positives", "negatives", "motion_cadence") if st.get(k)}


def _norm_scene(x) -> str:
    m = re.search(r"(\d+)", str(x or ""))
    return str(int(m.group(1))) if m else str(x or "").lower()


def _trim(v, n=4000):
    try:
        s = json.dumps(v, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        s = str(v)
    if len(s) <= n:
        return v
    return s[:n] + "…"


def artifacts(slug: str) -> dict:
    """What each step folder holds, plus the master film's length."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from layout import project_dir
    pd = project_dir(slug, "book")
    out: dict = {"dir": str(pd)}
    steps = pd / "steps"
    if steps.is_dir():
        for d in sorted(steps.iterdir()):
            if d.is_dir():
                files = [f for f in d.rglob("*") if f.is_file()]
                out[d.name] = {"files": len(files), "png": sum(f.suffix == ".png" for f in files), "mp4": sum(f.suffix == ".mp4" for f in files),
                               "wav": sum(f.suffix in (".wav", ".mp3") for f in files)}
    films = sorted([f for f in pd.rglob("*.mp4") if "film" in f.parts[-2].lower() or "export" in f.parts[-2].lower()],
                   key=lambda f: f.stat().st_mtime)
    if films:
        out["master"] = str(films[-1])
        out["master_secs"] = _duration(films[-1])
    return out


def _duration(p: Path) -> float | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, timeout=60)
        return round(float(r.stdout.strip()), 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main(argv):
    _load_looks()
    ids = list(CASES) if argv == ["all"] else argv
    for cid in ids:
        if cid not in CASES:
            print("unknown case", cid, "choose from", ", ".join(CASES))
            continue
        out = RES / f"{cid}.json"
        if argv == ["all"] and out.is_file() and json.loads(out.read_text(encoding="utf-8")).get("finished"):
            continue
        run = Run(cid)
        run.resume_slug = os.environ.get("HW_RESUME_SLUG", "").strip()   # resume that project after Step 13
        run.run()


if __name__ == "__main__":
    main(sys.argv[1:])
