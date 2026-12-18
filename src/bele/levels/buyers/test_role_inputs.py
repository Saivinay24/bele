"""Regression coverage for role sign-up, draft readers and numeric boundaries."""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from bele.api.app import BidIn, create_app
from bele.levels.buyers import CeilingIn, parse_typed
from bele.levels.escrow.vehicles import parse_text


@pytest.mark.parametrize("value", ["-5", "1e5", "0", "10001", "9" * 350, "₹1500", "1600 rupees"])
def test_bad_need_is_not_a_quantity(value):
    assert parse_typed(f"maize {value}", "en", date.today())["quantity_qtl"] is None
    assert parse_typed(f"maize {value} quintal", "en", date.today())["quantity_qtl"] is None


@pytest.mark.parametrize("value", ["-5", "1e5"])
def test_vehicle_does_not_extract_unsigned_suffix(value):
    d = parse_text(f"LCV {value} quintal {value} per km minimum 100.50", date.today())
    assert d["capacity_qtl"] is None and d["rate_per_km_rupees"] is None
    assert d["min_fare_rupees"] == 100.5


@pytest.mark.parametrize("value", ["15", "೧೫", "౧౫", "१५"])
def test_script_digits(value):
    assert parse_typed(f"maize {value} qtl at 1600 rupees", "en", date.today())["quantity_qtl"] == 15
    assert parse_text(f"truck {value} quintal", date.today())["capacity_qtl"] == 15


def test_precision():
    with pytest.raises(ValidationError):
        CeilingIn(need_id=1, max_landed_price_per_qtl=0.001)
    with pytest.raises(ValidationError):
        BidIn(mandi="Davangere", price_per_qtl=1600, quantity_qtl=70.0001, payment_delay_days=0)


def test_correct_details_without_new_code_and_reject_oversize_ids(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'roles.db'}", voice_enabled=False, demo=True)
    with TestClient(app) as client:
        for role in ("buyer", "transporter"):
            body = dict(role=role, phone="9876532112")
            sms = client.post("/api/accounts/otp", json=body).json()["simulated_sms"]
            body.update(code=sms.split("code is ")[1][:6], name="Bad@", mandi="Davangere")
            if role == "buyer":
                body.update(kind="retailer", crops=["onion"])
            assert client.post("/api/accounts/verify", json=body).status_code == 422
            body.update(name="Valid name")
            result = client.post("/api/accounts/verify", json=body)
            assert result.status_code == 200
            if role == "buyer":
                headers = {"Authorization": "Bearer " + result.json()["key"]}
        huge = "9" * 30
        assert client.delete(f"/api/buyer/needs/{huge}", headers=headers).status_code == 404
        assert client.post(f"/api/buyer/needs/voice/{huge}/confirm", headers=headers, json={"yes": True}).status_code == 404
