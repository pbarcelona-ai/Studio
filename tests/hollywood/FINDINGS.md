# Hollywood test — running findings ledger

Each entry: symptom seen in the test -> root cause -> fix (file) -> regression test. "OPEN" = not fixed yet.

## Fixed

1. **Studio used cloud Claude when no engine was sent** (Autopilot and ~14 routes), despite Step 14 planning
   "Local LLM". Cause: `body.get("engine") or "claude"` everywhere; Autopilot never sent the writer choice.
   Fix: `steps.default_engine()/requested_engine()` (local when a local LLM is ready; `STUDIO_DEFAULT_ENGINE`),
   used by all routes; `studio_v2.js` forwards the writer to read_it_in and shot_list.
2. **Short text PDF rejected as "scanned"** (1,799 chars on 2 pages). Cause: absolute 2,000-char floor in
   `book_formats.looks_scanned`. Fix: per-page density test. Test: `test_a_short_text_pdf_is_not_a_scan`.
3. **Single Prompts silently returned a Ken Burns animatic** when wan_diffusers was chosen but not installed.
   Fix: not-installed runners are reported as failures and the animatic warning always shows (`routes_post.py`).
4. **Video prompt auditor's PHYSICS lock made Wan draw fire/water/smoke** (all 4 lighthouse clips degenerated).
   Cause: rules triggered by nouns present in the shot (rain, lantern, window, "close-up"), and the lock sentences
   themselves named smoke, splashes, leaves (umT5 draws nouns). Fix: action-based triggers, noun-free sentences
   (`video_prompt_audit.py`). Verified by re-render. Test: `test_physics_come_from_actions_not_from_things_in_the_shot`.
5. **"Hold" lock invented a second object**; **hair/cloth lock grew long hair and changed a character's gender**
   (anime). Fix: reworded hold; split hair and cloth rules. Verified by re-render.
6. **engine=local without a model name failed Read it in** ("choose a local model name"). Fix:
   `bookkit.default_local_model()` (Ollama chat model, Qwen first; else KoboldCpp). Test added.
7. **Read it in revision failed 3x ("'scenes' is missing")** with Qwen3.8 thinking. Cause: 4,096-token reply cap;
   reasoning used ~3,200 tokens and the JSON was cut (finish_reason "length"), not detected. Fix: 16,384-token
   floor, `ReplyTruncated` detection, one retry with double room (`bookkit.py`). Test added.
8. **Autopilot carried on after a failed job** (failed Read it in -> confusing "No video clips to assemble").
   Cause: `waitForStudioJob` ignored a non-zero exit code. Fix: throws with the job's reason line (`studio_v2.js`).
9. **Local writer ~15x slower after any picture render** (shot list: 16 min for scene 1, 1 min after). Cause: the
   GPU lease unloads the LLM before media but nothing unloads ComfyUI (7.3 GB) before the 17 GB writer on a 24 GB
   card. Fix: `bookkit.free_gpu_for_writer()` before local chat and before Ollama step audits.
10. **Male lighthouse keeper voiced by a female voice (af_bella)**. Cause: gender by substring — "black leather
    work boots" contains "her ". Fix: whole-word pronoun/noun counts read from the name on, the sentence after a
    mention, first-name table as last resort (`continuity_book._voice_from_text`). Tests added.
11. **Fake characters "Man'S Face" and "Gale Slams"** got turnarounds/voices. Cause: action-line cast scan took a
    possessive and a capitalised verb as names. Fix in `screenplay_import.action_character_intros`. Test added.
12. **Imported FDX descriptions discarded**: "NORA (16, freckles, long blond braid, veil, green overalls)" became
    "A normal nora" (voiced male). Cause: description extractor only knew a fixed clothing word list and ignored the
    standard screenplay introduction `NAME (age, description)`; "MR." split the sentence. Fix: parenthetical
    introductions are authoritative, wider vocabulary, title-aware sentence split (`continuity_book.py`). Test added.
13. **Audit said "Screenplay clean … verified" while listing 3 findings.** Cause: message written before the
    craft-standard findings were merged. Fix in `early_prompt_audit.add_standards_review`.
14. **Step 20 lip-sync stopped Autopilot when no rendered shot speaks** (silent short, or dialogue only in
    unrendered shots). Fix: a finished Step 20 with "nothing to lip-sync" (`routes_post._v2_lipsync_run`).

15. **A stage note in a shot's dialogue field counted as a spoken line** ("(continuation of dialogue … no new
    lines)"). Lip-sync pairing and the dialogue mix read that field. Fix: `shot_list.clean_shot` blanks a dialogue
    field that is only a note. Test: `tests/test_shot_list.py`.

16. **Script actions baked into the reference sheets**: Walter coughs, hand to mouth, in all 6 keyframes; Nora
    holds the honeycomb frame in 4, including the night kitchen. Cause: the character description kept the whole
    introduction sentence ("NORA (…) lifts a honeycomb frame dripping gold"). Fix: only `NAME (description)` is
    kept; per-character handling when one sentence introduces two people. Test added.
17. **Set plates lettered with the location name** ("HILLSIDE APIARY", "COUNTFNY FAIJR") and garbled signs on the
    hives in keyframes. Cause: the uppercase set name led the prompt. Fix: `keyframe_context._plain_place` for
    keyframe and set-plate prompts. Test added.
