"""Testy ověření nanečisto na vzorku: scripts/google_ads/overeni_vzorkem.py.

Spuštění:  .venv/bin/python -m unittest tests/test_overeni_vzorkem.py -v
Nic neposílá do Google Ads — služba je podvržená, požadavky jsou skutečné proto-plus objekty.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "google_ads"))

import overeni_vzorkem as ov  # noqa: E402

try:
    from google.ads.googleads.v24.services.types.campaign_criterion_service import (
        CampaignCriterionOperation, MutateCampaignCriteriaRequest)
    MA_KNIHOVNU = True
except ImportError:  # pragma: no cover
    MA_KNIHOVNU = False


class FalesnaSluzba:
    def __init__(self):
        self.volani = []

    def mutate_campaign_criteria(self, *args, **kwargs):
        self.volani.append((args, kwargs))
        return "ok"

    def search(self, **kwargs):
        return "cteni"


def _req(n, validate):
    req = MutateCampaignCriteriaRequest()
    req.customer_id = "123"
    req.validate_only = validate
    for i in range(n):
        op = CampaignCriterionOperation()
        op.create.keyword.text = f"slovo {i}"
        op.create.negative = True
        req.operations.append(op)
    return req


@unittest.skipUnless(MA_KNIHOVNU, "chybí knihovna google-ads")
class TestRequestStyl(unittest.TestCase):
    def setUp(self):
        os.environ.pop("GOOGLE_ADS_OVERIT_VSE", None)
        self.sluzba = FalesnaSluzba()
        self.obal = ov._SluzbaSeVzorkem(self.sluzba, "CampaignCriterionService")

    def test_velka_davka_nanecisto_jen_vzorek_a_puvodni_beze_zmeny(self):
        req = _req(1980, True)
        self.obal.mutate_campaign_criteria(request=req)
        poslano = self.sluzba.volani[0][1]["request"]
        self.assertEqual(len(poslano.operations), ov.VZOREK)
        self.assertEqual(poslano.operations[0].create.keyword.text, "slovo 0")
        self.assertTrue(poslano.validate_only)
        self.assertEqual(len(req.operations), 1980)  # volajícímu se request nezměnil

    def test_ostry_zapis_posle_vse(self):
        req = _req(1980, False)
        self.obal.mutate_campaign_criteria(request=req)
        self.assertEqual(len(self.sluzba.volani[0][1]["request"].operations), 1980)

    def test_mala_davka_nanecisto_cela(self):
        req = _req(ov.PRAH, True)
        self.obal.mutate_campaign_criteria(request=req)
        self.assertEqual(len(self.sluzba.volani[0][1]["request"].operations), ov.PRAH)

    def test_pozicni_request(self):
        self.obal.mutate_campaign_criteria(_req(500, True))
        self.assertEqual(len(self.sluzba.volani[0][0][0].operations), ov.VZOREK)

    def test_vypinac_overit_vse(self):
        with mock.patch.dict(os.environ, {"GOOGLE_ADS_OVERIT_VSE": "1"}):
            self.obal.mutate_campaign_criteria(request=_req(500, True))
        self.assertEqual(len(self.sluzba.volani[0][1]["request"].operations), 500)


class TestKwargsStylAObal(unittest.TestCase):
    def setUp(self):
        os.environ.pop("GOOGLE_ADS_OVERIT_VSE", None)

    def test_kwargs_validate_only_zkrati(self):
        s = FalesnaSluzba()
        ov._SluzbaSeVzorkem(s, "X").mutate_campaign_criteria(
            customer_id="1", operations=list(range(300)), validate_only=True)
        self.assertEqual(s.volani[0][1]["operations"], list(range(ov.VZOREK)))

    def test_kwargs_bez_validate_nezkrati(self):
        s = FalesnaSluzba()
        ov._SluzbaSeVzorkem(s, "X").mutate_campaign_criteria(customer_id="1", operations=list(range(300)))
        self.assertEqual(len(s.volani[0][1]["operations"]), 300)

    def test_mutate_operations_google_ads_service(self):
        s = FalesnaSluzba()
        s.mutate = s.mutate_campaign_criteria
        ov._SluzbaSeVzorkem(s, "GoogleAdsService").mutate(
            customer_id="1", mutate_operations=list(range(150)), validate_only=True)
        self.assertEqual(len(s.volani[0][1]["mutate_operations"]), ov.VZOREK)

    def test_cteni_se_neobaluje(self):
        s = FalesnaSluzba()
        self.assertEqual(ov._SluzbaSeVzorkem(s, "X").search(query="q"), "cteni")

    def test_obal_klienta(self):
        class Klient:
            def get_service(self, nazev, version=None):
                return FalesnaSluzba()
        k = ov.obal_klienta(Klient())
        self.assertIsInstance(k.get_service("CampaignService"), ov._SluzbaSeVzorkem)


if __name__ == "__main__":
    unittest.main()
