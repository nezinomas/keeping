import json
from datetime import date

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import field_errors
from ...services.model_services import DebtModelService, DebtReturnModelService
from ..helpers import (
    BORROW,
    CANT_CLOSE,
    DEBT_FACTORIES,
    DEBT_TYPES,
    FIGURE,
    FOLDED_FIGURE,
    LEND,
    NAME_AND_LABEL,
    RETURN_FACTORIES,
    RETURN_TAB_PATHS,
    TAB_PATHS,
    figure_cells,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


@pytest.mark.parametrize(
    "returned, closed, cells",
    [
        pytest.param(
            0,
            False,
            [(FOLDED_FIGURE, "empty", NOTHING), (FIGURE, "", "10,00")],
            id="nothing",
        ),
        pytest.param(
            10_00,
            True,
            [(FOLDED_FIGURE, "", "10,00"), (FIGURE, "empty", NOTHING)],
            id="closed",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_debts_row_draws_its_figures(
    client_logged, debt_type, returned, closed, cells
):
    DEBT_FACTORIES[debt_type](price=10_00, returned=returned, closed=closed)

    content = client_logged.get(TAB_PATHS[debt_type]).content.decode("utf-8")

    assert figure_cells(content) == [(FOLDED_FIGURE, "", "10,00"), *cells]


@pytest.mark.parametrize(
    "paths", [TAB_PATHS, RETURN_TAB_PATHS], ids=["debts", "returns"]
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_closed_debt_is_labelled_beside_its_name_and_by_nothing_else(
    client_logged, debt_type, paths
):
    for name, closed in (("Open name", False), ("Shut name", True)):
        debt = DEBT_FACTORIES[debt_type](name=name, closed=closed)
        RETURN_FACTORIES[debt_type](debt=debt)

    content = client_logged.get(paths[debt_type]).content.decode("utf-8")

    assert (
        sorted(NAME_AND_LABEL.findall(content)),
        ">Uždaryta</th>" in content,
        "bi-check-circle-fill" in content,
        "data-tip" in content,
    ) == ([("Open name", ""), ("Shut name", "Grąžinta")], False, False, False)


def _post_debt(client, user, debt_type, posted):
    data = {**posted, "name": "AAA"}
    client.post(reverse("debts:new", kwargs={"debt_type": debt_type}), data)
    saved = DebtModelService(user, debt_type).items().get()
    return saved, (saved.debt_type, saved.name, saved.returned, saved.closed)


def _post_return(client, user, debt_type, posted):
    debt = DEBT_FACTORIES[debt_type](name="Jonas", date=date(1999, 1, 1), price=200_00)
    data = {**posted, "debt": debt.pk}
    client.post(reverse("debts:return_new", kwargs={"debt_type": debt_type}), data)
    saved = DebtReturnModelService(user, debt_type).items().get()
    return saved, (saved.debt.debt_type, saved.debt.name)


@pytest.mark.parametrize(
    "post, held",
    [
        pytest.param(_post_debt, ("AAA", 0, False), id="debt"),
        pytest.param(_post_return, ("Jonas",), id="return"),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_save_stores_the_record(main_user, client_logged, debt_type, post, held):
    # a decimal comma, as a Lithuanian keyboard sends it
    posted = {
        "date": "1999-01-03",
        "price": "12,1",
        "account": AccountFactory(title="Kasa").pk,
        "remark": "Rm",
    }

    saved, debt = post(client_logged, main_user, debt_type, posted)

    assert (saved.date, saved.account.title, saved.price, saved.remark, debt) == (
        date(1999, 1, 3),
        "Kasa",
        12_10,
        "Rm",
        (debt_type, *held),
    )


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
@pytest.mark.parametrize(
    "existing",
    [
        pytest.param({}, id="renamed"),
        pytest.param({"name": "XXX"}, id="name_kept"),
    ],
)
def test_debt_update(main_user, client_logged, debt_type, existing):
    # Closed before, at another price and account than the posted ones: both posts have
    # a change to make
    e = DEBT_FACTORIES[debt_type](
        **existing,
        price=5_00,
        returned=5_00,
        closed=True,
        account=AccountFactory(title="Kasa"),
    )
    a = AccountFactory(title="AAA")

    data = {
        "name": "XXX",
        "price": "6",
        "date": "1999-12-31",
        "remark": "Pastaba",
        "account": a.pk,
        "closed": False,
    }
    url = reverse("debts:update", kwargs={"pk": e.pk, "debt_type": debt_type})
    client_logged.post(url, data)

    actual = DebtModelService(main_user, debt_type).items().get()
    assert actual.name == "XXX"
    assert actual.date == date(1999, 12, 31)
    assert actual.price == 6_00
    assert actual.account.title == "AAA"
    assert actual.remark == "Pastaba"
    assert not actual.closed


def _saved_row(user, debt):
    rows = DebtModelService(user, debt.debt_type).items()
    return rows.filter(pk=debt.pk).values().get()


def _debt_not_yet_returned(debt_type):
    return DEBT_FACTORIES[debt_type](name="XXX", price=5)


def _closed_debt_beside_its_name(debt_type):
    DEBT_FACTORIES[debt_type](name="XXX")
    return DEBT_FACTORIES[debt_type](
        name="XXX", price=5_00, returned=5_00, closed=True, remark="Old"
    )


def _debt_with_returns(debt_type, saved_on):
    debt = DEBT_FACTORIES[debt_type](name="XXX", date=saved_on, price=5_00)
    for day in (9, 4):
        RETURN_FACTORIES[debt_type](debt=debt, date=date(1999, 1, day))
    return debt


def _debt_before_its_returns(debt_type):
    return _debt_with_returns(debt_type, date(1999, 1, 1))


def _debt_saved_after_its_first_return(debt_type):
    return _debt_with_returns(debt_type, date(1999, 1, 5))


AFTER_A_RETURN = ("date", "Data yra vėlesnė nei pirmojo grąžinimo data.")


@pytest.mark.parametrize(
    "debt_type, saved, posted, error",
    [
        (
            BORROW,
            _debt_not_yet_returned,
            {"closed": True},
            ("closed", CANT_CLOSE),
        ),
        (
            BORROW,
            _closed_debt_beside_its_name,
            {},
            ("name", "Vardas turi būti unikalus."),
        ),
        (LEND, _debt_before_its_returns, {}, AFTER_A_RETURN),
        (BORROW, _debt_before_its_returns, {}, AFTER_A_RETURN),
        (LEND, _debt_saved_after_its_first_return, {}, AFTER_A_RETURN),
    ],
    ids=[
        "closed_before_it_is_returned",
        "reopened_beside_its_name",
        "lend_moved_after_its_first_return",
        "borrow_moved_after_its_first_return",
        "saved_after_its_first_return_before",
    ],
)
def test_a_refused_edit_leaves_the_debt_as_it_was(
    main_user, client_logged, debt_type, saved, posted, error
):
    debt = saved(debt_type)
    before = _saved_row(main_user, debt)

    data = {
        "name": "XXX",
        "price": "6",
        "date": "1999-01-05",
        "remark": "New",
        "account": AccountFactory(title="AAA").pk,
    }
    response = client_logged.post(_debt_update(debt), data | posted)

    assert _saved_row(main_user, debt) == before
    assert field_errors(response.content.decode()) == [error]


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_debt_dated_on_its_first_returns_day_saves(
    main_user, client_logged, debt_type
):
    debt = DEBT_FACTORIES[debt_type](name="Jonas", price=5_00)
    RETURN_FACTORIES[debt_type](debt=debt, date=date(1999, 1, 4))
    # another Debt's earlier Return does not hold this one
    other = DEBT_FACTORIES[debt_type](name="Petras")
    RETURN_FACTORIES[debt_type](debt=other, date=date(1999, 1, 2))

    data = _debt_data(debt) | {"date": "1999-01-04"}
    client_logged.post(_debt_update(debt), data)

    assert _saved_row(main_user, debt)["date"] == date(1999, 1, 4)


def _debt_new(debt):
    return reverse("debts:new", kwargs={"debt_type": debt.debt_type})


def _debt_update(debt):
    return reverse("debts:update", kwargs={"pk": debt.pk, "debt_type": debt.debt_type})


def _debt_delete(debt):
    return reverse("debts:delete", kwargs={"pk": debt.pk, "debt_type": debt.debt_type})


def _return_new(debt):
    return reverse("debts:return_new", kwargs={"debt_type": debt.debt_type})


def _a_return_of(debt):
    obj = RETURN_FACTORIES[debt.debt_type](debt=debt)
    return {"pk": obj.pk, "debt_type": debt.debt_type}


def _return_update(debt):
    return reverse("debts:return_update", kwargs=_a_return_of(debt))


def _return_delete(debt):
    return reverse("debts:return_delete", kwargs=_a_return_of(debt))


def _debt_data(debt):
    return {
        "date": "1999-01-01",
        "name": "New name",
        "price": "1",
        "account": debt.account.pk,
    }


def _return_data(debt):
    return {
        "date": "1999-01-02",
        "price": "1",
        "account": debt.account.pk,
        "debt": debt.pk,
    }


SAVES = [
    pytest.param(_debt_new, _debt_data, TAB_PATHS, id="debt_new"),
    pytest.param(_debt_update, _debt_data, TAB_PATHS, id="debt_update"),
    pytest.param(_return_new, _return_data, RETURN_TAB_PATHS, id="return_new"),
    pytest.param(_return_update, _return_data, RETURN_TAB_PATHS, id="return_update"),
]
DELETES = [
    pytest.param(_debt_delete, _debt_data, id="debt_delete"),
    pytest.param(_return_delete, _return_data, id="return_delete"),
]
FORMS = [pytest.param(*row.values[:2], id=row.id) for row in [*SAVES, *DELETES]]


@pytest.mark.parametrize("url_of, data_of", FORMS)
def test_a_form_fires_reload(client_logged, url_of, data_of):
    debt = DEBT_FACTORIES[LEND](date=date(1999, 1, 1))

    response = client_logged.post(
        url_of(debt), data_of(debt), headers={"HX-Request": "true"}
    )

    assert response.status_code == 204
    assert json.loads(response.headers.get("HX-Trigger", "null")) == {"reload": {}}


@pytest.mark.parametrize("url_of, data_of, paths", SAVES)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_a_save_without_htmx_lands_on_its_tab(
    client_logged, debt_type, url_of, data_of, paths
):
    debt = DEBT_FACTORIES[debt_type]()

    response = client_logged.post(url_of(debt), data_of(debt))

    assert response.status_code == 302
    assert response.url == paths[debt_type]
