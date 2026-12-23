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


def test_a_film_or_tv_rating_is_read_as_the_age_band():
    """An auditor offered "G" for a children's story; the fix was refused and the rating stayed 13."""
    for given, kept in (("G", "all"), ("TV-Y", "all"), ("PG", "8"), ("TV-Y7", "8"), ("E10+", "8"), ("PG-13", "13"),
                        ("13+", "13"), ("R", "adult"), ("NC-17", "adult"), ("All ages", "all")):
        assert production._choice(given, production.RATINGS) == kept, given
    assert production._choice("PG", production.FAITHFULNESS) == "PG"      # only a rating is read this way


CHILDREN = {"genre": "Family / Adventure / Fantasy",
            "coverage_notes": {"commercial": "Target audience: children aged 4-10 and their families."}}


def _coverage(book, cov):
    import json
    (book / "readin").mkdir(parents=True, exist_ok=True)
    (book / "readin" / "coverage.json").write_text(json.dumps(cov), encoding="utf-8")


def test_the_rating_follows_the_story_audience():
    """A project started at 13+ and stayed there: a five-year-old's adventure was written for teens."""
    for cov, kept in ((CHILDREN, "all"), ({"genre": "Young Adult Dystopia"}, "13"), ({"genre": "Middle-grade mystery"}, "8"),
                      ({"genre": "Horror", "coverage_notes": {"commercial": "For mature audiences."}}, "adult"),
                      ({"genre": "Thriller", "coverage_notes": {"commercial": "Audience: 18-35 year olds."}}, "adult"),
                      ({"genre": "Drama", "logline": "A kid and his dog face a storm."}, None),     # about a child, not for children
                      ({}, None)):
        assert production.audience_rating(cov)[0] == kept, cov


def test_a_rating_the_user_chose_is_kept(book):
    _coverage(book, CHILDREN)
    assert production.load(book)["rating"] == "13" and production.load(book)["rating_from"] == "default"
    r = production.story_rating(book)
    assert (r["rating"], r["from"], r["changed"]) == ("all", "story", True)
    assert production.load(book)["rating"] == "all"
    production.set_rating(book, "13")                                      # the Step 05 pull-down
    assert production.story_rating(book)["rating"] == "13"                 # the story does not change it back
    assert production.set_rating(book, "keep")["rating"] == "13"           # Make Full Film: "As set in Step 05"
    s = production.load(book)
    production.save(book, {k: v for k, v in s.items() if k != "rating_from"})     # the Step 06 page saves every setting
    assert production.load(book)["rating_from"] == "user"
    assert production.set_rating(book, "auto")["rating"] == "all"          # given back to the story's audience
    assert production.load(book)["rating_from"] == "story"
    production.save(book, {**{k: v for k, v in production.load(book).items() if k != "rating_from"}, "rating": "adult"})
    assert production.load(book)["rating_from"] == "user"                  # changed on the Step 06 page: the user's
    import pytest
    with pytest.raises(ValueError):
        production.set_rating(book, "PG-99")


def test_the_audit_does_not_change_the_users_rating(book):
    from studio_app import early_prompt_audit
    production.set_rating(book, "13")
    r = early_prompt_audit.resolve_audit_decision(book, "demo", step_num=6, target="rating", field="rating",
                                                  issue_text="Rating 13 for a children's story", replacement_text="G",
                                                  option_label="Downgrade to G", record_sync=False)
    assert not r["ok"] and production.load(book)["rating"] == "13"
    production.set_rating(book, "auto")                                    # not the user's: the audit's fix is applied
    production.save(book, {**production.load(book), "rating": "13", "rating_from": "default"})
    r = early_prompt_audit.resolve_audit_decision(book, "demo", step_num=6, target="rating", field="rating",
                                                  issue_text="Rating 13 for a children's story", replacement_text="G",
                                                  option_label="Downgrade to G", record_sync=False)
    assert r["ok"] and production.load(book)["rating"] == "all"
