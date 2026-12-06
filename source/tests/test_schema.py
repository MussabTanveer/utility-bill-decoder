import json
import re

from billdecoder.schema import LEVEL1_KEYS, BillFacts, Level1, RawBill, raw_bill_json_schema

IDENTIFIER_WORDS = re.compile(
    r"(^|_)(name|address|cnic|ntn|account|reference|consumer|contract|invoice|dispatch|payment_id|meter_no|meter_number)(_|$)"
)


def all_field_names(model) -> set[str]:
    names = set()
    for name, field in model.model_fields.items():
        names.add(name)
        ann = field.annotation
        for arg in getattr(ann, "__args__", ()) or (ann,):
            if isinstance(arg, type) and hasattr(arg, "model_fields"):
                names |= all_field_names(arg)
    return names


def test_level1_dump_has_all_keys_in_guide_order():
    dumped = Level1().to_json_dict()
    assert list(dumped) == LEVEL1_KEYS
    assert len(dumped) == 18
    assert dumped["charges"] == [] and dumped["taxes"] == [] and dumped["arrears"] is None


def test_whole_numbers_compact():
    l1 = Level1(sanctioned_load_kw=3.0, current_bill=3430.24, charges=[{"type": "fixed", "amount": 900.0}])
    text = json.dumps(l1.to_json_dict(), separators=(",", ":"))
    assert '"sanctioned_load_kw":3,' in text and '"current_bill":3430.24' in text and '"amount":900}' in text


def test_no_identifier_fields_in_any_model():
    for model in (RawBill, BillFacts, Level1):
        offenders = [n for n in all_field_names(model) if IDENTIFIER_WORDS.search(n)]
        assert offenders == [], f"{model.__name__} has identifier-like fields: {offenders}"


def test_model_schema_is_inlined():
    schema = raw_bill_json_schema()
    assert "$defs" not in json.dumps(schema) and "$ref" not in json.dumps(schema)
    assert "history" in schema["properties"]
