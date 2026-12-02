"""The server check behind "Make the keyframes" (check_pictures_reviewed). The page buttons lived in the old film-path
screen (flow.js), removed from the page in a6b1a3c, so only the server side is tested."""

import pytest


def test_the_server_check(book):
    from studio_app.common import PlanError
    from studio_app.path import check_pictures_reviewed
    import review
    kf = book / "images" / "sdxl_turbo_keyframes"
    kf.mkdir(parents=True)
    (kf / "image-0001.png").write_bytes(b"p")
    check_pictures_reviewed("demo")                                 # shots 2-4 have no picture: a run may go ahead
    for n in range(2, 5):
        (kf / f"image-{n:04d}.png").write_bytes(f"p{n}".encode())
    with pytest.raises(PlanError, match="Every shot has a picture"):
        check_pictures_reviewed("demo")
    review.set_status(book, ["1#1", "1#2", "1#3"], "approved")
    review.set_status(book, ["1#4"], "rejected")
    with pytest.raises(PlanError, match="Re-roll"):
        check_pictures_reviewed("demo")
    review.set_status(book, ["1#4"], "approved")
    with pytest.raises(PlanError, match="nothing to make"):
        check_pictures_reviewed("demo")
