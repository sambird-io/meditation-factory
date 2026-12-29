"""Exercise the offline worksheet with synthetic data, without browser dependencies."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from meditation_factory import quality, release, reviewer
from meditation_factory.workspace import digest


def fixture():
    return {
        "title": "Testing",
        "narration": "Test guide",
        "words": [
            {
                "id": "w1",
                "word": "sit",
                "heard": "sit",
                "segment": "s1",
                "flags": ["Check the ending"],
                "at_s": 1,
            },
            {"id": "w2", "word": "here", "segment": "s1", "flags": [], "at_s": 1.5},
        ],
        "cues": [{"id": "c1", "reason": "How does the quiet sound?", "at_s": 3}],
        "script": {"s1": "Sit here."},
        "language": "en-GB",
        "rejected_segments": [],
        "summary": {"flagged_words": 1},
        "weights": release.WEIGHTS,
    }


def test_player_is_private_and_bound():
    data = fixture()
    html = reviewer.player(data)
    assert digest(data) in html
    assert "default-src 'none'" in html
    assert "localStorage" not in html and "fetch(" not in html
    assert "autoplay" not in html and "mobile.mp3" in html


@pytest.mark.skipif(shutil.which("node") is None, reason="Optional JS regression needs Node")
def test_worksheet_roundtrip(tmp_path):
    """Evaluate the same inline programme attached to the WAV's mobile companion."""
    data = fixture()
    script = reviewer.player(data).split("<script>")[1].split("</script>")[0]
    path = tmp_path / "test.cjs"
    harness = Path(__file__).with_name("worksheet.cjs").read_text(encoding="utf8")
    path.write_text(harness.replace("/* PROGRAMME */", script), encoding="utf8")
    out = subprocess.run(
        ["node", str(path)], capture_output=True, text=True, timeout=20, check=False
    )
    assert out.returncode == 0, out.stderr
    blank = json.loads(out.stdout)
    assert blank["decisions"] == {} and blank["sheet"] == digest(data)
    assert not blank["listening"]["independent_human"]
    with pytest.raises(ValueError):
        quality.validate_review(blank, data, "")
