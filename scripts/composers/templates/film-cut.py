"""Blender's video editor joins a film's shots: blender --background --python film-cut.py -- job.json  (studio_app/film_assembly.py).

Neighbouring shots lie on two channels in turn. At a crossfade the upper one fades, in or out, over the lower one."""
import json
import sys

import bpy

with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as f:
    job = json.load(f)
scene = bpy.context.scene
clips = job["clips"]
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = job["width"], job["height"], 100
r.fps, r.fps_base = job["fps"], 1.0
r.use_sequencer, r.use_compositing = True, False
scene.frame_start, scene.frame_end = 1, clips[-1]["start"] + clips[-1]["frames"]
scene.view_settings.view_transform = "Standard"            # Blender's own film look would change the colours
editor = scene.sequence_editor_create()
strips = editor.strips if hasattr(editor, "strips") else editor.sequences      # renamed in Blender 4.4


def fade(strip, first, frames, begin, end):
    strip.blend_type = "ALPHA_OVER"
    for frame, value in ((first, begin), (first + frames, end)):
        strip.blend_alpha = value
        strip.keyframe_insert("blend_alpha", frame=frame)


made = []
for i, c in enumerate(clips):
    strip = strips.new_movie(name=f"shot {i + 1}", filepath=c["file"], channel=1 + i % 2, frame_start=1 + c["start"])
    made.append(strip)
    if c["fade"]:
        if i % 2:
            fade(strip, 1 + c["start"], c["fade"], 0.0, 1.0)
        else:
            fade(made[i - 1], 1 + c["start"], c["fade"], 1.0, 0.0)

if hasattr(r.image_settings, "media_type"):                # Blender 5
    r.image_settings.media_type = "VIDEO"
r.image_settings.file_format = "FFMPEG"
r.ffmpeg.format, r.ffmpeg.codec = "MPEG4", "H264"
r.ffmpeg.constant_rate_factor, r.ffmpeg.ffmpeg_preset = "PERC_LOSSLESS", "GOOD"
r.ffmpeg.audio_codec = "NONE"
r.use_file_extension = False
r.filepath = job["out"]
bpy.ops.render.render(animation=True)