18. **Set plates ignored the script's set description** ("rows of white wooden beehives on a sunny lavender
    hillside"; "copper pots and jars of amber honey"). Cause: bootstrap stored only "NAME, DAY" as the location.
    Fix: `continuity_book._opening_set_description` (the scene's opening action up to the first character). Test.
19. **Night kitchen rendered as a sunny modern kitchen**: `sanitize_and_dedupe_locations` dropped every field
    but name/token, losing the NIGHT lighting. Fix: other fields are kept. Test added.
20. **People in "empty" set plates** (the fair full of fairgoers): the 4-step model ignores the negative prompt.
    Fix: people words removed from the plate's positive description (`routes_post._without_people`). Test added.
21. **Lip-sync fallback reason unreadable/not recorded**: QC said "fallback_from: latentsync" with no reason; the
    log held "…ssor.affine_transform(frame)" (last 300 chars of a traceback). Cause found by reproduction:
    LatentSync works on the full clip but finds no face in the one-speaker crop of a two-shot; MuseTalk then
    succeeded (fallback works). Fix: the exception line is kept (`_tool_error_line`) and recorded per shot.

22. **Wan cleaner turned the SCENE LOCK into its opposite** (most serious video bug). The auditor writes "…; no
    other people, animals or objects enter, appear or vanish. No text, signs or watermarks."; the Wan negation
    remover cut "no X" at the first comma, sending Wan "animals or objects enter, appear or vanish. , signs or
    watermarks." — a translucent grey panel grew over the Beekeeper clip and signs appeared. The token stripper
    also gutted sentences ("tightens from to near- over the 's duration"). Fix: whole negated clause/list moves to
    the negative prompt (single items still stop at a comma), repeated until stable; framing codes become words
    (`routes_post._extract_negations_from_motion_prompt`, `_WAN_FRAMING_WORDS`). Test added.

23. **GUS (60s, walrus moustache) voiced female** ("Gus puts a hand on her shoulder" = Rosa's), and **TEO
    DELGADO (…) kept "steps down from the last carriage"** (surname between name and parenthesis). Fix: subject
    pronouns that open a sentence weigh 3x, beard/moustache/stubble are male cues, introductions may carry a
    surname. Test added.

24. **Dark translucent rectangles / black bands grew in Wan clips** (Beekeeper S001-02, Juniper S001-01/02). Not
    lip-sync (the pre-lip-sync originals have them) and not only the inverted lock. Reproduced by replaying the
    exact prompt + negative from the clip's Wan2GP metadata with the same seed: CFG 2.0 banded, CFG 1.0 clean
    (`results/contact/cfg_ab_exact.jpg`). Cause: the runner raised the 4-step Lightning model (distilled for CFG 1)
    to CFG 2 whenever any negative prompt was present, and Studio always adds guard negatives. Fix: CFG 1.0 unless
    the person typed a negative or set a CFG (Step 19 and Single Prompts). Test added.
25. **Set heading in capitals in every video prompt** ("Preserve … EXT. JUNIPER STATION PLATFORM - NIGHT"); a
    "GSRV" sign appeared over the station. Fix: plain words (`_plain_place_words`).

26. **Adapted (prose) stories lost the source's look**: Kenji = "KENJI's black work boots on the gravel path"
    (source: grey wool cap, weathered face); **Aiko (8) got an adult voice**; **Hana voiced male** from one writer
    slip ("His patched orange oilskin"). Cause: "Step 06 always wins" even for a one-detail fragment; child age only
    as "N-year-old"; description weighed before other evidence. Fix: the screenplay wins when it is an
    introduction or a real description (>=3 details incl. wardrobe), else the coverage's appearance sentence; all
    evidence (description, source coverage, lines, first-name prior) weighed together; age after the name.
    Verified on all 9 pilot characters. Test added. (Kite itself ran before this fix.)
27. Set description took a sentence naming a character in possessive form ("AIKO's small hands…"). Fixed.

28. **"Zib'S Mother"** in the cast (str.title after an apostrophe) — name used in every prompt. Fix:
    `continuity_book._name_case` ("Zib's Mother", "O'Brien"). Test added.
29. Lip-sync failure reported only the last engine's reason. Fix: every engine's reason is recorded.
    (Diner ran on the pre-fix-26 build: June (30s, waitress) voiced male there; the current code gives female.)

30. **The Step 08 auditor reversed correct voices.** Bootstrap made June (30s, waitress) female; the auditor's own
    pronoun count ("June refills his coffee" — Sal's; "steps in front of him") auto-"fixed" her to male. Two
    inconsistent gender readers. Fix: the auditor uses `continuity_book._voice_from_text`; the old
    `_pronoun_voice` is removed. Reproduced on a project copy (no audit: female; with audit: male). Test added.
    (Diner's dialogue was rendered before this fix: June speaks with a male voice in that run.)

31. **Refused uploads could show a network error instead of the reason** (found through a flaky
    test_http_security on Windows, failing alone as well as under load). Early refusals (wrong file type, size,
    rights box, bad Content-Length, 413) answered without reading the body; Windows resets a socket closed with
    unread bytes and the reset wipes the answer from the client's buffer. Fix: every pre-read refusal goes through
    `_refuse`, which for a large/unknown body sends the answer, half-closes and drains for at most 2 s (lingering
    close). Test added (a 3 MB .exe upload gets its 400 reason); fails without the fix. Full suite: 3272 passed.

32. **Fire where none was written** (Diner S001-01 neon sign, S002-04 grill): "the sign flickers" / "lights flicker"
    picked the PHYSICS flame rule ("Existing flames flicker…"), and Wan draws every noun. Also "a tremor runs
    through the hull" picked running, "the hatch swings open" picked throwing. Fix: flicker counts as fire only next to
    a flame/candle/torch word; "runs through/out", "swings open/shut" excluded. Test added.
33. **A stranger beside the empty spacecraft** (S003-01): a shot with no characters said "the main subject holds the
    opening composition, settles weight naturally" -> Wan drew a man. Fix: no stand-in subject, no "Expression: n/a",
    "dust, smoke" as secondary motion. Test added.
34. **Truncated Wan prompts**: stripping "camera"/"shot" left "One continuous locked- ." and "…Storybook 3D ." Fix:
    reword (take, clip, steady locked framing) before stripping. Test added.
35. **Off-screen character drawn into the shot** (S002-03): June's close-up listed Sal although "facing left toward Sal
    (off-screen)"; the keyframe made Sal the subject, June showed her back, lip-sync failed on both engines.
    Fix: `shot_list.off_screen` drops characters the shot calls off-screen/O.S./out of frame (title-aware). Test added.
36. **"caught aing she delivers her line"** in keyframe prompts: the held-pose rewrite took "as" for a verb. Fix:
    "…, delivering her line"; `_gerund` rejects "as/us/is". Test added.
37. MuseTalk's no-face failure surfaced as an ffmpeg dump; now "found no face it could use (the speaker may face
    away…)".
38. (code review) The door PHYSICS sentence said "moves only when a hand pushes or pulls it": for a hatch that opens
    by itself it asks Wan for a hand (another way to the stranger in S003-01). Now "swings smoothly on its hinge".
39. **Non-human casts break (robot short, live action).** The robot changed design in every shot; a woman in teal and
    men wearing sunflowers/crows appeared; two robots in one frame. Root causes, all fixed and tested:
    a) "The Sunflower" and "The Crows (flock)" were cast as characters -> person-shaped reference sheets (a man with a
       sunflower on his head). Now non-speaking groups/things are story elements in the book's props
       (`continuity_book.story_element_kind`; whatever speaks stays cast; a person's name is never a thing).
    b) The shot list says "ROBOT"; the cast says "The Rusty Garden Robot"; no match -> no token and no reference in
       ANY keyframe. Now a shot name maps to the one cast member holding all its words; and the context no longer
       registers "the" as a first-name alias.
    c) The robot's token was the coverage's story notes ("core directive… internal conflict…"). Now only sentences a
       picture can show (`_visual_sentences`).
    d) Reference sheets for robots/birds used the human template (invented human face, A-pose, five fingers,
       "Wearing:"); the robot got a woman's face. Now machine and bird anatomy branches (`turnaround_sheet`).
    e) The live-action style line "natural unretouched skin and woven fabric textures" stayed in shots with no
       people (the stripper only knew other styles' wording). Now any skin/hair/fabric clause goes when no person is
       in the picture, and from non-human reference sheets.
    f) "in a tumbling, shrieking cloud" -> "in a , shrieking cloud" in keyframes. Fixed.
    The lighthouse cast had "The Fishing Boat" as a character too (now an element).
    g) Re-run showed Step 11's turnaround list re-gathering names from coverage.json (crows, sunflower sheets drawn
       again, unused). Now every cast assembler (Step 11 list, Step 18 context) leaves the book's story elements out
       (`continuity_book.story_element_names`). Test added.
    Verified on the re-run: all 6 robot keyframes show one consistent rusty robot (round lens eyes), real crows and
    a real sunflower, no people (contact/robot_fixed_keyframes.jpg vs robot_live_action_clips.jpg).
