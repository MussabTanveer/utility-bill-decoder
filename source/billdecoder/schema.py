"""Pydantic models.

RawBill is what the model returns: values as printed (amount strings keep commas and CR), so
code - not the model - does the normalisation. Level1 and BillFacts are the normalised records.
No model has a field for names, addresses or identifier numbers.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

Provider = Literal["KE", "LESCO", "IESCO"]
ChargeType = Literal["energy", "fixed", "fpa", "quarterly_adjustment", "surcharge", "meter_rent", "subsidy", "other"]
TaxType = Literal["gst", "electricity_duty", "income_tax", "municipal_tax", "other_tax"]

LEVEL1_KEYS = [
    "provider", "tariff", "sanctioned_load_kw", "bill_month", "reading_date", "issue_date", "due_date",
    "previous_reading", "current_reading", "units_consumed", "charges", "total_charges", "taxes",
    "total_taxes", "current_bill", "arrears", "payable_within_due_date", "payable_after_due_date",
]


# --- model output (as printed) ---------------------------------------------------------------

class RawLine(BaseModel):
    label: str = Field(description="The line's label as printed, in English (e.g. 'FCA :Feb-26', 'Subsidies').")
    type: str = Field(description="Charge or tax type from the allowed list.")
    amount: str = Field(description="Amount exactly as printed, keeping commas, minus signs and CR (e.g. '1,054.00', '38209CR').")


class RawHistoryRow(BaseModel):
    month: str = Field(description="History month as YYYY-MM.")
    units: Optional[str] = Field(None, description="Units as printed, or null if not printed.")
    bill_amount: Optional[str] = Field(None, description="Billed amount as printed, or null if not printed.")
    payment: Optional[str] = Field(None, description="Payment as printed, or null if blank or not printed.")


class RawRegister(BaseModel):
    label: Optional[str] = Field(None, description="Register label as printed (e.g. 'Energy - Off Peak', 'Import Energy Peak'), or null if unlabelled.")
    previous_reading: Optional[str] = None
    current_reading: Optional[str] = None
    units: Optional[str] = None


class RawNetMetering(BaseModel):
    labelled_net_metering: bool = Field(description="True if the bill prints a net-metering label, benefit or export/import registers.")
    evidence: list[str] = Field(default_factory=list, description="Short quotes of the printed evidence, e.g. 'NET METERING CONNECTION', 'Customer Type NM', 'Import Energy Peak'.")
    net_metering_benefit: Optional[str] = Field(None, description="Net metering benefit/credit amount as printed, if shown.")


class RawBill(BaseModel):
    readable: bool = Field(description="False if the image is not a readable K-Electric, LESCO or IESCO electricity bill.")
    unreadable_reason: Optional[str] = None
    provider: Optional[Provider] = None
    tariff: Optional[str] = Field(None, description="Tariff code exactly as printed.")
    sanctioned_load_kw: Optional[str] = None
    bill_month: Optional[str] = Field(None, description="YYYY-MM")
    reading_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    issue_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    due_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    previous_reading: Optional[str] = None
    current_reading: Optional[str] = None
    units_consumed: Optional[str] = None
    registers: list[RawRegister] = Field(default_factory=list, description="Every meter register row, when more than one is printed.")
    charges: list[RawLine] = Field(default_factory=list)
    total_charges: Optional[str] = None
    taxes: list[RawLine] = Field(default_factory=list)
    total_taxes: Optional[str] = None
    current_bill: Optional[str] = None
    arrears: Optional[str] = None
    payable_within_due_date: Optional[str] = None
    late_payment_amounts: list[str] = Field(default_factory=list, description="Every amount printed as payable after the due date.")
    late_payment_surcharges: list[str] = Field(default_factory=list, description="Late payment surcharge (LPS / L.P Surcharge) amounts as printed.")
    fpa_amount: Optional[str] = Field(None, description="Fuel price adjustment amount wherever it is printed (charges block, 'Total FPA' box, or the Urdu note).")
    fpa_month: Optional[str] = Field(None, description="YYYY-MM of the consumption month the FPA/FCA relates to.")
    energy_pct: Optional[str] = Field(None, description="Printed energy/net-charges percentage share, e.g. '83.39'.")
    tax_pct: Optional[str] = Field(None, description="Printed taxes percentage share, e.g. '16.61'.")
    history: list[RawHistoryRow] = Field(default_factory=list)
    net_metering: RawNetMetering
    notes: list[str] = Field(default_factory=list, description="Short non-identifying observations about ambiguous fields.")


# --- normalised records ---------------------------------------------------------------------

class Charge(BaseModel):
    type: ChargeType
    amount: float


class Tax(BaseModel):
    type: TaxType
    amount: float


class Level1(BaseModel):
    provider: Optional[Provider] = None
    tariff: Optional[str] = None
    sanctioned_load_kw: Optional[float] = None
    bill_month: Optional[str] = None
    reading_date: Optional[str] = None
    issue_date: Optional[str] = None
    due_date: Optional[str] = None
    previous_reading: Optional[float] = None
    current_reading: Optional[float] = None
    units_consumed: Optional[float] = None
    charges: list[Charge] = Field(default_factory=list)
    total_charges: Optional[float] = None
    taxes: list[Tax] = Field(default_factory=list)
    total_taxes: Optional[float] = None
    current_bill: Optional[float] = None
    arrears: Optional[float] = None
    payable_within_due_date: Optional[float] = None
    payable_after_due_date: Optional[float] = None

    def to_json_dict(self) -> dict[str, Any]:
        """Guide 5.1 shape: every key present, whole numbers written without a decimal point."""
        return _compact_numbers(self.model_dump())


class LineItem(BaseModel):
    section: Literal["charges", "taxes"]
    label: str
    type: str
    amount: float


class HistoryRow(BaseModel):
    month: str  # YYYY-MM
    units: Optional[float] = None
    bill_amount: Optional[float] = None
    payment: Optional[float] = None


class Register(BaseModel):
    label: Optional[str] = None
    previous_reading: Optional[float] = None
    current_reading: Optional[float] = None
    units: Optional[float] = None


class NetMetering(BaseModel):
    labelled_net_metering: bool = False
    evidence: list[str] = Field(default_factory=list)
    net_metering_benefit: Optional[float] = None
    registers: list[Register] = Field(default_factory=list)


class BillFacts(BaseModel):
    level1: Level1
    line_items: list[LineItem] = Field(default_factory=list)  # charges and taxes with printed labels
    history: list[HistoryRow] = Field(default_factory=list)
    fpa_amount: Optional[float] = None
    fpa_month: Optional[str] = None
    late_payment_amounts: list[float] = Field(default_factory=list)
    late_payment_surcharges: list[float] = Field(default_factory=list)
    energy_pct: Optional[float] = None
    tax_pct: Optional[float] = None
    net_metering: NetMetering = Field(default_factory=NetMetering)
    notes: list[str] = Field(default_factory=list)


def _compact_numbers(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _compact_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_compact_numbers(v) for v in value]
    return value


def raw_bill_json_schema() -> dict[str, Any]:
    """JSON schema for the model's structured output, with $refs inlined."""
    schema = RawBill.model_json_schema()
    defs = schema.pop("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs[node["$ref"].split("/")[-1]])
            return {k: inline(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [inline(v) for v in node]
        return node

    return inline(schema)
