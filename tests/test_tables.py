import pandas as pd

from engine.store.tables import (build_tables, current_event, next_event, season_label,
                                 team_fixture_counts)


def test_season_label(golden):
    assert season_label(golden("bootstrap")) == "2026-27"


def test_current_and_next_event(golden):
    b = golden("bootstrap")
    assert current_event(b)["id"] == 14
    assert next_event(b)["id"] == 15


def test_chips_two_sets(all_payloads):
    chips = build_tables(all_payloads)["chips"]
    assert len(chips) == 8
    assert set(chips["stop_event"]) == {19, 38}
    assert chips.loc[chips.stop_event == 38, "start_event"].eq(20).all()
    assert sorted(chips.groupby("name").size().tolist()) == [2, 2, 2, 2]


def test_player_types(all_payloads, golden):
    p = build_tables(all_payloads)["players"]
    assert len(p) == len(golden("bootstrap")["elements"])
    assert pd.api.types.is_integer_dtype(p["now_cost"])
    for col in ["selected_by_percent", "expected_goals", "ep_next", "form"]:
        assert pd.api.types.is_float_dtype(p[col]), col
    assert pd.api.types.is_string_dtype(p["news"]) and pd.api.types.is_string_dtype(p["web_name"])


def test_all_tables_flat(all_payloads):
    tables = build_tables(all_payloads)
    expected = {"players", "teams", "events", "chips", "element_types", "fixtures", "my_entry",
                "my_gw_history", "my_chips", "my_past_seasons", "my_transfers", "my_picks",
                "live", "element_history"}
    assert expected == set(tables)
    for name, df in tables.items():
        for col in df.columns:
            assert not df[col].map(lambda v: isinstance(v, (dict, list))).any(), (name, col)


def test_picks_and_live_carry_gw(all_payloads):
    t = build_tables(all_payloads)
    assert t["my_picks"]["event"].eq(14).all() and len(t["my_picks"]) == 15
    assert t["live"]["event"].eq(14).all()
    assert "defensive_contribution" in t["live"].columns


def test_team_fixture_counts_double_and_blank():
    fx = pd.DataFrame({"event": [1, 1, 2, 2, 3], "team_h": [1, 3, 1, 2, 2],
                       "team_a": [2, 4, 3, 1, 3]})
    c = team_fixture_counts(fx).set_index(["team", "event"])["n_fixtures"]
    assert c[(1, 2)] == 2          # double
    assert c[(4, 2)] == 0          # blank
    assert c[(1, 3)] == 0 and c[(2, 3)] == 1


def test_team_fixture_counts_real_season(all_payloads):
    fx = build_tables(all_payloads)["fixtures"]
    c = team_fixture_counts(fx)
    assert c["team"].nunique() == 20
    assert c.groupby("team")["n_fixtures"].sum().eq(38).all()  # every team plays 38