40. **Claymation short rendered as photoreal live action; both thieves in one outfit (heist short).** The turnarounds
    were right (clay figures, Vex in black, Koan in a white henley), but every keyframe was photoreal and Koan wore Vex's
    clothes. Root cause chain, all fixed and tested:
    a) The picture check read "stop-motion" (the claymation style line) and "sleeves rolled to mid-forearm" (Koan's
       outfit) as movement.
    b) `fix_prompt`'s clause splitter broke "16:9" at the colon, and its last resort deleted every sentence holding a
       flagged word: the whole style line went (sent prompt began "9 frame.") and so did Koan's entry ("…, Koan.").
       With no style words the model copied the photoreal set plate. Now the style sentence and Characters/Set/
       Lighting sentences are never dropped; "16:9" is no clause break; "stop-motion" and garment states are not
       movement.
    c) The Step 13 Script Supervisor answered one fix as an instruction ("Prepend to the blocking: '…' Then continue:
       '…'") and it was saved as the blocking, then drawn into S001-04's prompt. Now `shot_list.resolve_edit` carries
       out such instructions with their quoted text, and skips an instruction it cannot read.
    Note: the set plate itself is photoreal in a claymation film (Step 12) -> see item 41 when checked.
41. **Set plates lost their style (Step 12).** The environment filter that keeps faces out of empty sets dropped every
    style clause naming a body part, and "hand-sculpted plasticine clay" matched "hand": the claymation vault had no
    clay words and came out photoreal, and the keyframes then copied it. The same rule dropped watercolour's
    "hand-painted storybook illustration" (its main style phrase) and felt's "hand-stitched seams". The style line was
    also last in the set prompt. Now craft compounds (hand-sculpted/-painted/-stitched/...) are kept and the style
    leads the prompt. Test added.
42. **Lip-sync on a speaker with no visible face failed the whole step (anime fox short).** The girl's one line is in
    a wide profile shot. LatentSync: "Face not detected"; MuseTalk caught its own error ("division by zero" at
    bbox_shift: no face), printed it to stdout and exited 0, so Studio showed the tail of stderr (a diffusers
    "allow_pickle" loader warning) as the reason. Step 20 then returned HTTP 500. Fixed: MuseTalk's own error line is
    reported (no-face recognised); a shot where every engine finds no face is "skipped" with a plain reason (the line
    plays over the shot; reframe toward the speaker to sync it), not a failure. Tests added.
    Recommendation (not a bug): Step 13 put the film's only spoken line on a wide profile shot. A director covers a
    spoken line with the face visible at least once; the shot planner could prefer a frontal MCU/CU for speaking shots.
43. **Heist re-run: claymation now holds, but the cast was wrong.** Verified fixed: all keyframes are tabletop clay
    (contact/heist_fixed_keyframes.jpg). New faults, all root-caused, fixed and tested:
    a) Sound cues in capitals were cast: "The vault's outer door SLAMS shut. A dry, cracking THUD." -> "Slam", "Thud"
       (a He-sentence followed "A flat THUD."). Now a capitalised sound word, or one the script also writes as a
       verb (SLAMS), is never a character.
    b) "PA (V.O.)" (a public-address voice) got a man's reference sheet. Device voices (PA, intercom, radio, GPS…) are
       voice-only now.
    c) "Thief A (POV)" kept its camera note; the shots' "Thief A" never matched it, so his keyframes had no look.
       Camera/line notes (POV, V.O., O.S., CONT'D, ON PHONE…) are stripped from cast names.
    d) His look was a story note ("Internal flaw: …") and then just "protagonist" (a POV hero the script never
       describes); the model drew him as a copy of Thief B. Labelled notes are no longer looks, and the Step 08
       auto-check now designs a plain, distinct look (sex and age from the story, solid-colour clothes no one else
       wears) that the user can change. It had flagged the problem before but Autopilot went on with it.
    e) Run 3 (the writer wrote yet another script): "THIEF A's gloved hand" made a third character "Thief"; the
       thieves' looks were "The meticulous one. No backstory…" (long enough to pass the length check, nothing
       visible), so the designed look went to "Thief" and both thieves wore it. Now a capitalised part of a cast name
       is that character, and a look must name age, hair, eyes, build or clothes to count as one.
    f) Hand close-ups in claymation drew photographic wrinkled hands (run 2 and 3, even with "matte-waxy clay skin").
       A stylised look now says what hands are made of whenever a shot shows hands ("sculpted from the same
       plasticine clay…"); live action is left alone. Verify on the next heist run.
44. **Heist run 4: one character listed twice, wrong sex, costume missed.** Coverage named "The Meticulous Thief
    (Thief A)" while the script and shots say "THIEF A": two cast entries. The script's costume came as a nameless
    sentence after the introduction ("THIEF A works inside the pool. Solid black turtleneck, black slim cargo pants…")
    and was missed. Thief A (a woman: "her chest", "She locks onto…") was made male: the lines read for her pronouns
    took "A" as the article ("A grin is stuck to his face") and the sentence after "A yanks it from B's grip" ("His
    fingers release" — B's); the Step 08 check did the same and flipped her back. Fixed: "X (Y)" is Y when the script
    says Y; a costume sentence right after a character's sentence is theirs; one-letter labels are matched only as
    "A's"/"A <verb>s"; pronoun lines stop at the next cast member's name; the Step 08 check reads the same lines; a
    clothes-only look gets age, build and hair added (the script's clothes kept). Verified on a copy: Thief A, a woman
    in her thirties, black turtleneck…; Thief B, a man, olive henley… Tests added.
45. **User review of the lighthouse short (pixar_3d): five clip faults, all in the video prompts.** At 3 s a man with
    a ball ran into the sea in an empty storm shot; at 10 s the keeper's breath became steam bursting through the
    window and water ran down his legs; at 14 s a leg went through the railing; at 16 s a leg through a step; at 19 s
    something white flew out from his coat. Root causes (Wan at CFG 1 draws every noun it reads):
    a) "each wave hit" picked the throw rule ("A thrown or kicked object leaves the hand or foot…") and "wave" the
       hold rule ("…the hand… fingers"); the general physics line named "two arms, two legs, five fingers" in a shot
       with nobody in it. -> the throw rule needs an object leaving a hand/foot; "wave" only as a gesture; the
       anatomy clause only when someone is in the shot.
    b) "breath fogs the glass in a white cloud" and "water drips from the hem" were drawn big. -> said as small
       effects ("a faint, small mist", "a few small drops").
    c) a 3-second clip held five actions incl. "swings his shoulder hard into the iron railing" and three steps
       climbed. -> the main action is trimmed to what fits the clip (one per 1.5 s); a body driven "hard into"
       something is said as contact ("against").
    d) "rung" picked the running rule (strides through the stairs). -> "run" is no longer a prefix match.
    e) "The iron creaks audibly. The wind in the shaft sustains a long hollow note." stayed in the prompt (only
       "SOUND:" lines were removed); the model drew the wind as a white cloth. -> sentences that are only sound go.
    Also seen: the keeper's look changes between shots (helmet, teal shirt, green/brown coat). To check on the re-run.
