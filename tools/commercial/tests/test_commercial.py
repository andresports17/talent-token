"""Tests for the commercial accounting tool. All data here is FICTIONAL."""

import json
import os
from decimal import Decimal

import pytest

from tools.commercial import cli
from tools.commercial.agreement import compute_compensation, parse_agreement
from tools.commercial.guardrails import GuardrailError, check_payee_role
from tools.commercial.report import build_report, render_markdown
from tools.commercial.sales import LoadResult, load_returns, load_sales, reconcile
from tools.commercial.sponsorship import build_ledger
from tools.commercial.util import InputError, sha256_file, to_decimal

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")
CATALOG = {"TT-SCARF": {}, "ASA-BALL": {}}
HEADER = "order_id,sku,campaign,units,unit_price,date\n"
RHEADER = "return_id,order_id,sku,units,date\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def agreement(**over):
    base = {
        "agreement_id": "FICT-AGR", "participant_id": "FICT-TALENT", "participant_role": "talent",
        "income_type": "merchandise", "signed": True, "start_date": "2026-01-01", "end_date": "2026-12-31",
        "royalty_per_unit": "8.00", "minimum_fee": "500.00",
    }
    base.update(over)
    return base


def load(tmp_path, sales_text, returns_text=None, catalog=CATALOG):
    res = load_sales(write(tmp_path, "s.csv", HEADER + sales_text), catalog, LoadResult())
    if returns_text is not None:
        load_returns(write(tmp_path, "r.csv", RHEADER + returns_text), res)
    return res


# ---------- the owner's worked example ----------

