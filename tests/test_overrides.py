"""The user's overrides file: forgiving to read, never guesses, never raises."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from backtest.frozen import load_frozen
from engine.live import load_inputs, project_gws, recommend
from engine.model.availability import fixture_availability
from engine.overrides import (MadeEntry, Override, load_overrides, load_transfers,
                              overrides_hash, overrides_path)
from engine.store.snapshots import latest_table
from tests.pinned import DATA
from tests.test_availability import D, SCHED, frame

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
SAKA = '[[player]]\nname = "Saka"\ngw = 16\nplays = 50\nnote = "Manager hinted he\'ll be rested"\n'


@pytest.fixture(scope="module")
def tables():
    return latest_table(DATA, "players"), latest_table(DATA, "teams")


@pytest.fixture
def read(tables, tmp_path):
    def go(text, next_gw=15):
        f = tmp_path / "overrides.toml"
        f.write_text(text, encoding="utf-8")
        return load_overrides(f, *tables, next_gw)
    return go


def test_reads_spec_example(read):
    got, problems = read(SAKA)
    assert problems == []
    assert got == [Override(12, "Saka", 16, 16, 0.5, "Manager hinted he'll be rested")]


def test_names(read):
    entry = '[[player]]\nname = "{}"\ngw = 16\nplays = 50\n'
    assert read(entry.format("saka"))[0][0].element == 12
    assert read(entry.format("Sesko"))[0][0].element == 439
    got, problems = read(entry.format("Wilson"))
    assert got == [] and len(problems) == 1
    assert all(t in problems[0] for t in ("Wilson", "BRE", "COV", "LEE", "team"))
    assert read(entry.format("Wilson") + 'team = "bre"\n')[0][0].element == 108
    got, problems = read(entry.format("Saka") + 'team = "LIV"\n')
    assert got == [] and "Saka" in problems[0] and "LIV" in problems[0]


def test_range_and_expiry(read):
    got, _ = read('[[player]]\nname = "Saka"\ngw = [16, 18]\nplays = 0\n')
    assert (got[0].gw_from, got[0].gw_to) == (16, 18)
    assert read('[[player]]\nname = "Saka"\ngw = 14\nplays = 0\n') == ([], [])
    assert len(read('[[player]]\nname = "Saka"\ngw = [13, 15]\nplays = 0\n')[0]) == 1


def test_curly_quotes(read):
    curly = SAKA.replace('"Saka"', "“Saka”").replace('"Manager hinted he\'ll be rested"',
                                                     "“Manager hinted he’ll be rested”")
    got, problems = read(curly)
    assert problems == [] and got[0].element == 12 and got[0].plays == 0.5


GOOD = '\n[[player]]\nname = "Haaland"\ngw = 16\nplays = 75\n'


@pytest.mark.parametrize("body", [
    'gw = 16\nplays = 150', 'gw = 16\nplays = -5', 'gw = 16\nplays = "half"',
    'gw = 16\nplays = true', 'gw = 16\nplays = nan', 'plays = 50', 'gw = 39\nplays = 50',
    'gw = 0\nplays = 50', 'gw = [18, 16]\nplays = 50', 'gw = [16]\nplays = 50',
    'gw = "16"\nplays = 50', 'gw = true\nplays = 50', 'gw = 16\nplay = 50', 'gw = 16',
    'gw = 16\nplays = 0.5', 'gw = 16\nplays = 1', 'gw = 16\nplays = ' + '9' * 400,
    'gw = 16\nnote = 5', 'gw = 16\nplays = 50\nteam = 1'])
def test_bad_entries(read, body):
    got, problems = read(f'[[player]]\nname = "Saka"\n{body}\n{GOOD}')
    assert [o.name for o in got] == ["Haaland"]
    assert len(problems) == 1 and "Saka" in problems[0]


def test_bad_names(read):
    for text in ('[[player]]\ngw = 16\nplays = 50\n', '[[player]]\nname = 5\ngw = 16\nplays = 5\n',
                 '[[player]]\nname = "Nobody"\ngw = 16\nplays = 50\n'):
        got, problems = read(text + GOOD)
        assert [o.name for o in got] == ["Haaland"] and len(problems) == 1
    got, problems = read('[player]\nname = "Saka"\ngw = 16\nplays = 50\n')    # single brackets
    assert got == [] and "[[player]]" in problems[0]
    got, problems = read('[[players]]\nname = "Saka"\ngw = 16\nplays = 50\n')
    assert got == [] and "[[player]]" in problems[0]


def test_broken_file(read):
    got, problems = read('[[player]]\nname = "Saka\ngw = 16\n')
    assert got == [] and len(problems) == 1 and "line 2" in problems[0]


def test_hostile_numbers_and_nesting_never_raise(read):
    for text in ('[[player]]\nname = "Saka"\ngw = 16\nplays = ' + "9" * 5000,
                 "a = " + "[" * 5000):
        got, problems = read(text)
        assert got == [] and len(problems) == 1


def test_error_points_at_the_real_mistake(read):
    _, problems = read('[[player]]\nname = “Saka”\ngw = 16\nplays = half\n')
    assert "line 4" in problems[0]


def test_capitals_are_fine(read):
    got, problems = read('[[Player]]\nName = "Saka"\nGW = 16\nPlays = 50\n')
    assert problems == [] and got[0].plays == 0.5


def test_percentage_hint(read):
    assert "100" in read('[[player]]\nname = "Saka"\ngw = 16\nplays = 0.5\n')[1][0]


def test_missing_empty_or_unreadable_file(tables, tmp_path):
    assert load_overrides(tmp_path / "none.toml", *tables, 15) == ([], [])
    f = tmp_path / "x.toml"
    f.write_text("# only comments\n", encoding="utf-8")
    assert load_overrides(f, *tables, 15) == ([], [])
    f.write_bytes(b'\xff\xfe\x00bad')
    got, problems = load_overrides(f, *tables, 15)
    assert got == [] and len(problems) == 1
    f.write_bytes(b'\xef\xbb\xbf' + SAKA.encode())          # Windows Notepad's BOM
    assert len(load_overrides(f, *tables, 15)[0]) == 1


def test_two_entries_same_week(read):
    got, problems = read(SAKA + '[[player]]\nname = "Saka"\ngw = [16, 17]\nplays = 100\n')
    assert len(got) == 2 and len(problems) == 1 and "Saka" in problems[0]
    note = '[[player]]\nname = "Saka"\ngw = 16\nnote = "On penalties"\n'
    assert read(SAKA + note)[1] == []                        # a chance plus a note is fine


def factors(player, *overrides):
    a = fixture_availability(player, SCHED, 15, D, overrides).set_index("fixture")
    return [float(a["factor"].get(f, 1.0)) for f in (1, 2, 3, 4)], a


def test_override_beats_flag():
    hurt = frame("i", 0, "Knee injury - Unknown return date")
    f, a = factors(hurt, Override(7, "X", 16, 16, 1.0, "Trained all week"))
    assert f == [0, 1, 1, 0]
    assert a.at[2, "note"] == "your override: 100% to play. Trained all week"
    assert a["override"].tolist() == [False, True, True, False]
    assert factors(frame("a"), Override(7, "X", 15, 16, 0.0, ""))[0] == [0, 0, 0, 1]
    f, a = factors(hurt, Override(7, "X", 15, 15, None, "Back on penalties"))
    assert f == [0, 0, 0, 0] and a.at[1, "note"] == "flagged out; your note: Back on penalties"
    f, a = factors(frame("a"), Override(7, "X", 15, 15, None, "Back on penalties"))
    assert f == [1, 1, 1, 1] and a.at[1, "note"] == "your note: Back on penalties"
    two = Override(7, "X", 15, 15, 0.2, ""), Override(7, "X", 15, 15, 0.8, "")
    assert factors(frame("a"), *two)[0][0] == 0.8           # the later one wins


@pytest.fixture
def root(tmp_path):
    import shutil
    shutil.copytree(DATA, tmp_path / "data")
    return tmp_path / "data"


def test_path_and_hash(root):
    assert overrides_path(root) == root.parent / "overrides.toml"
    assert overrides_hash(root) == "none"
    overrides_path(root).write_text(SAKA, encoding="utf-8")
    h = overrides_hash(root)
    assert len(h) == 12 and h != "none"


def test_override_sets_the_chance_he_plays(root):
    """Saka has missed eight weeks, so the model alone expects ~7 minutes. Told he plays,
    it must project a real match, not 100% of 7 minutes."""
    overrides_path(root).write_text(
        '[[player]]\nname = "Saka"\ngw = 16\nplays = 100\n'
        '[[player]]\nname = "Haaland"\ngw = 16\nplays = 50\n'
        '[[player]]\nname = "Nobody"\ngw = 16\nplays = 50\n', encoding="utf-8")
    cfg, _, _ = load_frozen()
    inp = load_inputs(root, NOW)
    assert [o.name for o in inp.overrides] == ["Saka", "Haaland"]
    assert len(inp.override_problems) == 1
    p = project_gws(inp, cfg, [15, 16, 17]).set_index(["element", "gw"])
    assert p.at[(12, 16), "xmins"] > 60 and p.at[(12, 16), "xpts"] > 3
    assert p.at[(12, 17), "xmins"] < 15                      # one week only
    assert "your override: 100% to play" in p.at[(12, 16), "why"]
    assert 35 < p.at[(411, 16), "xmins"] < 46


def test_override_keeper_who_plays_starts(root):
    players = latest_table(root, "players")
    cfg, _, _ = load_frozen()
    inp = load_inputs(root, NOW)
    base = project_gws(inp, cfg, [16]).set_index("element")
    gk = players[(players["element_type"] == 1) & (players["status"] == "a")]["id"]
    backup = int(base.loc[gk, "xmins"].idxmin())
    from engine.model.project import project
    av = fixture_availability(inp.players, inp.view.schedule([16]), 15, date(2026, 12, 11),
                              [Override(backup, "B", 16, 16, 1.0, "")])
    r = project(inp.view, [16], cfg.with_(availability="given"), av).set_index("element")
    assert r.at[backup, "xmins"] > 80


def test_repo_file_loads_and_its_example_works(tables):
    """The shipped file has no mistakes, and its commented example does what it says."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "overrides.toml"
    assert load_overrides(f, *tables, 15)[1] == []
    lines = f.read_text(encoding="utf-8").splitlines()
    i = lines.index("# [[player]]")
    import tomllib
    assert tomllib.loads("\n".join(x[2:] for x in lines[i:i + 5]))["player"][0]["plays"] == 50


