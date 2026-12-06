import copy

from tests.eval_level1 import compare, load_fixtures


def test_harness_detects_mismatches():
    expected = load_fixtures()["KESC_0008"]
    predicted = copy.deepcopy(expected)
    predicted["current_bill"] = 3430.25
    predicted["charges"][0]["type"] = "other"
    predicted["arrears"] = None
    del predicted["due_date"]
    assert set(compare(expected, predicted)) == {"current_bill", "charges", "arrears", "due_date"}


def test_charge_order_does_not_matter_and_int_equals_float():
    expected = load_fixtures()["KESC_0008"]
    predicted = copy.deepcopy(expected)
    predicted["charges"].reverse()
    predicted["total_charges"] = float(predicted["total_charges"])
    assert compare(expected, predicted) == {}
