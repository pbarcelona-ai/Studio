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
- **Enable BiDir Helper:** Turns the bidirectional-sync helper on or off. When it is on, an edit in one step is offered to the steps before and after it for review. When it is off, edits pass on without the review gate, and you can dismiss its notes.
- **Creative Workbench ▸:** Opens any of the 5 Creative Workbench panels directly (also reachable from the workbench pill bar):
  - **ComfyUI Apps Gallery** — 120 local GPU workflows (`apps/`)
  - **Canvas & Compare View** — Mask inpainting painter and side-by-side model comparison
  - **Models & Hardware** — Local GPU VRAM monitor, model catalog, disk cleanup, and cloud providers
  - **Single Prompts** — Standalone text-to-image and text-to-video prompt runner
  - **Prompt Library** — Saved prompt presets and style recipes

### Help Menu
- **Manual (`F1`):** Opens this searchable, moveable **Studio Manual** dialog (with an **Open in New Tab** option). The text comes from `Manual/STUDIO_MANUAL.md`.
- **About Pistachio's Studio:** Shows Studio version, installed open-source tool count, and project info.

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

### Phase 1: Story & Script (Steps 01–06)
1. **Step 01 — Ingest & Source:**
   - Choose or create a Project (`File → New Project` or select from the Library dropdown).
   - Write/paste story text directly, select a book from `books/`, or upload a `.pdf`, `.epub`, `.docx`, `.txt`, `.fountain`, or `.fdx` file. A screenplay you upload is read in as the project's screenplay, and its scenes flow back to the earlier steps.
   - Scanned books and image-only PDFs are read with **Tesseract OCR** (RapidOCR if Tesseract is not installed).
   - **✨ Story Prompt Builder:** builds a story prompt for you from a few choices, when you start from an idea instead of a book.
   - Optional: Use **Firecrawl MCP Research** for comparable films or script structure notes, or press **Make Full Film** (1-Click Autopilot, for every film type) to run the entire pipeline automatically.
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
   - **Pull from Script** lists the hand props, vehicles and changing sky/viewscreen backdrops the screenplay mentions, each with a ready prompt. **Add Prop / Backdrop** adds one it misses; the **Props** and **Backdrops** buttons filter the list.
   - Make or import a reference picture for the items that come back in several shots. An imported photo is converted as it is, its prompt is updated from the picture, and the change syncs both ways from the scene where the item first appears.
   - Open in: **Krita**, **Stable UI ↗**.
