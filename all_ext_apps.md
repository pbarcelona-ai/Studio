# External apps that are part of Studio

"Installed" is checked on this PC (Dec 8, 2026, with Studio's own tool detection).

## 1. Apps and tools Studio finds and uses

This is Studio's External Tools list (`scripts/external_tools.py`, shown in Step 23). Each one is a separate
open-source program that Studio finds on the computer or in `.local_ai/`. The "Open in" buttons under a step open that
step's newest file in the app (for example Krita the cast picture at Step 10, Audacity the master mix at Step 22).

| App | Function in Studio | Website / source | Installed |
|---|---|---|---|
| Trelby | Screenwriting app. Step 06 round-trips the screenplay as `.fdx`, `.fountain` and `.trelby`; its "Open in Trelby" button opens the screenplay as `.trelby`. | https://www.trelby.org | Installed |
| Blender | 3D app. Makes previs `.blend` scenes, camera blocking and depth guides, and runs 3D renders in the background. | https://www.blender.org | Installed |
| Kdenlive | Video editor. Step 21/23 export the film as a `.kdenlive` timeline (and an EDL) for finishing by hand. | https://kdenlive.org | Installed |
| OpenTimelineIO | Timeline exchange library. Exports the edit as `.otio` for other editing apps. | https://github.com/AcademySoftwareFoundation/OpenTimelineIO | Installed |
| Krita | Painting app. Paints and fixes pictures and storyboards; also has an AI painting plugin that uses ComfyUI. | https://krita.org | Installed |
| Darktable | Photo editor. Color-grades reference photos and applies a look in batches. | https://www.darktable.org | Installed |
| Audacity | Audio editor. Cleans up dialogue and edits WAV stems. | https://www.audacityteam.org | Installed |
| HandBrake | Video converter. Converts the finished film for delivery to other devices and sizes. | https://handbrake.fr | Installed (desktop app and command line) |
| Subtitle Edit | Caption editor. Checks and fixes caption (`.srt`) timing. | https://www.nikse.dk/subtitleedit | Installed |
| Pandoc | Document converter. Converts books and scripts between formats. | https://pandoc.org | Installed |
| Calibre | E-book manager. Reads e-books in and exports illustrated EPUBs. | https://calibre-ebook.com | Installed |
| FFmpeg | Video and audio engine. Assembles the timeline, mixes audio, measures loudness, cuts silence, reframes, burns captions and encodes exports. | https://ffmpeg.org | Installed |
| Ollama | Runs AI language models on this PC. Used for free local writing help and picture checks (a KoboldCpp writer still sends pictures here). | https://ollama.com | Installed |
| KoboldCpp | One-file language-model server. The "local" writer with a `koboldcpp/<model>` model writes the Step 06 screenplay, the scene rewrites and the shot and keyframe prompts. Studio starts it with the model when it writes, and closes it before a local render (Wan2GP, ComfyUI, sd-cli, IndexTTS) so the GPU is free. Step 06 has an "Open in KoboldCpp" button that opens its own writing page with the project's screenplay loaded as the story. A "llama.cpp chat" button opens llama.cpp's chat page (served by KoboldCpp) with the screenplay sent as the first message; on Steps 13 and 18 the same button sends a prompt-writing brief (style, rules, characters, sets, every shot), and the step's "Paste the chat's reply" box puts the model's answer back into the shots or keyframe prompts. A "Close KoboldCpp" button next to it ends KoboldCpp and frees the GPU. Its "Stable UI" page (Steps 07, 10, 12, 18) makes pictures by hand with Z-Image-Turbo, and its "Music UI" page (Step 17) makes music by hand with ACE-Step 1.5; opening either restarts KoboldCpp in that mode, and the writer comes back the next time Studio writes. Writer model: Qwen3.8-27B, Q4_K_M, 16.5 GB. | https://github.com/LostRuins/koboldcpp (models: https://huggingface.co/unsloth/Qwen3.8-27B-GGUF, https://huggingface.co/koboldcpp/music) | Installed (`.local_ai/koboldcpp`, v1.125.1; writer model in `.local_ai/models/llm`, ACE-Step GGUF files in `.local_ai/models/music` (14.5 GB); image models from the Hugging Face cache) |
| ComfyUI | Node-based image and video AI engine. Runs local workflows such as keyframes and camera-angle edits. | https://github.com/comfyanonymous/ComfyUI | Installed |
| stable-diffusion.cpp | Image generator. Makes FLUX images locally on the GPU from GGUF model files. | https://github.com/leejet/stable-diffusion.cpp | Installed |
| Wan2GP | Video generator. Makes text-to-video and image-to-video clips on the GPU (Wan 2.1/2.2, Hunyuan, LTX). Step 19's local default is Wan 2.2 image-to-video Lightning (4 steps): a negative motion prompt runs it at CFG 2.0 (at CFG 1 it would be ignored), negated words are also taken out of the motion prompt, and shots of 4-6 s work best. Each clip runs in its own temporary folder, so no `*_seed*.mp4` copies are left behind. Step 19's "Render All" queue can be limited to a scene range, saves a checkpoint after every shot (resumes after a reload or restart) and retries a failed shot once. Single Prompts videos use it too. | https://github.com/deepbeepmeep/Wan2GP | Installed |
| Demucs | Audio separator. Splits imported audio into voice, music and effects. | https://github.com/facebookresearch/demucs | Installed |
| WhisperX | Speech aligner. Lines words up with the audio exactly and tells speakers apart. | https://github.com/m-bain/whisperX | Installed |
| F5-TTS | Voice cloning. Copies a character's voice from a short sample. | https://github.com/SWivid/F5-TTS | Installed |
| IndexTTS 2 | Voice cloning with emotion. Step 16 uses each line's emotion and delivery note. Studio runs version 2.5 (version 2 also works). | https://github.com/index-tts/index-tts (model: https://huggingface.co/IndexTeam/IndexTTS-2.5) | Installed (`.local_ai/index-tts`) |
| ACE-Step 1.5 | Music generator. Makes 48 kHz stereo score cues locally. | https://github.com/ace-step/ACE-Step-1.5 | Installed |
| LatentSync | Lip-sync. Step 20 re-times mouths to the dialogue on the speaking shots and splices the synced part back into the full clip. In a two-shot you pick who speaks per shot (left, center, right or a face box), saved with the project. | https://github.com/bytedance/LatentSync | Installed (`.local_ai/LatentSync`, version 1.6 checkpoints: `latentsync_unet.pt` 5.1 GB and `whisper/tiny.pt`) |

## 2. Engines installed inside Studio

These run inside Studio's own Python environment, in ComfyUI, or (Tesseract) as a program Studio calls. They have no window of their own.

| App | Function in Studio | Website / source | Installed |
|---|---|---|---|
| Kokoro | Text-to-speech. Gives characters their voices in Step 16 and voices dubbed lines. | https://github.com/hexgrad/kokoro | Installed |
| faster-whisper | Speech recognition on the CPU. Times caption words, finds filler words and transcribes imported media. | https://github.com/SYSTRAN/faster-whisper | Installed |
| OpenAI Whisper | Speech recognition. Fallback for word timings when faster-whisper cannot run. | https://github.com/openai/whisper | Installed |
| OpenVINO GenAI | Runs Whisper on the Intel NPU so the CPU stays free. Uses the OpenVINO Whisper model. | https://github.com/openvinotoolkit/openvino.genai (model: https://huggingface.co/OpenVINO/whisper-small-int8-ov) | Installed |
| Depth Anything V2 | Depth maps for Studio's 3D view of a picture. Its model downloads on first use. | https://github.com/DepthAnything/Depth-Anything-V2 | Installed |
| yt-dlp | Downloads a reference video from a link you are allowed to use, so the editing-style analyzer can study it. | https://github.com/yt-dlp/yt-dlp | Installed |
| Tesseract OCR | Reads the text of scanned books and image-only PDFs at Step 01. Studio uses it first, before RapidOCR. | https://github.com/tesseract-ocr/tesseract (Windows build: https://github.com/UB-Mannheim/tesseract) | Installed (`C:\Program Files\Tesseract-OCR`, English) |
| ComfyUI-GGUF | ComfyUI plugin. Loads GGUF model files so large models fit in GPU memory. | https://github.com/city96/ComfyUI-GGUF | Installed |

## 3. Engines Studio can run on this PC but are not installed

Studio's code supports these. Each feature works without them, using the alternative given.

| App | Function in Studio | Website / source | Installed |
|---|---|---|---|
| RapidOCR | Reads scanned books when Tesseract is not installed (Tesseract is now installed, so it is not needed here). | https://github.com/RapidAI/RapidOCR | Not installed in Studio's environment (Step 01 adds it, with onnxruntime, for the run that reads a scanned book) |
| LivePortrait | Lip-sync and face animation. Step 20 uses it when LatentSync is not ready. | https://github.com/KwaiVGI/LivePortrait | Not installed (LatentSync is used) |
| Wav2Lip | Lip-sync. Step 20's last fallback when neither LatentSync nor LivePortrait is ready. | https://github.com/Rudrabha/Wav2Lip | Not installed (LatentSync is used) |
| Hugging Face Diffusers | Python engine for Studio's local "Wan Diffusers" video runner, and for the cloud notebooks below. | https://github.com/huggingface/diffusers | Not installed on this PC (Wan2GP and ComfyUI are used) |

## 4. Engines Studio runs on a Kaggle or Colab GPU

Studio writes a notebook for these, and the notebook installs the engine on the cloud GPU each time it runs. None of
them need to be on this PC, and none are installed here.

| App | Function in Studio | Website / source | Installed |
|---|---|---|---|
| MusicGen (Meta AudioCraft) | Music cues for chapters and scenes. Can also run on this PC's CPU: `local_audio.py` sets up a temporary environment with `uv` (about 7 minutes per cue). | https://github.com/facebookresearch/audiocraft (model: https://huggingface.co/facebook/musicgen-small) | Not installed here (cloud GPU, or a temporary CPU environment) |
| MMAudio | Sound effects that match what is seen in the video. | https://github.com/hkchengrex/MMAudio | Not installed here (cloud GPU) |
| AudioLDM 2 | Sound effects and ambience from text (non-commercial license). | https://huggingface.co/cvssp/audioldm2 | Not installed here (cloud GPU) |
| Qwen3-TTS | Narration and character voices, more natural than Kokoro. | https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice | Not installed here (cloud GPU) |
| Chatterbox-Turbo (Resemble AI) | Fast narration that understands tags such as [chuckle]. | https://github.com/resemble-ai/chatterbox | Not installed here (cloud GPU) |
| MuseTalk 1.5 | Lip-syncs clips to the dialogue. | https://github.com/TMElyralab/MuseTalk | Not installed here (cloud GPU) |
| Real-ESRGAN | Upscales clips 2x, frame by frame. | https://github.com/xinntao/Real-ESRGAN | Not installed here (cloud GPU) |
| FlashVSR (FlashVSR-Pro) | Fast video upscaler (2x). | https://github.com/LujiaJin/FlashVSR-Pro | Not installed here (cloud GPU) |
| SeedVR2 | Diffusion video upscaler: sharper detail than Real-ESRGAN, but slower. | https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler | Not installed here (cloud GPU) |
| InstantID (with InsightFace) | Keeps a character's face the same across generated pictures. | https://huggingface.co/InstantX/InstantID, https://github.com/deepinsight/insightface | Not installed here (cloud GPU) |

AI models are not listed as separate apps. These include Wan, LTX-Video, HunyuanVideo, CogVideoX, SkyReels, Stable
Video Diffusion, FLUX, SDXL, Qwen-Image and similar. The engines above load them: ComfyUI, Wan2GP and
stable-diffusion.cpp on this PC, and Diffusers in the cloud notebooks.
