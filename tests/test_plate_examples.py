"""The pictures the AI learns from: where they lie, which ones go along with a look."""

from __future__ import annotations

from pathlib import Path

from custom_components.bambu_buddy import plate_examples as pe
from custom_components.bambu_buddy.plate_ai import INSTRUCTIONS, with_examples


def test_a_file_name_tells_its_label() -> None:
    assert pe.label_of("empty.jpg") == "empty"
    assert pe.label_of("Laser_Platform_2.PNG") == "laser_platform"
    assert pe.label_of("cutting_mat-green.jpg") == "cutting_mat"
    assert pe.label_of("holiday.jpg") is None and pe.label_of("emptyish.jpg") is None


def test_own_pictures_first_then_shared_ones_for_what_is_missing(tmp_path: Path) -> None:
    pe.save(tmp_path, "SERIAL/1", "empty", b"a")
    pe.save(tmp_path, "SERIAL/1", "occupied", b"b")
    shared = pe.folder(tmp_path, pe.SHARED)
    shared.mkdir(parents=True)
    (shared / "laser_platform_1.jpg").write_bytes(b"c")
    (shared / "empty.jpg").write_bytes(b"d")
    (shared / "notes.txt").write_text("no picture")
    found = pe.examples(tmp_path, "SERIAL/1")
    assert [(e.label, e.own) for e in found] == [("empty", True), ("occupied", True), ("laser_platform", False)]
    assert found[0].path.parent.name == "SERIAL_1"
    assert pe.media_id("bambu_buddy", tmp_path, found[2]) == "media-source://bambu_buddy/all/laser_platform_1.jpg"
    assert len(pe.examples(tmp_path, "SERIAL/1", most=2)) == 2
    assert pe.examples(tmp_path, "other") == [found[2].__class__("empty", shared / "empty.jpg", False), found[2]]


def test_a_new_picture_replaces_the_old_and_forgetting_removes(tmp_path: Path) -> None:
    pe.save(tmp_path, "p", "empty", b"old")
    assert pe.save(tmp_path, "p", "empty", b"new").read_bytes() == b"new"
    pe.save(tmp_path, "p", "rotary", b"r")
    assert pe.forget(tmp_path, "p", "rotary") == 1 and [e.label for e in pe.examples(tmp_path, "p")] == ["empty"]
    assert pe.forget(tmp_path, "p", None) == 1 and pe.examples(tmp_path, "p") == []
    assert pe.forget(tmp_path, "nobody", None) == 0


def test_only_our_pictures_resolve(tmp_path: Path) -> None:
    path = pe.save(tmp_path, "p", "empty", b"x")
    (tmp_path / "secrets.jpg").write_bytes(b"s")
    assert pe.resolve(tmp_path, "p/empty.jpg") == path.resolve()
    for bad in ("p/../../secrets.jpg", "../secrets.jpg", "p/missing.jpg", "p", "p/empty.jpg/x", "/etc/passwd"):
        assert pe.resolve(tmp_path, bad) is None


def test_the_model_is_told_which_pictures_are_references(tmp_path: Path) -> None:
    assert with_examples(INSTRUCTIONS, []) == INSTRUCTIONS
    pe.save(tmp_path, "p", "empty", b"x")
    text = with_examples(INSTRUCTIONS, pe.examples(tmp_path, "p"))
    assert "You get 2 pictures" in text and "Picture 1: an empty bed" in text and "this same printer" in text
    assert "Picture 2, the last one, is the present picture" in text
