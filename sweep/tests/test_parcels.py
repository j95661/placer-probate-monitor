"""Address normalization and parcel pick tests."""

from __future__ import annotations

from sweep.parcels import normalize_address, pick_parcel


def test_normalize_suffix_and_city_of():
    n = normalize_address("412 Maple Court, City of Auburn, County of Placer")
    assert n["street_num"] == "412"
    assert n["first_token"] == "MAPLE"
    assert n["suffix"] == "CT"
    assert n["city"] == "AUBURN"


def test_normalize_directionals_and_avenue():
    n = normalize_address("138 Palm Avenue, Auburn, CA 95603")
    assert n["street_num"] == "138"
    assert n["first_token"] == "PALM"
    assert n["suffix"] == "AV"
    assert "AUBURN" in n["city"]


def test_five_digit_house_number_is_not_a_zip():
    n = normalize_address("10230 Indian Hill Road, Newcastle, CA 94548")
    assert n["street_num"] == "10230"
    assert n["street_name"] == "INDIAN HILL"
    assert n["first_token"] == "INDIAN"
    assert n["suffix"] == "RD"
    assert n["city"] == "NEWCASTLE"


def test_repeated_city_keeps_five_digit_house_number():
    n = normalize_address(
        "10230 Indian Hill Road, Newcastle, CA 94548, Newcastle, CA, 94548"
    )
    assert n["street_num"] == "10230"
    assert n["first_token"] == "INDIAN"
    assert n["suffix"] == "RD"
    assert "NEWCASTLE" not in n["street_name"]


def test_street_without_suffix():
    n = normalize_address("36095 Teaford, POYAW Northfork, CA 93643")
    assert n["street_num"] == "36095"
    assert n["street_name"] == "TEAFORD"
    assert n["first_token"] == "TEAFORD"
    assert n["suffix"] == ""
    assert "NORTHFORK" in n["city"]


def test_junk_address_still_has_no_street_number():
    for raw in ("not a street", "PO BOX 12, Somewhere", "City of Auburn"):
        n = normalize_address(raw)
        assert not (n["street_num"] and n["first_token"])


def test_pick_parcel_disambiguates_city():
    features = [
        {
            "attributes": {
                "Apn": "111-111-111-000",
                "SitusAddressFull": "100 MAIN ST, ROSEVILLE, CA",
                "LandValue": "1",
                "Structure": "2",
                "Jurisdiction": "ROSEVILLE",
            }
        },
        {
            "attributes": {
                "Apn": "222-222-222-000",
                "SitusAddressFull": "100 MAIN ST, AUBURN, CA",
                "LandValue": "3",
                "Structure": "4",
                "Jurisdiction": "AUBURN",
            }
        },
    ]
    hit = pick_parcel(features, "100 Main Street, Auburn, CA", apn_source="de111")
    assert hit is not None
    assert hit.apn == "222-222-222-000"
    assert hit.confidence == "high"
    assert hit.apn_source == "de111"


def test_petitioner_source_is_weak():
    features = [
        {
            "attributes": {
                "Apn": "001062015000",
                "SitusAddressFull": "412 MAPLE CT, AUBURN, CA",
                "LandValue": "1",
                "Structure": "2",
                "Jurisdiction": "AUBURN",
            }
        }
    ]
    hit = pick_parcel(features, "412 Maple Ct, Auburn", apn_source="petitioner_address")
    assert hit is not None
    assert hit.apn == "001-062-015-000"
    assert hit.confidence == "weak"
