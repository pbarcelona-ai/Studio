# Pistachio's Studio — Complete User Manual

Welcome to **Pistachio's Studio**, a local-first AI Book-to-Film Production Studio. Everything runs on your own computer (with optional cloud GPU or API acceleration), turning books, stories, scripts, and ideas into continuity-locked screenplays, storyboards, 3D previs, voiced dialogue, musical score, video clips, timelines, and finished films.

*Updated December 2, 2026.*

---

## 1. Getting Started & First-Time Setup

### Launching Studio
- **Windows:** Double-click `run_studio.bat` in the Studio folder (or run `.venv\Scripts\python.exe scripts\studio.py`).
- **macOS / Linux:** Run `./run_studio.sh`.
- Studio starts a local server on `127.0.0.1` (default port `8765`), automatically starts local **ComfyUI** if installed in `.local_ai/ComfyUI`, and opens your browser with a one-time session token.

### Setup Window (`⚙` in the top-right header)
1. **Local GPU (Recommended if you have an NVIDIA GPU):** Select **Local GPU** in Step 14 or the Models tab to run `sd-cli`, ComfyUI, Wan 2.2 / Wan2GP, Kokoro-82M TTS, and Ollama Vision QA at \$0 cost.
2. **Free Local Vision QA & Prompt Writing (Ollama):** With Ollama installed and `qwen2.5vl:7b` / `gemma3:12b` pulled, Studio checks keyframe physics and room continuity locally with no paid Vision API needed. Studio starts Ollama in the background when it needs it and stops it again afterwards.
3. **Free Local Writer (KoboldCpp):** Under **Choose the AI to Write Prompts**, pick the **local** writer and a `koboldcpp/...` model (installed: Qwen3.8-27B). It writes the Step 06 screenplay, scene rewrites, and the shot and keyframe prompts on your own GPU. See section 5.
4. **Optional Cloud Providers:** Paste keys in **Setup (`⚙`)** for Kaggle (free weekly GPUs), Hugging Face, Gemini API, or Fal.ai. Keys stay strictly on your own computer in `~/.pistachios_studio/settings.json`.

### Hardware Studio uses by itself
- **Intel NPU (AI Boost):** When present, Whisper speech recognition (caption timing, the filler/retake cutter, media understanding, and the dialogue audit) runs on the NPU through OpenVINO, using about a tenth of the CPU time. If the NPU cannot run, Studio falls back to faster-whisper on the CPU. The hardware badge shows whether the NPU is in use; hover over it to see what is missing. Set `NEON_NPU=0` to turn it off.
- **GPU sharing:** Before a local render (Wan2GP, ComfyUI, sd-cli, IndexTTS), Studio unloads Ollama's models and closes KoboldCpp if they would not fit in the GPU alongside the render. They come back by themselves the next time Studio writes.

---

## 2. Projects & the Menu Bar

### Every project is its own

A project never reads or changes another project's work on its own: its story, cast, continuity book, shots, pictures,
sounds and settings stay inside it. To reuse something from another project, copy it in yourself. For an episode of a
series, use **Take the series' cast and looks again** on the Series card. **Make next episode** copies nothing.

- **Shared tools:** the voice and sound-effect libraries, looks and style recipes, models, crew and recipe templates,
  and the web lookups are tools, and every project can use them.
- **Picture search:** with **Show all my projects** ticked, the search shows pictures from other projects, but you can
  only look at them. Change them in their own project.

The desktop-style **Menu Bar** sits at the very top of Studio and gives you single-click and keyboard-shortcut control over projects, editing, views, and help.

### File Menu
- **New Project (`Ctrl+N`):** Opens the **New Project** dialog. Enter any custom **Project Name** (e.g., *Saturn Rocket Director's Cut*) and associate it with a **Book / Source Input** (choose a book from `books/`, or type/paste a new story). Studio creates an isolated project folder with a `project.json` manifest linking the project to its source book.
- **Open Project (`Ctrl+O`):** Opens a searchable list of all named projects and library books. Selecting a project automatically loads it, associates its linked input book, restores its last active step, and updates the active project indicator on the menu bar.
- **Save (`Ctrl+S`):** Saves your current project metadata (`project.json`), active step, and creates a timestamped project history snapshot (`history/moments.json`) so you can safely undo/redo later.
- **Save As (`Ctrl+Shift+S`):** Duplicates your current project (screenplay, continuity book, shots, look development, edits, and assets) under a new custom Project Name without overwriting the original. Great for alternate cuts, alternate visual styles, or darker/lighter endings.
- **Exit (`Ctrl+Q`):** Cleanly stops running jobs, shuts down managed local ComfyUI and the Studio server, and displays a safe-to-close screen. (It no longer asks for confirmation.)

### Edit Menu
- **Undo (`Ctrl+Z`):** Context-aware. Inside any text box or editor, performs standard text undo. Outside text fields, steps backward one snapshot in Studio's project history.
- **Redo (`Ctrl+Y` or `Ctrl+Shift+Z`):** Context-aware text redo inside text fields, or steps forward through Studio's project snapshots.
- **Copy (`Ctrl+C`) / Paste (`Ctrl+V`):** Copies selected text to your clipboard or pastes clipboard text into the focused input field.
- **Goto Step (`Ctrl+G`):** Opens the **Goto Step** dialog showing all 22 pipeline steps grouped by phase. Type a step number (`1`–`22`) or keyword and press **Enter** to jump straight there.

### View Menu
- **Pipeline (`Ctrl+1`):** Returns to the 22-step guided Book-to-Film pipeline view.
- **Audits look back, never forward:** every audit checks its own step against itself and the steps before it (for example, the Step 06 screenplay audit does not use the Step 12 sets, and the Step 13 shot audit does not change Step 18 keyframes). This holds whether the BiDir Helper is on or off.
- **Every audit reviews the step's prompts:** each prompt saved in the step's `prompts/` folder is checked, and the findings appear with the audit's other findings, naming the prompt file. A prompt for a picture (Steps 09, 10, 11, 12 and 18) must:
  - show **each character only once**: several characters may be in one picture, but never two of the same one (no "two foxes" when the fox is one character, no "another Tommy", no reflection of a character, no character sheet, split screen or several views in one picture);
  - describe **one still moment, no movement**: no walking, running or turning, no "then" or "begins to", no camera move (light coming in through a window, a sliding door or a pose frozen mid-leap are fine);
  - for **Step 18 keyframes, show the scene transition**: a scene's first keyframe is the exact moment the scene begins, in its place and with the characters who are there, carrying on from where the scene before ended; its last keyframe is the moment it ends, with the characters who are there at the end. With AI on, the AI also judges each scene-to-scene pair and suggests a rewrite.
  - **name nothing that is not in the picture** ("the grasshopper is gone": the model draws what a prompt names).
  "FOX" and "RED FOX" count as one character, and a Step 11 turnaround sheet may show its character's views. Every finding of a picture prompt comes with its fix: **Fix this prompt** in **⚖️ Resolve Decisions** shows the rewritten prompt (each moving clause becomes one held pose, "The fox, caught trotting in from screen right"; later stages, a second pose of the same character and things that are gone are left out; everything else is kept word for word). Choosing it writes the prompt where the step keeps it (for Step 18: the shot's prompt and its `.txt`, marked as yours); it never goes into the Step 13 shot list. With AI on, the AI also reads each Step 18 prompt the word checks passed and offers its rewrite. Steps without their own audit checks (for example Step 22) are still audited for their prompts.
