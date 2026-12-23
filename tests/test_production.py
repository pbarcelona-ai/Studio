"""The production settings (Step 06): a choice written as its label is read; one bad value does not cost the others."""
import production


def test_a_choice_written_as_its_label_is_read(tmp_path):
    """An audit fix wrote the rating as "All" (the label) for "all": the settings failed their check and every step
    used the defaults, a 10-minute film among them."""
    out, _ = production.normalise({"rating": "All", "tier": "Final", "faithfulness": "Balanced", "target_minutes": 6.5})
    assert (out["rating"], out["tier"], out["faithfulness"], out["target_minutes"]) == ("all", "final", "balanced", 6.5)
    assert production.normalise({"rating": "8+"})[0]["rating"] == "8"


def test_one_bad_setting_keeps_the_others(tmp_path):
    import json
    production.path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    production.path(tmp_path).write_text(json.dumps({"rating": "PG-99", "target_minutes": 6.5, "aspect": "9:16"}), encoding="utf-8")
    s = production.load(tmp_path)
    assert (s["target_minutes"], s["aspect"], s["rating"]) == (6.5, "9:16", "13")