46. **User review of the fox short (anime): the girl and the fox kept changing.** Red streaks blew through the
    trees at the start; the silent fox seemed to talk (6 s, 10 s); the girl gained gold earrings, a white headband
    and a new hair tie (7 s); at 14 s a fox-eared girl came out of the fox; at 20 s two foxes merged and the girl's
    hair and clothes changed; at 26 s the white fox was red and the girl had a fox's tail. Root causes:
    a) the cast had two grandfathers ("The Grandfather" from coverage, "GRANDFATHER" from the script) and the child
       height ("~3'6\" tall, waist-high to an adult") on the fox and the grandfather: any mention of "girl" in a
       description counted ("leads the girl", "the girl's missing grandfather"). The grandfather was "in his
       thirties". -> "The X" and "X" are one character; the child/dog height only when the name or the
       description's opening says so; a grandparent is designed older (sixties, grey hair).
    b) the girl's look gave no hair (only "red wool coat"), so each shot invented hair and accessories. -> a person
       whose look names no hair or headwear gets a fixed hairstyle, distinct from the cast's (not animals).
    c) the opening shot said "Girl not yet visible; her red coat hem is just visible at the bottom edge", yet the girl
       stayed in the shot's cast: her picture was attached, she was drawn, and the hem became red cloth in the wind.
       -> a character the shot itself keeps out of frame gets no reference picture and is not in the clip's cast.
    d) nothing in the clip prompt said what each character is: Wan merged girl and fox (a red fox is its default
       fox). -> the scene lock says it: "WHITE FOX is a luminous white fox, the same colour in every frame. THE
       GIRL is a human girl with no tail, animal ears or fur."
    e) nothing said nobody speaks: -> "Mouths stay closed: nobody speaks." when the shot has no dialogue. To fit the
       512 tokens, the beat template's filler lines go first.
    No dialogue in the film: the script's one line (GRANDFATHER, scene 3) is past the 6-shot test cap; not a bug.
    Mittens too big (9 s): a boot-level close-up; the child height is now on the girl only. To check on the re-run.
