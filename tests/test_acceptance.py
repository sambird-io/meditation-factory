"""Offline release exercises. Also runnable directly against an installed wheel."""

import contextlib
import io
import json
import subprocess
import sys
from importlib import metadata, resources
from pathlib import Path
from tempfile import TemporaryDirectory

import meditation_factory
from meditation_factory.cli import main
from meditation_factory.workspace import checksum, read, save


def cli(root, *args, code=0):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        actual = main(["-w", str(root), *args])
    assert actual == code, (args, actual, out.getvalue(), err.getvalue())
    return [json.loads(line) for line in out.getvalue().splitlines()]


def exercise(root):
    cli(root, "init")
    first, second = "morning", "pause"
    for slug, text in [
        (first, "Notice your hands.\n\nFeel the chair."),
        (second, "Let your shoulders rest.\n\nLook at the window."),
    ]:
        script = root / f"{slug}.txt"
        script.write_text(text, encoding="utf8")
        cli(root, "new", slug, "A quiet break", "--script", str(script), "--seconds", "12")
    path = root / f"{second}.json"
    m = read(path)
    m["ambience"] = "rain"
    m["segments"][0]["pause_s"] = 1.375
    save(path, m)
    ids = (first, second)
    assert [r["uncached"] for r in cli(root, "estimate", *ids)] == [2, 2]
    cli(root, "review", *ids, "--by", "test editor")
    cli(root, "authorize", *ids, "--max-usd", "0")
    renders = cli(root, "render", *ids)
    assert [r["job"] for r in renders] == list(ids)
    assert [r["uncached"] for r in cli(root, "estimate", *ids)] == [0, 0]
    result = {}
    for r in renders:
        assert r["technical_passed"] and r["pause_checks"]["passed"]
        if r["job"] == second:
            assert r["pause_checks"]["gaps"][0]["actual_frames"] == round(r["rate"] * 1.375)
        build = Path(r["preview"]).parent
        result[r["job"]] = {
            key: checksum(build / key) for key in ("mobile.mp3", "master.wav", "transcript.txt")
        }
        assert read(build / "costs.json")["attempts"] == 0
        assert read(build.parent / "inputs.json")["engine"] == meditation_factory.__version__
    cli(root, "listen", first, "--by", "sandbox", "--notes", "Timing fixture only")
    cli(root, "approve", first, "--by", "sandbox")
    cli(root, "publish", first, code=2)
    cli(root, "publish", first, "--sandbox")
    (status,) = cli(root, "status", first)
    assert status["lifecycle"] == "sandbox_exported" and not status["release_approved"]
    cli(root, "qa", first, "--require-approval", code=1)
    (item,) = read(root / "sandbox/catalogue.json")["items"]
    assert item["approval"] == "test_only"
    for name, asset in item["assets"].items():
        assert checksum(root / "sandbox" / asset["path"]) == result[first][name]
    assert not (root / "published").exists()
    # Corruption must invalidate the previous technical pass, even outside export.
    preview = Path(renders[-1]["preview"])
    preview.write_bytes(preview.read_bytes()[:80])
    cli(root, "status", second, code=2)
    cli(root, "qa", second, code=2)
    return result


def test_two_fresh_workspaces_produce_identical_deliveries(tmp_path):
    assert exercise(tmp_path / "work one") == exercise(tmp_path / "work two")


def test_examples_validate_before_render(tmp_path):
    examples = Path(__file__).resolve().parents[1] / "examples"
    for path in (examples / "demo").glob("*.json"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    cli(tmp_path, "score", "one-sound", "--source", str(examples / "one-sound.score"))
    ids = sorted(p.stem for p in tmp_path.glob("*.json") if p.stem != "workspace")
    assert len(ids) == 6
    for slug in ids:
        (plan,) = cli(tmp_path, "plan", slug)
        assert not plan["issues"]
    assert all(r["estimated_usd"] == "0" for r in cli(tmp_path, "estimate", *ids))
    assert not (tmp_path / "private").exists()


if __name__ == "__main__":
    # Code runs outside the checkout with no dev dependencies or PYTHONPATH.
    assert Path(meditation_factory.__file__).is_relative_to(Path(sys.prefix))
    assert resources.files("meditation_factory").joinpath("review.html").is_file()
    version = metadata.version("meditation-factory")
    assert version == meditation_factory.__version__
    assert subprocess.check_output(["meditate", "--version"], text=True).strip() == (
        f"meditate {version}"
    )
    with TemporaryDirectory() as folder:
        print(json.dumps(exercise(Path(folder)), indent=2))
