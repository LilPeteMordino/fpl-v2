"""Both data-committing workflows write data/decisions/latest.json; a push race between them
must resolve instead of leaving a rebase in progress."""
from pathlib import Path

import pytest

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows"


@pytest.mark.parametrize("name", ["refresh.yml", "sample.yml"])
def test_push_loop_recovers_from_conflicts(name):
    text = (WF / name).read_text(encoding="utf-8")
    assert "git pull --rebase -X theirs" in text       # keep this run's files on a clash
    assert "git rebase --abort" in text                  # never retry inside a stuck rebase


def test_refresh_runs_when_overrides_are_saved():
    text = (WF / "refresh.yml").read_text(encoding="utf-8")
    on = text[:text.index("permissions:")]
    assert "push:" in on and "branches: [main]" in on and "paths: [overrides.toml]" in on
    assert "ref: main" in text                             # a queued run must see newer data
    assert "if: ${{ !inputs.kind }}" in text               # the tick runs for a push too