47. **User review of the robot short (live action).** A car drove onto the rooftop at 1 s, a flat rock grew under
    it, its doors opened and a figure got out, water appeared on the roof and crows sat on the car; three of five
    crows hung still in the sky; the robot close-up lit one eye, then two, and oil ran from its eyes and arms.
    Root causes: a) "Crows wheel in slow, tightening circles" picked the vehicle rule ("Vehicles stay on the
    ground, wheels turn…"): Wan drew a car, and everything after followed from it. -> wheels only of a vehicle
    ("the front wheels", "wheels spin"); crows, gulls etc. pick the flight rule. b) "wings locked" (the script's
    glide) froze the birds. -> "wings spread wide, gliding". c) the robot's look ("a dimming sensor light") and the
    script ("the single sensor eye") give one eye, but the turnaround asked for "lens or sensor eyes" and drew two.
    -> a machine whose description gives one sensor/eye/lens is designed with one. d) "Oil weeps in a thin dark line
    down the rust" -> "a single thin line of dark oil slowly runs down the rust". e) a breeze on the sunflower asked
    for "Clothing and fabric trail…" -> wind alone no longer picks the cloth rule.
    The sunflower growing from the roof's concrete: the script places it on the rooftop by "a hairline crack"; not
    a bug (a pot would have to be written in).
48. **Lighthouse short re-run (fixes 44-45).** Autopilot wrote a new script, so the shots differ; on the new film
    the ball, the steam, the legs through rail and step, and the white cloth are gone, and the keeper is one man in
    every shot (black hair, navy coat). New: a) his look read "a man in his thirties … THE KEEPER, mid-fifties":
    "mid-fifties" was not counted as an age, so a second one was added. -> decade ages count, and a designed look
    takes the story's decade. b) "no hat, no gloves, no accessories" in the look drew a hat (CFG 1 draws each noun).
    -> "no …" list items are taken out of looks at Step 08. Also seen, not fixed: a tie and waistcoat in some shots
    (not in the look); "the warm amber glow in the stairwell" drawn as flames.
49. **Robot short re-run (fixes 47): the car and the frozen birds are gone; the robot is a new machine in every
    shot.** Autopilot wrote a new script. Its cast was "The Robot: Beak and chest strike the robot's front, the
    impact catching the left shoulder." and "Garden Robot, recurring character": one eye, two eyes, a box head, and
    human hands holding the flower (7-9 s). Causes: a) the script introduces "the GARDEN ROBOT"; coverage calls it
    "The Robot": two cast entries. -> an introduction that extends a known name is that character. b) the script's
    look came as nameless fragments after the introduction ("Dark grey metal body. Orange-brown rust streaking its
    torso. One amber eye-lens, cracked.") and was never read (only clothing fragments were). -> a body/material
    fragment right after a character's sentence is their look (up to 5; one that shows an action is not).
    c) a sentence where the character is only the object ("strike the robot's front") was read as its look. -> not
    any more. On a copy: "The Robot: Dark grey metal body. Orange-brown rust … One amber eye-lens, cracked … Every
    joint seized with grime." (and one eye by fix 47c). Test added.
50. **User review of the robot re-run ("update 1").** Leaves flew off as the robot pulled the sunflower out of its
    pot (0 s); a colour trail from its neck (1 s); two eyes; human hands (6-8 s); a different robot each shot; it
    walked through the planter (10 s); wings, a human eye and a talking mouth on the eye close-up (13-15 s); talking
    with no dialogue (17 s). Besides the broken robot entry (49), clip-prompt causes: a) the eye close-up got the
    flight rule ("Wings beat…") because crows are named in its prompt. -> flight only when something in the shot
    flies. b) "reaches toward the stem", "holds the opening composition", "FINAL HOLD" and "push in" (a camera
    move) picked the holding rule ("What is held stays in the same hand…"): the robot gripped and pulled the flower.
    -> none of those is a grip; the template's stock lines no longer choose rules. c) "A single flake of rust shakes
    loose from its shoulder and drifts down" / "a burst of sparks and rust flakes scatters outward" -> "A tiny speck
    of rust falls from its shoulder" / "A few tiny sparks … fall". d) "catching the low sun" picked the throw rule.
    e) the identity line had no look to give ("Garden Robot is a Garden Robot"); framing notes such as "(eye- only)"
    were read as part of the name. -> a machine's line: "a robot: dark grey metal body, with metal hands and a metal
    face, never human skin, hands or eyes"; the script's fuller name finds its cast entry; framing notes are dropped.
    Not fixed: walking through the planter (the collision rule is already in the prompt).
51. **Heist short run 5 (fixes 43-44).** The cast is right: two thieves in their script costumes, one hairstyle
    each, no sound cues or PA cast. New: a woman with curly hair crawls through the vault at 11-14 s (shot S001-03,
    Thief B alone). Cause: keyframe planning drops articles and titles from cast names to find nicknames, anywhere in
    the name: "Thief A" lost its "A" and was skipped, so "Thief" became the nickname of "Thief B" only; "the thief" in
    the shot's text then added a third character "Thief" (a copied face crop), and the model drew a stranger. ->
    only a leading article or title is dropped; a lettered name ("Thief A", "Unit 7") has no nickname. Test added.
    Also seen: action fragments left in the thieves' looks ("squares up, jaw already working", "meets his eyes").
