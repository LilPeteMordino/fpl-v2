import json
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "golden"


def load(name):
    return json.loads((GOLDEN / f"{name}.json").read_text())


@pytest.fixture
def golden():
    return load


@pytest.fixture
def all_payloads():
    es = load("element_summary")
    return {
        "bootstrap": load("bootstrap"),
        "fixtures": load("fixtures"),
        "entry": load("entry"),
        "history": load("history"),
        "transfers": load("transfers"),
        "picks": load("picks"), "picks_gw": 14,
        "live": load("live"), "live_gw": 14,
        "element_summaries": {es["history"][0]["element"]: es},
    }
