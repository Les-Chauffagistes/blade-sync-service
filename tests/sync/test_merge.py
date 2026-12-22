"""Fusion : vecteurs partagés avec l'app + propriétés (commutativité, associativité, idempotence)."""

import json
import random
from pathlib import Path

import pytest

from app.sync.merge import (
    CLOCK_SKEW_MS,
    MAX_DEVICES,
    MAX_PRESETS_PER_DEVICE,
    SyncValidationError,
    check_limits,
    clamp_future,
    merge,
    merge_all,
    parse_state,
    purge_tombstones,
    to_wire,
)

VECTORS = json.loads((Path(__file__).parent / "merge-vectors.json").read_text())["vectors"]


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(vector):
    a, b, expected = (parse_state(vector[k]) for k in ("a", "b", "expected"))
    assert merge(a, b) == expected
    assert merge(b, a) == expected


def test_vectors_wire_form_matches_expected_without_defaults():
    # La sortie réseau omet les champs absents (pas de null)
    out = to_wire(merge(parse_state({"devices": [_dev("aa:01", presets=[_preset("p1")])]}), parse_state({"devices": []})))
    device = out["devices"][0]
    assert device["mac"] == "AA:01"
    assert "deletedAt" not in device and "baseUrl" not in device
    assert "deletedAt" not in device["presets"][0] and "fanSpeed" not in device["presets"][0]


# --- propriétés sur des états aléatoires ---

NAMES = ["", "a", "b", "Salon", "é", "\U0001F600", "￿", "Z"]
OSES = ["AxeOS", "NerdOS", "BraiinsOS", "Future"]
IPS = [None, "192.168.1.10", "192.168.1.11", "s19.example.org"]
URLS = [None, "https://s19.example.org", "https://a.example.org"]


def _random_preset(rng):
    updated = rng.randint(0, 6)
    p = {"id": rng.choice(["p1", "p2", "p3"]), "name": rng.choice(NAMES), "updatedAt": updated,
         "fanMode": rng.choice(["AUTO", "MANUAL"])}
    if rng.random() < 0.3:
        p["deletedAt"] = rng.randint(0, 8)
    for k in ("frequency", "voltage", "fanSpeed", "targetTemp"):
        if rng.random() < 0.5:
            p[k] = rng.randint(0, 3)
    return p


def _random_device(rng):
    d = {"mac": rng.choice(["AA:01", "aa:01", "AA:02", "bb:03"]), "os": rng.choice(OSES),
         "name": rng.choice(NAMES), "updatedAt": rng.randint(0, 6), "addressUpdatedAt": rng.randint(0, 6),
         "presets": [_random_preset(rng) for _ in range(rng.randint(0, 3))]}
    if rng.random() < 0.3:
        d["deletedAt"] = rng.randint(0, 8)
    if (ip := rng.choice(IPS)) is not None:
        d["ip"] = ip
    if (url := rng.choice(URLS)) is not None:
        d["baseUrl"] = url
    return d


def _random_state(rng):
    return parse_state({"devices": [_random_device(rng) for _ in range(rng.randint(0, 4))]})


@pytest.fixture
def states():
    rng = random.Random(20261218)
    return [(_random_state(rng), _random_state(rng), _random_state(rng)) for _ in range(500)]


def test_commutative(states):
    for a, b, _ in states:
        assert merge(a, b) == merge(b, a)


def test_associative(states):
    for a, b, c in states:
        assert merge(merge(a, b), c) == merge(a, merge(b, c)) == merge_all([a, b, c])


def test_idempotent(states):
    for a, b, _ in states:
        assert merge(a, a) == merge_all([a])
        m = merge(a, b)
        assert merge(m, a) == m
        assert merge(m, b) == m
        assert merge(m, m) == m


def test_parse_of_wire_is_stable(states):
    for a, b, _ in states:
        m = merge(a, b)
        assert parse_state(to_wire(m)) == m


# --- ordre UTF-16 ---


def test_sort_and_compare_use_utf16_units():
    # U+FFFF (une unité 0xFFFF) > U+1F600 (paire 0xD83D 0xDE00) en UTF-16, mais < en points de code
    a = parse_state({"devices": [_dev("AA:01", name="\U0001F600", updated=5)]})
    b = parse_state({"devices": [_dev("AA:01", name="￿", updated=5)]})
    assert merge(a, b)["devices"][0]["name"] == "￿"
    ids = parse_state({"devices": [_dev("AA:01", presets=[_preset("\U0001F600"), _preset("￿")])]})
    out = merge(ids, ids)
    assert [p["id"] for p in out["devices"][0]["presets"]] == ["\U0001F600", "￿"]


# --- horloges ---


def test_clamp_future():
    now = 1_000_000
    state = parse_state({"devices": [_dev("AA:01", updated=now + CLOCK_SKEW_MS + 1, address=now + CLOCK_SKEW_MS,
                                          deleted=now + 10**9, presets=[_preset("p", updated=now + 10**9)])]})
    out = clamp_future(state, now)["devices"][0]
    assert out["updatedAt"] == now
    assert out["addressUpdatedAt"] == now + CLOCK_SKEW_MS  # dans la tolérance : inchangé
    assert out["deletedAt"] == now
    assert out["presets"][0]["updatedAt"] == now
    assert out["presets"][0]["deletedAt"] is None