52. **Robot short run 3 (fixes 49-50).** The robot is now one machine in every shot (metal face and hands, no
    wings, no human eye, no talking). New: a) people stand about the rooftop in many shots (seven on the set plate,
    two with rifles): the Step 12 plate prompt said "Keep clear open foreground space for characters", and the
    location's look was only "ROOFTOP, SUNDOWN" -> the clause names nobody ("clear empty open foreground space") and
    the plate is "A deserted, unoccupied set, as before anyone arrives". b) the sunflower became a pink daisy in the
    close-ups: its prop look "The last living flower on the rooftop" never says sunflower -> a prop look that does not
    name the prop gets the name in front ("Sunflower: …"). Tests added. Also seen: red scraps flying at 13-15 s.
53. **Fox short run 3 (fixes 46).** The girl keeps one hairstyle, no fox-girl, no transformations, the grandfather
    is in his sixties with grey hair, the height note is on the girl only. Left: a) the girl's clothes change (blue
    top, brown dress; once orange hair): her look was "THE GIRL, seven; ~3'6\" tall; short chestnut-brown hair", no
    clothes. -> Step 08 adds a fixed solid-colour outfit to a person whose look has no clothes. b) one shot has a red
    fox: the fox's look "Its white fur carries a soft warm amber glow" never says fox, so its identity line could not
    either. -> a creature whose look does not name it gets the name in front ("White Fox: Its white fur…"). Test added.
54. **Robot short run 4 (fixes 52).** The rooftop plate is empty (no people) and the sunflower is a sunflower in
    every shot. The robot changed design again (a black ball head, a mannequin, a chrome android): its look was "A
    thin ring of amber light. A motor whir, small and strained… A low mechanical groan from its shoulder joint." —
    a later moment and its sounds. The script's introduction came mid-sentence ("Beside it, a small GARDEN ROBOT sits
    in standby. Rounded torso streaked with solid orange rust. One optical lens, clouded…"): the fragment reader
    (fix 49) started only at a name opening the sentence, and the fragments stayed one long piece. -> any non-possessive
    mention starts the run, only the introduction's run is read, each fragment is its own sentence, and sounds are
    never a look. On a copy: "Robot: Rounded torso streaked with solid orange rust. One optical lens, clouded with a
    fine film of dust." Test added.
55. **Fox short run 4 (fix 53).** The fox is white in most shots and the girl's hair holds. Left: a) the girl wore
    a t-shirt and shorts in the snow, then other clothes, and once grew wing-like cloth: her look was "Snow sprays
    from her white boots in small puffs. THE GIRL, ten or eleven. Her boots crunch; …; short chestnut-brown hair" —
    a moment and a sound, and "boots" counted as an outfit, so none was added. -> Step 08 takes sounds and moments
    out of a look clause by clause; only a garment on the body counts as dressed. b) the last shot drew a red fox:
    the identity line said "a small fox" (the look's opening, "A small fox whose fur glows…"). -> the name's colour
    is kept ("a small white fox"). c) the sound-word list took "human" for "hum…" (caught by a test). Tests added.
56. **User review of the lighthouse re-run (12:22 build): the keeper changes several times; a physics fault on the
    stairs.** a) The stairs (16-21 s): the keeper pauses for breath, but the physics line was "Running: … both feet
    leave the ground mid-stride", picked by "A single thread of rain runs down the glass". -> water, light, a line or
    a road running is no runner. b) The keeper changed: that build still had the look "a man in his thirties … mid-
    fifties … no hat" (fixed by 48), and a person alone in a clip got no look in the scene lock ("Preserve THE KEEPER,
    wardrobe" only; the identity line was only for shots with an animal). -> every person gets a short look in the
    lock: age, hair, then the garments ("mid-fifties, short grey hair, solid dark navy wool overcoat…"). Test added.
57. **User review of fox run 4: the girl and the fox change, and other faults.** Besides 55 (clothes, colour):
    a) a third character "White" in S001-04 (a red-haired girl next to the fox): "The White Fox" gave the nickname
    "white", and "white" in the shot text matched it. -> a describing word (colour, size, age, "rusty", "glowing"…) is
    no nickname. b) "THE GIRL (hand only)" / "WHITE FOX (distant glow)" were not matched to the cast: a new face crop
    "the_girl__hand_only" (the blonde figure at the end) and no reference for the distant fox. -> a framing note in
    brackets is dropped from a shot's character names. c) "Her breath fogs in the cold" drew a frame-filling cloud
    (2 s). -> "A faint wisp of her breath shows". Tests added.
58. **The common cause, fixed at the root (the user's "make those changes, then redo each test").** Faults 1-57 came
    from free text passed between steps, read by word rules, and drawn word for word by the CFG-1 models, with no
    check of the result. Four changes:
    a) **Cast records** (scripts/cast_records.py): every character, set and prop gets a fixed id, the script's other
       names for it (aliases) and required fields (character: kind, who, build, hair, face, outfit, features; set:
       place, layout, fixtures, surfaces, palette; prop: what, colour, material, size, features). The local writer
       fills them from the script at Step 08; without it they come from the script's own phrases and plain defaults.
       A field holds only what a camera sees (sounds, actions, story notes and "no ..." are dropped).
    b) **Prompts from fields only**: the look text every later step sends ("token") is built from the record; Step 08's
       word-rule repairs no longer touch a record; a Step 10 dossier no longer overrides it in keyframes; each clip's
       identity line and each set plate's description come from the record. A look typed by hand is kept as typed.
    c) **Structured shot list**: each shot carries "motion" (a fixed list: walk, run, hold, fly, liquid, vehicle ...)
       that picks the clip physics instead of word matching, and "framing" ("hand only") kept out of the names; sounds
       stay in "sound".
    d) **Picture check** (scripts/studio_app/cast_check.py): a local vision model (qwen2.5vl) describes each keyframe,
       set plate and three frames of each clip (who is there, kind, colour, hair); Studio compares that with the
       records and re-renders with a new seed on a fault (keyframe twice, plate and clip once), keeping the best.
       Tried on earlier faulty renders: it flagged the orange fox, the missing girl, the girl drawn as a woman, and the
       16 people on the rooftop plate; the fixed plate passed.
    With the local writer, the records of the four short films read e.g. "a man in his mid fifties, tall, lean, short
    salt-and-pepper hair, deep-set eyes, wearing solid dark navy wool overcoat …" and "a small white fox, compact,
    short white fur with a soft glow, dark eyes". All tests were then re-run from the start (results/pre_records holds
    the earlier ones).
