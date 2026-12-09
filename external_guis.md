# Desktop apps you can open from Studio's steps

Each step below has an **Open in** row of buttons under its title. A button appears only when the app is installed
with a window you can open. After you install a new app, it shows up the next time you return to the Studio tab.

| Step | Buttons | What each app does in this step |
|---|---|---|
| 06 Script | Trelby, KoboldCpp, llama.cpp chat | **Trelby:** a screenwriting app. Edit the screenplay in a proper script editor. It opens the screenplay as `screenplay.trelby`, made fresh from Studio's screenplay. Once you save it in Trelby, Studio never overwrites it. **KoboldCpp:** the local writing model's own page, for drafting or polishing a scene by hand. It opens in a new browser tab with the project's screenplay already loaded as the story (the logline and characters go in its Memory). If the page already holds another story, it asks before replacing it. It starts KoboldCpp with its model if needed (up to a minute or two). **llama.cpp chat:** llama.cpp's chat page, which KoboldCpp also serves. It opens a new chat with the whole screenplay sent as the first message; the model replies with the title and scene count, then you ask questions or request rewrites. (A screenplay too long to send this way: attach `exports/screenplay.fountain` with the chat's Add files button.) **Close KoboldCpp:** shown while KoboldCpp is running. It ends KoboldCpp and frees its GPU memory; closing its browser tab does not. |
| 07 Style | Krita, Darktable, Stable UI | **Krita:** a painting app. Paint mood boards and style frames, or touch up reference pictures. It opens the newest picture (keyframe, set, turnaround or cast picture). **Darktable:** a photo editor. Color-grade reference photos so they share one look. It opens the same picture. **Stable UI:** KoboldCpp's picture page, for trying picture ideas by hand from a prompt with Z-Image-Turbo (about 30 s a picture). It restarts KoboldCpp in image mode (about 20 s) and opens in a new browser tab; save a picture from the page to use it. |
| 09 Props & Backdrops | Krita, Stable UI | **Krita:** paint or fix prop and backdrop pictures (a toybox, a planet on the viewscreen). It opens the newest prop or backdrop picture. **Stable UI:** try a prop or backdrop idea by hand before making its reference picture. |
| 10 Cast | Krita, Stable UI | **Krita:** paint over character pictures to fix faces, hands or costumes. It opens the newest cast front view. **Stable UI:** try character looks by hand before generating the cast picture. |
| 11 Turnaround | Blender, Krita | **Blender:** a 3D app. Model or pose a character to check its turnaround from every angle. It opens the project's previs `.blend`. **Krita:** clean up or repaint turnaround views. It opens the newest turnaround sheet. |
| 12 Static Sets | Blender, Krita, Stable UI | **Blender:** lay out sets in 3D (walls, props, scale). It opens the previs `.blend`. **Krita:** paint or fix set pictures. It opens the newest set picture. **Stable UI:** try set and location ideas by hand. |
| 13 Shots | Blender, Krita, llama.cpp chat | **Blender:** previs, which means blocking cameras, lenses and staging for each shot in 3D. It opens your newest previs `.blend`. **Krita:** sketch storyboard frames. It opens the newest previs frame (or keyframe). **llama.cpp chat:** a chat with the local writing model that opens already knowing the film: the style, world rules, characters, sets, props and every shot with its id. Ask it to rework shot descriptions; it answers `[S001-01] Composition: ... \| Lighting: ... \| Action: ...`. Paste the reply into **Paste the chat's reply** under the buttons, press **Check reply**, then **Apply**. |
| 16 Dialogue | Audacity | **Audacity:** an audio editor. Clean up, trim and fix dialogue takes. It opens the newest dialogue `.wav`. |
| 17 Score & Foley | Audacity, Music UI | **Audacity:** edit music cues and sound effects (trim, fade, loop). It opens the newest score or foley file. **Music UI:** KoboldCpp's music page, for auditioning score ideas by hand with ACE-Step 1.5: describe the music (and lyrics, or `[Instrumental]`), plan, then generate (about 20 s for a 15-second cue). It restarts KoboldCpp in music mode (about 20 s) and opens in a new browser tab; download a song from the page to use it. |
| 18 Keyframes | Krita, Blender, ComfyUI, Stable UI, llama.cpp chat | **Krita:** paint over keyframes before they are animated. It opens the newest keyframe. **Blender:** make depth or pose guides for a keyframe. It opens the previs `.blend`. **ComfyUI:** a node editor for image workflows. Build and run your own image workflows. It starts if needed and opens in a new browser tab. **Stable UI:** try a keyframe idea by hand from a prompt. **llama.cpp chat:** the same film-aware chat as Step 13, for keyframe prompts: it answers `[S001-01] the prompt`. Paste the reply into **Paste the chat's reply**, **Check reply**, then **Apply**. Studio puts the film's style words in front and keeps the prompts as your edits; locked keyframes are skipped. Generate those keyframes again to use them. Prompts you change (here, by hand, or with **Save All Prompts (All Scenes)**) are never rebuilt by Studio on its own; only a Sync button you click replaces them. An edit not yet saved is kept in the browser until you save it. |
| 19 Video | ComfyUI | **ComfyUI:** build and run your own video workflows. It opens in a new browser tab. (Step 19's own local renders use Wan2GP, which has no button: it runs without a window.) |
| 20 Polish | Kdenlive | **Kdenlive:** a video editor. Trim or fix individual clips after lip-sync and upscaling. It opens the film's `.kdenlive` timeline. (Lip-sync itself runs inside Studio with LatentSync; **🎯 Speaker targeting (two-shots)** picks who speaks in each shot.) |
| 21 Timeline | Kdenlive, Subtitle Edit | **Kdenlive:** edit the film on a full timeline. It opens the `.kdenlive` project, exported fresh from the current clips and mix. Once you save it in Kdenlive, Studio never overwrites it. **Subtitle Edit:** a caption editor. Check and fix caption timing. It opens the newest `.srt`. |
| 22 Audio Mix | Audacity | **Audacity:** edit or check the mixed soundtrack and its stems. It opens `master_mix.wav`. |
| 23 Premiere | Kdenlive, Subtitle Edit, HandBrake | **Kdenlive:** make final edits to the finished film. **Subtitle Edit:** check the final caption files. **HandBrake:** a video converter. Convert the finished film for other devices, sizes and file formats. It opens the finished film. |

Notes:
- The "Open" buttons in Step 23's External Tools list open the same apps.
- Each button opens that step's newest file of the kind listed above. If the project has none yet (for example no
  dialogue audio before Step 16 runs, or no captions before Step 21), the app opens empty.
- Trelby and Kdenlive get a file Studio writes for them. Studio rewrites it only when its own data has changed since,
  and never after you have saved the file in the app. Edits made in Trelby come back into Studio by exporting `.fdx` or
  `.fountain` from Trelby and importing it at Step 06.
- KoboldCpp also writes for Studio itself: choose the "local" writer with a `koboldcpp/...` model under "Choose the AI to
  Write Prompts", and it writes the Step 06 screenplay, the scene rewrites and the shot and keyframe prompts. Studio
  closes KoboldCpp before a local render (Steps 13-20) so the GPU is free, and starts it again the next time it writes.
- KoboldCpp's page keeps what you write there (its Save button), but it does not flow back into Studio by itself: copy a
  scene back into Step 06, or save it from KoboldCpp as text. Studio also saves the story it hands over as
  `exports/screenplay_kobold.json` (KoboldCpp's Load button opens it). A very long screenplay is handed over by
  restarting KoboldCpp with the story preloaded; if the page still shows another story, use Load with that file.
- KoboldCpp runs in one mode at a time, since each fills most of the GPU: the writer (Step 06's KoboldCpp and llama.cpp
  chat buttons, and Studio's own writing), image (Stable UI) or music (Music UI). Opening a page of another mode restarts
  it in that mode, and Studio's next writing request switches it back to the writer by itself. **Close KoboldCpp** appears
  after the last KoboldCpp button of a step while it runs, in any mode.
- Stable UI and Music UI appear only when their model files are installed (Z-Image-Turbo from Studio's image downloads;
  ACE-Step 1.5 in `.local_ai/models/music`). They take no project data: what you make there stays on the page until you
  save it and bring it into the step yourself.
- The llama.cpp chat on Steps 13 and 18 also saves what it sends as `exports/prompt_brief_step13.md` / `_step18.md`; a film too long to send in the address opens an empty chat, and that file is attached with the chat's Add files button.
- The first time ComfyUI or KoboldCpp starts, it can take a minute or two.
