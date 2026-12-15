"""Merchandise sales/returns loading, validation and per-campaign reconciliation.

SCOPE: Talent Token / academy merchandise accounting only. Nothing here pays
token holders, node holders or supporters, and nothing here touches a talent's
wages, transfer fees, prize money or royalties.

Every row that is not used is kept as an *exclusion* with a reason code, so
the final report can show exactly what was left out and why.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional

from .util import InputError, parse_date, to_decimal

SALES_COLUMNS = ("order_id", "sku", "campaign", "units", "unit_price", "date")
RETURNS_COLUMNS = ("order_id", "sku", "units", "date")


@dataclass(frozen=True)
class Sale:
    order_id: str
    sku: str
    campaign: str
    units: int
    unit_price: Decimal
    date: _dt.date
    line: int

    @property
    def gross(self) -> Decimal:
        return self.unit_price * self.units


@dataclass(frozen=True)
class Return:
    order_id: str
    sku: str
    units: int
    date: _dt.date
    line: int
    return_id: str = ""


@dataclass
class LoadResult:
    sales: List[Sale] = field(default_factory=list)
    returns: List[Return] = field(default_factory=list)
    exclusions: List[dict] = field(default_factory=list)

    def exclude(self, source: str, line: int, record: dict, code: str, reason: str) -> None:
        self.exclusions.append(
            {"source": source, "line": line, "reason_code": code, "reason": reason, "record": dict(record)}
        )


def load_catalog(path) -> Dict[str, dict]:
    """Catalog JSON: {"skus": {"SKU": {"description": ..., ...}, ...}}."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    skus = data.get("skus") if isinstance(data, dict) else None
    if not isinstance(skus, dict) or not skus:
        raise InputError("catalog must be a JSON object with a non-empty 'skus' object")
    return {str(k).strip(): v for k, v in skus.items()}


def _read_csv(path, required) -> List[tuple]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in required if c not in header]
        if missing:
            raise InputError(f"{path}: missing required column(s): {', '.join(missing)}")
        rows = []
        for i, raw in enumerate(reader, start=2):  # line 1 is the header
            row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if k is not None}
            if not any(row.values()):
                continue  # blank line
            rows.append((i, row))
    return rows


def _positive_int(value: str, field_name: str) -> int:
    d = to_decimal(value, field_name)
    if d != d.to_integral_value():
        raise InputError(f"{field_name}: '{value}' must be a whole number")
    n = int(d)
    if n <= 0:
        raise InputError(f"{field_name}: '{value}' must be greater than zero")
    return n


def load_sales(path, catalog: Optional[Dict[str, dict]] = None, result: Optional[LoadResult] = None,
               source: Optional[str] = None) -> LoadResult:
    """Load the sales CSV, excluding duplicates, bad values and unknown SKUs."""
    result = result or LoadResult()
    source = source or str(path)
    seen_rows = set()
    seen_orders = {}
    for line, row in _read_csv(path, SALES_COLUMNS):
        key = tuple(row.get(c, "") for c in SALES_COLUMNS)
        if key in seen_rows:
            result.exclude(source, line, row, "duplicate_row", "identical to an earlier row (duplicate transaction)")
            continue
        seen_rows.add(key)
        oid = row["order_id"]
        if not oid:
            result.exclude(source, line, row, "invalid_value", "order_id is empty")
            continue
        if oid in seen_orders:
            result.exclude(source, line, row, "duplicate_order_id",
                           f"order_id '{oid}' already used on line {seen_orders[oid]} (duplicate transaction)")
            continue
        try:
            units = _positive_int(row["units"], "units")
            price = to_decimal(row["unit_price"], "unit_price")
            if price <= 0:
                raise InputError(f"unit_price: '{row['unit_price']}' must be greater than zero")
            date = parse_date(row["date"])
        except InputError as e:
            result.exclude(source, line, row, "invalid_value", str(e))
            continue
        if not row["campaign"]:
            result.exclude(source, line, row, "invalid_value", "campaign is empty")
            continue
        if catalog is not None and row["sku"] not in catalog:
            result.exclude(source, line, row, "unknown_sku", f"SKU '{row['sku']}' is not in the catalog")
            continue
        seen_orders[oid] = line
        result.sales.append(Sale(oid, row["sku"], row["campaign"], units, price, date, line))
    return result


def load_returns(path, result: LoadResult, source: Optional[str] = None) -> LoadResult:
    """Load the returns CSV. Must be called AFTER load_sales (returns reference sales by order_id)."""
    source = source or str(path)
    sales_by_order = {s.order_id: s for s in result.sales}
    returned_so_far: Dict[str, int] = {}
    seen_rows = set()
    seen_return_ids = {}
    for line, row in _read_csv(path, RETURNS_COLUMNS):
        key = tuple(sorted(row.items()))
        if key in seen_rows:
            result.exclude(source, line, row, "duplicate_row", "identical to an earlier return row (duplicate transaction)")
            continue
        seen_rows.add(key)
        rid = row.get("return_id", "")
        if rid:
            if rid in seen_return_ids:
                result.exclude(source, line, row, "duplicate_return_id",
                               f"return_id '{rid}' already used on line {seen_return_ids[rid]}")
                continue
            seen_return_ids[rid] = line
        try:
            units = _positive_int(row["units"], "units")
            date = parse_date(row["date"])
        except InputError as e:
            result.exclude(source, line, row, "invalid_value", str(e))
            continue
        sale = sales_by_order.get(row["order_id"])
        if sale is None:
            result.exclude(source, line, row, "no_matching_sale",
                           f"no valid sale with order_id '{row['order_id']}'")
            continue
        if row["sku"] and row["sku"] != sale.sku:
            result.exclude(source, line, row, "sku_mismatch",
                           f"return SKU '{row['sku']}' does not match the sale SKU '{sale.sku}'")
            continue
        if date < sale.date:
            result.exclude(source, line, row, "invalid_value", "return is dated before the sale")
            continue
        already = returned_so_far.get(sale.order_id, 0)
        if already + units > sale.units:
            result.exclude(source, line, row, "returns_exceed_units",
                           f"returning {units} would bring returns to {already + units}, but only {sale.units} were sold")
            continue
        returned_so_far[sale.order_id] = already + units
        result.returns.append(Return(sale.order_id, sale.sku, units, date, line, rid))
    return result


def returned_units_by_order(returns: List[Return]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for r in returns:
        out[r.order_id] = out.get(r.order_id, 0) + r.units
    return out


def reconcile(sales: List[Sale], returns: List[Return]) -> Dict[str, dict]:
    """Per-campaign totals: gross/returned/retained units, gross revenue, refunds, net revenue."""
    returned = returned_units_by_order(returns)
    out: Dict[str, dict] = {}
    for s in sales:
        c = out.setdefault(s.campaign, {
            "gross_units": 0, "returned_units": 0, "retained_units": 0,
            "gross_revenue": Decimal("0"), "refunds": Decimal("0"), "net_revenue": Decimal("0"),
            "orders": 0,
        })
        r = returned.get(s.order_id, 0)
        c["orders"] += 1
        c["gross_units"] += s.units
        c["returned_units"] += r
        c["retained_units"] += s.units - r
        c["gross_revenue"] += s.gross
        c["refunds"] += s.unit_price * r
        c["net_revenue"] += s.unit_price * (s.units - r)
    return dict(sorted(out.items()))