59. **User: "always make it the LLM, if it isn't running start it up" and "allow a character to change outfits".**
    a) The cast records are always filled by the local writer: Studio starts Ollama when it is off (up to 90 s), asks
       again when a reply is unusable (then one character per call), and otherwise stops Step 08 with the reason
       (not installed, no chat model, did not start). Only the tests fill records without it.
    b) Outfit changes: the writer gets each character's lines marked by scene ("[S007] … his t-shirt becomes a solid
       maroon shirt …") and returns every later change of clothes ({"scenes": "S007" or "S007-S012", "outfit"}).
       The record keeps the first outfit and the changes; they are written to Step 08's per-scene wardrobe
       (wardrobe_states.json, rows marked "record", hand-written rows kept), covering the whole film with the first
       outfit as row 1, so Step 11 makes one turnaround per outfit. A keyframe in a changed scene gets the record's
       look with that scene's outfit (not both outfits), and each clip's identity line says that scene's clothes.
       Checked with the writer: Tommy's brown t-shirt (S001-S006, S009 on) and maroon captain's shirt (S007-S008).
60. **Lighthouse short re-run with records (review at keyframes).** Records were writer-filled and coherent, but:
    a) "The Storm" (a personified antagonist) was cast as a character; the keyframe check then flagged it as "drawn as
       a person" and the keeper as missing in S002-01 and re-rendered twice for nothing. Weather and other phenomena
       named "the ..." are now story elements (props), and the check counts only names that are in the cast.
    b) The check's "robot/creature drawn as a person" now needs a person beyond the cast's own people.
    c) The keeper's look said "short, grey, thinning" with no "hair"; a person's hair field now always names hair.
       A set token began "LIGHTHOUSE, BASE LEVEL, STORM (" with a cut bracket; brackets are now closed or dropped.
       Set fields dropped any clause with a cast word, so "lighthouse" (from "The Lighthouse Keeper") was removed
       from set descriptions; only each name's head word ("keeper") now counts.
    d) The shot list's motion labels had "animal" on the keeper climbing stairs and "fly" on the lamp beam. A label
       the shot's words cannot back (no animal, nothing flying, no vehicle named) is dropped before it picks physics.
61. **Lighthouse short clips (frames reviewed).** The keeper keeps his look across all six clips (grey hair, dark
    oilskin coat), the result of the records. One real fault: S002-01 starts on the stairs and ends outside on the
    open sea, and his face gets younger mid-clip. Cause: the clip's lock said "Only THE KEEPER and THE STORM appear …
    THE STORM is a churning mass of black water", so the model brought the sea into a staircase. Clip prompts now
    name only cast members (cast_records.cast_only); weather stays in the action words and the set. The clip check's
    other two flags on S001-01 ("an extra robot", "blonde hair" in the last frame) were the vision model misreading a
    smoke column and grey hair: the clip is right.
62. **Robot short re-run (0 errors; frames reviewed).** The robot keeps its record's look in most clips (small,
    matte-grey, rusted, one optical lens), the sunflower and planter stay put, and the crows only appear in their
    shots. Faults and causes:
    a) In S001-01 the robot turns into a boxy robot with binocular eyes, and S001-04 shows an orange box body on
       tank treads. The clip cleaner deleted every bare "lens" as camera jargon, so the lock said "single optical ,
       cracked down its midline". With no eye described, the model drew its own. Only camera lenses (35 mm, wide,
       telephoto...) are stripped now; a story lens stays (this also restores the lighthouse's Fresnel lens).
    b) The lock named the crows and the sunflower as characters, each "exactly once". After 61 it names only cast,
       so it now adds, positively, "everything else in the start picture stays where it is" (negative sentences
       go to the negative prompt, which is unused at CFG 1).
    c) Seven crows got the four-legged animal gait; birds alone now get flight physics only.
63. **Robot changes through the film (user review) and the root-cause test.** Keyframes gave the robot 3 legs, 3
    arms, 4 legs; clips turned it into a stock robot (binocular eyes, box body, treads). A controlled test of the
    S001-01 keyframe (same model, references and seeds) showed the cause is the prompt: Studio's prompt (2,000 chars,
    cut mid-word, design words, "real animal, natural posture" for a robot, an auditor's note) drew a wrong robot;
    the same references with a short prompt that points at them ("the robot from image 2, exactly as in image 2")
    drew the turnaround's robot 6 of 6. Without references, a different robot every time. Full step-by-step review in
    Studio_Step_Review.md. Code changes: records get "moves" and "limbs" for machines and creatures; square-bracket
    crew notes are stripped from every generator prompt and an auditor can no longer save one into the script; clip
    prompts name only cast members and hold the start picture's design. Two vision checks (limb count, design
    comparison) were tried and removed: qwen2.5vl:7b counted 2 arms and 2 legs on every robot and called every
    drifted clip "the same design".
