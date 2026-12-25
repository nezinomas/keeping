# a line's fields a kept row must fill, in the row's order
REQUIRED_FIELDS = (
    "title",
    "amount",
    "price",
    "expense_type",
    "expense_name",
    "keyword",
)


def line_data(**overrides):
    return {
        "title": "Naturalus jogurtas VILVI",
        "amount": "1",
        "price": "5,00",
        "expense_type": "",
        "expense_name": "",
        "keyword": "",
        "skip": "",
        "is_deposit": "",
    } | overrides


def row_data(index, **overrides):
    return {
        f"form-{index}-{key}": value for key, value in line_data(**overrides).items()
    }


def management_data(total):
    return {
        "form-TOTAL_FORMS": str(total),
        "form-INITIAL_FORMS": "0",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
    }
