import copy

import pytest

from engine.ingest import endpoints
from engine.ingest.validate import SchemaError, validate

NAMES = ["bootstrap", "fixtures", "entry", "history", "transfers", "picks", "live",
         "element_summary"]


@pytest.mark.parametrize("name", NAMES)
def test_golden_payloads_validate(golden, name):
    validate(name, golden(name))


def test_missing_now_cost_is_named(golden):
    b = copy.deepcopy(golden("bootstrap"))
    del b["elements"][0]["now_cost"]
    with pytest.raises(SchemaError) as e:
        validate("bootstrap", b)
    assert "elements.now_cost" in str(e.value)


def test_missing_chips_block_fails(golden):
    b = copy.deepcopy(golden("bootstrap"))
    del b["chips"]
    with pytest.raises(SchemaError, match="chips"):
        validate("bootstrap", b)


def test_empty_fixtures_fails():
    with pytest.raises(SchemaError):
        validate("fixtures", [])


def test_strip_personal_drops_names():
    out = endpoints.strip_personal({"id": 1, "player_first_name": "A", "player_last_name": "B",
                                    "name": "Team"})
    assert out == {"id": 1, "name": "Team"}


def test_golden_entry_has_no_personal_names(golden):
    e = golden("entry")
    assert "player_first_name" not in e and "player_last_name" not in e


class _FakeClient:
    def __init__(self, payload):
        self.payload, self.paths = payload, []

    def get_json(self, path):
        self.paths.append(path)
        return self.payload


def test_league_standings_validates(golden):
    c = _FakeClient(golden("standings"))
    out = endpoints.league_standings(c, endpoints.OVERALL_LEAGUE, 2)
    assert len(out["standings"]["results"]) == 50
    assert c.paths == ["leagues-classic/314/standings/?page_standings=2"]


def test_league_standings_missing_field_raises(golden):
    s = copy.deepcopy(golden("standings"))
    del s["standings"]["results"][7]["total"]
    with pytest.raises(SchemaError, match="results.total"):
        endpoints.league_standings(_FakeClient(s), 314, 2)


def test_golden_standings_has_no_names(golden):
    for r in golden("standings")["standings"]["results"]:
        assert r["player_name"] == "x" and r["entry_name"] == "x"