64. **2-minute robot film (C_robot_2min, 2026-12-10/11): compiled keyframes, end keyframes, Step 09 frames and IDs,
    one-canvas turnaround.** 0 errors, a 120.0 s 1920x1080 master with audio, 28 shots, all 8 scenes on the
    approved rooftop set. Frames reviewed at every stage.
    - Fixed during the run:
      - The Step 08 auditor ran after approval and its auto-fixes voided it, so Step 13 refused. The runner now
        audits first.
      - Text audits went to the 7B vision model, which applied person wardrobe rules to the robot. They now go to
        the writer.
      - The front turnaround drew the robot's single lens on its chest and gave the head two eyes. Records now put
        the face on the head, and the front view is drawn from the record alone.
      - Builder-resolved cast and book props:
        - The compiled prompt dropped characters known only from Step 10 and ignored scene names
          (TOMMY -> CAPTAIN TOMMY).
        - A book prop the builder resolved as cast was drawn as a figure with no picture (two sunflowers).
        - Shot props took the picture slots before book props.
      - Step 09 listed Chest, Coin and Note from "on its chest", "a coin-sized disc" and "a sharp questioning note",
        and gave one "overturned pot" four plates.
      - End frames dropped every prop. End frames that FLUX copied from the start (0-1.6% changed) are now dropped,
        so Wan does not hold the clip still; real ones changed 4-45%.
      - The clip prompt's "keeping exactly the head, eyes, body" made Wan grow binocular eyes on the one-lens robot
        mid-clip. It now says "the head with only one amber sensor disc (never two eyes)". Re-rendered S001-02 and
        S002-02 keep one lens throughout.
      - The clip cast check counted crows and the sunflower (props) as cast and flagged 17/28 clips. It now follows
        only the cast's kinds.
    - Result:
      - Keyframes: the robot is the same design in every keyframe (boxy grey-green body, one amber lens, chest slot,
        two arms, two legs). Set, crows and the dried sunflower plate hold. 26/27 pass the cast check; S003-01 is
        flagged (the robot was cropped out "at the edge of the frame").
      - End keyframes: 13 of 28 were kept as real end states.
    - OPEN:
      - 26 of 28 clips were rendered before the design-hold fix: re-render Step 19 to apply it.
      - The sunflower still varies between a fresh bloom and the dried plate.
      - S002-01 went overcast under "late golden hour".
      - S006-01's end frame changes the light (a scripted dusk?).
      - The vision check sometimes misses a turned-away robot ("not in the picture").
      - The end prompt cannot make FLUX move objects much (a leaf stays in the air).
      - Step 18 keeps saved prompts, so an existing project needs Sync Prompt to get the compiled builder.
- Diner verified good: strong cast consistency across 12 clips (June platinum bob + name tag, Sal bald/tattoos,
  Zib lavender alien in a too-big orange suit, helmet under arm — all as written); CFG 1.0, no bands.
- OPEN: the sign change "OPEN 24 HOURS -> CLOSED" rendered as garbled neon ("JUNE OPER", "CLCB"). Video models cannot
  letter reliably; Studio should flag on-screen text changes at Step 13 (insert shot with a still/graphic overlay).

## UX findings
- Autopilot made a 13.8-min film for a 90-min order without stopping: the Step 04 audit flags "Planned runtime
  90.0 min, but the shot list runs 13.8 min" (major), but Autopilot never shows it. The script (18 scenes) only
  supports ~14 min; Studio should say so at Step 01/07 (script length vs target) before a 35-min shot list.

## Verified good
- Diner feature (FDX, 18 scenes): 29/29 lines verbatim in Step 06 and all in the 69-shot list (35.7 min to write).
- Prose PDF adaptation (Kite, 5 min, local Qwen3.8 27B, 24.9 min): 9 scenes following the story's beats; all 8
  source quotes kept (split quotes merged); drift: two silent contractions ("We will"→"We'll"); 2 invented lines
  (reasonable). Logline captures the emotional core.
- Juniper (guided, Trelby, pixar_disney): 0 errors in 34.9 min; 4 shots lip-synced (3 LatentSync, 1 MuseTalk
  after "Face not detected"), 1 wide shot correctly skipped ("mouth too small").
- Trelby import fidelity (Juniper): 9/9 Step 06 lines reach the shot list; 13 shots = 60 s; both locations get
  the script's set description and night lighting.
- Lip-sync (Beekeeper, pixar_3d): 3 speaking shots synced, 1 LatentSync, 2 MuseTalk after fallback; QC length
  match on all three.
- FDX import fidelity (Beekeeper): 8/8 dialogue lines verbatim in Step 06 and in the Step 13 shot list; shot
  timing sums to the 60 s target.
- One-line idea (Lighthouse): tight 3-scene structure, clear stakes and logline; 13 shots summing to 60 s.

- CFG fix verified on Kite: 8/8 clips at CFG 1.0 (from clip metadata), no rectangles/bands in storm skies.

## OPEN

- **Step 17 score engine choice is cosmetic.** Step 14 offers MusicGen and ACE-Step 1.5 as ready, the manual says
  renders use them, but `/api/v2_sound_design_render` only runs the procedural `_synth_score_wav`. Installed:
  ACE-Step 1.5 GGUF set for KoboldCpp "music" mode (`.local_ai/models/music`, `koboldcpp.ensure_mode("music")`,
  `--musiclowvram`); the ACE-Step repo has a venv but no checkpoints. Integration plan: score render with
  engine=ace_step -> ensure_mode("music") -> KoboldCpp music API -> WAV -> back to writer mode. Needs the music
  endpoint probed on a free GPU (between pilot runs).
- Step auditors fall back to Gemini (cloud) after a 40 s local timeout — track per case.
- Shot-list writer puts timing meta-text into actions ("At second 3…", "2 seconds of action within the 3-second
  shot") that video models cannot use.
- Kite (pre-fix-26 cast): Kenji and Aiko drift between shots (fragment descriptions); a duplicate smaller whale
  kite appears in two clips; one shot draws a diamond kite. Recheck in the full run with fix 26.
- Screenplay action paragraphs run past the 4-line standard (auditor flags, writer does not obey).

## Test-harness notes (not Studio bugs)
- Driver labels any failed async render job "HTTP 500".
- Capped Autopilot renders the first N shots (as the app does), so a film whose lines come late gets no lip-sync;
  guided runs now sample speaking shots.