- **Step 18 keyframe prompts:**
  - **Built as one still moment:** the prompt builder turns the shot list's composition, action, blocking, expression and lighting into one instant, one pose per character, leaves out the characters of the story who are not in the shot, and for an INSERT or extreme close-up says that only the named part of a character is in frame.
  - **✨ Generate Prompt** on a shot card writes that shot's prompt from Steps 07–13 with a language model on your computer (Ollama, best with `qwen3.8:27b`). The model is given only this shot's facts, and its text is checked: no characters from outside the shot, no movement, every part of the Text to Image formula. When it does not pass, or Ollama is off or a picture is rendering, Studio builds the prompt itself and says so.
  - **✏️ Rewrite prompt** (Steps 18 and 19) uses `qwen3.8:27b` on your computer by itself (another installed Ollama model when that one is missing). Type a change in the box under the prompt ("move the stone to the background", "make it night") and only that changes; leave the box empty and the whole prompt is written anew from the earlier steps. **↩ Undo** puts the old prompt back, and nothing is saved until you click **Save Prompt** or render. Taking something out of the prompt does not take its approved picture out of the shot: remove it from the shot in Step 13 as well.
  - **🩹 Fix prompt** on a shot card and **🩹 Fix Scene Prompts** fix the prompts the review finds wrong and save them as yours (locked shots are left alone).
  - **Render waits for a fix:** a prompt with a character twice, movement or something that is not there is not rendered straight away: you choose to fix it and render, or to render it as it is. Generate Scene Keyframes asks once per scene; the full autopilot fixes such prompts before it renders.
  - **Your prompts stay yours:** opening Step 18 never replaces a saved prompt (a prompt older than Steps 07–13 shows **🔄 Sync Prompt**). A prompt is yours once you change it (Save Prompt, an edit before Render, a fix you chose); a prompt you save unchanged stays the builder's. Rebuilds after Steps 08–13 change (sets, props, characters, shot fixes, the shot audit, a step's 🔄 Sync) only rebuild the builder's prompts; **🔄 Sync Scene Prompts** and **🔄 Sync All Scenes** ask before they replace yours. `keyframes_v2.json` and the prompt `.txt` files are always written together.
  - **What made a picture:** each render keeps `keyframes/<shot>.render.json` beside the picture: the prompt, the text sent to the model, the references, seed, model and whether it was rendered with open findings.
