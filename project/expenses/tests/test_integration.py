from datetime import date, timedelta
from urllib.parse import urlparse

import pytest
import time_machine
from django.conf import settings
from django.urls import reverse
from parameterized import parameterized

from ...accounts.models import Account
from ...accounts.tests.factories import AccountFactory
from ...core.lib.money_cells import NOTHING
from ...core.tests.browser import (
    CHART_ARRIVALS,
    FAILED_POSTS,
    TOOLTIP_ON_THE_FIRST,
    TOOLTIP_SPAN,
    TOP_IS_SEEN,
    Browser,
)
from ...core.tests.utils import (
    ENTER_THE_PRICE,
    MONEY_TOO_LARGE,
    PRICE_NOT_ADDED,
    REQUIRED,
    STALE,
    TWO_DECIMALS,
    UNSURE,
)
from ...journals.models import Journal
from ..models import Expense, ExpenseName
from .factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory
from .receipts.pdfs import FIXTURES

pytestmark = pytest.mark.django_db

# expense_list.html's cells
COLUMNS = (
    "date",
    "type",
    "name",
    "quantity",
    "price",
    "remark",
    "attachment",
    "account",
)


# counts in `window.draws` each chart drawn from here on
COUNT_CHART_LOADS = (
    "window.draws = 0;"
    " Highcharts.addEvent(Highcharts.Chart, 'load', () => window.draws++);"
)


# the id of the dialog an element is drawn in
DIALOG_AROUND = "element => element.closest('dialog')?.id"


IMAGE = '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300"></svg>'


# each day of an open date picker as "year month day"
DAYS_IN_FULL = """days => days.map(day => {
    const month = day.closest('.month-item');
    const read = part => month.querySelector(`.month-item-${part}`).textContent;
    return `${read('year')} ${read('name')} ${day.textContent}`;
})"""


# what each Tab's content alone draws
TAB_HOOKS = {"data": "#search-form", "types": ".sorted-table"}