# --- purge ---


def test_purge_tombstones():
    state = parse_state({"devices": [
        _dev("AA:01", updated=10, deleted=10, presets=[_preset("p", updated=1)]),
        _dev("AA:02", updated=10, presets=[_preset("old", updated=1, deleted=2), _preset("new", updated=1, deleted=50),
                                           _preset("live", updated=1)]),
        _dev("AA:03", updated=10, deleted=100),
    ]})
    out = purge_tombstones(state, 20)
    assert [d["mac"] for d in out["devices"]] == ["AA:02", "AA:03"]
    assert [p["id"] for p in out["devices"][0]["presets"]] == ["new", "live"]


# --- validation ---


def _dev(mac, *, name="n", os="AxeOS", updated=1, deleted=None, address=0, presets=(), **extra):
    d = {"mac": mac, "os": os, "name": name, "updatedAt": updated, "addressUpdatedAt": address,
         "presets": list(presets), **extra}
    if deleted is not None:
        d["deletedAt"] = deleted
    return d


def _preset(pid, *, name="p", updated=1, deleted=None):
    p = {"id": pid, "name": name, "updatedAt": updated}
    if deleted is not None:
        p["deletedAt"] = deleted
    return p


def test_defaults_applied():
    out = parse_state({"devices": [{"mac": "aa", "os": "AxeOS", "name": "x", "updatedAt": 3,
                                    "presets": [{"id": "p", "name": "x", "updatedAt": 1}], "inconnu": 1}]})
    d = out["devices"][0]
    assert d["addressUpdatedAt"] == 0 and d["mac"] == "AA" and "inconnu" not in d
    assert d["presets"][0]["fanMode"] == "AUTO"
    assert parse_state({"devices": [{"mac": "a", "os": "o", "name": "", "updatedAt": 0}]})["devices"][0]["presets"] == []


BAD = {
    "pas un objet": [],
    "devices absent": {},
    "devices pas une liste": {"devices": {}},
    "mineur pas un objet": {"devices": [1]},
    "mac vide": {"devices": [_dev("")]},
    "mac trop long": {"devices": [_dev("A" * 65)]},
    "mac absent": {"devices": [{"os": "o", "name": "n", "updatedAt": 1}]},
    "os vide": {"devices": [_dev("A", os="")]},
    "os trop long": {"devices": [_dev("A", os="o" * 65)]},
    "name trop long": {"devices": [_dev("A", name="n" * 256)]},
    "name absent": {"devices": [{"mac": "A", "os": "o", "updatedAt": 1}]},
    "ip trop long": {"devices": [_dev("A", ip="1" * 256)]},
    "baseUrl http": {"devices": [_dev("A", baseUrl="http://x.example.org")]},
    "updatedAt absent": {"devices": [{"mac": "A", "os": "o", "name": "n"}]},
    "updatedAt booléen": {"devices": [_dev("A", updated=True)]},
    "updatedAt flottant": {"devices": [_dev("A", updated=1.5)]},
    "updatedAt négatif": {"devices": [_dev("A", updated=-1)]},
    "updatedAt énorme": {"devices": [_dev("A", updated=2**60)]},
    "deletedAt chaîne": {"devices": [_dev("A", deletedAt="1")]},
    "presets pas une liste": {"devices": [{**_dev("A"), "presets": {}}]},
    "fanMode inconnu": {"devices": [_dev("A", presets=[{**_preset("p"), "fanMode": "TURBO"}])]},
    "preset id vide": {"devices": [_dev("A", presets=[_preset("")])]},
    "preset id trop long": {"devices": [_dev("A", presets=[_preset("i" * 65)])]},
    "preset frequency flottant": {"devices": [_dev("A", presets=[{**_preset("p"), "frequency": 1.5}])]},
    "caractère nul": {"devices": [_dev("A", name="a\x00b")]},
    "surrogate isolé": {"devices": [_dev("A", name="\ud800")]},
}


@pytest.mark.parametrize("raw", BAD.values(), ids=BAD.keys())
def test_invalid(raw):
    with pytest.raises(SyncValidationError):
        parse_state(raw)


def test_business_values_not_validated():
    parse_state({"devices": [_dev("A", presets=[{**_preset("p"), "frequency": -5, "voltage": 10**9}])]})


def test_limits():
    devices = [_dev(f"AA:{n:03d}") for n in range(MAX_DEVICES)]
    check_limits(parse_state({"devices": devices}))
    with pytest.raises(SyncValidationError):
        check_limits(parse_state({"devices": devices + [_dev("ZZ")]}))
    # les pierres tombales ne comptent pas
    check_limits(parse_state({"devices": devices + [_dev("ZZ", deleted=5)]}))
    presets = [_preset(f"p{n}") for n in range(MAX_PRESETS_PER_DEVICE)]
    check_limits(parse_state({"devices": [_dev("A", presets=presets)]}))
    with pytest.raises(SyncValidationError):
        check_limits(parse_state({"devices": [_dev("A", presets=presets + [_preset("x")])]}))
