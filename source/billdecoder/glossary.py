"""Plain-language explanations of bill line items in English and Urdu (design D12).

A fixed, hand-written glossary: no model call, so explanations cost no quota and cannot invent
figures. A line is matched by its printed label first (FCA, PHL, MUCT, ...), then by its type.
The only bill values filled in are ones already extracted (e.g. the FPA month).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .analytics import month_label
from .schema import BillFacts, ChargeType, LineItem, TaxType

URDU_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]


@dataclass(frozen=True)
class Entry:
    en: str
    ur: str


# Matched against the printed label (case-insensitive), most specific first.
BY_LABEL: list[tuple[str, Entry]] = [
    (r"gst\s+on\s+fpa|sales\s+tax\s+on\s+fpa", Entry(
        "Sales tax on the fuel price adjustment.",
        "فیول پرائس ایڈجسٹمنٹ پر سیلز ٹیکس۔")),
    (r"ed\s+on\s+fpa|duty\s+on\s+fpa", Entry(
        "Electricity duty on the fuel price adjustment.",
        "فیول پرائس ایڈجسٹمنٹ پر بجلی ڈیوٹی۔")),
    (r"\bf\.?\s?c\.?\s+surcharge|financing\s+cost", Entry(
        "Financing cost surcharge: a per-unit charge set by the government to cover the power sector's financing costs.",
        "فنانسنگ کاسٹ سرچارج: پاور سیکٹر کے مالیاتی اخراجات پورے کرنے کے لیے حکومت کی طرف سے فی یونٹ چارج۔")),
    (r"phl|additional\s+surcharge", Entry(
        "Additional surcharge, charged per unit, that goes towards paying off power sector debt (PHL: Power Holding Limited).",
        "پاور سیکٹر کے قرضے (پاور ہولڈنگ لمیٹڈ) کی ادائیگی کے لیے اضافی سرچارج، جو فی یونٹ لیا جاتا ہے۔")),
    (r"muct|kmc|municipal", Entry(
        "Municipal utility charges and taxes collected for the local government (KMC in Karachi).",
        "مقامی حکومت (کراچی میں کے ایم سی) کے لیے میونسپل یوٹیلٹی چارجز اور ٹیکس۔")),
    (r"tv\s*fee|ptv", Entry(
        "Pakistan Television licence fee collected with the electricity bill.",
        "بجلی کے بل کے ساتھ وصول کی جانے والی پی ٹی وی لائسنس فیس۔")),
    (r"extra\s+tax", Entry(
        "Extra sales tax charged to customers who are not registered for sales tax.",
        "سیلز ٹیکس میں رجسٹرڈ نہ ہونے والے صارفین پر اضافی سیلز ٹیکس۔")),
    (r"further\s+tax", Entry(
        "Further sales tax, charged in some cases on top of the normal sales tax.",
        "بعض صورتوں میں عام سیلز ٹیکس کے علاوہ مزید سیلز ٹیکس۔")),
    (r"off[\s-]?peak", Entry(
        "The cost of units used outside peak hours, which are cheaper per unit.",
        "آف پیک اوقات میں استعمال ہونے والے یونٹس کی قیمت، جو فی یونٹ سستے ہوتے ہیں۔")),
    (r"\bpeak\b", Entry(
        "The cost of units used during peak hours (evenings), which cost more per unit.",
        "پیک اوقات (شام) میں استعمال ہونے والے یونٹس کی قیمت، جو فی یونٹ مہنگے ہوتے ہیں۔")),
    (r"total\s+electricity\s+charges|cost\s+of\s+electricity", Entry(
        "The cost of the electricity you used this month, before subsidies and taxes.",
        "سبسڈی اور ٹیکسوں سے پہلے اس مہینے استعمال ہونے والی بجلی کی قیمت۔")),
]

BY_TYPE: dict[str, Entry] = {
    "energy": Entry(
        "The cost of the electricity units you used this month, charged at the tariff rate for your consumption slab.",
        "اس مہینے استعمال ہونے والے بجلی کے یونٹس کی قیمت، جو آپ کے سلیب کے ٹیرف ریٹ کے مطابق لگائی جاتی ہے۔"),
    "fixed": Entry(
        "A fixed monthly charge based on your sanctioned load, payable even if you use few units.",
        "منظور شدہ لوڈ کی بنیاد پر ماہانہ مقررہ چارج، جو کم یونٹس استعمال کرنے پر بھی لگتا ہے۔"),
    "fpa": Entry(
        "Fuel price adjustment: the difference between the fuel cost assumed in the tariff and the actual cost of "
        "fuel used to generate electricity{month_en}, charged per unit.",
        "فیول پرائس ایڈجسٹمنٹ: ٹیرف میں فرض کی گئی ایندھن کی قیمت اور{month_ur} بجلی بنانے میں استعمال ہونے والے "
        "ایندھن کی اصل قیمت کا فرق، جو فی یونٹ وصول کیا جاتا ہے۔"),
    "quarterly_adjustment": Entry(
        "Quarterly tariff adjustment set by the regulator (NEPRA) to correct the tariff for the previous quarter's "
        "costs. It can be a charge or a credit.",
        "ریگولیٹر (نیپرا) کی طرف سے سہ ماہی ٹیرف ایڈجسٹمنٹ، جو پچھلی سہ ماہی کی لاگت کے مطابق ٹیرف درست کرتی ہے۔ "
        "یہ چارج بھی ہو سکتی ہے اور رعایت بھی۔"),
    "surcharge": Entry(
        "A surcharge added to the bill on top of the energy charges.",
        "بجلی کے چارجز کے علاوہ بل میں شامل کیا گیا اضافی سرچارج۔"),
    "meter_rent": Entry(
        "Monthly rent for the meter or service connection.",
        "میٹر یا سروس کنکشن کا ماہانہ کرایہ۔"),
    "subsidy": Entry(
        "A government subsidy or relief that reduces your bill, shown as a credit.",
        "حکومت کی طرف سے سبسڈی یا ریلیف جو آپ کا بل کم کرتا ہے، اور رعایت کے طور پر دکھایا جاتا ہے۔"),
    "other": Entry(
        "Another charge printed in the charges section of the bill.",
        "بل کے چارجز والے حصے میں درج ایک اور چارج۔"),
    "gst": Entry(
        "General sales tax charged by the federal government on the electricity charges.",
        "بجلی کے چارجز پر وفاقی حکومت کا جنرل سیلز ٹیکس۔"),
    "electricity_duty": Entry(
        "Electricity duty charged by the provincial government on the electricity charges.",
        "بجلی کے چارجز پر صوبائی حکومت کی بجلی ڈیوٹی۔"),
    "income_tax": Entry(
        "Advance income tax collected with the bill; it usually depends on the bill amount and whether you are a tax filer.",
        "بل کے ساتھ وصول کیا جانے والا ایڈوانس انکم ٹیکس؛ یہ عموماً بل کی رقم اور آپ کے ٹیکس فائلر ہونے یا نہ ہونے پر منحصر ہوتا ہے۔"),
    "municipal_tax": Entry(
        "Municipal or local government charges collected with the bill.",
        "بل کے ساتھ وصول کیے جانے والے میونسپل یا مقامی حکومت کے چارجز۔"),
    "other_tax": Entry(
        "Another tax or government charge, such as extra tax, further tax or the TV fee.",
        "کوئی اور ٹیکس یا سرکاری چارج، جیسے ایکسٹرا ٹیکس، فردر ٹیکس یا ٹی وی فیس۔"),
}

COMBINED_TAXES = Entry(
    "This bill prints only the total of all taxes (such as sales tax and electricity duty), not each tax separately.",
    "اس بل میں تمام ٹیکسوں (جیسے سیلز ٹیکس اور بجلی ڈیوٹی) کی صرف کل رقم درج ہے، ہر ٹیکس الگ سے نہیں۔")


def entry_for(item: LineItem) -> Entry:
    for pattern, entry in BY_LABEL:
        if re.search(pattern, item.label, flags=re.IGNORECASE):
            return entry
    return BY_TYPE.get(item.type, BY_TYPE["other_tax" if item.section == "taxes" else "other"])


def _fill(text: str, facts: BillFacts, lang: str) -> str:
    month = facts.fpa_month
    if lang == "en":
        return text.replace("{month_en}", f" in {month_label(month)}" if month else "")
    if month:
        y, m = month.split("-")
        return text.replace("{month_ur}", f" {URDU_MONTHS[int(m) - 1]} {y} میں")
    return text.replace("{month_ur}", "")


def explain(item: LineItem, facts: BillFacts, lang: str = "en") -> str:
    entry = entry_for(item)
    return _fill(entry.en if lang == "en" else entry.ur, facts, lang)


def explained_lines(facts: BillFacts, lang: str = "en") -> list[dict]:
    """One row per charge/tax line, plus a row for a combined tax amount when no tax lines are printed."""
    rows = [{"section": i.section, "label": i.label, "type": i.type, "amount": i.amount,
             "explanation": explain(i, facts, lang)} for i in facts.line_items]
    if not any(i.section == "taxes" for i in facts.line_items) and facts.level1.total_taxes is not None:
        rows.append({"section": "taxes", "label": "Taxes (combined)", "type": "combined", "amount": facts.level1.total_taxes,
                     "explanation": COMBINED_TAXES.en if lang == "en" else COMBINED_TAXES.ur})
    return rows


def missing_types() -> list[str]:
    """Guide 5.4 types without both an English and an Urdu entry (should be empty)."""
    from typing import get_args
    types = list(get_args(ChargeType)) + list(get_args(TaxType))
    return [t for t in types if t not in BY_TYPE or not BY_TYPE[t].en or not BY_TYPE[t].ur]


def explanation_for_label(label: str, section: str = "charges", type_: str = "other",
                          facts: Optional[BillFacts] = None, lang: str = "en") -> str:
    item = LineItem(section=section, label=label, type=type_, amount=0)
    return explain(item, facts or BillFacts(level1={}), lang)
