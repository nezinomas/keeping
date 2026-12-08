import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ...core.tests.utils import (
    clean_content,
    closed_fold,
    field_errors,
    field_value,
    hook,
    lead_link,
)
from .. import models
from .factories import Pension, PensionFactory, PensionTypeFactory

pytestmark = pytest.mark.django_db


@time_machine.travel("2000-03-04")
def test_pensions_load_form(client_logged, main_user):
    main_user.year = 1999
    main_user.save()
    url = reverse("pensions:new")

    response = client_logged.get(url)
    actual = response.content.decode()

    assert f'hx-post="{url}"' in actual
    assert 'name="date" value="1999-03-04"' in actual


def test_pensions_save(client_logged):
    i = PensionTypeFactory(title="Fondas A")

    data = {"date": "1999-01-01", "price": "0.01", "fee": "0.01", "pension_type": i.pk}

    url = reverse("pensions:new")
    client_logged.post(url, data, follow=True)
    actual = Pension.objects.get()

    assert actual.date == date(1999, 1, 1)
    assert actual.price == 1
    assert actual.fee == 1
    assert actual.pension_type.title == "Fondas A"


@pytest.mark.parametrize(
    "url, data, errors, model",
    [
        pytest.param(
            "/pensions/new/",
            {"date": "x", "price": "x", "pension_type": "x"},
            [
                ("date", "Įveskite tinkamą datą."),
                (
                    "pension_type",
                    "Pasirinkite tinkamą reikšmę. Parinkta reikšmė nėra galima.",
                ),
                ("price", "Įveskite skaičių."),
                ("price", "Laukeliai `Suma` ir `Mokestis` abu negali būti tušti."),
                ("fee", "Laukeliai `Suma` ir `Mokestis` abu negali būti tušti."),
            ],
            models.Pension,
            id="pension",
        ),
        pytest.param(
            "/pensions/type/new/",
            {"title": ""},
            [("title", "Šis laukas yra privalomas.")],
            models.PensionType,
            id="pension_type",
        ),
    ],
)
def test_invalid_data_is_refused_with_its_errors(
    client_logged, url, data, errors, model
):
    response = client_logged.post(url, data)

    assert (field_errors(response.content.decode()), model.objects.count()) == (
        errors,
        0,
    )


def test_pensions_load_update_load_form(client_logged):
    obj = PensionFactory()

    url = reverse("pensions:update", kwargs={"pk": obj.pk})
    response = client_logged.get(url)
    actual = clean_content(response.content.decode("utf-8"))

    assert f'hx-post="{url}"' in actual
    assert "Atnaujinti ir uždaryti</button>" in actual


# a stored zero shows as an empty field
@pytest.mark.parametrize(
    "price, fee, expected_price, expected_fee",
    [(1, 1, "0.01", "0.01"), (1, 0, "0.01", ""), (0, 1, "", "0.01")],
    ids=["both", "no_fee", "no_price"],
)
def test_pensions_load_update_form_field_values(
    client_logged, price, fee, expected_price, expected_fee
):
    obj = PensionFactory(
        date=date(1999, 1, 3),
        price=price,
        fee=fee,
        remark="Pastaba",
        pension_type=PensionTypeFactory(title="Fondas A"),
    )

    url = reverse("pensions:update", kwargs={"pk": obj.pk})
    content = client_logged.get(url).content.decode()

    selected = rf'<option value="{obj.pension_type.pk}" selected>Fondas A</option>'
    assert (
        field_value(content, "date"),
        field_value(content, "price"),
        field_value(content, "fee"),
        bool(re.search(selected, content)),
        bool(re.search(r'<textarea name="remark"[^>]*>\s*Pastaba</textarea>', content)),
    ) == ("1999-01-03", expected_price, expected_fee, True, True)


# a listed row's date: its Lead cell's edit link
LISTED_DATE = lead_link("main__date")


def _update_pension(client, posted):
    """A pension updated to `posted`: (its pk, the page the update answers)."""
    pension = PensionFactory()
    data = {
        "price": "0.01",
        "fee": "0.02",
        "date": posted,
        "remark": "Pastaba",
        "pension_type": pension.pension_type.pk,
    }
    url = reverse("pensions:update", kwargs={"pk": pension.pk})
    response = client.post(url, data, follow=True)
    return pension.pk, response.content.decode()


