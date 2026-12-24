

def test_a_lines_note_becomes_a_chatterbox_tag(tmp_path):
    """Chatterbox-Turbo takes direction only as a sound tag in the text; the line's note was dropped for it."""
    from studio_app import pipeline_engines as pe
    it = pe.voice_item("chatterbox_turbo", "We made it!", tmp_path / "a.wav", note="laughing")
    assert it["text"] == "[laugh] We made it!"
    assert pe.voice_item("chatterbox_turbo", "Oh no.", tmp_path / "b.wav", emotion="sad", note="with a sigh")["text"] == "[sigh] Oh no."
    assert pe.voice_item("chatterbox_turbo", "Hello.", tmp_path / "c.wav", note="whispering")["text"] == "Hello."
    assert pe.voice_item("chatterbox_turbo", "[chuckle] Hi.", tmp_path / "d.wav", note="laughing")["text"] == "[chuckle] Hi."
