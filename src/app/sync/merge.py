from __future__ import annotations

from typing import Any

MAX_DEVICES = 200
MAX_PRESETS_PER_DEVICE = 100
MAX_BODY_BYTES = 1024 * 1024
CLOCK_SKEW_MS = 5 * 60 * 1000

MAX_MAC = 64
MAX_OS = 64
MAX_NAME = 255
MAX_IP = 255
MAX_PRESET_ID = 64
MAX_BASE_URL = 2048
MAX_INT = 2**53 - 1

FAN_MODES = ("AUTO", "MANUAL")
_PRESET_INTS = ("frequency", "voltage", "fanSpeed", "targetTemp")


class SyncValidationError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _string(obj: dict, key: str, where: str, *, required: bool, max_len: int, non_empty: bool = False) -> str | None:
    value = obj.get(key)
    if value is None:
        if required:
            raise SyncValidationError(f"{where} : '{key}' est obligatoire")
        return None
    if not isinstance(value, str):
        raise SyncValidationError(f"{where} : '{key}' doit être une chaîne")
    if non_empty and not value:
        raise SyncValidationError(f"{where} : '{key}' ne peut pas être vide")
    if len(value) > max_len:
        raise SyncValidationError(f"{where} : '{key}' dépasse {max_len} caractères")
    # Postgres (jsonb) refuse U+0000 et les demi-paires de substitution isolées : mieux vaut un 400 qu'un 500.
    if "\x00" in value:
        raise SyncValidationError(f"{where} : '{key}' contient un caractère nul")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise SyncValidationError(f"{where} : '{key}' n'est pas du texte Unicode valide") from None
    return value


def _integer(obj: dict, key: str, where: str, *, required: bool = False, default: int | None = None,
             minimum: int = -MAX_INT) -> int | None:
    value = obj.get(key)
    if value is None:
        if required:
            raise SyncValidationError(f"{where} : '{key}' est obligatoire")
        return default
    if not _is_int(value) or not (minimum <= value <= MAX_INT):
        raise SyncValidationError(f"{where} : '{key}' doit être un entier valide")
    return value


def _parse_preset(raw: Any, where: str) -> dict:
    if not isinstance(raw, dict):
        raise SyncValidationError(f"{where} : objet attendu")
    fan_mode = raw.get("fanMode")
    if fan_mode is None:
        fan_mode = "AUTO"
    if fan_mode not in FAN_MODES:
        raise SyncValidationError(f"{where} : 'fanMode' doit valoir AUTO ou MANUAL")
    preset = {
        "id": _string(raw, "id", where, required=True, max_len=MAX_PRESET_ID, non_empty=True),
        "name": _string(raw, "name", where, required=True, max_len=MAX_NAME),
        "fanMode": fan_mode,
        "updatedAt": _integer(raw, "updatedAt", where, required=True, minimum=0),
        "deletedAt": _integer(raw, "deletedAt", where, minimum=0),
    }
    for key in _PRESET_INTS:
        preset[key] = _integer(raw, key, where)
    return preset


def _parse_device(raw: Any, where: str) -> dict:
    if not isinstance(raw, dict):
        raise SyncValidationError(f"{where} : objet attendu")
    mac = _string(raw, "mac", where, required=True, max_len=MAX_MAC, non_empty=True)
    if not mac:
        raise SyncValidationError(f"{where} : 'mac' ne peut pas être vide")
    mac = mac.upper()
    if len(mac) > MAX_MAC:
        raise SyncValidationError(f"{where} : 'mac' dépasse {MAX_MAC} caractères")
    base_url = _string(raw, "baseUrl", where, required=False, max_len=MAX_BASE_URL)
    if base_url is not None and not base_url.startswith("https://"):
        raise SyncValidationError(f"{where} : 'baseUrl' doit commencer par https://")
    presets_raw = raw.get("presets")
    if presets_raw is None:
        presets_raw = []
    if not isinstance(presets_raw, list):
        raise SyncValidationError(f"{where} : 'presets' doit être une liste")
    return {
        "mac": mac,
        "os": _string(raw, "os", where, required=True, max_len=MAX_OS, non_empty=True),
        "name": _string(raw, "name", where, required=True, max_len=MAX_NAME),
        "updatedAt": _integer(raw, "updatedAt", where, required=True, minimum=0),
        "deletedAt": _integer(raw, "deletedAt", where, minimum=0),
        "ip": _string(raw, "ip", where, required=False, max_len=MAX_IP),
        "baseUrl": base_url,
        "addressUpdatedAt": _integer(raw, "addressUpdatedAt", where, default=0, minimum=0),
        "presets": [_parse_preset(p, f"{where}.presets[{n}]") for n, p in enumerate(presets_raw)],
    }