10. **Step 10 — Cast & Characters:**
   - Lock visual character tokens (age, build, hair, wardrobe, distinguishing features) and optional life stages.
   - **One tile per character:** spellings of the same character from the book, coverage, scenes and screenplay (*Panther*, *The Panther*, *PANTHER (ANTAGONIST)*) share one tile, named after its saved dossier or the plain name, with the other spellings under **Also called**. **Delete** removes every spelling. Step 11 lists the character once too. If a merged name is really a different character (for example *Black Panther* and *Panther*), press **✂ Black Panther** next to it: it gets its own tile (the same as **Keep Independent** in Step 11's Identity menu).
   - **Generate / Regenerate** a character picture, with the step's Free Local Engines and a **Debug Payload** viewer showing exactly what was sent.
   - **Sync from Book** refreshes descriptions from the continuity book. **Delete** on a character card removes that character everywhere (dossiers, continuity book, coverage, locks), and later syncs don't bring it back.
   - Click **3D Cast Scale Lineup (Blender)** to render a true-to-scale height reference of adults, children, pets, and props.
   - Open in: **Krita**, **Stable UI ↗**.
11. **Step 11 — Look Development & Turnarounds:**
    - Generate 4-angle character turnaround sheets (Front, 3/4, Profile, Back) and seamless **3-Panel Pro Sheets**, and lock each character's canonical face/identity. Animals and insects get correct non-human anatomy.
    - **Sync Descriptions** pulls the latest descriptions from Steps 06–10. **Audit Appearance** checks each character's look and clothing across those steps, and **Resolve Decisions** walks you through any conflicts one at a time. **Delete Sheet** removes a 3-panel sheet.
    - Use **3D Turnaround Guides (Blender)** or **Launch Blender Live** for true-scale 3D sculpting/blocking.
12. **Step 12 — Static Sets:**
    - Lock every permanent room and environment (duplicate sets are merged). Render consistent **5-angle 3D Set Plates** (Wide, Reverse, Corner, Over-the-Shoulder, Top-Down) from one Blender 3D room so backgrounds stay coherent across cuts. Empty-room establishing shots are locked to these plates.
    - Open in: **Blender**, **Krita**, **Stable UI ↗**.

### Phase 3: Camera & Compute (Steps 13–14)
13. **Step 13 — Shot List & Cinematography:**
    - Review and refine every scene's shot-by-shot camera plan (framing, lens, movement, duration, transitions). The list follows live edits to cast, wardrobe, props and sets. **Sync & Rebuild Shot List** forces a full rebuild.
    - **llama.cpp chat ↗** (Open in) opens a chat with the local writing model that already knows the film (see *Writing prompts in the llama.cpp chat* below). Ask it to rework shot descriptions, then paste its reply into **Paste the chat's reply (shot descriptions)**.
    - Render **3D Previs (Blender)** stills or a **3D Animatic MP4** to verify camera blocking before generating AI visuals.
14. **Step 14 — Hardware & Where to Run:**
    - Choose between **This Computer (Local GPU)** (`ComfyUI`, `sd-cli`, `Wan 2.2`, `Wan2GP`, `Kokoro-82M`, `FFmpeg`) or cloud compute (Kaggle, Colab, Hugging Face Spaces, Gemini API, Fal.ai). Kaggle's GPU choice stays in sync with this step.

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
    - Generate locked keyframes per shot using character turnarounds, set plates, and optional **Blender 3D Scale & Depth Guides**. Each shot shows its place in the film (cumulative timecodes), and its duration can be edited in place, which updates Steps 13, 19 and 21.
    - Use **Free Local Engines** (`FLUX.2 Klein`, `FLUX.1 Kontext Dev`, **Ollama Vision QA**, **ComfyUI Angles**) and **Mask Inpaint** (in Canvas Studio) for pixel-identical background edits.
    - **llama.cpp chat ↗** opens a chat that knows the film, for writing keyframe prompts with the local model. Paste its reply into **Paste the chat's reply (keyframe prompts)** (see below).
    - Open in: **Krita**, **Blender**, **ComfyUI ↗**, **Stable UI ↗**, **llama.cpp chat ↗**.
19. **Step 19 — Motion & Video Synthesis:**
    - Animate keyframes into video clips using **Wan 2.2 Diffusers**, **Wan2GP**, **ComfyUI**, **Gemini API**, or motion animatics. Long renders run as background jobs.
    - The clip grid lists every shot of the film in order. A shot without a keyframe says so ("No keyframe yet: make it in Step 18"), and a summary line names the missing ones.
    - Render optional 3D extruded title cards via Blender or programmatic graphics via **Remotion** / **HyperFrames**.
20. **Step 20 — Lip-Sync & Visual Polish:**
    - Configure lip-sync synchronization (cloud or local **LatentSync**), AI upscaling (**Real-ESRGAN**, **FlashVSR**, **SeedVR2**), and temporal deflickering.

### Phase 6: Post & Premiere (Steps 21–23)
21. **Step 21 — Timeline Sequence Assembly:**
    - Review video, dialogue, and score/foley tracks, set crossfade durations, run **Pre-Render QA Check**, and assemble cuts using **FFmpeg**, **Remotion**, **HyperFrames + Ink Theater**, or **Blender 3D World**. Each clip is held to its planned length.
22. **Step 22 — Audio Stem Mix & Mastering (`-16 LUFS`):**
    - Balance Dialogue, Foley, and Score levels with sliders, toggle automatic music ducking under speech, and normalize to broadcast loudness (`-14` / `-16` LUFS). The mix runs for the whole planned film length.
23. **Step 23 — Cinema Premiere & Multi-Format Export:**
    - Watch your assembled film in the Cinema Theater player.
    - Export **16:9 Master MP4**, **9:16 Vertical Shorts** (with Face-Tracked Auto-Reframe, Silence Cutter, and Frame-Snapped Safe-Zone Captions), **Master Audio WAV**, **Fountain Screenplay**, **Pitch Deck (`.pptx`)**, and **Production Breakdown (`.xlsx`)**.
    - **Caption look:** seven burned-in caption styles: Safe-Zone (plain), Pop (word by word), Karaoke (colour sweep), Bold Impact, Box Highlight, Neon, and Minimal. Captions stay in sync after silence and filler cuts.
    - **🧹 Remove filler words & retakes:** cuts hesitation sounds and the first take of a phrase that is repeated straight away (recorded speech; uses local Whisper).
    - **Dub the dialogue into another language:** translates every Step 16 line with the writer, voices it again (Kokoro locally, or Gemini TTS), fits each line to the original's length, and mixes it with your Step 22 levels as an extra language-tagged audio track. Mouths are not re-synced; run Step 20 lip-sync on the dubbed lines if they must match.
    - Open the **Pro Studio NLE, Open-Source Tools & Stems Console** to export **Kdenlive (`.kdenlive`)**, **OpenTimelineIO (`.otio`)**, **CMX 3600 EDL**, and uncompressed **WAV Stems ZIP**, or launch installed open-source tools directly.

---

## 4. Creative Workbench & Media

Access via **View → Creative Workbench** (or the workbench pill bar):
- **ComfyUI Apps Gallery:** Browse, search, and run 120 pre-configured local GPU ComfyUI workflows (camera angles, relighting, character swap, VFX clean plates, upscaling, posters) and send outputs straight into your active project.
- **Canvas & Compare View:** Paint precise inpainting masks over keyframes to change only one region while keeping the rest pixel-identical, or rate model outputs side by side.
- **Models & Hardware:** Monitor GPU VRAM, verify installed local models, and manage cloud API tokens. **Downloaded & Unused Models on Disk** lists models no step uses; **🗑️ Delete All Unused** frees that space.
- **Single Prompts & Prompt Library:** Run quick one-off experiments and save reusable prompts.

Across Studio:
- **Save As… on every picture and video:** hover over any image or clip to save a copy wherever you like.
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