@pytest.mark.webtest
class Expenses(Browser):
    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert (
            self.overview_charts_drawn(
                self._index_path(), "chart-months-container", tabs
            )
            == 1
        )

    # the month chart's money axis reads from 100 in thousands, below it whole (L15)
    @parameterized.expand(
        [
            ("thousands", 300000, ["0", "1,0k", "2,0k", "3,0k", "4,0k"]),
            ("under_a_hundred", 8000, ["0", "50", "0,1k"]),
            # Highcharts' step of 50 past 100 would print 150 and 200 alike (Q358)
            ("past_a_hundred", 15000, ["0", "0,1k", "0,2k"]),
        ]
    )
    def test_the_month_chart_axis_reads_thousands(self, _, price, expected):
        ExpenseFactory(price=price)
        self.open(self._index_path())

        assert self.y_axis_labels("chart-months-container") == expected

    # its tooltip keeps the cents (user, 2026-11-29), suffixed as paperEuros (Q367)
    def test_the_month_chart_tooltip_reads_a_sum_in_cents(self):
        ExpenseFactory(date=date(1999, 1, 1), price=123456)
        self.open(self._index_path())

        assert self.read_chart(
            "chart-months-container",
            f"{TOOLTIP_ON_THE_FIRST}"
            " const text = c.tooltip.label.text.element;"
            " return [text.checkVisibility(),"
            " text.innerText.split('\\n').filter(Boolean).at(-1)];",
        ) == [True, "● 1999: 1.234,56€"]

    def _index_path(self):
        return reverse("expenses:index")

    def _data_path(self):
        return reverse("expenses:tab_data", args=[date.today().month])

    def _open_add_expense(self, path):
        self.open(path)
        self._press_add_expense()

    def _add_pill(self):
        return self.page.locator(
            f'.quick-add__bar .quick-add__pill[hx-get="{reverse("expenses:new")}"]'
        )

    def _press_the_add_pill(self):
        self._add_pill().click()

    def _press_add_expense(self):
        self._press_the_add_pill()
        self.wait_until_idle()

    def _open_an_insert_form(self):
        self._open_add_expense(self._data_path())

    def _press_escape(self):
        self.page.keyboard.press("Escape")

    def _do_nothing(self):
        pass

    def _select(self, expense_type, expense_name, account):
        self._select_by_pk("expense_type", expense_type)
        # the type's names arrive over htmx: select_option waits for the name's option
        self._select_by_pk("expense_name", expense_name)
        self._select_by_pk("account", account)

    def _select_by_pk(self, field, instance):
        self.page.locator(f"#id_{field}").select_option(value=f"{instance.pk}")

    def _fill_selects(self):
        account = AccountFactory(title="Kasa")
        expense_type = ExpenseTypeFactory(title="Maistas")
        expense_name = ExpenseNameFactory(title="Pienas", parent=expense_type)

        self._open_add_expense(self._data_path())
        self._select(expense_type, expense_name, account)

    def _open_update_form(self):
        self.open(self._data_path())
        self._press_edit()

    def _press_edit(self):
        # the first row's
        self.page.locator(".lead-cell__link").first.click()
        self.wait_until_idle()

    def _press_close_submit(self):
        self.page.locator("#_close").click()
        self.wait_until_idle()

    def _feedback(self, field):
        # the field's wrapper holds it
        return self.page.locator(f"div:has(#id_{field}) > .invalid-feedback")

    def _add_to_the_price(self, total):
        self.page.locator("#id_total_sum").fill(total)
        self.page.locator("#add_price").click()

    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_in_the_sum_saves_it_as_the_expenses_price(self):
        self._fill_selects()

        price = self.page.locator("#id_total_sum")
        price.fill("123.45")
        price.press("Enter")

        self.page.locator("#id_quantity").press("Enter")
        self.wait_until_idle()
        forms = self.page.locator("#mainModal .modal-form").count()

        self._press_escape()
        self.wait_until_idle()

        [expense] = self.listed_rows(COLUMNS)
        assert (forms, expense["type"], expense["name"], expense["price"]) == (
            1,
            "Maistas",
            "Pienas",
            "123,45",
        )

    def _sum_read(self):
        """The box's text, its marks as invalid, the price, the errors a user sees."""
        box = self.page.locator("#id_total_sum")
        errors = self.page.locator(".item-price + .invalid-feedback").all()
        marks = (
            "is-invalid" in box.get_attribute("class").split(),
            box.get_attribute("aria-invalid") == "true",
        )
        return (
            box.input_value(),
            marks,
            self.page.locator("#id_price").input_value(),
            [error.inner_text() for error in errors if error.is_visible()],
        )

    def test_an_unreadable_sum_stays_in_its_box(self):
        self._open_add_expense(self._index_path())
        self._add_to_the_price("5")

        read = []
        for text in ("1.500,50", "-5/0", "5//3", "abc", "3x2,50", "5;3", "€"):
            self._add_to_the_price(text)
            read.append(self._sum_read())
        self.page.locator("#id_total_sum").fill("5+")
        self.page.locator("#id_total_sum").press("Enter")
        read.append(self._sum_read())

        assert read == [
            (text, (True, True), "5.00", ["Įveskite skaičių."])
            for text in ("1.500,50", "-5/0", "5//3", "abc", "3x2,50", "5;3", "€", "5+")
        ]

    def test_a_sum_with_a_third_decimal_stays_in_its_box(self):
        self._open_add_expense(self._index_path())
        self._add_to_the_price("5")

        read = []
        for text in ("1.500", "12,345", "5+1.500", "1.500-1"):
            self._add_to_the_price(text)
            read.append(self._sum_read())

        assert read == [
            (text, (True, True), "5.00", [TWO_DECIMALS])
            for text in ("1.500", "12,345", "5+1.500", "1.500-1")
        ]

    def _stored_prices(self):
        return list(Expense.objects.values_list("price", flat=True))

    def _open_insert_form_at_five(self):
        self._fill_selects()
        self._add_to_the_price("5")

    def _open_update_form_at_five(self):
        ExpenseFactory(price=400)
        self._open_update_form()
        self._add_to_the_price("1")

    @parameterized.expand(
        [
            ("insert", _open_insert_form_at_five, "12,80", "#_new", "click"),
            (
                "insert_and_close",
                _open_insert_form_at_five,
                "12,80",
                "#_close",
                "click",
            ),
            ("enter", _open_insert_form_at_five, "12,80", "#id_quantity", "enter"),
            (
                "update_and_close",
                _open_update_form_at_five,
                "12,80",
                "#_close",
                "click",
            ),
            ("unreadable", _open_insert_form_at_five, "1.500,50", "#_close", "click"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_stores_the_full_price_alone(self, _, open_form, left, target, act):
        open_form(self)
        self.page.locator("#id_total_sum").fill(left)

        if act == "click":
            self.page.locator(target).click()
        else:
            self.page.locator(target).press("Enter")
        self.wait_until_idle()

        assert self._stored_prices() == [500]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_refused_save_keeps_the_sum_left_in_the_box(self):
        self._fill_selects()
        self.page.locator("#id_total_sum").fill("12,80")

        self._press_close_submit()
        price_error = self._feedback("price")
        refused = (
            self._stored_prices(),
            self._sum_read(),
            (price_error.is_visible(), price_error.inner_text()),
        )
        self.page.locator("#add_price").click()
        self._press_close_submit()

        assert refused == (
            [],
            ("12,80", (False, False), "0.00", []),
            (True, PRICE_NOT_ADDED),
        )
        assert self._stored_prices() == [1280]

    def _full_price_read(self):
        """The full price, its marks as invalid, its messages, each with whether it
        shows."""
        price = self.page.locator("#id_price")
        errors = self._feedback("price").all()
        return (
            price.input_value(),
            "is-invalid" in price.get_attribute("class").split(),
            price.get_attribute("aria-invalid") == "true",
            [(error.inner_text(), error.is_visible()) for error in errors],
        )

    def _press_add(self):
        self.page.locator("#add_price").click()

    def _press_enter_in_the_sum(self):
        self.page.locator("#id_total_sum").press("Enter")

    @parameterized.expand([("button", _press_add), ("enter", _press_enter_in_the_sum)])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_an_added_price_clears_the_full_prices_refusal(self, _, add):
        self._fill_selects()
        self.page.locator("#id_total_sum").fill("12,80")
        self._press_close_submit()
        refused = self._full_price_read()

        add(self)

        assert refused == ("0.00", True, True, [(PRICE_NOT_ADDED, True)])
        assert self._full_price_read() == ("12.80", False, False, [])

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_press_that_adds_no_price_leaves_the_full_prices_refusal(self):
        self._fill_selects()
        self._press_close_submit()

        read = []
        # the last comes to 0.001, drawn as 0.00
        for text in ("5+", "", "-5", "0,001*1"):
            self._add_to_the_price(text)
            read.append(self._full_price_read())

        assert read == [("0.00", True, True, [(ENTER_THE_PRICE, True)])] * 4

    @time_machine.travel("1999-1-1 10:11:12")
    def test_an_empty_box_leaves_a_too_large_full_prices_refusal(self):
        self._open_insert_form_at_five()
        self._add_to_the_price("10000000")
        self._press_close_submit()

        self._press_add()

        assert self._full_price_read() == (
            "10000005.00",
            True,
            True,
            [(MONEY_TOO_LARGE, True)],
        )

    def _add_while_a_save_is_out(self, end):
        """The price box and the full price: with the save out, answered, then added."""
        save = self.hold_request(
            reverse("expenses:new"), self.page.locator("#_new").click
        )
        self._add_to_the_price("7")
        self._press_enter_in_the_sum()
        read = [self._sum_read()]

        end(save)
        self.wait_until_idle()
        read.append(self._sum_read())
        self._press_add()

        return [(box, price) for box, _, price, _ in [*read, self._sum_read()]]

    @parameterized.expand(
        [
            ("stored", lambda save: save.continue_(), "0.00", "7.00"),
            ("failed", dict(FAILED_POSTS)["server_error"], "5.00", "12.00"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_sum_typed_during_a_save_waits_in_its_box(self, _, end, answered, added):
        self._open_insert_form_at_five()

        read = self._add_while_a_save_is_out(end)

        assert read == [("7", "5.00"), ("7", answered), ("", added)]

    def _press_during_a_save_of_eight(self, press, end):
        """The save sent with 8 left in the box, `press` made, then answered."""
        self._open_insert_form_at_five()
        self.page.locator("#id_total_sum").fill("8")
        save = self.hold_request(
            reverse("expenses:new"), self.page.locator("#_new").click
        )
        press(self)
        end(save)
        self.wait_until_idle()

    @parameterized.expand([("button", _press_add), ("enter", _press_enter_in_the_sum)])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_posted_sum_pressed_during_its_save_waits_in_its_box(self, _, press):
        self._press_during_a_save_of_eight(press, lambda save: save.continue_())

        assert self._stored_prices() == [500]
        assert self._sum_read() == ("8", (False, False), "0.00", [])

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_press_during_a_failed_save_keeps_no_sum_from_the_next(self):
        self._press_during_a_save_of_eight(
            Expenses._press_add, dict(FAILED_POSTS)["server_error"]
        )
        self.page.unroute_all()

        self._submit_new()

        assert self._stored_prices() == [500]
        assert self._sum_read() == ("", (False, False), "0.00", [])

    def test_a_form_shut_before_its_script_throws_nothing(self):
        errors = self.watch_page_errors()
        self.open(self._data_path())
        script = self.hold_request("/expense_form*.js", self._press_the_add_pill)
        self.page.locator("#add_price").wait_for()
        self._press_escape()
        self.page.locator("#add_price").wait_for(state="detached")

        with self.page.expect_event("requestfinished"):
            script.continue_()
        self.page.unroute_all()
        self.wait_until_idle()
        self.wait_two_frames()
        self._press_add_expense()
        self._add_to_the_price("5")
        self._add_to_the_price("5")

        assert (errors, self._sum_read()[2]) == ([], "10.00")

    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_in_the_sum_before_the_forms_script_waits_to_be_added(self):
        ExpenseFactory(price=1280)
        saves = []
        self.page.on(
            "request", lambda request: request.method == "POST" and saves.append(1)
        )
        self.open(self._data_path())
        script = self.hold_request(
            "/expense_form*.js", self.page.locator(".lead-cell__link").first.click
        )
        self.page.locator("#id_total_sum").fill("5")

        self._press_enter_in_the_sum()
        self.wait_two_frames()
        early = (len(saves), self._sum_read())
        with self.page.expect_event("requestfinished"):
            script.continue_()
        self.page.unroute_all()
        self.wait_until_idle()
        self.wait_two_frames()
        self._press_enter_in_the_sum()
        added = (len(saves), self._sum_read())
        self._press_close_submit()

        assert (early, added, self._stored_prices()) == (
            (0, ("5", (False, False), "12.80", [])),
            (0, ("", (False, False), "17.80", [])),
            [1780],
        )

    @parameterized.expand([("as_posted", "5+", ""), ("typed_since", "12,", "12,")])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_stored_save_empties_the_sum_it_posted(self, _, held, left):
        self._open_insert_form_at_five()
        # its error goes with the save
        self._add_to_the_price("5+")

        save = self.hold_request(
            reverse("expenses:new"), self.page.locator("#_new").click
        )
        self.page.locator("#id_total_sum").fill(held)
        save.continue_()
        self.wait_until_idle()

        assert self._stored_prices() == [500]
        assert self._sum_read() == (left, (False, False), "0.00", [])

    @parameterized.expand(
        [
            ("past_the_limit", "10000000", MONEY_TOO_LARGE),
            ("to_nought", "-5", ENTER_THE_PRICE),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_sum_that_takes_the_price_out_of_its_range_is_refused(
        self, _, total, error
    ):
        self._open_insert_form_at_five()
        self._add_to_the_price(total)

        self._press_close_submit()

        # first, as a save takes the form away
        assert self._stored_prices() == []
        price_error = self._feedback("price")
        assert (price_error.is_visible(), price_error.inner_text()) == (True, error)

    def test_a_readable_sum_is_added_to_the_price(self):
        self._open_add_expense(self._index_path())
        # its error goes with the next sum read
        self._add_to_the_price("5+")

        read = []
        for text in (
            "5+3",
            "12,80",
            "-3",
            "05,50",
            "010",
            "5*3",
            "5/0,5",
            # a weight times a price per kilogram: 4,48155
            "0,345*12,99",
            "12,99*0,345",
            "2*-1,125",
            "3,375/1,5",
            "1,5/0,125",
            "1 500 €",
            "",
        ):
            self._add_to_the_price(text)
            read.append(self._sum_read())

        assert read == [
            ("", (False, False), price, [])
            for price in (
                "8.00",
                "20.80",
                "17.80",
                "23.30",
                "33.30",
                "48.30",
                "58.30",
                "62.78",
                "67.26",
                "65.01",
                "67.26",
                "79.26",
                "1579.26",
                "1579.26",
            )
        ]

    @time_machine.travel("1999-12-01 10:11:12")
    def test_add_two_expenses(self):
        account = AccountFactory(title="Kasa")
        first = ExpenseNameFactory(
            title="Pienas", parent=ExpenseTypeFactory(title="Maistas")
        )
        second = ExpenseNameFactory(
            title="Vaistai", parent=ExpenseTypeFactory(title="Sveikata")
        )

        self._open_add_expense(self._data_path())
        for name, total, submit in [
            (first, "123.45", "_new"),
            (second, "65.78", "_close"),
        ]:
            self._select(name.parent, name, account)
            self._add_to_the_price(total)
            self.page.locator(f"#{submit}").click()
            self.wait_until_idle()

        expenses = sorted(
            (expense["type"], expense["name"], expense["price"], expense["account"])
            for expense in self.listed_rows(COLUMNS)
        )
        assert expenses == [
            ("Maistas", "Pienas", "123,45", "Kasa"),
            ("Sveikata", "Vaistai", "65,78", "Kasa"),
        ]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_empty_required_fields_name_their_errors_in_the_open_modal(self):
        self._open_add_expense(self._index_path())

        self._press_close_submit()

        feedback = {
            field: self._feedback(field)
            for field in ("expense_type", "expense_name", "price")
        }
        errors = {
            field: (error.is_visible(), error.inner_text())
            for field, error in feedback.items()
        }
        assert errors == {
            "expense_type": (True, REQUIRED),
            "expense_name": (True, REQUIRED),
            "price": (True, ENTER_THE_PRICE),
        }

    @parameterized.expand([("lt", "sausis"), ("en", "January")])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_date_picker_names_its_month_in_the_journals_language(
        self, lang, month
    ):
        Journal.objects.update(lang=lang)
        self._open_add_expense(self._index_path())

        self.page.locator("#id_date").click()

        # Litepicker renders its month while hidden: the name is read in an open picker
        name = self.page.locator(".litepicker .month-item-name")
        assert (name.is_visible(), name.text_content()) == (True, month)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_reopened_form_leaves_one_date_picker(self):
        Journal.objects.update(lang="lt")
        self._open_add_expense(self._index_path())
        self._press_the_close_button()
        self._press_add_expense()

        self.page.locator("#id_date").click()

        names = [
            (name.is_visible(), name.text_content(), name.evaluate(DIALOG_AROUND))
            for picker in self.page.locator(".litepicker").all()
            for name in [picker.locator(".month-item-name")]
        ]
        self._pick_the_15th()

        assert (names, self.page.locator("#id_date").input_value()) == (
            [(True, "sausis", "mainModalContainer")],
            "1999-01-15",
        )

    # a text that is no date stays for the form to refuse; Litepicker cannot pick from
    # the last two, slips of a year
    @parameterized.expand(
        [
            ("a_date", "1999-05-05", ["1999 gegužė 5"]),
            ("cleared", "", []),
            ("no_date", "1999-02-31", []),
            ("long_past", "1926-05-05", []),
            ("five_digits", "19990-05-05", []),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_typed_text_outlives_its_open_picker(self, _, typed, chosen):
        self._open_add_expense(self._index_path())
        field = self.page.locator("#id_date")
        field.click()
        field.fill(typed)

        self.page.locator("#mainModal .modal-header").click()
        left = (field.input_value(), self.page.locator(".litepicker").is_visible())
        field.click()

        days = self.page.locator(".litepicker .day-item.is-start-date")
        assert (left, days.evaluate_all(DAYS_IN_FULL)) == ((typed, False), chosen)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_day_picked_over_a_date_long_past_is_the_day_pressed(self):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").click()
        self.page.locator("#id_date").fill("1926-05-05")
        # not today, which the broken pick wrote
        day = self.page.locator(".litepicker .day-item:not(.is-today)").first
        pressed = day.evaluate(
            "day => new Date(Number(day.dataset.time)).toLocaleDateString('sv')"
        )

        day.click()

        assert self.page.locator("#id_date").input_value() == pressed

    # the account left empty has the form drawn anew; the server reads the second as
    # 6 May
    @parameterized.expand([("no_date", "1999-02-31", 1), ("dotted", "06.05.1999", 0)])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_refused_forms_date_is_drawn_as_typed(self, _, typed, date_errors):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").fill(typed)

        self._press_close_submit()
        errors = [self._feedback(field).count() for field in ("date", "account")]
        self.page.locator("#id_date").click()

        assert (
            errors,
            self.page.locator("#id_date").input_value(),
            self.page.locator(".litepicker .day-item.is-start-date").count(),
        ) == ([date_errors, 1], typed, 0)

    # each act redraws the picker, and with it what held the focus
    @parameterized.expand(
        [
            ("a_day", ".day-item >> text=/^15$/", "id_date", "1999-01-15", "sausis"),
            (
                "previous_month",
                ".button-previous-month",
                "button-previous-month",
                "1999-01-01",
                "gruodis",
            ),
            (
                "next_month",
                ".button-next-month",
                "button-next-month",
                "1999-01-01",
                "vasaris",
            ),
            (
                "the_day_after",
                ".day-item >> text=/^15$/",
                "id_date",
                "1999-01-16",
                "sausis",
                ["ArrowRight", "Enter"],
            ),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_in_the_date_picker_keeps_the_focus(
        self, _, start, focused, value, month, keys=("Enter",)
    ):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").click()

        self.page.locator(f".litepicker {start}").focus()
        for key in keys:
            self.page.keyboard.press(key)

        assert (
            self.page.evaluate(
                "() => document.activeElement.id || document.activeElement.className"
            ),
            self.page.locator("#id_date").input_value(),
            self.page.locator(".litepicker .month-item-name").text_content(),
        ) == (focused, value, month)

    # the second keydown is the key's own repeat, on the field the pick gave the focus
    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_held_on_a_day_saves_no_form(self):
        self._open_add_expense(self._index_path())
        asked = self._watch_requests(reverse("expenses:new"))
        self.page.locator("#id_date").click()
        self.page.locator(".litepicker .day-item >> text=/^15$/").focus()

        for _ in range(2):
            self.page.keyboard.down("Enter")
        self.wait_until_idle()

        assert (asked, self.page.locator("#id_date").input_value()) == (
            [],
            "1999-01-15",
        )

    def _focus_the_quantity(self):
        self.page.locator("#id_quantity").focus()

    def _press_the_next_month(self):
        self.page.locator(".litepicker .button-next-month").click()

    @parameterized.expand(
        [
            ("on_another_field", _focus_the_quantity, "id_quantity"),
            ("on_nothing", _press_the_next_month, "id_date"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_escape_returns_only_a_focus_no_field_has(self, _, act, expected):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").click()
        act(self)

        self._press_escape()

        assert (
            self.page.locator(".litepicker").is_visible(),
            self.page.evaluate("() => document.activeElement.id"),
        ) == (False, expected)

    def _leave_the_picker_a_month_on(self):
        self.page.locator("#id_date").click()
        self.page.locator(".litepicker .button-next-month").click()
        self._press_escape()

    @parameterized.expand(
        [
            ("a_date", "1999-05-05", _leave_the_picker_a_month_on, "is-start-date"),
            ("today", "", _leave_the_picker_a_month_on, "is-today"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_down_arrow_opens_the_date_picker_on_its_day(
        self, _, typed, before, expected
    ):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").fill(typed)
        before(self)

        self.page.locator("#id_date").press("ArrowDown")

        assert self.page.locator(f".litepicker .{expected}:focus").count() == 1

    @time_machine.travel("1999-1-1 10:11:12")
    def test_escape_closes_an_open_date_picker_before_its_form(self):
        self._open_add_expense(self._index_path())
        self.page.locator("#id_date").click()
        # the focus in the picker, which goes with it
        self.page.locator(".litepicker .button-next-month").press("Enter")

        states = []
        for _ in range(2):
            # held, a key repeats: one press all the same
            self.page.keyboard.down("Escape")
            self.page.keyboard.down("Escape")
            self.page.keyboard.up("Escape")
            self.wait_two_frames()
            states.append(
                (
                    self.page.locator(".litepicker").is_visible(),
                    self._open_dialogs(),
                    self.page.evaluate("() => document.activeElement.id"),
                )
            )

        assert states[0] == (False, ["mainModalContainer"], "id_date")
        assert states[1][:2] == (False, [])

    @parameterized.expand(
        [
            ("lt", "Ankstesnis mėnesis", "Kitas mėnuo"),
            ("en", "Previous month", "Next month"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_month_steps_are_named_in_the_journals_language(
        self, lang, previous, following
    ):
        Journal.objects.update(lang=lang)
        self._open_add_expense(self._index_path())

        self.page.locator("#id_date").click()

        steps = [
            self.page.locator(f".litepicker .{step}").and_(
                self.page.get_by_role("link", name=name, exact=True)
            )
            for step, name in [
                ("button-previous-month", previous),
                ("button-next-month", following),
            ]
        ]
        assert [step.is_visible() for step in steps] == [True, True]

    def _pick_the_15th(self):
        days = self.page.locator(".litepicker .day-item")
        # the first: a second picker's day would throw before the test counts them
        days.get_by_text("15", exact=True).first.click()

    def _leave_a_form_of_the_launcher(self):
        url = reverse("expenses:new")
        # not a pointer: the launcher's row is hidden until the list opens
        self.page.locator(f'#launcher button[hx-get="{url}"]').evaluate(
            "b => b.click()"
        )
        self.wait_until_idle()
        self._press_escape()
        self.page.locator("#mainModal .modal-form").wait_for(state="detached")

    # the page's own field, in no dialog; a form opened over it draws every picker anew
    @parameterized.expand(
        [
            ("as_loaded", _do_nothing),
            ("after_a_form", _leave_a_form_of_the_launcher),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_receipts_date_is_picked_on_its_page(self, _, before):
        self.open(reverse("expenses:import"))
        before(self)

        self.page.locator("#id_receipt_date").click()
        shown = [p.is_visible() for p in self.page.locator(".litepicker").all()]
        self._pick_the_15th()

        assert (shown, self.page.locator("#id_receipt_date").input_value()) == (
            [True],
            "1999-01-15",
        )

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_receipts_date_typed_after_a_form_reaches_no_destroyed_picker(self):
        errors = self.watch_page_errors()
        self.open(reverse("expenses:import"))
        self._leave_a_form_of_the_launcher()

        self.page.locator("#id_receipt_date").fill("1999-05-05")

        assert (errors, self.page.locator("#id_receipt_date").input_value()) == (
            [],
            "1999-05-05",
        )

    # the search re-renders the whole tab, the form with it, so the card comes back
    # closed
    @parameterized.expand(
        [
            ("box", "-r dovana"),
            ("rows", ["dovana"]),
            ("card", False),
            ("focus", True),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_search_example_clicked_shows_its_search_under_a_closed_help(
        self, part, expected
    ):
        ExpenseFactory(remark="dovana")
        ExpenseFactory(remark="kita")

        # the click focuses the box, and htmx gives the focus back to the box drawn
        # anew, by its id
        box, card, focus = self.click_a_search_example(self._data_path(), "-r dovana")
        rows = [expense["remark"] for expense in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "card": card, "focus": focus}[
            part
        ] == expected

    def _search(self, text):
        self.open(self._data_path())
        self._search_again(text)

    def _search_again(self, text):
        self._send_search(text)
        self.wait_until_idle()

    def _send_search(self, text):
        search = self.page.locator("#id_search")
        search.fill(text)
        search.press("Enter")

    # the chart draws once a search, on #data's swap (lessons/charts.md, the redraw
    # item): never on a modal's swap, and a chartless result (one month) throws nothing
    @time_machine.travel("1999-06-15 10:11:12")
    def test_the_search_chart_draws_once_a_search_on_its_own_swap(self):
        for year in (1997, 1998):
            ExpenseFactory(date=date(year, 1, 1), remark="xxxx")
        ExpenseFactory(date=date(1998, 3, 3), remark="yyyy")
        errors = self.watch_page_errors()
        self._search("xxxx")
        self.page.evaluate(
            "() => { document.querySelectorAll('#chart-search-container"
            " .highcharts-root').forEach(root => root.dataset.drawnBefore = '');"
            f" {COUNT_CHART_LOADS} }}"
        )

        after_each = []
        for _ in range(2):
            self._search_again("xxxx")
            after_each.append(
                self.page.evaluate(
                    "() => [[...document.querySelectorAll('#chart-search-container"
                    " .highcharts-root')].map(root => 'drawnBefore' in root.dataset"
                    " ? 'stale' : 'redrawn'), window.draws]"
                )
            )
        self._press_edit()
        draws_on_the_modal = self.page.evaluate("() => window.draws")
        # the save reloads the result, which draws again
        self._press_close_submit()
        draws_before = self.page.evaluate("() => window.draws")
        self._search_again("yyyy")
        draws_on_a_chartless_result = (
            self.page.evaluate("() => window.draws") - draws_before
        )

        assert (
            after_each,
            draws_on_the_modal,
            draws_on_a_chartless_result,
            errors,
        ) == ([[["redrawn"], 1], [["redrawn"], 2]], 2, 0, [])

    # the chart's euros are whole: a tooltip's sum and the average rule's chip, which
    # keeps its "€" (Q18.14); a faded bar's tooltip says it is not averaged (Q18.3)
    @time_machine.travel("1999-06-15 10:11:12")
    def test_the_search_charts_words_read_whole_euros(self):
        for year, price in ((1998, 1234), (1999, 567800)):
            ExpenseFactory(date=date(year, 1, 1), price=price, remark="xxxx")
        self._search("xxxx")

        tooltips = [
            self.read_chart(
                "chart-search-container",
                "c.tooltip.refresh(c.series[0].points[args[0]]);"
                f"const t = {TOOLTIP_SPAN};"
                "return t.innerHTML.split('<br>');",
                index,
            )
            for index in (0, 1)
        ]
        rule = self.read_chart(
            "chart-search-container",
            "return c.yAxis[0].plotLinesAndBands"
            ".map(line => line.label.element.textContent);",
        )

        assert (tooltips, rule) == (
            [
                ["<b>1998</b>", "Suma: <b>12€</b>"],
                ["<b>1999</b>", "Suma: <b>5.678€</b>", "neįskaičiuota į vidurkį"],
            ],
            ["Vidurkis per metus: 12€"],
        )

    def _save_the_first_row(self):
        self._press_edit()
        self._press_close_submit()

    def _reload_the_page(self):
        self.page.reload()
        self.wait_until_idle()

    # (the pushed url, the rows, the box) once the act is done
    @parameterized.expand(
        [("a_save", _save_the_first_row), ("a_reload", _reload_the_page)]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_search_stays_after(self, _, act):
        ExpenseFactory(remark="xxxx")
        ExpenseFactory(remark="yyyy")
        self._search("xxxx")

        act(self)

        assert (
            self.page.url.removeprefix(self.live_server_url),
            [expense["remark"] for expense in self.listed_rows(COLUMNS)],
            self.page.locator("#id_search").input_value(),
        ) == ("/expenses/data/1/?search=xxxx", ["xxxx"], "xxxx")

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_on_a_later_search_page_stays_on_it(self):
        # a day apart, so the search's latest-first order is known: page 2 holds
        # the five earliest
        for cents in range(100, 155):
            ExpenseFactory(
                remark="xxxx",
                price=cents,
                date=date(1999, 1, 1) + timedelta(days=cents - 100),
            )

        self._search("xxxx")
        # the page's number, before the next-page arrow to the same page
        page_link = self.page.locator(".pagination a[hx-get*='page=2']").first
        # the quick-add bar is fixed over the page's foot, where the pager sits
        page_link.evaluate("link => link.scrollIntoView({block: 'center'})")
        page_link.click()
        self.wait_until_idle()

        self._save_the_first_row()

        assert (
            self.page.locator(".pagination .active").inner_text(),
            [expense["price"] for expense in self.listed_rows(COLUMNS)],
        ) == ("2", ["1,04", "1,03", "1,02", "1,01", "1,00"])

    def _modal_is_open(self):
        return self.page.locator("#mainModalContainer").evaluate("d => d.open")

    def _add_to_the_price_the_form_holds(self):
        ExpenseFactory(price=112)
        self._open_update_form()
        self._add_to_the_price("5.36")

    def _delete_the_latest_row(self):
        ExpenseFactory(remark="AAAA", date=date(1999, 1, 1))
        ExpenseFactory(remark="BBBB", date=date(1999, 1, 2))
        self.open(self._data_path())
        # the first row's, the latest
        self.page.locator(".bin-cell__bin").first.click()
        self.wait_until_idle()

    # the sum adds to the price the form holds; a delete refreshes the table
    @parameterized.expand(
        [
            ("sum", _add_to_the_price_the_form_holds, "price", ["6,48"]),
            ("delete", _delete_the_latest_row, "remark", ["AAAA"]),
        ]
    )
    @time_machine.travel("1999-1-2 10:11:12")
    def test_a_closed_modal_refreshes_the_table(self, _, act, column, expected):
        act(self)

        self._press_close_submit()

        feedback = self.page.locator("#mainModal .invalid-feedback").count()
        rows = [row[column] for row in self.listed_rows(COLUMNS)]

        assert (feedback, rows) == (0, expected)

    def _click_the_backdrop(self):
        # the dialog covers the container's centre, so press near its corner
        self.page.locator("#mainModalContainer").click(position={"x": 5, "y": 5})

    def _press_the_close_button(self):
        self.page.locator("#mainModal .modal-header button").click()

    def _press_the_footers_close(self):
        footer = self.page.locator("#mainModal .modal-footer")
        footer.get_by_role("button", name="Uždaryti", exact=True).click()

    # the pill of the page behind, by the keyboard: the modal covers it from a pointer
    def _press_the_add_pill_behind(self):
        self._add_pill().evaluate("pill => pill.focus()")
        self.page.keyboard.press("Enter")

    # (whether the modal is open, its forms, the new forms asked for) once the update
    # form is open and a way out is taken, or none
    @parameterized.expand(
        [
            ("backdrop", _click_the_backdrop, (False, 0, [])),
            ("button", _press_the_close_button, (False, 0, [])),
            ("escape", _press_escape, (False, 0, [])),
            ("save", _press_close_submit, (False, 0, [])),
            ("opened", _do_nothing, (True, 1, [])),
            ("behind", _press_the_add_pill_behind, (True, 1, [])),
            ("footer", _press_the_footers_close, (False, 0, [])),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_modal_stays_open_until_a_way_out_closes_it(self, _, act, expected):
        ExpenseFactory()
        self._open_update_form()
        asked = self._watch_requests(reverse("expenses:new"))

        act(self)
        self.wait_until_idle()

        assert (
            self._modal_is_open(),
            self.page.locator("#mainModal .modal-form").count(),
            asked,
        ) == expected

    def _centre_of(self, locator):
        box = locator.bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    # a click lands on the element around both of its ends: here the dialog itself
    @parameterized.expand([("out_of_a_field", False), ("into_a_field", True)])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_drag_over_a_dialogs_edge_keeps_its_form(self, _, is_inward):
        self._open_an_insert_form()
        remark = self.page.locator("#id_remark")
        remark.fill("Rye")
        ends = [self._centre_of(remark), (5, 5)]
        start, end = reversed(ends) if is_inward else ends

        self.page.mouse.move(*start)
        self.page.mouse.down()
        self.page.mouse.move(*end)
        self.page.mouse.up()
        self.wait_two_frames()

        typed = remark.evaluate_all("fields => fields.map(field => field.value)")
        assert (self._modal_is_open(), typed) == (True, ["Rye"])

    def _click_nth(self, selector, nth):
        """One click of a double click, the `nth`, on `selector`'s middle."""
        self.page.mouse.move(*self._centre_of(self.page.locator(selector)))
        self.page.mouse.down(click_count=nth)
        self.page.mouse.up(click_count=nth)

    # the form comes between the two clicks, and the second lands on what it brought:
    # the backdrop, or a button drawn over the opener
    @parameterized.expand(
        [
            ("the_backdrop", ".lead-cell__link", ".lead-cell__link", _do_nothing),
            ("delete", ".bin-cell__bin", "#_close", _do_nothing),
            (
                "its_tab_drawn_anew",
                ".lead-cell__link",
                ".lead-cell__link",
                Browser.reload_the_tab,
            ),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_on_an_opener_leaves_its_form(
        self, _, opener, under, between
    ):
        ExpenseFactory()
        self.open(self._data_path())

        self._click_nth(opener, 1)
        self.page.locator("#mainModal .modal-form").wait_for()
        between(self)
        self._click_nth(under, 2)
        self.wait_until_idle()

        in_form = "() => document.activeElement.closest('.modal-form') !== null"
        assert (
            self._modal_is_open(),
            Expense.objects.count(),
            self.page.evaluate(in_form),
        ) == (True, 1, True)

    def _let_enter_go(self):
        self.page.keyboard.up("Enter")

    # the delete form opens with the focus on its button
    @parameterized.expand(
        [
            ("held", _do_nothing, (True, 1)),
            ("pressed_again", _let_enter_go, (False, 0)),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_only_a_second_press_of_enter_deletes_the_row(self, _, between, expected):
        ExpenseFactory()
        self.open(self._data_path())
        self.page.locator(".bin-cell__bin").focus()

        self.page.keyboard.down("Enter")
        self.page.locator("#mainModal .modal-form").wait_for()
        between(self)
        self.page.keyboard.down("Enter")
        self.wait_until_idle()

        assert (self._modal_is_open(), Expense.objects.count()) == expected

    # the second click asks again
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_opens_its_form_after_a_failed_answer(self):
        expense = ExpenseFactory()
        self.open(self._data_path())
        self.page.route(
            f"**{reverse('expenses:update', args=[expense.pk])}",
            lambda route: route.fulfill(status=500, body="error"),
            times=1,
        )

        self._click_nth(".lead-cell__link", 1)
        self.wait_until_idle()
        self._click_nth(".lead-cell__link", 2)
        self.wait_until_idle()

        assert self._modal_is_open()

    # only a dialog's coming takes the second click
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_acts_twice_though_its_tab_is_drawn_anew(self):
        self.open(self._data_path())
        self.page.evaluate(
            "() => { window.clicks = 0;"
            " document.addEventListener('click', () => window.clicks++); }"
        )

        self._click_nth("#tab_content", 1)
        self.reload_the_tab()
        self._click_nth("#tab_content", 2)

        assert self.page.evaluate("() => window.clicks") == 2

    # the opener's own press is over by then; a screen reader's click comes with no
    # mouse or key before it
    @parameterized.expand(
        [
            ("double_click", lambda box: box.dblclick(), 2),
            ("screen_reader", lambda box: box.evaluate("box => box.click()"), 1),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_later_press_in_an_opened_form_lands(self, _, press, expected):
        self._open_an_insert_form()
        clicks = (
            "window.clicks = 0; box.addEventListener('click', () => window.clicks++);"
        )
        box = self.page.locator("#id_exception")
        box.evaluate(f"box => {{ {clicks} }}")

        press(box)

        assert self.page.evaluate("() => window.clicks") == expected

    def _watch_requests(self, path):
        """The requests to `path` from now on, each by its method."""
        asked = []

        def note(request):
            if urlparse(request.url).path == path:
                asked.append(request.method)

        self.page.on("request", note)
        return asked

    def _press_a_refused(self, button):
        self.page.locator(button).click()
        self.wait_until_idle()
        self.page.locator("#mainModal .invalid-feedback").first.wait_for()

    # the first insert set the price back to 0.00
    def _leave_a_refused_next_one(self):
        self._press_a_refused("#_new")
        self._press_escape()

    @parameterized.expand(
        [
            ("button", _press_the_close_button),
            ("backdrop", _click_the_backdrop),
            ("escape", _press_escape),
            ("after_a_refusal", _leave_a_refused_next_one),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_form_closed_after_an_insert_refreshes_the_table(self, _, leave):
        self._open_insert_form_at_five()
        self._submit_new()
        asked = self._watch_requests(self._data_path())

        leave(self)
        self.wait_until_idle()

        assert (
            asked,
            [row["price"] for row in self.listed_rows(COLUMNS)],
        ) == (["GET"], ["5,00"])

    def _leave_before_the_answer(self):
        new = reverse("expenses:new")
        save = self.hold_request(new, self.page.locator("#_new").click)
        self._press_escape()
        self.wait_until_idle()

        with self.page.expect_response(lambda answer: new in answer.url):
            save.continue_()
        self.wait_until_idle()

    def _store_but_answer(self, end):
        def store(route):
            route.fetch()
            end(route)

        self.page.route(f"**{reverse('expenses:new')}", store, times=1)
        self._press_close_submit()
        self._press_escape()
        self.wait_until_idle()

    def _lose_the_answer(self):
        self._store_but_answer(lambda route: route.abort())

    def _fail_after_storing(self):
        self._store_but_answer(lambda route: route.fulfill(status=502, body="error"))

    def _store_once_left(self, event, end):
        save = self.hold_request(
            reverse("expenses:new"), self.page.locator("#_new").click
        )
        self._press_escape()
        self.wait_until_idle()

        save.fetch()
        with self.page.expect_event(event):
            end(save)
        self.wait_until_idle()

    def _leave_and_lose_the_answer(self):
        self._store_once_left("requestfailed", lambda save: save.abort())

    def _leave_and_fail_once_stored(self):
        self._store_once_left(
            "requestfinished", lambda save: save.fulfill(status=502, body="error")
        )

    @parameterized.expand(
        [
            ("closed_by_its_answer", _press_close_submit),
            ("left_before_its_answer", _leave_before_the_answer),
            ("its_answer_lost", _lose_the_answer),
            ("failed_once_stored", _fail_after_storing),
            ("left_and_its_answer_lost", _leave_and_lose_the_answer),
            ("left_and_failed_once_stored", _leave_and_fail_once_stored),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_an_insert_reloads_the_table_once(self, _, save):
        self._open_insert_form_at_five()
        asked = self._watch_requests(self._data_path())

        save(self)

        assert (
            asked,
            [row["price"] for row in self.listed_rows(COLUMNS)],
        ) == (["GET"], ["5,00"])

    # `close` is heard after the call: by then the dialog may hold the next form
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_modal_opened_again_at_once_keeps_its_form(self):
        ExpenseFactory()
        self._open_update_form()

        self.page.locator("#mainModalContainer").evaluate(
            "modal => { modal.close(); modal.showModal(); }"
        )
        self.wait_two_frames()

        assert (
            self._modal_is_open(),
            self.page.locator("#mainModal .modal-form").count(),
        ) == (True, 1)

    def _scroll_the_dialog(self, to):
        self.page.locator("#mainModalContainer").evaluate(
            f"dialog => dialog.scrollTo(0, {to})"
        )
        self.wait_two_frames()

    def _leave_the_price_out(self):
        name = ExpenseName.objects.get()
        self._select(name.parent, name, Account.objects.get())
        self._scroll_the_dialog("0")

    def _leave_every_field_out(self):
        self._scroll_the_dialog("dialog.scrollHeight")

    def _submit_and_leave(self):
        self.race(
            reverse("expenses:new"),
            self.page.locator("#_new").click,
            self._press_escape,
            "() => !document.querySelector('#mainModalContainer').open",
        )

    # the late answer opens the closed dialog again
    @parameterized.expand(
        [
            ("below", _leave_the_price_out, lambda self: self._submit_new()),
            ("above", _leave_every_field_out, lambda self: self._submit_new()),
            ("answered_late", _leave_the_price_out, _submit_and_leave),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_refused_save_shows_its_first_error(self, _, fill, save):
        AccountFactory()
        ExpenseNameFactory()
        self.page.set_viewport_size({"width": 1280, "height": 400})
        self._open_an_insert_form()
        fill(self)

        save(self)
        self.wait_two_frames()

        error = self.page.locator("#mainModal .invalid-feedback").first
        assert error.evaluate(TOP_IS_SEEN)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_form_opens_at_its_top_not_where_the_last_was_left(self):
        ExpenseFactory()
        self.page.set_viewport_size({"width": 1280, "height": 400})
        self._open_update_form()
        self._scroll_the_dialog("dialog.scrollHeight")
        first_field = self.page.locator("#id_date")
        left = first_field.evaluate(TOP_IS_SEEN)
        self._press_escape()

        self._press_edit()
        self.wait_two_frames()

        assert (left, first_field.evaluate(TOP_IS_SEEN)) == (False, True)

    def _open_a_delete_form(self):
        ExpenseFactory()
        self.open(self._data_path())
        self.page.locator(".bin-cell__bin").click()
        self.wait_until_idle()

    def _save_a_form_with_no_account_by_enter(self):
        self._open_an_insert_form()
        self.page.locator("#id_quantity").press("Enter")
        self.wait_until_idle()
        self.page.locator("#mainModal .invalid-feedback").first.wait_for()

    # a new form's own box: a stray Enter presses nothing there, and no phone opens its
    # keyboard
    @parameterized.expand(
        [
            ("insert", _open_an_insert_form, "generic-form"),
            ("delete", _open_a_delete_form, "_close"),
            ("refused", _save_a_form_with_no_account_by_enter, "id_quantity"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_an_opened_form_holds_the_focus(self, _, open_form, focused):
        self.focus_dialogs_as_firefox()

        open_form(self)

        assert self.page.evaluate("() => document.activeElement.id") == focused

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_on_insert_stores_one_row(self):
        self._open_insert_form_at_five()

        # both clicks before the first one's answer
        self.page.locator("#_new").evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        stored = Expense.objects.values_list("price", "quantity")
        assert list(stored) == [(500, 1)]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_on_delete_asks_once(self):
        self._open_a_delete_form()
        asked = self._watch_requests(
            reverse("expenses:delete", args=[Expense.objects.get().pk])
        )

        # both clicks before the first one's answer
        self.page.locator("#_close").evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        assert (asked, Expense.objects.count()) == (["POST"], 0)

    def _open_an_insert_form_after_a_save(self):
        self._open_insert_form_at_five()
        self._press_close_submit()
        self._press_add_expense()

    def _refuse_insert_and_close(self):
        self._open_an_insert_form()
        self._press_a_refused("#_close")

    def _refuse_insert_and_add_another(self):
        self._open_an_insert_form()
        self._press_a_refused("#_new")

    def _refuse_the_token(self):
        self._open_insert_form_at_five()
        self._change_the_csrf_cookie()
        self._press_close_submit()
        self.page.locator("#mainModal .modal-stale").wait_for()

    def _fail_to_load_the_names(self):
        expense_type = ExpenseTypeFactory()
        self._open_an_insert_form()
        names = reverse("expenses:load_expense_name")
        self.page.route(
            lambda url: names in url,
            lambda route: route.fulfill(status=500, body="error"),
        )
        with self.page.expect_response(lambda answer: names in answer.url):
            self._select_by_pk("expense_type", expense_type)
        self.wait_until_idle()

    @parameterized.expand(
        [
            ("first", _open_an_insert_form),
            ("after_a_save", _open_an_insert_form_after_a_save),
            ("refused_token", _refuse_the_token),
            ("names_failed", _fail_to_load_the_names),
            ("refused_and_close", _refuse_insert_and_close),
            ("refused_and_another", _refuse_insert_and_add_another),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_form_closed_with_nothing_stored_reloads_nothing(self, _, open_form):
        open_form(self)
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self.page.keyboard.press("Escape")
        self.wait_until_idle()

        assert asked == []

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_answered_late_leaves_the_next_form_as_typed(self):
        self._open_insert_form_at_five()

        def save_and_leave():
            self.page.locator("#_new").click()
            self.page.keyboard.press("Escape")

        def type_in_the_next_form():
            self._press_the_add_pill()
            self.page.locator("#id_quantity").fill("7")

        self.race(
            reverse("expenses:new"),
            save_and_leave,
            type_in_the_next_form,
            "() => document.querySelector('#id_quantity').value === '7'",
        )

        quantity = self.page.locator("#id_quantity").input_value()
        assert (self._stored_prices(), quantity) == ([500], "7")

    # hx-alpine-compat holds Alpine's observer back while any swap runs
    def _press_escape_inside_a_swap(self):
        self.page.evaluate("() => Alpine.deferMutations()")
        self._press_escape()
        self.page.evaluate("() => Alpine.flushAndStopDeferringMutations()")

    @parameterized.expand(
        [
            ("alone", _press_escape),
            ("inside_a_swap", _press_escape_inside_a_swap),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_stored_after_its_form_was_left_reaches_the_list(self, _, leave):
        self._open_insert_form_at_five()
        saves = []
        new = reverse("expenses:new")
        self.page.route(
            lambda url: new in url, lambda route: saves.append(route), times=1
        )
        # a route left after the save's own (`Browser._hold` says why)
        self.page.route(lambda url: new not in url, lambda route: route.continue_())
        with self.page.expect_request(lambda request: new in request.url):
            self.page.locator("#_new").click()
        leave(self)
        self.wait_until_idle()

        with self.page.expect_response(lambda answer: new in answer.url):
            saves[0].continue_()
        self.wait_until_idle()

        assert [row["price"] for row in self.listed_rows(COLUMNS)] == ["5,00"]

    @parameterized.expand(
        [
            *FAILED_POSTS,
            ("empty_error", lambda route: route.fulfill(status=502, body="")),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_after_a_failed_one_is_stored(self, _, fail):
        self._open_insert_form_at_five()
        self.page.route(lambda url: reverse("expenses:new") in url, fail, times=1)

        self._submit_new()
        failed = self._stored_prices()
        self._submit_new()

        assert (failed, self._stored_prices()) == ([], [500])

    def _change_the_csrf_cookie(self):
        self.page.context.add_cookies(
            [
                {
                    "name": settings.CSRF_COOKIE_NAME,
                    "value": "a" * 32,
                    "url": self.live_server_url,
                }
            ]
        )

    def _fail_each_save(self):
        self.page.route(
            f"**{reverse('expenses:new')}", dict(FAILED_POSTS)["server_error"]
        )

    def _alerts_shown(self):
        return [
            alert.inner_text()
            for alert in self.page.locator("#mainModal .alert").all()
            if alert.is_visible()
        ]

    def _pick_no_type(self):
        # the type's names arrive over htmx, an answer that is no save's
        self.page.locator("#id_expense_type").select_option(value="")
        self.wait_until_idle()

    @parameterized.expand(
        [
            ("stale_token", _change_the_csrf_cookie, [STALE]),
            ("server_error", _fail_each_save, [UNSURE]),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_stale_token_is_named_in_the_form(self, _, refuse, alerts):
        self._open_insert_form_at_five()
        refuse(self)

        self._submit_new()
        self._submit_new()
        self._pick_no_type()

        assert (
            self._alerts_shown(),
            self.page.locator("#id_price").input_value(),
            self._stored_prices(),
        ) == (alerts, "5.00", [])

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_stored_after_a_refused_token_drops_its_line(self):
        self._open_insert_form_at_five()
        self.page.route(
            f"**{reverse('expenses:new')}",
            lambda route: route.fulfill(status=403, body="refused"),
            times=1,
        )

        self._submit_new()
        refused = self._alerts_shown()
        self._submit_new()

        assert (refused, self._alerts_shown(), self._stored_prices()) == (
            [STALE],
            [],
            [500],
        )

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_field_emptied_after_a_refused_save_stays_empty(self):
        self._open_add_expense(self._data_path())
        quantity = self.page.locator("#id_quantity")

        read = []
        for typed in ("7", ""):
            quantity.fill(typed)
            self._press_close_submit()
            read.append(quantity.input_value())

        assert read == ["7", ""]

    def _submit_new(self):
        self.page.locator("#_new").click()
        self.wait_until_idle()

    def _fill_and_insert(self):
        self._add_to_the_price("123.45")
        self.page.locator("#id_remark").fill("AAAA")
        self.page.locator("#id_exception").click()
        self._submit_new()

    def _insert_form_state(self):
        return {
            **{
                field: self.page.locator(f"#id_{field}").input_value()
                for field in ("price", "quantity", "remark")
            },
            "exception": self.page.locator("#id_exception").is_checked(),
            "invalid": self.page.locator("#mainModal .is-invalid").evaluate_all(
                "elements => elements.map(element => element.id)"
            ),
            "feedback": [
                (feedback.inner_text(), feedback.is_visible())
                for feedback in self.page.locator("#mainModal .invalid-feedback").all()
            ],
        }

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_filled_insert_leaves_no_trace_of_a_refused_one(self):
        self._fill_selects()
        self._submit_new()
        # a refusal never drawn would leave nothing to clear
        self.page.wait_for_function(
            "() => [...document.querySelectorAll('#mainModal .is-invalid')]"
            ".map(element => element.id).join() === 'id_price'"
        )

        self._fill_and_insert()

        assert self._insert_form_state() == {
            "price": "0.00",
            "quantity": "1",
            "remark": "",
            "exception": False,
            "invalid": [],
            "feedback": [],
        }

    def _open_the_data_tab_with_a_receipt(self):
        ExpenseFactory(attachment="receipt.jpg")

        self.open(self._index_path())
        self.click_tab("data")

    def _press_image(self):
        self.page.locator('button[hx-target="#imgModal"]').click()
        self.wait_until_idle()

    def _serve_the_image(self):
        self.page.route(
            "**/media/receipt.jpg",
            lambda route: route.fulfill(content_type="image/svg+xml", body=IMAGE),
        )

    def _hold_the_image(self):
        # never answered
        self.page.route("**/media/receipt.jpg", lambda route: None)

    # the tests' media folder holds no receipt
    @parameterized.expand(
        [
            ("missing", _do_nothing, ["Paveikslėlio atidaryti nepavyko."], False),
            ("on_its_way", _hold_the_image, ["Paveikslėlis įkeliamas…"], False),
            ("drawn", _serve_the_image, [], True),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_image_dialog_says_why_it_shows_no_image(
        self, _, answer, lines, is_drawn
    ):
        answer(self)
        self._open_the_data_tab_with_a_receipt()

        self._press_image()
        self.wait_two_frames()

        shown = self.page.locator("#imgModal p").and_(self.page.locator(":visible"))
        assert (
            shown.all_inner_texts(),
            self.page.locator("#imgModal img").is_visible(),
        ) == (lines, is_drawn)

    def _close_image(self):
        self.page.locator("#imgModal .modal-close").click()
        self.wait_until_idle()

    def _image_modal_state(self):
        sources = self.page.locator("#imgModal img").evaluate_all(
            "images => images.map(image => image.src)"
        )
        return {
            "image": [source.rsplit("/", 1)[-1] for source in sources],
            "shown": self.page.locator("#imgModalContainer").is_visible(),
        }

    # the second open is the second swap into the same modal
    @parameterized.expand(
        [
            ("opens", [_press_image], {"image": ["receipt.jpg"], "shown": True}),
            (
                "closes",
                [_press_image, _close_image],
                {"image": ["receipt.jpg"], "shown": False},
            ),
            (
                "opens_again",
                [_press_image, _close_image, _press_image],
                {"image": ["receipt.jpg"], "shown": True},
            ),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_receipt_image_opens_in_the_image_modal(self, _, acts, expected):
        self._open_the_data_tab_with_a_receipt()
        for act in acts:
            act(self)

        assert self._image_modal_state() == expected

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_closed_image_throws_nothing(self):
        errors = self.watch_page_errors()
        self._open_the_data_tab_with_a_receipt()
        self._press_image()

        self._close_image()
        self.wait_two_frames()

        assert (self._image_modal_state()["shown"], errors) == (False, [])

    # the page's first press: the dialog is still empty
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_failed_image_dialog_throws_nothing(self):
        errors = self.watch_page_errors()
        self._open_the_data_tab_with_a_receipt()
        self.page.route(
            f"**{reverse('core:modal_image')}",
            lambda route: route.fulfill(status=500, body="error"),
        )

        self._press_image()
        self.wait_two_frames()

        assert (self._open_dialogs(), errors) == ([], [])

    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_last_receipt_pressed_is_the_one_shown(self):
        for receipt in ("milk.jpg", "beer.jpg"):
            ExpenseFactory(attachment=receipt)
        self.open(self._index_path())
        self.click_tab("data")

        def press(receipt):
            return lambda: self.page.locator(f'button[data-url$="{receipt}"]').click()

        self.race(
            reverse("core:modal_image"),
            press("milk.jpg"),
            press("beer.jpg"),
            "() => document.querySelector('#imgModalContainer').open",
        )

        assert self._image_modal_state() == {"image": ["beer.jpg"], "shown": True}

    # a save answered late redraws the Tab under the image
    @time_machine.travel("1999-1-1 10:11:12")
    def test_an_open_image_outlives_its_tab_drawn_anew(self):
        self._open_the_data_tab_with_a_receipt()
        self._press_image()
        asked = self._watch_requests(self._data_path())

        self.reload_the_tab()

        assert (asked, self._image_modal_state()) == (
            ["GET"],
            {"image": ["receipt.jpg"], "shown": True},
        )

    def _press_the_date(self):
        self.page.locator(".lead-cell__link").click()

    def _open_dialogs(self):
        return self.page.locator("dialog[open]").evaluate_all(
            "dialogs => dialogs.map(dialog => dialog.id)"
        )

    # its answer comes after another act's: the Tab drawn anew, or a form opened,
    # which was asked for last
    @parameterized.expand(
        [
            (
                "after_a_reload",
                Browser.send_reload,
                "() => !document.querySelector('#tab_content table[data-old]')",
                (["imgModalContainer"], ["receipt.jpg"]),
            ),
            (
                "after_a_form",
                _press_the_date,
                "() => document.querySelector('#mainModalContainer').open",
                (["mainModalContainer"], []),
            ),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_late_image_opens_unless_a_form_was_asked_for_since(
        self, _, act, drawn, expected
    ):
        self._open_the_data_tab_with_a_receipt()

        self.race(
            reverse("core:modal_image"),
            self.page.locator('button[hx-target="#imgModal"]').click,
            lambda: act(self),
            drawn,
        )

        assert (self._open_dialogs(), self._image_modal_state()["image"]) == expected

    # the row's own double click opens its form
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_double_click_on_image_opens_it_alone(self):
        self._open_the_data_tab_with_a_receipt()
        asked = self._watch_requests(reverse("core:modal_image"))

        # both clicks before the first one's answer
        self.race(
            reverse("core:modal_image"),
            self.page.locator('button[hx-target="#imgModal"]').dblclick,
            self.wait_two_frames,
            "() => true",
        )

        assert (asked, self._open_dialogs()) == (["GET"], ["imgModalContainer"])

    # on a phone an open date picker stops the page's scroll
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_form_closed_over_its_date_picker_lets_the_page_scroll(self):
        self.open_at(self._data_path(), 360)
        self.page.locator(
            f'.quick-add__phone-pill[hx-get="{reverse("expenses:new")}"]'
        ).click()
        self.wait_until_idle()
        self.page.locator("#id_date").click()
        held = self.page.locator("body.litepicker-open")
        opened = held.count()

        # by a key: the phone picker's backdrop covers the button
        self.page.locator("#mainModal .modal-header button").press("Enter")
        self.page.locator("#mainModal .modal-form").wait_for(state="detached")

        assert (opened, held.count()) == (1, 0)

    # a save answered late closes the form, or draws it anew with its errors, over a
    # picker no press or key has hidden
    @parameterized.expand(
        [("stored", "1", _do_nothing), ("refused", "", _press_escape)]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_late_save_over_an_open_date_picker_lets_the_page_scroll(
        self, _, quantity, leave
    ):
        ExpenseFactory()
        self.page.set_viewport_size({"width": 360, "height": 1000})
        self._open_update_form()
        self.page.locator("#id_quantity").fill(quantity)

        self.race(
            reverse("expenses:update", args=[Expense.objects.get().pk]),
            lambda: self.page.locator("#_close").click(),
            lambda: self.page.locator("#id_date").click(),
            "() => document.body.classList.contains('litepicker-open')",
        )
        leave(self)
        self.wait_two_frames()

        assert (
            self._open_dialogs(),
            self.page.locator("body.litepicker-open").count(),
        ) == ([], 0)

    def _type_price(self, line, value):
        self.page.locator(f'[name="form-{line}-price"]').fill(value)

    def _open_the_review(self, shop, lang="lt"):
        AccountFactory()
        # after the factory, which writes the journal's language
        Journal.objects.update(lang=lang)
        self.open(reverse("expenses:import"))
        self._read_the_receipt(shop)

    def _read_the_receipt(self, shop):
        self.page.locator("#id_receipt_pdf").set_input_files(FIXTURES / f"{shop}.pdf")
        self._press_read()

    # the file box is empty after each read, so a second press is refused
    def _press_read(self):
        self.page.locator("#upload button").click()
        self.wait_until_idle()

    def _review_totals(self):
        lines_total = self.page.locator("#review tfoot span")
        notice = self.page.locator(
            "xpath=//form[@id='review']/p[contains(., 'Sumos nesutampa')]"
        )
        # one entry per notice found: is_visible would read a lost notice as hidden
        return (
            lines_total.inner_text(),
            lines_total.locator("xpath=..").get_attribute("data-cell"),
            notice.evaluate_all(
                "notices => notices.map(notice => notice.checkVisibility())"
            ),
        )

    # Barbora's line 2 reads 2,80 of the receipt's 71,35, over its 29 lines; Maxima's
    # line 1 reads 3,95 of 15,57, which is the receipt's 14,51 and 1,06 of Shop money
    @parameterized.expand(
        [
            ("off_the_receipt", "barbora", [(1, "12,80")], ("81,35", "", [True])),
            (
                "back_to_the_receipt",
                "barbora",
                [(1, "12,80"), (1, "2,80")],
                ("71,35", "", [False]),
            ),
            # past a thousand, the thousands dot the server draws (Q44.7)
            (
                "past_a_thousand",
                "barbora",
                [(1, "1002,80")],
                ("1.071,35", "", [True]),
            ),
            # every line typed to 0: the total is the empty mark
            (
                "to_nothing",
                "barbora",
                [(line, "0") for line in range(29)],
                (NOTHING, "empty", [True]),
            ),
            (
                "back_to_the_receipt_with_shop_money",
                "maxima",
                [(0, "2,89"), (0, "3,95")],
                ("15,57", "", [False]),
            ),
            # the lines add up to the printed total, so the Shop money is over it
            (
                "off_the_receipt_by_its_shop_money",
                "maxima",
                [(0, "2,89")],
                ("14,51", "", [True]),
            ),
            (
                "below_zero",
                "maxima",
                [(0, "-5,00"), (1, "-0,01")],
                ("5,02", "", [True]),
            ),
            # each text the server refuses counts nothing; it reads " 1,00 " and
            # "5,00 €"
            (
                "unread_by_the_server",
                "maxima",
                [
                    (0, "5,00 €"),
                    (1, "1,2,3"),
                    (2, "0x10"),
                    (3, "Infinity"),
                    (4, " 1,00 "),
                    (5, "0B1"),
                    (6, "0o7"),
                ],
                ("6,00", "", [True]),
            ),
            ("an_exponent", "maxima", [(0, "1e1")], ("11,62", "", [True])),
            ("a_third_decimal", "maxima", [(0, "1.500")], ("11,62", "", [True])),
        ]
    )
    def test_the_import_review_lines_total_follows_a_typed_price(
        self, _, shop, prices, expected
    ):
        self._open_the_review(shop)

        for line, price in prices:
            self._type_price(line, price)

        assert self._review_totals() == expected

    # the field drops the euro sign after the browser's `input`, and the total follows
    # it; any other mark stays, for the server to refuse
    @parameterized.expand(
        [
            ("a_letter", "12,80a", "12.80a", "68,55"),
            ("the_euro_sign", "€12,80", "12.80", "81,35"),
            ("a_thousands_dot", "1.500,50", "1.500.50", "68,55"),
        ]
    )
    def test_the_import_review_lines_total_follows_what_the_field_keeps(
        self, _, typed, kept, total
    ):
        self._open_the_review("barbora")
        self._type_price(1, "")

        price = self.page.locator('[name="form-1-price"]')
        price.press_sequentially(typed)

        assert (price.input_value(), self._review_totals()) == (
            kept,
            (total, "", [True]),
        )

    # no line has an Expense name, so the Save is refused and draws the Review again
    def test_the_totals_follow_a_typed_price_after_a_refused_save(self):
        self._open_the_review("maxima")
        self._type_price(0, "2,89")
        self.page.locator("#review button[type=submit]").click()
        self.page.locator("#review .invalid-feedback").first.wait_for()
        self.wait_until_idle()

        self._type_price(0, "3,95")

        assert self._review_totals() == ("15,57", "", [False])

    def _open_a_review_of_one_line(self):
        ExpenseNameFactory()
        self._open_the_review("maxima")
        lines = self.page.locator("#review [name$='-skip']")
        for line in range(1, lines.count()):
            lines.nth(line).check()
        for field in ("expense_type", "expense_name"):
            self.page.locator(f"[name='form-0-{field}']").select_option(index=1)
            self.wait_until_idle()
        # no skipped line may carry the Shop money
        self.page.locator("[name='shop_money_line'][value='0']").check()
        title = self.page.locator("[name='form-0-title']").input_value()
        self.page.locator("[name='form-0-keyword']").fill(title.split()[0])
        self.save = self.page.locator("#review button[type=submit]")

    def _upload_errors(self):
        errors = self.page.locator("#upload .invalid-feedback").all()
        return [(error.is_visible(), error.inner_text()) for error in errors]

    def test_a_refused_read_keeps_the_open_review_as_typed(self):
        self._open_the_review("maxima")
        self._type_price(0, "2,89")

        self._press_read()

        price = self.page.locator('[name="form-0-price"]')
        assert (self._upload_errors(), price.input_value()) == (
            [(True, REQUIRED)],
            "2,89",
        )

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_review_is_saved_on_the_date_and_account_a_refused_read_left(self):
        other = AccountFactory(title="Other account")
        self._open_a_review_of_one_line()
        self.page.locator("#id_receipt_date").fill("1999-01-05")
        self.page.locator("#id_receipt_account").select_option(str(other.pk))
        self._press_read()
        self._press_read()
        kept = self._read_date()

        self.page.locator("#id_receipt_date").click()
        pickers = [p.is_visible() for p in self.page.locator(".litepicker").all()]
        self._pick_the_15th()
        self.save.click()
        self.wait_until_idle()

        saved = Expense.objects.values_list("date", "account")
        assert (kept, pickers, list(saved)) == (
            "1999-01-05",
            [True],
            [(date(1999, 1, 15), other.pk)],
        )

    def test_a_receipt_read_after_a_refused_one_replaces_the_review(self):
        self._open_the_review("maxima")
        self._press_read()

        self._read_the_receipt("barbora")

        assert (self._upload_errors(), self._review_totals()) == (
            [],
            ("71,35", "", [False]),
        )

    def _press_enter_on(self, selector):
        self.page.locator(selector).focus()
        self.page.keyboard.press("Enter")

    def _type_a_year_later(self):
        self.page.evaluate("() => document.querySelector('#id_receipt_date').focus()")
        self.page.keyboard.press("Control+A")
        self.page.keyboard.type("2000-01-01")

    def _read_date(self):
        return self.page.locator("#id_receipt_date").input_value()

    # the answer draws the posted date again, so one typed since would be lost
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_read_on_its_way_holds_its_date(self):
        self.open(reverse("expenses:import"))
        held = self.hold_request(
            reverse("expenses:import"),
            lambda: self._press_enter_on("#upload button"),
        )

        self._type_a_year_later()
        typed = self._read_date()
        held.continue_()
        self.wait_until_idle()

        assert (typed, self._read_date()) == ("1999-01-01", "1999-01-01")

    @parameterized.expand(FAILED_POSTS)
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_failed_read_lets_its_date_be_typed(self, _, fail):
        self.open(reverse("expenses:import"))
        self.page.route(f"**{reverse('expenses:import')}", fail, times=1)
        self._press_read()

        self._type_a_year_later()

        assert self._read_date() == "2000-01-01"

    @parameterized.expand([("receipt-read",), ("id_receipt_date",)])
    def test_a_refused_read_by_enter_keeps_the_focus(self, focused):
        AccountFactory()
        self.open(reverse("expenses:import"))
        # late enough for the page to have dropped the focus of what it holds
        held = self.hold_request(
            reverse("expenses:import"), lambda: self._press_enter_on(f"#{focused}")
        )
        self.wait_two_frames()
        held.continue_()
        self.wait_until_idle()

        assert (
            self._upload_errors(),
            self.page.evaluate("() => document.activeElement.id"),
        ) == ([(True, REQUIRED)], focused)

    @parameterized.expand(FAILED_POSTS)
    def test_a_failed_read_by_enter_keeps_the_focus(self, _, fail):
        self.open(reverse("expenses:import"))
        held = self.hold_request(
            reverse("expenses:import"), lambda: self._press_enter_on("#receipt-read")
        )
        self.wait_two_frames()
        fail(held)
        self.wait_until_idle()

        assert self.page.evaluate("() => document.activeElement.id") == "receipt-read"

    def test_a_refused_read_leaves_the_focus_in_the_review(self):
        self._open_the_review("maxima")
        held = self.hold_request(
            reverse("expenses:import"), lambda: self._press_enter_on("#receipt-read")
        )
        self.page.locator('[name="form-0-price"]').focus()
        held.continue_()
        self.wait_until_idle()

        assert (
            self._upload_errors(),
            self.page.evaluate("() => document.activeElement.name"),
        ) == ([(True, REQUIRED)], "form-0-price")

    # a good read gives the focus back to its button, and the file box is empty again
    @parameterized.expand(
        [
            ("held", _do_nothing, ["POST"], []),
            ("pressed_again", _let_enter_go, ["POST"] * 2, [(True, REQUIRED)]),
        ]
    )
    def test_only_a_second_press_of_enter_reads_again(self, _, between, posts, errors):
        AccountFactory()
        self.open(reverse("expenses:import"))
        asked = self._watch_requests(reverse("expenses:import"))
        self.page.locator("#id_receipt_pdf").set_input_files(FIXTURES / "maxima.pdf")
        self.page.locator("#receipt-read").focus()

        self.page.keyboard.down("Enter")
        self.page.locator("#review").wait_for()
        self.wait_until_idle()
        between(self)
        self.page.keyboard.down("Enter")
        self.wait_until_idle()

        assert (asked, self._upload_errors()) == (posts, errors)

    def test_a_double_click_reads_a_receipt_once(self):
        self.open(reverse("expenses:import"))
        asked = self._watch_requests(reverse("expenses:import"))

        # both clicks before the first one's answer
        self.page.locator("#upload button").evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        assert asked == ["POST"]

    def test_a_double_click_saves_a_receipt_once(self):
        self._open_a_review_of_one_line()

        # both clicks before the first one's answer
        self.save.evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        assert Expense.objects.count() == 1

    def test_a_second_click_while_the_next_page_loads_saves_no_receipt(self):
        self._open_a_review_of_one_line()
        self.save.scroll_into_view_if_needed()
        box = self.save.bounding_box()
        # a 204 to the next page leaves the browser on this one, as a slow answer does
        self.page.route(
            lambda url: "/import/" not in url, lambda route: route.fulfill(status=204)
        )

        posts = []
        with self.page.expect_request(lambda request: request.is_navigation_request()):
            self.page.mouse.click(box["x"] + 5, box["y"] + 5)
        self.page.on("request", lambda request: posts.append(request.url))
        self.page.mouse.click(box["x"] + 5, box["y"] + 5)
        self.wait_two_frames()

        assert posts == []

    # Playwright's browser restores no page: the event a restored one gets, by script
    @parameterized.expand([("saved", True, 1), ("not_saved", False, 0)])
    def test_back_to_a_review_reloads_one(self, _, saved, reloads):
        self._open_a_review_of_one_line()
        if saved:
            self.page.route(
                lambda url: "/import/" not in url,
                lambda route: route.fulfill(status=204),
            )
            with self.page.expect_request(lambda r: r.is_navigation_request()):
                self.save.click()
        loads = []
        self.page.route(
            f"**{reverse('expenses:import')}",
            lambda route: (loads.append(route.request.url), route.fulfill(status=204)),
        )

        self.page.evaluate("() => dispatchEvent(new PageTransitionEvent('pageshow'))")
        self.wait_two_frames()

        assert len(loads) == reloads

    @parameterized.expand(FAILED_POSTS)
    def test_a_receipt_after_a_failed_save_is_saved(self, _, fail):
        self._open_a_review_of_one_line()
        self.page.route(f"**{reverse('expenses:import_save')}", fail, times=1)

        stored = []
        for _ in range(2):
            self.save.click()
            self.wait_until_idle()
            stored.append(Expense.objects.count())

        assert stored == [0, 1]

    # the server counts it as nought, the page's own script adds it up
    def test_a_refused_save_totals_a_price_past_its_column(self):
        self._open_the_review("maxima")
        self._type_price(0, "30000000")
        self.page.locator("#review button[type=submit]").click()
        self.page.locator("#review .invalid-feedback").first.wait_for()
        self.wait_until_idle()

        assert self._review_totals() == ("30.000.011,62", "", [True])

    # Barbora's 71,35 with its 2,80 line typed anew
    def test_the_lines_total_reads_the_separators_of_the_journals_language(self):
        self._open_the_review("barbora", "en")
        total = self.page.locator("#review tfoot span")
        drawn = (total.is_visible(), total.inner_text())

        self._type_price(1, "1165.95")

        assert (drawn, (total.is_visible(), total.inner_text())) == (
            (True, "71.35"),
            (True, "1,234.50"),
        )

    # Q382: htmx gives the focus back by id; the sticky head's placeholder keeps none
    def test_a_keyboard_sort_on_a_type_header_keeps_its_focus(self):
        ExpenseFactory()
        self.open(reverse("expenses:tab_types"))
        header = "#types-sort-this_year"
        self.page.evaluate(
            "(header) => document.querySelector(header)?.focus()", header
        )
        self.page.keyboard.press("Enter")
        self.wait_until_idle()

        assert self.page.evaluate(
            "(header) => [document.activeElement.id,"
            " document.querySelectorAll(header).length]",
            header,
        ) == [header[1:], 1]

    # the sort's answer comes back late, after the Tab clicked next has drawn
    def test_the_last_control_clicked_draws_into_the_tab_content(self):
        ExpenseFactory()
        self.open(self._index_path())
        self.click_tab("types")
        self.race(
            "order=",
            lambda: self.page.locator("#types-sort-this_year").click(),
            lambda: self.page.locator("#tab-data").click(),
            "() => !!document.querySelector('#tab_content #search-form')",
        )

        assert self.page.evaluate(
            "() => [!!document.querySelector('#tab_content #search-form'),"
            " !!document.querySelector('#tab_content .sorted-table')]"
        ) == [True, False]

    # each control's answer into the Tab content is drawn over the other Tab's late one
    @parameterized.expand(
        [
            (
                "sort_control",
                "types",
                lambda test: None,
                lambda test: test.page.locator("#types-pick-this_year").click(),
            ),
            (
                "filter_line",
                "data",
                lambda test: None,
                lambda test: test.page.locator(
                    ".filter-line__item:not([aria-current])"
                ).first.click(),
            ),
            (
                "search_form",
                "data",
                lambda test: None,
                lambda test: test._send_search("maistas"),
            ),
            (
                "reset",
                "data",
                lambda test: None,
                lambda test: test.page.get_by_role("button", name="Išvalyti").click(),
            ),
            (
                "paging",
                "data",
                lambda test: test._search_again("maistas"),
                lambda test: test.page.locator(
                    "#tab_content .pagination a", has_text="2"
                ).click(),
            ),
        ]
    )
    def test_a_controls_answer_is_drawn_over_a_tabs_late_one(
        self, _, shown, setup, control
    ):
        expense_type = ExpenseTypeFactory(title="Maistas")
        ExpenseFactory.create_batch(
            51,
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(parent=expense_type),
        )
        self.open(self._index_path())
        self.click_tab(shown)
        setup(self)
        late = {"types": "data", "data": "types"}[shown]
        self.race(
            f"/expenses/{late}/",
            lambda: self.page.locator(f"#tab-{late}").click(),
            lambda: control(self),
            f"() => !!document.querySelector("
            f"'#tab_content {TAB_HOOKS[shown]}:not([data-old])')",
        )

        assert (
            self.page.evaluate(
                f"() => !!document.querySelector('#tab_content {TAB_HOOKS[late]}')"
            )
            is False
        )

    # the form carries its hx-sync for its buttons and for itself
    def test_a_tab_pressed_last_opens_over_a_late_search(self):
        ExpenseFactory()
        self.open(self._index_path())
        self.click_tab("data")
        types = "() => !!document.querySelector('#tab_content .sorted-table')"
        self.race(
            "/expenses/index/",
            lambda: self.page.locator("#tab-index").click(),
            lambda: self.race(
                "search=maistas",
                lambda: self._send_search("maistas"),
                lambda: self.page.locator("#tab-types").click(),
                types,
            ),
            types,
        )

        assert self.page.evaluate(types) is True

    # a save's reload waits for the sort asked before it, then keeps its order
    def test_a_reload_is_drawn_after_a_late_sort_in_its_order(self):
        ExpenseFactory()
        self.open(self._index_path())
        self.click_tab("types")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self.race(
            "order=this_year",
            lambda: self.page.locator("#types-sort-this_year").click(),
            lambda: self.page.evaluate("() => htmx.trigger(document.body, 'reload')"),
            "() => true",
        )

        sorted_types = f"{self.live_server_url}/expenses/types/?order=this_year"
        assert (asked, self.page.url) == ([sorted_types] * 2, sorted_types)

    # a control in the shown Tab cancels the clicked Tab's load: the shown one stays
    # marked open
    def test_a_tab_whose_load_is_cancelled_is_not_marked_open(self):
        ExpenseFactory()
        self.open(self._index_path())
        self.click_tab("types")
        self.race(
            "/expenses/data/",
            lambda: self.page.locator("#tab-data").click(),
            lambda: self.page.locator("#types-sort-this_year").click(),
            "() => location.search === '?order=this_year'",
        )

        assert self.page.evaluate(
            "() => [[...document.querySelectorAll('[role=tab].active')]"
            ".map(tab => tab.id),"
            " document.querySelector('#tab_content').getAttribute('aria-labelledby'),"
            " location.pathname + location.search]"
        ) == [["tab-types"], "tab-types", "/expenses/types/?order=this_year"]

    # the subnav sits outside the swap, so Alpine alone moves the open mark
    def test_a_clicked_tab_is_the_one_marked_open(self):
        self.open(self._index_path())
        self.click_tab("types")

        assert self.page.evaluate(
            "() => [...document.querySelectorAll('[role=tab]')].map(tab => [tab.id,"
            " tab.classList.contains('active'), tab.getAttribute('aria-selected'),"
            " tab.getAttribute('tabindex')])"
        ) == [
            ["tab-index", False, "false", "-1"],
            ["tab-data", False, "false", "-1"],
            ["tab-types", True, "true", "0"],
        ]
