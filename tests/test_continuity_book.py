

def test_characters_and_what_they_wear_are_not_props():
    """2026-12-20: qwen4's continuity book listed "Kibble's toy form" and "Judah's red collar" as props."""
    import continuity_book as cb
    props = [{"name": n, "token": "x"} for n in ("the wooden toybox", "Kibble's toy form", "Bits' toy form", "Judah's red collar",
                                                 "Judah's blue First Officer vest", "Mom's Chef apron", "Mom's blue towel",
                                                 "the viewscreen", "Judah's toy", "hat box", "Tommy", "Tommy's backpack", "Helmet")]
    kept, dropped = cb.clean_props(props, ["TOMMY", "JUDAH", "MOM", "KIBBLE", "BITS"])
    assert [p["name"] for p in kept] == ["the wooden toybox", "Mom's blue towel", "the viewscreen", "Judah's toy", "hat box",
                                         "Tommy's backpack", "Helmet"]
    assert dropped == ["Kibble's toy form", "Bits' toy form", "Judah's red collar", "Judah's blue First Officer vest",
                       "Mom's Chef apron", "Tommy"]
