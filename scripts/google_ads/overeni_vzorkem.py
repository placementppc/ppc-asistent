"""Ověření nanečisto (validate_only) jen na vzorku u velkých dávek — šetří denní kvótu Google Ads API.

PROČ: Google Ads API počítá do denní kvóty (Basic 15 000 operací / 24 h, sdílená celou
agenturou) KAŽDOU změnu uvnitř požadavku — i když jde jen o ověření nanečisto
(`validate_only`). Dávka 1 980 vylučujících slov tak stála 1 980 operací za ověření
+ 1 980 za ostrý zápis. 1. 12. 2026 právě takové dávky (ALOve SK) pomohly kvótu vyčerpat
a do rána pak stály reporty i importy nákladů.

CO DĚLÁ: u dávky nad `PRAH` změn pošle k ověření jen prvních `VZOREK` (typicky jsou si
změny v dávce podobné — stejný typ, stejná kampaň, takže chyba typu „špatné pole / špatná
kampaň“ se ukáže i na vzorku). Zbytek zkontroluje až ostrý zápis:
  - atomická dávka (bez partial_failure) při chybě nezapíše NIC,
  - dávka s partial_failure zapíše jen bezchybné řádky a vadné vypíše.
Malé dávky (do `PRAH`) se ověřují celé jako dřív.

Vypnutí (ověřit celou dávku): proměnná prostředí GOOGLE_ADS_OVERIT_VSE=1.
Zapojeno centrálně v client.build_client() — žádný skript se upravovat nemusí.
"""
from __future__ import annotations

import os
import sys

PRAH = 100      # od kolika změn v dávce ověřovat jen vzorek
VZOREK = 50     # kolik změn z velké dávky Google zkontroluje nanečisto
POLE_OPERACI = ("operations", "mutate_operations")


def _overit_vse() -> bool:
    return (os.environ.get("GOOGLE_ADS_OVERIT_VSE") or "").strip() in ("1", "true", "ano")


def _hlaska(nazev: str, celkem: int) -> None:
    print(f"ℹ️  Ověření nanečisto ({nazev}): Google kontroluje prvních {VZOREK} z {celkem} změn "
          f"(šetří denní kvótu); zbytek zkontroluje ostrý zápis. "
          f"Celou dávku ověříš s GOOGLE_ADS_OVERIT_VSE=1.", file=sys.stderr)


def _kopie(req):
    """Hluboká kopie proto-plus požadavku (volajícímu původní request neměníme)."""
    typ = type(req)
    if hasattr(typ, "serialize") and hasattr(typ, "deserialize"):
        return typ.deserialize(typ.serialize(req))
    import copy
    return copy.deepcopy(req)


def zkrat_pro_overeni(nazev: str, args: tuple, kwargs: dict) -> tuple[tuple, dict]:
    """Vrátí (args, kwargs) pro volání mutate_*; u velké dávky v režimu validate_only
    s operacemi zkrácenými na VZOREK. Jinak vrací vstup beze změny."""
    if _overit_vse():
        return args, kwargs

    # Styl 1: mutate_x(request=req) nebo mutate_x(req)
    req = kwargs.get("request")
    if req is None and args and not isinstance(args[0], (str, bytes)):
        req = args[0]
    if req is not None and not isinstance(req, dict):
        if not getattr(req, "validate_only", False):
            return args, kwargs
        for pole in POLE_OPERACI:
            ops = getattr(req, pole, None)
            if ops is not None and len(ops) > PRAH:
                celkem = len(ops)
                kopie = _kopie(req)
                del getattr(kopie, pole)[VZOREK:]
                _hlaska(nazev, celkem)
                if "request" in kwargs:
                    kwargs = {**kwargs, "request": kopie}
                else:
                    args = (kopie,) + tuple(args[1:])
                return args, kwargs
        return args, kwargs

    # Styl 2: mutate_x(customer_id=..., operations=[...], validate_only=True)
    if kwargs.get("validate_only"):
        for pole in POLE_OPERACI:
            ops = kwargs.get(pole)
            if ops is not None and len(ops) > PRAH:
                _hlaska(nazev, len(ops))
                return args, {**kwargs, pole: list(ops)[:VZOREK]}
    return args, kwargs


class _SluzbaSeVzorkem:
    """Obal služby Google Ads: metody mutate* ověřují velké dávky jen na vzorku."""

    def __init__(self, sluzba, nazev_sluzby: str):
        self._sluzba = sluzba
        self._nazev = nazev_sluzby

    def __getattr__(self, jmeno):
        cil = getattr(self._sluzba, jmeno)
        if not (callable(cil) and jmeno.startswith("mutate")):
            return cil

        def obalene(*args, **kwargs):
            args, kwargs = zkrat_pro_overeni(f"{self._nazev}.{jmeno}", args, kwargs)
            return cil(*args, **kwargs)

        return obalene


def obal_klienta(client):
    """Přepíše client.get_service tak, aby vracel služby s ověřováním na vzorku."""
    puvodni = client.get_service

    def get_service(nazev, *args, **kwargs):
        return _SluzbaSeVzorkem(puvodni(nazev, *args, **kwargs), nazev)

    client.get_service = get_service
    return client