- **Every audit shows its progress in a log frame:** while an audit runs (a step's **Audit** button, the Step 10 appearance check, and in Step 18 the shot continuity audit and the plate consistency audit), a 📋 log frame above the audit's results shows what it is doing, line by line, with the time: the scene it is checking, each prompt it reviews (`Prompt 12/201: S003-02 - keyframe`), each AI call and how long the AI took, and how many findings it made. It is marked ✓ when the audit is done and ✗ if it fails. It stays open afterwards so you can read it; **Hide** closes it.
- **Enable BiDir Helper:** Turns the bidirectional-sync helper on or off (it is off until you turn it on).
  - **On:** an edit in one step is passed to the steps before and after it, and the helper walks you through reviewing them.
  - **Off:** the pipeline moves forward one step at a time.
    - An edit, import, audit or sync changes only its own step. What it would change in later steps waits until you click that step's **Approve & Next**. Then the later steps that use it are updated and flagged for a look. The corner message lists what is waiting ("⏳ Later steps update when you click Approve & Next").
    - A later step never rewrites an earlier one. Saving a character in Step 10 no longer changes the Step 08 Continuity Book or Step 03 Coverage, a Step 06 screenplay edit no longer changes the Step 05 outline, and the Step 18 shot audit no longer changes the Step 13 shot list. The corner message lists what was left as it was ("⏸ Earlier steps left as they were").
    - Approving a step clears every earlier step's red flag: approving Step 13 never leaves Step 09 red. Earlier pills never flash red because of a later step.
    - Buttons you press on purpose in an earlier step still work as before.
- **Creative Workbench ▸:** Opens any of the 5 Creative Workbench panels directly (also reachable from the workbench pill bar):
  - **ComfyUI Apps Gallery** — 120 local GPU workflows (`apps/`)
  - **Canvas & Compare View** — Mask inpainting painter and side-by-side model comparison
  - **Models & Hardware** — Local GPU VRAM monitor, model catalog, disk cleanup, and cloud providers
  - **Single Prompts** — Standalone text-to-image and text-to-video prompt runner
  - **Prompt Library** — Saved prompt presets and style recipes

### Help Menu
- **Manual (`F1`):** Opens this searchable, moveable **Studio Manual** dialog (with an **Open in New Tab** option). The text comes from `Manual/STUDIO_MANUAL.md`.
- **About Pistachio's Studio:** Shows Studio version, installed open-source tool count, project info, and the licences of the AI models (**AI model licences**). Check those before you publish or sell a film.

### Keyboard Shortcuts Reference

| Shortcut | Action |
|---|---|
| `Ctrl+N` | File → New Project |
| `Ctrl+O` | File → Open Project |
| `Ctrl+S` | File → Save (snapshot + metadata) |
| `Ctrl+Shift+S` | File → Save As (clone project) |
| `Ctrl+Q` | File → Exit Studio cleanly |
| `Ctrl+Z` | Edit → Undo (text or project snapshot) |
| `Ctrl+Y` / `Ctrl+Shift+Z` | Edit → Redo (text or project snapshot) |
| `Ctrl+C` / `Ctrl+V` | Edit → Copy / Paste |
| `Ctrl+G` | Edit → Goto Step (1–23) |
| `Ctrl+1` | View → 23-Step Pipeline |
| `F1` | Help → Studio Manual |
| `Ctrl+K` | Command Palette |
| `Esc` | Close active menu or popup |

> **Tip — Moveable Popups:** Every modal, dialog, manual window, and floating panel in Studio can be dragged anywhere on screen by its title bar. **Double-click** any popup's header to snap it back to its default centered position.

> **Tip — Pill bars:** Scene, character, and workbench pill bars scroll sideways with the mouse wheel and keep their scroll position when you pick a pill. Titles are shown in full, not cut off.

---

## 3. The 23-Step Guided Production Pipeline

Studio is organized into **6 Production Phases** containing **23 sequential steps**. Each step has an approval/next dock at the bottom and keeps downstream steps synchronized whenever you revise earlier work. Every step also has a **Sync** button that pulls in the latest changes from the steps before it. A status badge, or a toast message, tells you when a rebuild needs the AI.

Many steps have an **Open in** row of app buttons under the title (see section 5).

**Each step's own folder.** Everything a step makes or saves is kept in that step's folder inside the project, `steps/<NN>_<step>/`: its data files, pictures, sound, video and prompts. Only what belongs to the whole project stays at the top (`project.json`, the history, the picture store `assets/objects`, the crew log, the read-in's progress):

| Step | Its folder holds |
|---|---|
| 01 Ingest | `source/`, `source_text.txt` |
| 02 Chapters | `chapters/`, `chapters.json` |
| 03 Coverage | `coverage.json`, `critique.json` |
| 04 Scope | `development.json`, `production.json` |
| 05 Outline | `beats.json`, `adaptation/` (the plan and the treatment) |
| 06 Script | `screenplay/` (one file per scene), `screenplay_draft.json` |
| 07 Style | `global_params.json` |
| 08 Continuity | the continuity book `<project>.json`, `cast_lock.json`, `project_rules.json` |
| 09 Props | `props_backdrops.json`, `props/` |
| 10 Cast | `characters/` (the dossiers), `pictures/` (reference pictures), `cast_removed.json`, `character_identity.json`, `step10_appearance_locks.json`, `wardrobe_states.json` |
| 11 Turnaround | `turnarounds/` |
| 12 Static Sets | `sets/`, `sets_custom.json`, `sets_state.json`, `sets_views.json`, `sets_deleted.json` |
| 13 Shots | `shots/` (the shot list), `previs/` |
| 14 Hardware | `step_models.json` |
| 15 Voices | `voice_cast.json`, `voice_refs/` |
| 16 Dialogue | `dialogue_lines.json`, `dialogue/` |
| 17 Score & Foley | `sound_design_v2.json`, `score/`, `foley/`, `sfx/` |
| 18 Keyframes | `keyframes/`, `keyframes_v2.json`, `qa/` |
| 19 Video | `videos/` |
| 20 Polish | `postprod_v2.json` |
| 21 Timeline | `edit/` |
| 22 Audio Mix | `mix/` |
| 23 Premiere | `films/`, `exports/`, `marketing/` |

A project made before this is moved into its step folders when the Studio starts; `steps/_moved.json` lists every move. To put a project back the old way, run `python scripts/step_layout.py <project> --undo`. Links to the old places keep working.

Inside each step's folder:

| What | Where | Example |
|---|---|---|
| Prompts, as plain text files named after what they describe | `steps/<NN>_<step>/prompts/` | `steps/10_cast/prompts/GRASSHOPPER - character prompt.txt` |
| Pictures you save with **💾** | `steps/<NN>_<step>/pictures/` | `steps/12_locations/pictures/Kitchen.png` |
| Videos you save with **💾** | `steps/<NN>_<step>/videos/` | `steps/19_video/videos/S001-04.mp4` |
| What you type into the step's text boxes (kept automatically) | `steps/<NN>_<step>/fields/` | `steps/08_continuity/fields/Wardrobe, props, and world continuity rules.txt` |

- A prompt file is written whenever the step saves or uses a prompt, with a title that says what it is:

  | Step | When | File |
  |---|---|---|
  | 07 Look & Style | saving the look | `Look - comic pop style prompt.txt` (positives, negatives, motion) |
  | 09 Props & Backdrops | **Save Prompt** | `<prop>.txt` |
  | 10 Cast | **Save Dossier**, **Create Character**, **Save Wardrobe States**, an appearance decision in the audit | `GRASSHOPPER - character prompt.txt`, `GRASSHOPPER - appearance lock.txt`, `GRASSHOPPER - wardrobe, scenes S003-S005 at Kitchen.txt` (one per wardrobe state), next to the cast's pictures in `pictures/` |
  | 11 Lookdev | drawing a turnaround | `GRASSHOPPER front - turnaround render prompt.txt` |
  | 12 Locations & Sets | **Save Set** | `<set>.txt` |
  | 17 Score & SFX | saving the sound design, a sound preset | `Master score - music prompt.txt`, `S001 - sound effect cue.txt` |
  | 18 Keyframes | **Save Prompt**, **Save Prompts Only**, drawing a keyframe | `S001-04 - keyframe, MCU Tommy waves at the kitchen window.txt` |
  | 19 Video | rendering a shot with its prompt | `S001-04 - video motion, MCU Tommy waves at the kitchen window.txt` |

  Saving again replaces the file (a shot whose title changed keeps one file, under the new title); deleting the item deletes it. Open it in any text editor.
- **📥 Import prompt** appears at the lower-right corner of a step's prompt box while you are in it (Tab reaches it too). It lists the prompts saved in that step's folder by title, with a filter box; pick one and it goes into the box, and the step treats it as typed text. A `.txt` file you copy into the folder yourself is listed too.
- **📁 Step folder** in every step's header opens that step's folder in Explorer.
- **Open / Import** buttons in a step (Import Prompt, Import Only, Import & Convert, …) first list the files saved in that step's folder; pick one, or click **Browse computer…** for anything else. When the folder has nothing of that kind, the computer's picker opens straight away.
- **💾** on a picture or video in a step asks for a name (it suggests what the picture shows, e.g. "Panther front view") and saves it into the step's folder; an existing file is never replaced (`Kitchen (2).png`). **Shift+click 💾** to save somewhere else instead.

**Your typed text is kept.** Everything you type into a step's text boxes — the continuity rules of Step 08, a character's description, a shot's camera notes, a keyframe prompt — is saved as a text file a moment after you stop typing (and when you leave the box), without pressing Save. So when AI rewrites a box, your own words are still there:

- Only what you type or paste is kept. Text that AI or the page puts into a box is not, so the file always holds your words.
- When you come back to a box and type again, the text saved before is kept as an earlier version (the newest 10 of each box).
- A box with saved text shows **⟲ Saved text** at its top-right corner while you are in it (Tab reaches it too). It lists **Last typed** and the earlier versions; **⟲ Put back** puts one into the box, and the step saves it as if you had typed it.
- **📝 Typed text** in every step header lists every box of that step with saved text, to put back or to find with **📁 Show folder**.
- The file is named after the box: `steps/08_continuity/fields/Wardrobe, props, and world continuity rules.txt`, `steps/10_cast/fields/Description of The Panther.txt`. Earlier versions are in `fields/earlier/<box>/`.
- An empty box saves nothing, so clearing a box never loses what you had.

**Reference image / video prompt window.** Whenever you import a reference — a prop or backdrop photo (Step 09), a cast photo (Step 10), a turnaround view (Step 11), a set photo (Step 12), an uploaded keyframe (Step 18) or a reference video (Step 21) — a vision model looks at it and writes the prompt that would recreate it. The prompt appears in a **🖼 Reference image prompt** (or **🎬 Reference video prompt**) window next to that reference:

- It shows "writing…" for a few seconds, then the prompt and which model wrote it. A video is described from three of its frames (start, middle, end).
- **↺ Regenerate** writes it again; **💾 Save** keeps your edit; **⇩ Use as prompt** copies it into the item's own prompt box (save it there to keep it).
- It is also saved as a text file next to the item's own prompt: `steps/<NN>_<step>/prompts/<name> (reference).txt`.
- It uses a local Ollama vision model first (e.g. qwen2.5vl), then Gemini. With neither, the window says so; set one up and press Regenerate.
- Props, cast and sets already updated their own description from the imported photo; the window shows that same result, so importing is no slower.

### Phase 1: Story & Script (Steps 01–06)
1. **Step 01 — Ingest & Source:**
   - Choose or create a Project (`File → New Project` or select from the Library dropdown).
   - Write/paste story text directly, select a book from `books/`, or upload a `.pdf`, `.epub`, `.docx`, `.txt`, `.fountain`, or `.fdx` file. A screenplay you upload is read in as the project's screenplay, and its scenes flow back to the earlier steps.
   - Scanned books and image-only PDFs are read with **Tesseract OCR** (RapidOCR if Tesseract is not installed).
   - **✨ Story Prompt Builder:** builds a story prompt for you from a few choices, when you start from an idea instead of a book.
   - Optional: Use **Firecrawl MCP Research** for comparable films or script structure notes, or press **Make Full Film** (1-Click Autopilot, for every film type) to run the entire pipeline automatically.
   - **Make Full Film runs in Studio itself:** every step, from reading the book to the finished film, is made by Studio, not by the page, so it keeps going when you switch to another tab or window or the screen turns off. The Autopilot window shows the step it is on (for example *Step 19: clip 3 of 42 (S005-07)*) and catches up on its log when you come back. Reloading the page and pressing **Make Full Film** again shows the run that is going instead of starting a second one. **Stop** ends the run safely; pressing **Make Full Film** again carries on from what is missing. For the cast (Step 11) it makes every outfit's Front, 3/4, Profile and Back views and its **3-Panel Pro Sheet**, keeping any you already have; a view it cannot make is noted in the log and the run goes on. Every step is also audited, as its **🔍 Audit** button does, with the fixes applied: a step's text is audited once it is written and before anything is drawn from it (Steps 11, 12, 18 and 19 before their pictures and clips; Step 18 also gets the shot continuity audit, and the plate consistency audit once the keyframes are made). Nothing waits for you: every finding the audit does not fix itself gets its recommended fix, the first option that **⚖️ Resolve Decisions** selects (a decision with no option keeps its text). The log gives each audit's findings, how many the audit fixed, how many recommended fixes were applied, and the notes that come with no fix (for example a clip not made yet). The audits use the local writer, which is unloaded afterwards so the pictures and clips have the graphics card; they add a few minutes per step. A step that was audited after its last change (and after the steps before it, and the audit checks themselves, last changed) is not audited again: the log says when it was audited, and any finding it left waiting gets its recommended fix. New pictures and clips do not count as a change; the plate consistency audit runs again only when a character, set or keyframe picture changed.
2. **Step 02 — Check & Split Chapters:**
   - Inspect how your source book was divided into chapters. Rename chapters, drop front/back matter (cover, contents, acknowledgments), merge sections, or click inside text and press **Split** to adjust chapter boundaries.
3. **Step 03 — Coverage & Logline:**
   - Generate studio script coverage, logline, synopsis, tone notes, and audience rating. Studio checks the result against its craft rules and flags problems. Resolve any flagged `[Needs Decision]` items using **Resolve Decisions**.
4. **Step 04 — Format & Runtime Scope:**
   - Choose your target format (Feature Film, Short Film, Vertical Microdrama, Illustrated Book, Animatic, Trailer, Audiobook, Music Video), aspect ratio (`16:9`, `2.39:1`, `9:16`, `4:3`, `1:1`), and target runtime.
5. **Step 05 — Story Outline & Beat Sheet:**
   - Pre-script blueprint: review and edit the 3-act beat sheet and scene pacing before drafting the screenplay. Studio checks the beats against its story rules.
   - **Bi-directional Sync:** Editing or importing a screenplay in Step 06 (including `.fdx`/`.fountain` from Trelby) automatically reverse-syncs Step 05's beats and scene summaries—or click **Sync from Screenplay** anytime.
6. **Step 06 — Screenplay Editor:**
   - Edit individual scenes or view all scenes together. Use **Humanize Script & Dialogue** to polish natural speech and **Audit Screenplay Continuity** to catch prop/location contradictions early.
   - **Rewrite a scene with AI** using the writer chosen under **Choose the AI to Write Prompts** (Claude, Gemini, or the free local writer).
   - The screenplay is the single source of truth: Step 08's continuity book, Step 10's cast and Step 13's shots read from it.
   - **Open in** buttons:
     - **Trelby** opens the screenplay as `screenplay.trelby` in a dedicated screenwriting app. Bring revisions back with **Import .fdx / .fountain**.
     - **KoboldCpp ↗** opens the local writing model's own page in a new tab, with this screenplay already loaded as the story (the logline and characters are in its Memory). Use it to draft or polish scenes by hand.
     - **llama.cpp chat ↗** opens a chat page with the whole screenplay sent as the first message. The model replies with the title and number of scenes, then waits for your questions or rewrite requests. If a screenplay is too long to send, attach `exports/screenplay.fountain` with the chat's **Add files** button.
     - **Close KoboldCpp** (red, shown only while KoboldCpp runs) ends KoboldCpp and frees its GPU memory. Closing its browser tab does not.
   - What you write on the KoboldCpp or chat pages does not flow back into Studio by itself. Copy a scene back into Step 06, or save it as text and import it.

### Phase 2: Look, World & Cast (Steps 07–12)
7. **Step 07 — Art Direction & Style Recipe:**
   - Select or customize your film's visual style (e.g., *Pixar 3D*, *Live Action 35mm*, *Claymation*, *Anime*, *Oil Painting*) with positive and negative style keywords applied consistently across every render. The style is chosen first, so the cast, sets and turnarounds all use it.
   - **🆓 Free Local Engines:** a panel listing the top 5 local image models (plus **More Models**). The model you pick becomes this step's default and is remembered. Steps 11, 12, 18 and 19 have the same panel.
   - Open in: **Krita**, **Darktable**, **Stable UI ↗** (see section 5).
8. **Step 08 — Continuity & World Rules:**
   - Define immutable **Project Rules** (e.g., *"Eve never wears red"*, *"No modern cars"*) that every AI crew member obeys.
   - Build the Continuity Book from the Step 06 screenplay (**Write with AI** or **Quick-Build**). Character descriptions are kept in full and flow on to Steps 10, 13 and 18.
   - The headings in this step carry no numbers, and the buttons of each header row stay on the right when you press them.
9. **Step 09 — Visual Props & Dynamic Backdrops:**
   - **Pull from Script** lists the hand props, vehicles and changing sky/viewscreen backdrops the screenplay mentions, each with a ready prompt. What you deleted here stays off the list; when the story still has it, the pull names it with a **↩** button that brings it back. **Add Prop / Backdrop** adds one it misses; the **Props** and **Backdrops** buttons filter the list.
   - Make or import a reference picture for the items that come back in several shots. An imported photo is converted as it is, its prompt is updated from the picture, and the change syncs both ways from the scene where the item first appears.
   - Open in: **Krita**, **Stable UI ↗**.
10. **Step 10 — Cast & Characters:**
   - **The cast lineup** at the top shows every character side by side on the studio backdrop: the film-style front view from Step 11, or the imported photo until one is drawn. A character not drawn yet is a dashed outline. Pick a character to open its card.
   - Lock visual character tokens (age, build, hair, wardrobe, distinguishing features) and optional life stages.
   - **One tile per character:** spellings of the same character from the book, coverage, scenes and screenplay (*Panther*, *The Panther*, *PANTHER (ANTAGONIST)*) share one tile, named after its saved dossier or the plain name, with the other spellings under **Also called**. **Delete** removes every spelling. Step 11 lists the character once too. If a merged name is really a different character (for example *Black Panther* and *Panther*), press **✂ Black Panther** next to it: it gets its own tile (the same as **Keep as a separate character** in Step 11's Identity menu).
   - **Generate / Regenerate** a character picture, with the step's Free Local Engines and a **Debug Payload** viewer showing exactly what was sent.
   - **A cast picture shows the character standing still with nothing behind them.** The audit (Steps 08, 10 and 11) finds what in a character's look, cast dossier, outfit or picture prompt has the character doing something (*wiping her hands on a towel*, *paws on the console*) or puts something behind them (*the viewscreen filling with red canyons*, *in the kitchen*), and takes it out; a garment named after an activity or a place (*running shoes*, *house slippers*) and the plain studio backdrop stay. The turnaround drawing leaves them out too.
   - **Sync from Book** refreshes descriptions from the continuity book. **Delete** on a character card removes that character everywhere (dossiers, continuity book, coverage, locks), and later syncs don't bring it back.
   - Click **3D Cast Scale Lineup (Blender)** to render a true-to-scale height reference of adults, children, pets, and props.
   - Open in: **Krita**, **Stable UI ↗**.
11. **Step 11 — Look Development & Turnarounds:**
    - Each outfit of each character is laid out as a turnaround strip: the front, 3/4, profile and back stand side by side on one studio backdrop, each view's buttons (**Draw**, **Draw again**, **Upload**, **Delete**) and prompt in the column under it. A view not drawn yet shows a dashed blue outline. Below the strip are the sheets drawn from the views: **All views in one picture**, **Expression sheet** and the **3-panel sheet**. Animals and insects get correct non-human anatomy.
    - Every picture shows its prompt: **Drawn with this prompt** (what made the picture) and, when it differs, **Next time it will use**. A picture not drawn yet shows the prompt its button would send. The one-canvas, expression and 3-panel sheets show theirs too.
    - **Back** is drawn from the character's Front View (an insect's from its side view): same colours, clothes and drawing style, seen from directly behind. An animal stands on its own legs and wears clothes only when its Step 08 record has an outfit.
    - **Sync descriptions** pulls the latest descriptions from Steps 06–10. **Audit Appearance** checks each character's look and clothing across those steps, and **Resolve Decisions** walks you through any conflicts one at a time. **Delete** under the 3-panel sheet removes it.
    - Use **3D guides in Blender** or **Open Blender** for true-scale 3D sculpting/blocking.
12. **Step 12 — Static Sets:**
    - **The plate board** at the top shows every set's plate in set order (the baselined view, else the first converted view). A set with no plate yet is a dashed frame. Pick a plate to open its card.
    - Lock every permanent room and environment (duplicate sets are merged). Render consistent **5-angle 3D Set Plates** (Wide, Reverse, Corner, Over-the-Shoulder, Top-Down) from one Blender 3D room so backgrounds stay coherent across cuts. Empty-room establishing shots are locked to these plates.
    - **Render 3D Multi-Angle Set** builds the set you name from its own card: outdoors (grass, sand, snow, road or dirt, with trees, hills, water, buildings, a stone), underground (a burrow, cave or tunnel) or a room with the furniture its description names. It says what it built; the five plates appear on the set's card as views, ready for **Convert to Film Style**.
    - **Delete Reference Photo** on a view removes only its reference photo; **Delete Image** removes only the converted picture; **Remove View** removes the whole view.
    - Open in: **Blender**, **Krita**, **Stable UI ↗**.

### Phase 3: Camera & Compute (Steps 13–14)
13. **Step 13 — Shot List & Cinematography:**
    - Review and refine every scene's shot-by-shot camera plan (framing, lens, movement, duration, transitions). The list follows live edits to cast, wardrobe, props and sets. **Sync & Rebuild Shot List** forces a full rebuild.
    - **llama.cpp chat ↗** (Open in) opens a chat with the local writing model that already knows the film (see *Writing prompts in the llama.cpp chat* below). Ask it to rework shot descriptions, then paste its reply into **Paste the chat's reply (shot descriptions)**.
    - Render **3D Previs (Blender)** stills or a **3D Animatic MP4** to verify camera blocking before generating AI visuals.
14. **Step 14 — Hardware & Where to Run:**
    - Choose between **This Computer (Local GPU)** (`ComfyUI`, `sd-cli`, `Wan 2.2`, `Wan2GP`, `Kokoro-82M`, `FFmpeg`) or cloud compute (Kaggle, Hugging Face Spaces, Gemini API, Fal.ai). Kaggle's GPU choice stays in sync with this step.

### Phase 4: Audio & Voices (Steps 15–17)
15. **Step 15 — Voice Casting & Dialects:**
    - Assign distinct voices, accents, and delivery notes to every speaking character and narrator (local **Kokoro-82M**, optional **F5-TTS** or **IndexTTS 2** voice cloning, or Gemini TTS with an accent override).
16. **Step 16 — Spoken Dialogue Delivery:**
    - Render individual dialogue WAV tracks, audition each line, adjust pacing or pronunciation, and re-render single lines cleanly.
    - **IndexTTS 2.5** (local) clones the character's voice and acts each line's emotion and delivery note. All lines render in one batch, and any line that fails is reported on its own.
    - Open in: **Audacity**.
17. **Step 17 — Score & Foley Sound Design:**
    - Generate per-scene or per-chapter musical score cues and foley/ambient sound effects (local **MusicGen**, **ACE-Step 1.5**, or cloud audio). Cues run for the full planned length.
    - Open in: **Audacity**, **Music UI ↗** (audition music ideas by hand, see section 5).

### Phase 5: Visuals & Motion (Steps 18–20)
18. **Step 18 — Storyboard Keyframes:**
    - **The contact sheet** at the top shows every keyframe of the film, one row per scene, with how many of each scene's shots are drawn. The scene you are viewing is marked in the margin, a shot not drawn yet is a dashed frame, and a shot that needs attention is circled in red. Pick a frame to open that scene and the shot's card.
    - **Keyframe model** picks the model that draws every keyframe of the project (the small list in the step's header is the same pick). **Auto** uses the best installed one. Only models that can follow your character and set pictures are listed; install the missing ones under **Free Local Engines**. **Google Gemini** sends the prompt and pictures to Google. This pick wins over the backend chosen in Step 14.
    - Generate locked keyframes per shot using character turnarounds, set plates, and optional **Blender 3D Scale & Depth Guides**. Each shot shows its place in the film (cumulative timecodes), and its duration can be edited in place, which updates Steps 13, 19 and 21.
    - Use **Free Local Engines** (`FLUX.2 Klein`, `FLUX.1 Kontext Dev`, **Ollama Vision QA**, **ComfyUI Angles**) and **Mask Inpaint** (in Canvas Studio) for pixel-identical background edits.
    - **llama.cpp chat ↗** opens a chat that knows the film, for writing keyframe prompts with the local model. Paste its reply into **Paste the chat's reply (keyframe prompts)** (see below).
    - Open in: **Krita**, **Blender**, **ComfyUI ↗**, **Stable UI ↗**, **llama.cpp chat ↗**.
19. **Step 19 — Motion & Video Synthesis:**
    - **The film strip** at the top shows every shot in cutting order, each frame as wide as its clip is long, with how many shots are filmed and their running time. A shot with a keyframe but no clip yet is grey; a shot with neither is hatched. Pick a frame to open the shot's card.
    - Animate keyframes into video clips using **Wan 2.2 Diffusers**, **Wan2GP**, **ComfyUI**, **Gemini API**, or motion animatics. Long renders run as background jobs.
    - **Pick a model for each way of working**, as in Create Anything: **Image to video model** (Wan 2.2, Wan2GP, Pika H3 Flex, ComfyUI or an animated still; the ones that cannot run now say why) and **Text to video model** (Wan 2.2 Lightning first). A model you picked that cannot run is an error, not a still picture; **Best installed** may fall back to an animated still and says so. A Pika clip is cut to the shot's length and its own sound is left out, unless you tick **🔊 Keep Pika's sound** (shown when a Pika model is picked). Pika is then asked for the sound Step 13 lists for the shot, without music or voices. The card gets a player for it and **Remove sound**; Step 22 plays it during that shot in place of the Step 17 effects, at the Foley level. A new clip of the shot drops the old sound.
    - **Clip from:** each shot is animated from its keyframe. A shot with nobody in it (a landscape, weather, an object) can be set to **From text** instead: it needs no keyframe, and the steps, the batch and the autopilot no longer wait for one. Shots with characters do not have this choice, because text to video would invent a new look for them. The approved pictures of the set and props are not used either, and the card says so.
    - **✏️ Rewrite prompt** under each prompt has `qwen3.8:27b` write or change it: a motion prompt for a keyframe, a full description (checked against the Text to Video formula) for text. Rendering keeps the prompt. An empty text prompt is written for you when you render.
    - The clip grid lists every shot of the film in order. A shot without a keyframe says so ("No keyframe yet: make it in Step 18"), and a summary line names the missing ones.
    - Render optional 3D extruded title cards via Blender or programmatic graphics via **Remotion** / **HyperFrames**.
20. **Step 20 — Lip-Sync & Visual Polish:**
    - Configure lip-sync synchronization (cloud or local **LatentSync**), AI upscaling (**Real-ESRGAN**, **FlashVSR**, **SeedVR2**), and de-flickering. **Polish the Clips** applies all three: the upscaler doubles the clips, then they are fitted to 1080p or 4K. With 4K picked, the film is made in 4K too.

### Phase 6: Post & Premiere (Steps 21–23)
21. **Step 21 — Timeline Sequence Assembly:**
    - Review video, dialogue, and score/foley tracks, set crossfade durations, run **Pre-Render QA Check**, and assemble cuts using **FFmpeg**, **Remotion**, **HyperFrames**, or **Blender** (its video editor). The Runtime and the crossfade picked here are used for the film, and for the MP4s of Step 23. Each clip is held to its planned length, and a crossfade does not move the cuts. The Multi-Runtime Composer card in Film Studio sets the same Runtime; its buttons check the shot list and the film, cut the pauses, and make 9:16 and 1:1 versions as new files.
22. **Step 22 — Audio Stem Mix & Mastering (`-16 LUFS`):**
    - Balance Dialogue, Foley, and Score levels with sliders, toggle automatic music ducking under speech, and normalize to broadcast loudness (`-14` / `-16` LUFS). The mix runs for the whole planned film length.
23. **Step 23 — Cinema Premiere & Multi-Format Export:**
    - Watch your assembled film in the Cinema Theater player.
    - Export **16:9 Master MP4**, **9:16 Vertical Shorts** (with Face-Tracked Auto-Reframe, Silence Cutter, and Frame-Snapped Safe-Zone Captions), **Master Audio WAV**, **Fountain Screenplay**, **Pitch Deck (`.pptx`)**, and **Production Breakdown (`.xlsx`)**.
    - **Caption look:** seven burned-in caption styles: Safe-Zone (plain), Pop (word by word), Karaoke (colour sweep), Bold Impact, Box Highlight, Neon, and Minimal. Captions stay in sync after silence and filler cuts.
    - **🧹 Remove filler words & retakes:** cuts hesitation sounds and the first take of a phrase that is repeated straight away (recorded speech; uses local Whisper).
    - **Dub the dialogue into another language:** translates every Step 16 line with the writer, voices it again (Kokoro locally, or Gemini TTS), fits each line to the original's length, and mixes it with your Step 22 levels as an extra language-tagged audio track. Mouths are not re-synced; run Step 20 lip-sync on the dubbed lines if they must match.
    - **🪝 Marketing hooks:** **Write hooks** has `qwen3.8:27b` write three options each for the tagline, poster, thumbnail, YouTube title, teaser captions and social posts (Ollama must be running). It reads only the first part of the screenplay, so it cannot give the ending away. Each line is checked for length, worn openers, hype and claims the story does not make, and weak ones are rewritten; a yellow **Check** note says what is still doubtful. They are drafts: edit a line in its box, click **Use** to keep it, or **↻ 3 new** for other ideas. The marketing kit (Episodes, queue and marketing) puts the lines in use on its poster, thumbnail, teasers and `captions.txt` the next time you cut it.
    - Open the **Pro Studio NLE, Open-Source Tools & Stems Console** to export **Kdenlive (`.kdenlive`)**, **OpenTimelineIO (`.otio`)**, **CMX 3600 EDL**, and uncompressed **WAV Stems ZIP**, or launch installed open-source tools directly.

---

## 4. Creative Workbench & Media

Access via **View → Creative Workbench** (or the workbench pill bar):
- **ComfyUI Apps Gallery:** Browse, search, and run 120 pre-configured local GPU ComfyUI workflows (camera angles, relighting, character swap, VFX clean plates, upscaling, posters) and send outputs straight into your active project.
- **Canvas & Compare View:** Paint precise inpainting masks over keyframes to change only one region while keeping the rest pixel-identical, or rate model outputs side by side.
- **Models & Hardware:** Monitor GPU VRAM, verify installed local models, and manage cloud API tokens. **Downloaded & Unused Models on Disk** lists models no step uses; **🗑️ Delete All Unused** frees that space.
  - **Downloaded models** lists what is on this computer in columns by what it makes: Text to Image, Image to Text, Image to Image, Text to Video, Video to Text and Image to Video (Create Anything's frames, in its order), then Sound and Clean-up. A model only partly downloaded (Pika H3 Flex) shows how much is left and a **Download the rest** button. The Video, Image and Audio Models lists mark the models that are downloaded and list the other downloaded models under them; Suggested Models has a **Downloaded on this computer** column. A model that needs more GPU memory than this computer has is not listed anywhere on the page, the model packs offered for download included. **Check again** reads the folders again.
  - Picture models run by name from Create Anything's Text to Image (and Text to Video's picture model), under **On this computer (sd-cli / ComfyUI)**: FLUX.2 Klein 9B (text encoder Qwen3-8B), FLUX.1 Dev, Schnell and Kontext, and FLUX 3 Image Klein (model pack image-flux3). Pika H3 Flex and Pika H3 Flex Turbo (model pack video-pika-h3) animate pictures in Create Anything, Step 19 and the Video Models list (on this computer through ComfyUI; needs about 21 GB of GPU memory). LTX-2.5 uncensored (model pack video-ltx25-uncensored) appears in the same lists only while adult models are switched on.
- **Create Anything, six frames in two rows:** Text to Image, Image to Text, Image to Image on top; Text to Video, Video to Text, Image to Video below.
  - **Image to Text:** choose, drop or reuse a picture, and pick what to write: a description, a prompt to recreate it, a prompt to animate it, or the text that can be read in it.
  - **Video to Text:** the same for a video (up to 500 MB): a description of what happens, a prompt to recreate it, or only what is said. The model sees up to 12 still pictures spread over the video, so a quick moment in a long video can be missed.
  - **The result** can be changed, copied, deleted, or sent to the frame that makes a picture or video from it.
  - **What it needs:** Ollama running, with a model that reads pictures (such as qwen2.5vl:7b). Speech is written out by Whisper, which needs no Ollama. The picture or video stays on this computer.
- **Single Prompts & Prompt Library:** Run quick one-off experiments and save reusable prompts.
  - **The prompt set is your project:** name it (or pick a saved one from the list, which opens it) at the top. **💾 Save Prompt Set** keeps the prompts, negative prompt, idea, reference pictures (uploaded ones become files of the set), visual style, aspect ratio, video length and seed in `projects/prompts/<set>/single_prompt_set.json`, and the prompts also in `prompts.txt`. **📂 Import Prompts** adds the lines of a `.txt` file to the Prompts box, or opens a saved prompt set (`.json`).
  - **The page, top to bottom:** prompts → **📷 Reference Picture(s)** → **🎨 Visual Style** (its own frame) → Results → **Generate**.
  - **Just two buttons:** at the bottom, **🖼️ Generate Image** and **🎬 Generate Video**, side by side. Each renders every prompt line on this computer.
    - **Three steps:** pick a model, type a prompt, press a Generate button. Nothing else is needed: the set name, size and style have defaults.
    - **Which model:** pick it in **Image model** / **Video model** on the Generate card. The lists hold the models this computer can run; adult ones appear only with the adult switch on.
    - **The default:** the first choice is the built-in FLUX.2 klein, the fastest, with no install. For video, a klein picture is animated by Wan.
    - **First run:** the first picture with another model installs it, which takes several minutes, longer for large models. The log follows the run.
    - **Reference pictures:** with reference picture(s) attached, FLUX.2 klein makes the picture, since it is the model that follows references.
    - **Picture size:** pictures follow the Aspect Ratio, at the model's own picture size, unless Advanced sets a width and height.
    - **Settings that apply:** the reference picture(s), visual style (none = from the prompt alone), aspect ratio and, for video, the length set beside the buttons.
    - **No silent cloud fallback:** nothing goes to Gemini or another cloud service. If the local run fails, you see its error. Results stay listed newest first, each with its prompt, and are saved in `projects/prompts/<set>/`.
  - **A new picture each click:** leave **Seed** blank for a new seed every time; type a seed to repeat a picture exactly.
  - **Advanced (folded):** the batch run with the models ticked on the Models tab (Kaggle or this computer), with its size, steps and variations options, is under **Advanced** below the two buttons.
  - **Your prompt is never cut:** every word goes to the model.
    - **Generate buttons:** the prompt goes through without the shortening Step 18 keyframes get.
    - **Run batch:** a line is refused with a message when it is too long (over 2000 characters), never cut; the look and same-person words are added without pushing your text out.
    - **SDXL-family models:** they read only 77 tokens at a time, so they read a long prompt in pieces.
    - **FLUX.1, SD 3.5 and LTX:** they read up to 512 tokens.
    - **Fixed limits:** CogVideoX (226), HunyuanVideo (256) and Wan (512) cannot read further; when a line is longer, the log says which row and by how much.
  - **Cast references from any project:** the reference list works for projects kept in `projects/<name>` (such as test_project1) as well as `projects/books/<name>`.

Across Studio:
- **Save As… on every picture and video:** hover over any image or clip to save a copy. In a pipeline step it goes into that step's own folder (see section 3); elsewhere, or with Shift+click, you choose where.
- **Live media:** pictures and clips made by local renders appear in the open step as soon as they finish. A video that is playing waits until you pause it. Thumbnails of regenerated pictures update straight away.
- **Repeatable results:** image and video seeds are worked out from the inputs, so the same prompt and settings give the same picture.

---

## 5. Open-Source External Tools, App Buttons & GitHub Auto-Updates

Studio automatically detects and integrates your installed open-source suite (visible in Step 23's **Installed Open-Source Studio Tools** panel):
- **Screenplay & Docs:** Trelby (`.fdx`/`.fountain`/`.trelby`), Pandoc, Calibre, Tesseract OCR
- **3D & Art:** Blender 5.4 (headless & Live MCP), Krita (works with local ComfyUI), Darktable
- **Video & Subtitles:** Kdenlive (`.kdenlive`), OpenTimelineIO (`.otio`), FFmpeg, HandBrake, Subtitle Edit, WhisperX
- **Audio & Voice:** Audacity, Demucs, Kokoro-82M, F5-TTS, IndexTTS 2.5, ACE-Step 1.5
- **Local AI Engines:** ComfyUI, `stable-diffusion.cpp` (`sd-cli`), Wan2GP, LatentSync, Ollama, KoboldCpp, OpenVINO (Whisper on the NPU)

### "Open in" app buttons under each step
A button appears only when its app is installed. An app you install while Studio is open shows up the next time you return to the Studio tab. Each button opens that step's newest file of the right kind, or the app empty if there is none yet. Buttons marked **↗** open a page in a new browser tab. The full list per step is in `external_guis.md`.

### KoboldCpp: writer, chat, Stable UI and Music UI
KoboldCpp (`.local_ai/koboldcpp`) is one program that runs in one of three modes at a time, because each needs most of the GPU:

| Mode | Used by | Models |
|---|---|---|
| **Writer** | The local writer (Step 06 screenplay, scene rewrites, shot and keyframe prompts), the **KoboldCpp ↗** and **llama.cpp chat ↗** buttons | Qwen3.8-27B (`.local_ai/models/llm`) |
| **Image** | **Stable UI ↗** (Steps 07, 10, 12, 18): try picture ideas by hand from a prompt | Z-Image-Turbo with its Qwen3-4B text encoder and VAE (from Studio's Hugging Face downloads, or `.local_ai/models/image`) |
| **Music** | **Music UI ↗** (Step 17): plan lyrics and make songs or score ideas by hand | ACE-Step 1.5 XL turbo, 4B planner (`.local_ai/models/music`, about 14.5 GB) |

- Opening a page in another mode restarts KoboldCpp in that mode (about 15–20 seconds; the first writer load can take a minute or two). Studio's next writing request switches it back to the writer by itself.
- Stable UI and Music UI are for trying ideas by hand. Save a picture or download a song from the page, then bring it into the step (for example with Import, or by putting it in the project folder). Studio's own renders keep using sd-cli / ComfyUI and ACE-Step.
- Measured on this PC: a 768×512 picture in about 28 s, and a 15-second stereo music cue in about 19 s.
- **Close KoboldCpp** (shown after the KoboldCpp buttons while it runs) ends it in any mode and frees the GPU. Studio also closes it before a local render when the two would not fit together.

### Writing prompts in the llama.cpp chat (Steps 13 and 18)
1. Press **llama.cpp chat ↗** on Step 13 or Step 18. The chat opens with a first message that holds everything Studio's own writer knows: the style recipe, world rules, each character's locked look, the sets and props, and every shot with its id (`[S001-01]`), camera and action. The model answers with the number of shots and scenes, then waits.
2. Ask for what you want, for example *"Write the keyframe prompts for every shot of scene S003"* or *"Make the lighting of scene S002 colder and more threatening."* The model answers one line per shot:
   - Step 18: `[S003-01] the prompt` (without style words; Studio adds the film's style in front when it saves).
   - Step 13: `[S002-01] Composition: ... | Lighting: ... | Action: ...` (fields left out stay as they are; `Blocking:`, `Expression:` and `Angle:` also work).
3. Copy the reply into the step's **Paste the chat's reply** box and press **Check reply**. It lists each shot that would change and any it skips (a shot id that doesn't exist, or a locked keyframe). Lines without a shot id, such as the model's own remarks, are ignored.
4. Press **Apply**. Step 18 saves the prompts as your own edits, so automatic syncs keep them; generate those keyframes again to use them. Step 13 changes the shots and passes the change on to their unlocked Step 18 prompts, just as editing a shot by hand does.

- The brief is also saved as `exports/prompt_brief_step12.md` / `prompt_brief_step17.md`. If a film is too long to send in the address, the chat opens empty: attach that file with **Add files**.
- The brief takes about 6,000 of the model's 16,000-token memory for a 42-shot film, so ask for a scene or two at a time on long films.
- Measured on this PC: the first answer in 15 s, five keyframe prompts in about 100 s, four lighting rewrites in 28 s.
- Any chat's reply in the same format works in the box, not only the llama.cpp chat's.

### GitHub Update Notifications
- Studio tracks all installed GitHub repositories (`.local_ai/ComfyUI`, `Wan2GP`, `ACE-Step-1.5`, `LatentSync`, and any future clones) plus GitHub-released tools (`Pandoc`, `HandBrake CLI`, `Audacity`, `Darktable`, `Subtitle Edit`, `Calibre`, `Ollama`, `Trelby`, `sd-cli`).
- When an update is available, a moveable popup notifies you (**"There is an update for `<Name>`"**) with **Update**, **Don't Update**, and **Update All** actions.
- Toggle **🔔 GitHub Update Notifications** ON or OFF anytime inside the popup or in the Step 23 tools bar; click **🔄 Check GitHub Updates** to force a fresh check at any time.

---

## 6. Producer Chat, History & Troubleshooting

- **Producer Chat (bottom-right floating panel):** Ask for creative changes in plain language—nothing executes until you approve. Drag its title bar to move it out of the way.
- **History & Undo/Redo:** Every `File → Save` (`Ctrl+S`) and approval creates a lightweight snapshot in the project's `history/` folder. Use `Ctrl+Z` / `Ctrl+Y` to step backward and forward safely.
- **Troubleshooting:**
  - *Page says "Forbidden":* Reopen the tokenized URL printed in the terminal when Studio launched.
  - *Ollama Vision QA shows offline:* Start Ollama (`ollama serve` or launch the Ollama app) so `127.0.0.1:11434` responds.
  - *Out of GPU VRAM:* Press **Close KoboldCpp** if it is running, switch heavy video models to `Wan2GP` or quantized GGUF `sd-cli` models, or pause other GPU apps.
  - *KoboldCpp page shows the wrong story:* If another story was open, the page asks before replacing it. For a very long screenplay, press **Load** and pick `exports/screenplay_kobold.json`.
  - *Stable UI or Music UI button missing:* its model files are not there (see the table in section 5). The button appears once they are.
  - *NPU not used:* hover over the hardware badge to see what is missing (OpenVINO runtime or the OpenVINO Whisper model).
  - *Popup dragged near screen edge:* Double-click its header to re-center it immediately.
