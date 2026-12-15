"""overrides.toml: what the user knows that FPL's data doesn't say yet.

Read on every run. Nothing in it can stop a run: a bad entry is ignored and described in
plain words, for the Decision page to show. Names are matched, never guessed.
"""
from __future__ import annotations

import hashlib
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

KEYS = {"name", "team", "gw", "plays", "note"}
TRANSFER_KEYS = {"gw", "out", "in", "in_team"}
CURLY = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'"})
LETTERS = str.maketrans({"ø": "o", "đ": "d", "ł": "l", "ı": "i", "ß": "ss", "æ": "ae"})


@dataclass(frozen=True)
class Override:
    element: int
    name: str
    gw_from: int
    gw_to: int
    plays: float | None                      # chance he plays, 0 to 1; None = note only
    note: str


@dataclass(frozen=True)
class MadeEntry:
    """A transfer already made for the next deadline. out_ids: every player with that name
    (the squad decides which one); in_id: the one player bought."""
    out_ids: tuple[int, ...]
    out_name: str
    in_id: int
    in_name: str


def overrides_path(data_root) -> Path:
    return Path(data_root).resolve().parent / "overrides.toml"


def overrides_hash(data_root) -> str:
    try:
        raw = overrides_path(data_root).read_bytes()
    except OSError:
        return "none"
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()[:12]


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.strip().casefold().translate(LETTERS))
    return "".join(c for c in s if not unicodedata.combining(c))


def _parse(text: str) -> dict:
    """As typed; phone keyboards turn quotes curly, so try again with straight ones."""
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as first:
        straight = text.translate(CURLY)
        if straight == text:
            raise first
        return tomllib.loads(straight)               # its error is about the real mistake


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _weeks(gw) -> tuple[int, int] | None:
    pair = [gw, gw] if _int(gw) else gw
    if (isinstance(pair, list) and len(pair) == 2 and all(_int(g) for g in pair)
            and 1 <= pair[0] <= pair[1] <= 38):
        return pair[0], pair[1]
    return None


def _entry(e: dict, names: dict, next_gw: int) -> Override | str | None:
    """An Override, a problem in plain words, or None when it has expired."""
    e = {str(k).lower(): v for k, v in e.items()}    # phones capitalise the first letter
    name = e.get("name")
    if not isinstance(name, str) or not name.strip():
        return "an entry has no player name."
    unknown = sorted(set(e) - KEYS)
    if unknown:
        return f"{name}: '{unknown[0]}' is not a setting (use {', '.join(sorted(KEYS))})."
    weeks = _weeks(e.get("gw"))
    if weeks is None:
        return f"{name}: gw must be a gameweek such as 16, or a range such as [16, 18]."
    if weeks[1] < next_gw:
        return None
    plays, note, team = e.get("plays"), e.get("note", ""), e.get("team", "")
    if plays is not None and (isinstance(plays, bool) or not isinstance(plays, (int, float))
                              or not 0 <= plays <= 100):              # also refuses nan
        return f"{name}: plays must be a number from 0 to 100."
    if plays is not None and 0 < plays <= 1:
        return f"{name}: plays is a percentage, so write 50 for half and 100 for certain."
    if not isinstance(note, str) or not isinstance(team, str):
        return f"{name}: note and team must be text in quotes."
    if plays is None and not note.strip():
        return f"{name}: add plays, a note, or both."
    found = names.get(_plain(name), [])
    if not found:
        return f"{name}: no player has that name. Use the name shown in the app."
    if team.strip():
        found = [p for p in found if p[2].casefold() == team.strip().casefold()]
        if not found:
            return f"{name}: no player with that name at {team.strip()}."
    if len(found) > 1:
        teams = ", ".join(sorted(p[2] for p in found))
        return f"{name}: more than one player has that name. Add team, one of {teams}."
    return Override(found[0][0], found[0][1], *weeks,
                    None if plays is None else plays / 100, " ".join(note.split()))


def load_overrides(path: Path, players: pd.DataFrame, teams: pd.DataFrame, next_gw: int
                   ) -> tuple[list[Override], list[str]]:
    """(overrides still to come or active, problems in plain words). Never raises."""
    try:
        return _load(path, players, teams, next_gw)
    except Exception as exc:  # noqa: BLE001 - numbers or nesting too big for the parser
        return [], [f"the file can't be read, so every override is ignored ({type(exc).__name__})."]


