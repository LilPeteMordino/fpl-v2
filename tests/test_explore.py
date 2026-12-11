"""Step 6 Explorer query handling: sort, filter, page - junk values fall back to defaults."""
import pytest

from engine.pages.explore import explore


def row(i, **over):
    r = {"id": i, "name": f"P{i}", "team": ["ARS", "LIV"][i % 2], "pos": ["DEF", "MID"][i % 2],
         "price": 40 + i, "own": float(i), "xp1": i / 10, "xp5": float(i), "xmins": 80.0,
         "form5": i, "season_pts": i, "d_xp5": float(i) if i % 2 else None, "d_own": 0.0,
         "avail": i % 10 != 0}
    r.update(over)
    return r


ROWS = [row(i) for i in range(120)]


def test_explore_default_sort_and_page():
    shown, st = explore(ROWS, {})
    assert len(shown) == 50 and shown[0]["xp5"] == 119.0
    assert st["more"] and st["total"] == 120 and st["sort"] == "xp5" and st["order"] == "desc"
    shown, st = explore(ROWS, {"n": "150"})
    assert len(shown) == 120 and not st["more"]


def test_explore_filters():
    extra = ROWS + [row(200, name="Mo Salah", team="LIV", pos="MID", price=130)]
    assert {r["pos"] for r in explore(extra, {"pos": "DEF"})[0]} == {"DEF"}
    assert {r["team"] for r in explore(extra, {"team": "ARS"})[0]} == {"ARS"}
    assert max(r["price"] for r in explore(extra, {"max": "5.0", "n": "200"})[0]) == 50
    assert [r["name"] for r in explore(extra, {"q": "sal"})[0]] == ["Mo Salah"]
    assert all(r["avail"] for r in explore(extra, {"avail": "1", "n": "200"})[0])
    combo, st = explore(extra, {"pos": "MID", "team": "LIV", "max": "6.0", "avail": "1"})
    assert combo and all(r["pos"] == "MID" and r["team"] == "LIV" and r["price"] <= 60
                         for r in combo)


def test_explore_sort_dir_and_none_last():
    shown, st = explore(ROWS, {"sort": "price", "order": "asc"})
    assert shown[0]["price"] == 40 and st["order"] == "asc"
    shown, _ = explore(ROWS, {"sort": "d_xp5", "order": "asc", "n": "150"})
    vals = [r["d_xp5"] for r in shown]
    assert vals[0] == 1.0 and vals[-1] is None
    shown, _ = explore(ROWS, {"sort": "name", "order": "asc"})
    assert shown[0]["name"] == "P0"


@pytest.mark.parametrize("params", [{"sort": "evil"}, {"max": "abc"}, {"pos": "XX"},
                                    {"n": "-5"}, {"n": "abc"}, {"order": "sideways"},
                                    {"team": "ZZZ"}, {"n": "99999999999"}])
def test_explore_junk_params(params):
    shown, st = explore(ROWS, params)
    assert len(shown) == (120 if params.get("n") == "99999999999" else 50)
    assert shown[0]["xp5"] == 119.0 and st["total"] == 120


def test_explore_search_ignores_accents():
    extra = ROWS + [row(201, name="A.García"), row(202, name="Groß")]
    assert [r["name"] for r in explore(extra, {"q": "garcia"})[0]] == ["A.García"]
    assert [r["name"] for r in explore(extra, {"q": "gross"})[0]] == ["Groß"]


def test_search_folds_letters_that_do_not_decompose():
    from engine.pages.explore import _fold
    assert [_fold(x) for x in ("Ødegaard", "Kadıoğlu", "Łukasz", "Đorđe", "Æbelø")] == [
        "odegaard", "kadioglu", "lukasz", "dorde", "aebelo"]