# --- transfers already made -------------------------------------------------------------
TR = '[[transfer]]\ngw = 15\nout = "Isak"\nin = "Barry"\n'


@pytest.fixture
def read_tr(tables, tmp_path):
    def go(text, next_gw=15):
        f = tmp_path / "overrides.toml"
        f.write_text(text, encoding="utf-8")
        return load_transfers(f, *tables, next_gw)
    return go


def test_reads_a_transfer(read_tr):
    got, problems = read_tr(TR)
    assert problems == [] and got == [MadeEntry((379,), "Isak", 249, "Barry")]


def test_transfer_block_keeps_player_entries(read):
    got, problems = read(SAKA + TR)
    assert problems == [] and [o.name for o in got] == ["Saka"]


def test_player_only_file_has_no_transfers(read_tr):
    assert read_tr(SAKA) == ([], [])


def test_transfer_expiry_and_future(read_tr):
    assert read_tr(TR.replace("15", "14")) == ([], [])
    got, problems = read_tr(TR.replace("15", "16"))
    assert got == [] and "GW16" in problems[0]


def test_transfer_in_needs_team_when_shared(read_tr):
    body = '[[transfer]]\ngw = 15\nout = "Isak"\nin = "{}"\n'
    got, problems = read_tr(body.format("Gomez"))
    assert got == [] and "in_team" in problems[0]
    got, _ = read_tr(body.format("Gomez") + 'in_team = "BHA"\n')
    assert got[0].in_id == 127