def _read_doc(path: Path) -> tuple[dict | None, list[str]]:
    """(top-level tables with lower-case keys, problems). None when nothing can be used."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None, []
    except (OSError, ValueError):
        return None, ["the file can't be read, so every override is ignored."]
    try:
        doc = _parse(text)
    except tomllib.TOMLDecodeError as exc:
        return None, [f"the file has a typing mistake, so every override is ignored ({exc})."]
    return {str(k).lower(): v for k, v in doc.items()}, []


def _names(players: pd.DataFrame, teams: pd.DataFrame) -> dict[str, list]:
    short = dict(zip(teams["id"].astype(int), teams["short_name"].astype(str)))
    names: dict[str, list] = {}
    for p in players.itertuples():
        names.setdefault(_plain(str(p.web_name)), []).append(
            (int(p.id), str(p.web_name), short.get(int(p.team), "?")))
    return names


def _load(path: Path, players: pd.DataFrame, teams: pd.DataFrame, next_gw: int
          ) -> tuple[list[Override], list[str]]:
    doc, problems = _read_doc(path)
    if doc is None:
        return [], problems
    entries = doc.pop("player", [])
    doc.pop("transfer", None)                          # read by load_transfers
    if doc or not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return [], ["each player must start with [[player]], so every override is ignored."]
    names = _names(players, teams)
    out: list[Override] = []
    for e in entries:
        got = _entry(e, names, next_gw)
        if isinstance(got, str):
            problems.append(got)
        elif got is not None:
            if got.plays is not None and any(
                    o.element == got.element and o.plays is not None and o.gw_from <= got.gw_to
                   and got.gw_from <= o.gw_to for o in out):
                problems.append(f"{got.name} is listed twice for the same gameweek; "
                                "the later entry is used.")
            out.append(got)
    return out, problems


def load_transfers(path: Path, players: pd.DataFrame, teams: pd.DataFrame, next_gw: int
                   ) -> tuple[list[MadeEntry], list[str]]:
    """Transfers already made for the next deadline, in file order, and problems in plain
    words. Never raises. A file that can't be read is reported by load_overrides, not here."""
    try:
        doc, _ = _read_doc(path)
        if doc is None:
            return [], []
        entries = doc.get("transfer", [])
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            return [], ["each transfer must start with [[transfer]], so they are all ignored."]
        names = _names(players, teams)
        out: list[MadeEntry] = []
        problems: list[str] = []
        for e in entries:
            got = _transfer(e, names, next_gw)
            if isinstance(got, str):
                problems.append(got)
            elif got is not None:
                out.append(got)
        return out, problems
    except Exception as exc:  # noqa: BLE001 - never stop a run
        return [], [f"transfers can't be read, so they are ignored ({type(exc).__name__})."]


def _transfer(e: dict, names: dict, next_gw: int) -> MadeEntry | str | None:
    """A MadeEntry, a problem in plain words, or None when its gameweek has passed."""
    e = {str(k).lower(): v for k, v in e.items()}
    out, into, team = e.get("out"), e.get("in"), e.get("in_team", "")
    label = (f"transfer {out if isinstance(out, str) else '?'} → "
             f"{into if isinstance(into, str) else '?'}")
    unknown = sorted(set(e) - TRANSFER_KEYS)
    if unknown:
        return f"{label}: '{unknown[0]}' is not a setting (use gw, out, in, in_team)."
    if not (isinstance(out, str) and out.strip() and isinstance(into, str) and into.strip()):
        return f"{label}: give both out and in, as names in quotes."
    if not isinstance(team, str):
        return f"{label}: in_team must be text in quotes, such as \"NFO\"."
    gw = e.get("gw")
    if not _int(gw):
        return f"{label}: gw must be the gameweek of the next deadline, such as {next_gw}."
    if gw < next_gw:
        return None
    if gw > next_gw:
        return (f"{label}: GW{gw} isn't the next deadline (GW{next_gw}). List a transfer "
                "only once you've made it.")
    outs = names.get(_plain(out), [])
    if not outs:
        return f"{label}: no player is called {out}. Use the name shown in the app."
    found = names.get(_plain(into), [])
    if not found:
        return f"{label}: no player is called {into}. Use the name shown in the app."
    if team.strip():
        found = [p for p in found if p[2].casefold() == team.strip().casefold()]
        if not found:
            return f"{label}: no player called {into} at {team.strip()}."
    if len(found) > 1:
        teams = ", ".join(sorted(p[2] for p in found))
        return f"{label}: more than one {into}. Add in_team, one of {teams}."
    return MadeEntry(tuple(p[0] for p in outs), outs[0][1], found[0][0], found[0][1])