@pytest.mark.parametrize("posted", ["1999-12-31", "2010-12-31"])
def test_an_updated_pension_stores_what_was_posted(client_logged, posted):
    pk, _ = _update_pension(client_logged, posted)

    stored = Pension.objects.filter(pk=pk).values_list("date", "price", "fee", "remark")
    assert list(stored) == [(date.fromisoformat(posted), 1, 2, "Pastaba")]


@pytest.mark.parametrize(
    "posted, listed",
    [
        pytest.param("1999-12-31", ["1999-12-31"], id="same_year"),
        pytest.param("2010-12-31", [], id="to_another_year"),
    ],
)
def test_an_updated_pension_is_listed_only_in_its_year(client_logged, posted, listed):
    _, content = _update_pension(client_logged, posted)

    assert re.findall(LISTED_DATE, content) == listed


def test_view_pensions_delete_load_form(client_logged):
    p = PensionFactory(
        date=date(1999, 1, 3), pension_type=PensionTypeFactory(title="Fondas A")
    )

    url = reverse("pensions:delete", kwargs={"pk": p.pk})
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert f'hx-post="{url}"' in actual
    assert '<form method="POST"' in actual
    assert "Ar tikrai norite ištrinti: <strong>1999-01-03: Fondas A</strong>?" in actual


def test_view_pensions_delete(client_logged):
    p = PensionFactory()

    url = reverse("pensions:delete", kwargs={"pk": p.pk})

    client_logged.post(url, follow=True)

    assert models.Pension.objects.all().count() == 0


def _other_journals_pension(journal):
    return PensionFactory(
        pension_type=PensionTypeFactory(title="yyy", journal=journal), price=666
    )


def _other_journals_fund(journal):
    return PensionTypeFactory(title="yyy", journal=journal)


@pytest.mark.parametrize(
    "url_name, other_row",
    [
        pytest.param("pensions:update", _other_journals_pension, id="update"),
        pytest.param("pensions:delete", _other_journals_pension, id="delete"),
        pytest.param("pensions:type_update", _other_journals_fund, id="type_update"),
    ],
)
def test_a_form_does_not_load_another_journals_row(
    client_logged, second_user, url_name, other_row
):
    PensionFactory(pension_type=PensionTypeFactory(title="xxx"))
    other = other_row(second_user.journal)

    response = client_logged.get(reverse(url_name, kwargs={"pk": other.pk}))

    assert response.status_code == 404


def test_pensions_delete_other_journal_post_form(client_logged, second_user):
    it2 = PensionTypeFactory(title="yyy", journal=second_user.journal)
    i2 = PensionFactory(pension_type=it2, price=666)

    url = reverse("pensions:delete", kwargs={"pk": i2.pk})
    client_logged.post(url)

    assert Pension.objects.all().count() == 1


# the update renames a fund of its own, so either save leaves one fund
PENSION_FUND_SAVES = [
    pytest.param(lambda: reverse("pensions:type_new"), id="new"),
    pytest.param(
        lambda: reverse(
            "pensions:type_update", kwargs={"pk": PensionTypeFactory(title="XXX").pk}
        ),
        id="update",
    ),
]


@pytest.mark.parametrize("url_of", PENSION_FUND_SAVES)
def test_a_pension_fund_save_lands_on_its_tab_drawing_it(client_logged, url_of):
    response = client_logged.post(url_of(), {"title": "TTT"}, follow=True)

    assert response.redirect_chain == [("/savings/pension-funds/", 302)]
    assert closed_fold(response.content.decode(), "Uždaryti fondai") == [
        ("", [(("main__name",), "Fondas")], [("TTT", False, "")])
    ]


@pytest.mark.parametrize(
    "url_of",
    [
        pytest.param(lambda: reverse("pensions:type_new"), id="new"),
        pytest.param(
            lambda: reverse(
                "pensions:type_update", kwargs={"pk": PensionTypeFactory().pk}
            ),
            id="update",
        ),
    ],
)
def test_a_pension_fund_form_names_a_pension_fund(client_logged, url_of):
    url = url_of()

    actual = client_logged.get(url).content.decode("utf-8")

    assert f'hx-post="{url}"' in actual
    assert re.search(rf"<h5 {hook('modal-title')}>II pakopos fondas</h5>", actual)
