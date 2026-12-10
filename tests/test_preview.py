"""The map preview must cope with items that have no position yet."""
import pytest

cv2 = pytest.importorskip("cv2")
from tirnanog.original.preview import render_png  # noqa: E402


def test_preview_handles_hidden_items(tmp_path):
    world = {"paths": [[[0, 0], [10, 0]]], "regions": [], "doors": [],
             "items": [{"id": "a", "name": "SWORD", "pos": [2, 0]},
                       {"id": "b", "name": "TORC"}]}          # hidden: no pos
    render_png(world, tmp_path / "w.png")
    assert (tmp_path / "w.png").exists()