def parse_state(raw: Any) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("devices"), list):
        raise SyncValidationError("corps invalide : {\"devices\": [...]} attendu")
    return {"devices": [_parse_device(d, f"devices[{n}]") for n, d in enumerate(raw["devices"])]}


def check_limits(state: dict) -> None:
    live = [d for d in state["devices"] if d["deletedAt"] is None]
    if len(live) > MAX_DEVICES:
        raise SyncValidationError(f"limite dépassée : {MAX_DEVICES} mineurs par compte")
    for device in state["devices"]:
        if sum(1 for p in device["presets"] if p["deletedAt"] is None) > MAX_PRESETS_PER_DEVICE:
            raise SyncValidationError(
                f"limite dépassée : {MAX_PRESETS_PER_DEVICE} presets par mineur ({device['mac']})"
            )


def clamp_future(state: dict, now_ms: int, skew_ms: int = CLOCK_SKEW_MS) -> dict:
    limit = now_ms + skew_ms

    def clamp(value: int | None) -> int | None:
        return now_ms if value is not None and value > limit else value

    devices = []
    for d in state["devices"]:
        devices.append({
            **d,
            "updatedAt": clamp(d["updatedAt"]),
            "deletedAt": clamp(d["deletedAt"]),
            "addressUpdatedAt": clamp(d["addressUpdatedAt"]),
            "presets": [{**p, "updatedAt": clamp(p["updatedAt"]), "deletedAt": clamp(p["deletedAt"])}
                        for p in d["presets"]],
        })
    return {"devices": devices}


def purge_tombstones(state: dict, cutoff_ms: int) -> dict:
    devices = []
    for d in state["devices"]:
        if d["deletedAt"] is not None and _version(d) < cutoff_ms:
            continue
        presets = [p for p in d["presets"] if not (p["deletedAt"] is not None and _version(p) < cutoff_ms)]
        devices.append({**d, "presets": presets})
    return {"devices": devices}


def _version(x: dict) -> int:
    return max(x["updatedAt"], x["deletedAt"] if x["deletedAt"] is not None else -1)


# Clés de comparaison : le plus grand gagne. Absent < présent ; chaînes par unités UTF-16 (utf-16-be : l'ordre
# des octets est celui des unités) ; AUTO < MANUAL.
def _s(value: str | None):
    return (0,) if value is None else (1, value.encode("utf-16-be", "surrogatepass"))


def _i(value: int | None):
    return (0,) if value is None else (1, value)


def _fan(value: str):
    return 1, FAN_MODES.index(value)


def _identity_key(d: dict):
    return (_version(d), d["deletedAt"] is not None, _s(d["os"]), _s(d["name"]), _i(d["updatedAt"]),
            _i(d["deletedAt"]))


def _address_key(d: dict):
    return d["addressUpdatedAt"], _s(d["ip"]), _s(d["baseUrl"])


def _preset_key(p: dict):
    return (_version(p), p["deletedAt"] is not None, _s(p["name"]), _i(p["frequency"]), _i(p["voltage"]),
            _fan(p["fanMode"]), _i(p["fanSpeed"]), _i(p["targetTemp"]), _i(p["updatedAt"]), _i(p["deletedAt"]))


def _sort_key(text: str) -> bytes:
    return text.encode("utf-16-be", "surrogatepass")


def _merge_presets(presets: list[dict]) -> list[dict]:
    best: dict[str, dict] = {}
    for p in presets:
        current = best.get(p["id"])
        if current is None or _preset_key(p) > _preset_key(current):
            best[p["id"]] = p
    return [best[k] for k in sorted(best, key=_sort_key)]


def merge_all(states: list[dict]) -> dict:
    by_mac: dict[str, list[dict]] = {}
    for state in states:
        for device in state["devices"]:
            by_mac.setdefault(device["mac"], []).append(device)
    merged = []
    for mac in sorted(by_mac, key=_sort_key):
        versions = by_mac[mac]
        identity = max(versions, key=_identity_key)
        address = max(versions, key=_address_key)
        merged.append({
            "mac": mac,
            "os": identity["os"],
            "name": identity["name"],
            "updatedAt": identity["updatedAt"],
            "deletedAt": identity["deletedAt"],
            "ip": address["ip"],
            "baseUrl": address["baseUrl"],
            "addressUpdatedAt": address["addressUpdatedAt"],
            "presets": _merge_presets([p for v in versions for p in v["presets"]]),
        })
    return {"devices": merged}


def merge(a: dict, b: dict) -> dict:
    return merge_all([a, b])


def to_wire(state: dict) -> dict:
    def strip(obj: dict) -> dict:
        return {k: v for k, v in obj.items() if v is not None}

    return {"devices": [{**strip(d), "presets": [strip(p) for p in d["presets"]]} for d in state["devices"]]}