def test_transfer_out_keeps_every_namesake(read_tr):
    got, _ = read_tr('[[transfer]]\ngw = 15\nout = "Gomez"\nin = "Gibbs-White"\n')
    assert set(got[0].out_ids) == {127, 359}


def test_transfer_capitals_and_curly_quotes(read_tr):
    got, problems = read_tr('[[Transfer]]\nGW = 15\nOut = “Isak”\nIn = “Barry”\n')
    assert problems == [] and got[0].in_id == 249


@pytest.mark.parametrize("body", ['gw = 15\nin = "Barry"\n', 'gw = 15\nout = "Isak"\n',
                                  'out = "Isak"\nin = "Barry"\n', TR[13:] + 'plays = 5\n',
                                  'gw = 15\nout = "Nobody"\nin = "Barry"\n',
                                  'gw = 15\nout = "Isak"\nin = "Nobody"\n'])
def test_bad_transfer_entries(read_tr, body):
    got, problems = read_tr("[[transfer]]\n" + body)
    assert got == [] and len(problems) == 1


def test_transfers_never_raise(read_tr, tables, tmp_path):
    assert read_tr("[[transfer]]\ngw = 1e999\nout = 3\nin = []\n")[0] == []
    assert load_transfers(tmp_path / "missing.toml", *tables, 15) == ([], [])


GW15 = ('[[transfer]]\ngw = 15\nout = "Gomez"\nin = "Gibbs-White"\n'
        '[[transfer]]\ngw = 15\nout = "Isak"\nin = "Barry"\n')


def test_no_file_changes_nothing(root):
    inp = load_inputs(root, NOW)
    assert inp.made == [] and inp.made_hits == 0 and 127 in inp.squad and 379 in inp.squad


def test_made_moves_start_the_advice(root):
    before = load_inputs(root, NOW)
    overrides_path(root).write_text(GW15, encoding="utf-8")
    inp = load_inputs(root, NOW)
    assert inp.made == [(127, 480), (379, 249)] and {480, 249} <= set(inp.squad)
    assert inp.ft == max(before.ft - 2, 0) and inp.override_problems == []
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol, inp=inp)
    assert rec.made == inp.made and rec.made_hits == 0 and rec.outs == [] and rec.captain == 411


def test_made_move_problem_reaches_the_page(root):
    overrides_path(root).write_text('[[transfer]]\ngw = 15\nout = "Saka"\nin = "Barry"\n',
                                    encoding="utf-8")
    inp = load_inputs(root, NOW)
    assert inp.made == [] and "isn't in your squad" in inp.override_problems[0]
