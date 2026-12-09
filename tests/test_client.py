import pytest
import requests

from engine.config import Config
from engine.ingest.client import FplClient, FplHttpError, GameUpdating


class FakeResp:
    def __init__(self, status=200, json_data=None, text=""):
        self.status_code = status
        self._json = json_data
        self.text = text if text else ("{}" if json_data is not None else "")

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.calls = []

    def get(self, url, timeout):
        self.calls.append(url)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def make(responses, **cfg):
    sleeps = []
    session = FakeSession(responses)
    client = FplClient(Config(max_retries=3, **cfg), session=session,
                       sleep=sleeps.append, clock=lambda: 0.0)
    return client, session, sleeps


def test_retries_5xx_then_succeeds():
    client, session, _ = make([FakeResp(502), requests.Timeout("t"), FakeResp(200, {"ok": 1})])
    assert client.get_json("bootstrap-static/") == {"ok": 1}
    assert len(session.calls) == 3


def test_game_updating_raises_game_updating():
    client, _, _ = make([FakeResp(503, text="The game is being updated.")] * 4)
    with pytest.raises(GameUpdating):
        client.get_json("bootstrap-static/")


def test_game_updating_html_on_200_is_retried():
    client, _, _ = make([FakeResp(200, None, text="<html>The game is being updated.</html>"),
                         FakeResp(200, {"ok": 1})])
    assert client.get_json("x/") == {"ok": 1}


def test_404_raises_without_retry():
    client, session, _ = make([FakeResp(404, text="nope")])
    with pytest.raises(FplHttpError) as e:
        client.get_json("entry/1/")
    assert not isinstance(e.value, GameUpdating)
    assert len(session.calls) == 1


def test_rate_limit_sleeps_between_requests():
    client, _, sleeps = make([FakeResp(200, {}), FakeResp(200, {})], min_interval_s=1.0)
    client.get_json("a/")
    client.get_json("b/")
    assert sleeps == [1.0]  # clock frozen at 0 -> full interval wait before 2nd call


def test_user_agent_is_generic():
    client, session, _ = make([])
    assert session.headers["User-Agent"] == "fpl-v2-pipeline/0.1"