def test_royalty_beats_minimum_100_sold_10_returned(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,FICT-C,100,25.00,2026-03-10\n", "R1,O1,TT-SCARF,10,2026-03-20\n")
    recon = reconcile(res.sales, res.returns)["FICT-C"]
    assert (recon["gross_units"], recon["returned_units"], recon["retained_units"]) == (100, 10, 90)
    comp = compute_compensation(parse_agreement(agreement()), res.sales, res.returns)
    assert comp["royalty_total"] == "720.00"
    assert comp["minimum_fee"] == "500.00"
    assert comp["amount_owed_to_participant"] == "720.00"
    assert comp["basis"] == "earned"


def test_minimum_fee_wins_when_royalty_is_lower(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,FICT-C,50,25.00,2026-03-10\n", "R1,O1,TT-SCARF,10,2026-03-20\n")
    comp = compute_compensation(parse_agreement(agreement()), res.sales, res.returns)
    assert comp["qualifying_retained_units"] == 40
    assert comp["royalty_total"] == "320.00"
    assert comp["amount_owed_to_participant"] == "500.00"
    assert comp["basis"] == "minimum_fee"


def test_percentage_of_net_revenue_and_cap(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,FICT-C,100,25.00,2026-03-10\n", "R1,O1,TT-SCARF,10,2026-03-20\n")
    # 90 * 8 = 720 ; 10% of net 2250 = 225 ; earned 945
    comp = compute_compensation(parse_agreement(agreement(percent_of_net_revenue="10")), res.sales, res.returns)
    assert comp["percent_total"] == "225.00" and comp["amount_owed_to_participant"] == "945.00"
    comp = compute_compensation(parse_agreement(agreement(percent_of_net_revenue="10", cap="900.00")), res.sales, res.returns)
    assert comp["amount_owed_to_participant"] == "900.00" and comp["cap_applied"] and comp["basis"] == "cap"


def test_sales_outside_agreement_dates_are_excluded_with_reason(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,FICT-C,100,25.00,2026-03-10\nO0,TT-SCARF,FICT-C,30,25.00,2025-12-31\n"
                         "O9,TT-SCARF,FICT-C,30,25.00,2027-01-01\n")
    comp = compute_compensation(parse_agreement(agreement()), res.sales, res.returns)
    assert comp["qualifying_retained_units"] == 100
    codes = [e["reason_code"] for e in comp["exclusions"]]
    assert codes == ["outside_agreement_dates", "outside_agreement_dates"]


def test_campaign_and_sku_filters(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,A,10,5,2026-03-10\nO2,ASA-BALL,A,10,5,2026-03-10\nO3,TT-SCARF,B,10,5,2026-03-10\n")
    comp = compute_compensation(parse_agreement(agreement(campaigns=["A"], skus=["TT-SCARF"], minimum_fee="0")),
                                res.sales, res.returns)
    assert comp["qualifying_retained_units"] == 10
    assert sorted(e["reason_code"] for e in comp["exclusions"]) == ["campaign_not_covered", "sku_not_covered"]


# ---------- agreement validation and guardrails ----------

def test_unsigned_agreement_is_refused():
    with pytest.raises(GuardrailError, match="not signed"):
        parse_agreement(agreement(signed=False))
    with pytest.raises(GuardrailError):
        parse_agreement(agreement(signed="true"))  # must be the JSON boolean true


@pytest.mark.parametrize("missing", ["participant_id", "agreement_id", "start_date", "end_date"])
def test_agreement_requires_core_fields(missing):
    a = agreement()
    del a[missing]
    with pytest.raises(InputError):
        parse_agreement(a)


@pytest.mark.parametrize("role", ["holder", "token_holder", "node", "node_holder", "Node Holder", "supporter",
                                  "supporters", "investor"])
def test_holder_node_supporter_payees_are_refused(role):
    with pytest.raises(GuardrailError, match="holder|supporter|not allowed"):
        parse_agreement(agreement(participant_role=role))
    with pytest.raises(GuardrailError):
        check_payee_role(role)


def test_extra_payees_must_be_the_participant():
    with pytest.raises(GuardrailError):
        parse_agreement(agreement(payees=[{"id": "WALLET-X", "role": "node"}]))
    with pytest.raises(GuardrailError):
        parse_agreement(agreement(payees=[{"id": "SOMEONE-ELSE", "role": "talent"}]))
    parse_agreement(agreement(payees=[{"id": "FICT-TALENT", "role": "talent"}]))


@pytest.mark.parametrize("income", ["wages", "transfer_fee", "prize_money", "royalties", "salary"])
def test_talent_income_types_are_refused(income):
    with pytest.raises(GuardrailError, match="never touch"):
        parse_agreement(agreement(income_type=income))


def test_bad_terms_rejected():
    with pytest.raises(InputError):
        parse_agreement(agreement(cap="100.00"))  # cap below minimum
    with pytest.raises(InputError):
        parse_agreement(agreement(royalty_per_unit="-1"))
    with pytest.raises(InputError):
        parse_agreement(agreement(end_date="2025-01-01"))
    with pytest.raises(InputError):
        parse_agreement(agreement(royalty_per_unit=8.0))  # floats never accepted for money


def test_money_is_decimal_never_float():
    assert to_decimal("0.10") + to_decimal("0.20") == Decimal("0.30")
    with pytest.raises(InputError):
        to_decimal(0.1)


# ---------- sales / returns validation ----------

def test_duplicates_and_bad_values_detected(tmp_path):
    res = load(tmp_path,
               "O1,TT-SCARF,C,5,10,2026-02-01\n"
               "O1,TT-SCARF,C,5,10,2026-02-01\n"      # identical row
               "O1,TT-SCARF,C,7,10,2026-02-02\n"      # same order_id
               "O2,NOPE,C,1,10,2026-02-01\n"          # unknown SKU
               "O3,TT-SCARF,C,0,10,2026-02-01\n"      # zero units
               "O4,TT-SCARF,C,-2,10,2026-02-01\n"     # negative units
               "O5,TT-SCARF,C,1,0,2026-02-01\n"       # zero price
               "O6,TT-SCARF,C,1,-3,2026-02-01\n"      # negative price
               "O7,TT-SCARF,C,1.5,3,2026-02-01\n"     # fractional units
               "O8,TT-SCARF,C,1,3,2026-13-01\n")      # bad date
    assert [s.order_id for s in res.sales] == ["O1"]
    codes = [e["reason_code"] for e in res.exclusions]
    assert codes == ["duplicate_row", "duplicate_order_id", "unknown_sku"] + ["invalid_value"] * 6
    assert all(e["reason"] for e in res.exclusions)


def test_return_problems_detected(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,C,5,10,2026-02-01\n",
               "R1,O1,TT-SCARF,3,2026-02-05\n"
               "R1,O1,TT-SCARF,3,2026-02-05\n"   # identical row
               "R2,O1,TT-SCARF,3,2026-02-06\n"   # would exceed 5 sold
               "R3,O404,TT-SCARF,1,2026-02-06\n"  # no matching sale
               "R4,O1,ASA-BALL,1,2026-02-06\n"   # SKU mismatch
               "R5,O1,TT-SCARF,0,2026-02-06\n"   # zero units
               "R6,O1,TT-SCARF,1,2026-01-01\n"   # before sale
               "R1,O1,TT-SCARF,1,2026-02-07\n")  # reused return_id
    assert sum(r.units for r in res.returns) == 3
    codes = [e["reason_code"] for e in res.exclusions]
    assert codes == ["duplicate_row", "returns_exceed_units", "no_matching_sale", "sku_mismatch",
                     "invalid_value", "invalid_value", "duplicate_return_id"]


def test_return_against_excluded_duplicate_sale_has_no_match(tmp_path):
    res = load(tmp_path, "O1,NOPE,C,5,10,2026-02-01\n", "R1,O1,NOPE,1,2026-02-05\n")
    assert [e["reason_code"] for e in res.exclusions] == ["unknown_sku", "no_matching_sale"]


def test_missing_columns_rejected(tmp_path):
    with pytest.raises(InputError, match="missing required column"):
        load_sales(write(tmp_path, "s.csv", "order_id,sku\nO1,X\n"))


def test_reconcile_per_campaign(tmp_path):
    res = load(tmp_path, "O1,TT-SCARF,A,10,2.50,2026-02-01\nO2,ASA-BALL,B,4,20,2026-02-01\nO3,TT-SCARF,A,6,2.50,2026-02-02\n",
               "R1,O1,TT-SCARF,2,2026-02-03\nR2,O2,ASA-BALL,4,2026-02-03\n")
    r = reconcile(res.sales, res.returns)
    assert r["A"]["gross_units"] == 16 and r["A"]["returned_units"] == 2 and r["A"]["retained_units"] == 14
    assert r["A"]["gross_revenue"] == Decimal("40.00") and r["A"]["net_revenue"] == Decimal("35.00")
    assert r["B"]["retained_units"] == 0 and r["B"]["net_revenue"] == 0 and r["B"]["refunds"] == Decimal("80")


# ---------- sponsorship ----------

def test_sponsorship_ledger_outstanding_and_exclusions():
    data = {
        "commitments": [
            {"commitment_id": "C1", "sponsor": "S", "beneficiary_role": "academy", "amount": "1000.00",
             "due_date": "2026-06-30", "signed": True},
            {"commitment_id": "C2", "sponsor": "S", "beneficiary_role": "talent", "amount": "300",
             "due_date": "2027-06-30", "signed": True},
            {"commitment_id": "C3", "sponsor": "S", "beneficiary_role": "academy", "amount": "50",
             "due_date": "2027-06-30", "signed": False},
        ],
        "payments": [
            {"payment_id": "P1", "commitment_id": "C1", "amount": "400.00", "date": "2026-03-01"},
            {"payment_id": "P1", "commitment_id": "C1", "amount": "400.00", "date": "2026-03-01"},
            {"payment_id": "P2", "commitment_id": "C2", "amount": "350", "date": "2026-03-01"},
            {"payment_id": "P3", "commitment_id": "C3", "amount": "50", "date": "2026-03-01"},
            {"payment_id": "P4", "commitment_id": "C1", "amount": "-5", "date": "2026-03-01"},
        ],
    }
    led = build_ledger(data, as_of="2026-12-15")
    rows = {r["commitment_id"]: r for r in led["commitments"]}
    assert rows["C1"]["outstanding"] == "600.00" and rows["C1"]["status"] == "overdue"
    assert rows["C2"]["outstanding"] == "0.00" and rows["C2"]["overpaid"] == "50.00" and rows["C2"]["status"] == "overpaid"
    assert led["totals"]["outstanding"] == "600.00"
    assert [e["reason_code"] for e in led["exclusions"]] == [
        "invalid_commitment", "duplicate_payment", "no_matching_commitment", "invalid_payment"]


@pytest.mark.parametrize("role", ["node_holder", "token holder", "supporter"])
def test_sponsorship_to_holders_refused(role):
    with pytest.raises(GuardrailError):
        build_ledger({"commitments": [{"commitment_id": "C1", "beneficiary_role": role, "amount": "1",
                                       "due_date": "2026-01-01", "signed": True}]})


# ---------- report + CLI on the FICTIONAL examples ----------

def ex(name):
    return os.path.join(EXAMPLES, name)


def test_example_report_has_hashes_exclusions_and_720(tmp_path):
    r = build_report(ex("sales.csv"), ex("returns.csv"), ex("catalog.json"), ex("agreement.json"),
                     ex("sponsorships.json"), as_of="2026-12-15")
    assert {i["role"]: i["sha256"] for i in r["inputs"]}["sales"] == sha256_file(ex("sales.csv"))
    assert all(len(i["sha256"]) == 64 for i in r["inputs"])
    assert r["participant_compensation"]["amount_owed_to_participant"] == "720.00"
    codes = {e["reason_code"] for e in r["exclusions"]}
    assert {"duplicate_row", "duplicate_order_id", "unknown_sku", "invalid_value", "no_matching_sale",
            "returns_exceed_units", "outside_agreement_dates", "duplicate_payment"} <= codes
    assert r["exclusion_count"] == len(r["exclusions"])
    md = render_markdown(r)
    assert "Amount owed to participant" in md and "720.00" in md and "Exclusions" in md
    assert "never pays token holders" in md
    json.dumps(r)  # serialisable


def test_examples_are_marked_fictional():
    for name in ("catalog.json", "agreement.json", "sponsorships.json"):
        with open(ex(name)) as f:
            assert "FICTIONAL" in json.load(f)["_notice"]
    with open(ex("README.md")) as f:
        assert "FICTIONAL" in f.read()


def test_cli_writes_reports(tmp_path, capsys):
    out = tmp_path / "out"
    code = cli.main(["report", "--sales", ex("sales.csv"), "--returns", ex("returns.csv"), "--catalog",
                     ex("catalog.json"), "--agreement", ex("agreement.json"), "--as-of", "2026-12-15",
                     "--out", str(out)])
    assert code == 0
    assert (out / "accounting_evidence.json").exists() and (out / "accounting_evidence.md").exists()
    assert "720.00" in capsys.readouterr().out


def test_cli_refuses_holder_agreement(tmp_path):
    bad = write(tmp_path, "a.json", json.dumps(agreement(participant_role="node_holder")))
    code = cli.main(["report", "--sales", ex("sales.csv"), "--agreement", bad, "--out", str(tmp_path / "o")])
    assert code == 3
    assert not (tmp_path / "o").exists()
