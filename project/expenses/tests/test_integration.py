from datetime import date, timedelta

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import CHART_ARRIVALS, Browser
from ...core.tests.utils import at_least
from ...journals.models import Journal
from .factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory
from .receipts.pdfs import FIXTURES

pytestmark = pytest.mark.django_db

# expense_list.html's cells, up to the edit and delete links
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

        assert (
            self.read_chart(
                "chart-months-container",
                "c.tooltip.refresh(c.series.map(s => s.points[0]));"
                " return c.tooltip.label.text.element.innerText.split('\\n')"
                ".filter(Boolean).at(-1);",
            )
            == "● 1999: 1.234,56€"
        )

    # each year's column a tint inside a drawn edge of its ramp step, last year the
    # palest (Q359)
    @parameterized.expand(
        [
            (
                "fill",
                "style.fill",
                lambda test: [test.skin("year-0-tint"), test.skin("year-5-tint")],
            ),
            (
                "edge",
                "style.stroke",
                lambda test: [test.skin("year-0"), test.skin("year-5")],
            ),
            ("edge_drawn", "parseFloat(style.strokeWidth) > 0", lambda _: [True, True]),
        ]
    )
    def test_the_month_chart_draws_each_year_as_a_tint_inside_its_edge(
        self, _, read, expected
    ):
        ExpenseFactory(date=date(1998, 1, 1), price=1000)
        ExpenseFactory(date=date(1999, 1, 1), price=1000)
        self.open(self._index_path())

        assert self.read_chart(
            "chart-months-container",
            "return c.series.map(s => {"
            " const style = getComputedStyle(s.points[0].graphic.element);"
            f" return {read}; }});",
        ) == expected(self)

    def _index_path(self):
        return reverse("expenses:index")

    def _data_path(self):
        return reverse("expenses:tab_data", args=[date.today().month])

    def _open_add_expense(self, path):
        self.open(path)
        self._press_add_expense()

    def _press_add_expense(self):
        self.page.locator(
            f'.quick-add__pill[hx-get="{reverse("expenses:new")}"]'
        ).click()
        self.wait_until_idle()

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
        self.page.locator("a.edit").first.click()
        self.wait_until_idle()

    def _press_close_submit(self):
        self.page.locator("#_close").click()
        self.wait_until_idle()

    def _add_to_the_price(self, total):
        self.page.locator("#id_total_sum").fill(total)
        self.page.locator("#add_price").click()

    def test_enter_in_the_sum_saves_it_as_the_expenses_price(self):
        self._fill_selects()

        price = self.page.locator("#id_total_sum")
        price.fill("123.45")
        price.press("Enter")

        self.page.locator("#id_quantity").press("Enter")
        self.wait_until_idle()

        self._press_escape()
        self.wait_until_idle()

        [expense] = self.listed_rows(COLUMNS)
        assert (expense["type"], expense["name"], expense["price"]) == (
            "Maistas",
            "Pienas",
            "123,45",
        )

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

        errors = {
            # the field's wrapper holds its feedback
            field: self.page.locator(
                f"div:has(#id_{field}) > .invalid-feedback"
            ).inner_text()
            for field in ("expense_type", "expense_name", "price")
        }
        # a hidden modal's texts still read: the errors are read in an open one
        assert (self._modal_display(), errors) == (
            "block",
            {
                "expense_type": "Šis laukas yra privalomas.",
                "expense_name": "Šis laukas yra privalomas.",
                "price": at_least("0.01"),
            },
        )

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
        assert (name.is_visible(), name.inner_text()) == (True, month)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_reopened_form_leaves_one_date_picker(self):
        Journal.objects.update(lang="lt")
        self._open_add_expense(self._index_path())
        self._press_the_close_button()
        self._press_add_expense()

        self.page.locator("#id_date").click()

        names = [
            picker.locator(".month-item-name")
            for picker in self.page.locator(".litepicker").all()
        ]
        assert [(name.is_visible(), name.inner_text()) for name in names] == [
            (True, "sausis")
        ]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_sum_adds_to_the_price_the_form_holds(self):
        ExpenseFactory(price=112)

        self._open_update_form()

        self._add_to_the_price("5.36")

        self._press_close_submit()

        assert not self.page.locator("#mainModal .invalid-feedback").count()
        assert [expense["price"] for expense in self.listed_rows(COLUMNS)] == ["6,48"]

    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        assert self.search_help_on_load(self._data_path()) == ("false", [False, False])

    # the search re-renders the whole tab, the form with it, so the help comes back
    # folded (the design's call)
    @parameterized.expand(
        [
            ("box", "-r dovana"),
            ("rows", ["dovana"]),
            ("switch", "false"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_search_example_clicked_shows_its_search_under_a_refolded_help(
        self, part, expected
    ):
        ExpenseFactory(remark="dovana")
        ExpenseFactory(remark="kita")

        box, switch = self.click_a_search_example(self._data_path(), "-r dovana")
        rows = [expense["remark"] for expense in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "switch": switch}[part] == expected

    def _search(self, text):
        self.open(self._data_path())
        search = self.page.locator("#id_search")
        search.fill(text)
        search.press("Enter")
        self.wait_until_idle()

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

    def _modal_display(self):
        return self.style_of("#mainModalContainer", "display")

    @time_machine.travel("1999-1-2 10:11:12")
    def test_a_delete_refreshes_the_table(self):
        ExpenseFactory(remark="AAAA", date=date(1999, 1, 1))
        ExpenseFactory(remark="BBBB", date=date(1999, 1, 2))

        self.open(self._data_path())

        # the first row's, the latest
        self.page.locator(".delete-col a").first.click()
        self.wait_until_idle()
        self._press_close_submit()

        assert [expense["remark"] for expense in self.listed_rows(COLUMNS)] == ["AAAA"]

    def _click_the_backdrop(self):
        # the dialog covers the container's centre, so press near its corner
        self.page.locator("#mainModalContainer").click(position={"x": 5, "y": 5})

    def _press_the_close_button(self):
        # the header's, before the footer's Close
        self.page.locator("#mainModal .modal-close").first.click()

    def _press_escape(self):
        self.page.keyboard.press("Escape")

    def _take_no_way_out(self):
        pass

    # (the modal's display, its forms) once the update form is open and a way out
    # is taken, or none
    @parameterized.expand(
        [
            ("backdrop", _click_the_backdrop, ("none", 0)),
            ("button", _press_the_close_button, ("none", 0)),
            ("escape", _press_escape, ("none", 0)),
            ("save", _press_close_submit, ("none", 0)),
            ("opened", _take_no_way_out, ("block", 1)),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_modal_stays_open_until_a_way_out_closes_it(self, _, act, expected):
        ExpenseFactory()
        self._open_update_form()

        act(self)
        self.wait_until_idle()

        assert (
            self._modal_display(),
            self.page.locator("#mainModal .modal-form").count(),
        ) == expected

    def _submit_new(self):
        self.page.locator("#_new").click()
        self.wait_until_idle()

    def _fill_and_insert(self):
        self._add_to_the_price("123.45")
        self.page.locator("#id_remark").fill("AAAA")
        self.page.locator("#id_exception").click()
        self._submit_new()

    def _weight(self, field):
        return int(self.style_of(f"#id_{field}", "font-weight"))

    def test_the_price_reads_bolder_than_the_quantity(self):
        self._open_add_expense(self._data_path())

        assert self._weight("price") > self._weight("quantity")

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
            "feedback": self.page.locator(
                "#mainModal .invalid-feedback"
            ).all_inner_texts(),
        }

    @parameterized.expand(
        [
            (
                "an_empty_insert_names_its_error",
                [],
                {
                    "price": "0.00",
                    "quantity": "1",
                    "remark": "",
                    "exception": False,
                    "invalid": ["id_price"],
                    "feedback": [at_least("0.01")],
                },
            ),
            (
                "a_filled_insert_clears_the_form_and_the_error",
                [_fill_and_insert],
                {
                    "price": "0.0",
                    "quantity": "1",
                    "remark": "",
                    "exception": False,
                    "invalid": [],
                    "feedback": [],
                },
            ),
        ]
    )
    def test_an_insert_leaves_the_form_as_its_input_asks(self, _, acts, expected):
        self._fill_selects()
        self._submit_new()
        for act in acts:
            act(self)

        assert self._insert_form_state() == expected

    def _open_the_data_tab_with_a_receipt(self):
        ExpenseFactory(attachment="receipt.jpg")
        # from Apžvalga, so imgModal's container arrives with the Duomenys swap
        self.open(self._index_path())
        self.click_tab("data")

    def _press_image(self):
        self.page.locator('button[hx-target="#imgModal"]').click()
        self.wait_until_idle()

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

    # its shade covers the window; its dialog sits centred and narrower than it
    @parameterized.expand(
        [
            (
                "shade_covers_the_window",
                "[shade.left, shade.top, shade.width - window.innerWidth,"
                " shade.height - window.innerHeight].every(gap => Math.abs(gap) <= 2)",
            ),
            (
                "dialog_centred",
                "Math.abs(dialog.left - (window.innerWidth - dialog.right)) <= 2",
            ),
            ("dialog_narrower", "dialog.width < window.innerWidth"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_image_modal_lays_out_its_shade_and_dialog(self, _, relation):
        self._open_the_data_tab_with_a_receipt()
        self._press_image()

        assert self.page.evaluate(
            "() => { const rect = id => document.getElementById(id)"
            ".getBoundingClientRect();"
            " const shade = rect('imgModalContainer'), dialog = rect('imgModal');"
            f" return {relation}; }}"
        )

    def _type_price(self, line, value):
        self.page.locator(f'[name="form-{line}-price"]').fill(value)

    def _review_totals(self):
        lines_total = self.page.locator("#review tfoot span")
        notice = self.page.locator(
            "xpath=//form[@id='review']/p[contains(., 'Sumos nesutampa')]"
        )
        # one entry per notice found: is_visible would read a lost notice as hidden
        return lines_total.inner_text(), notice.evaluate_all(
            "notices => notices.map(notice => notice.checkVisibility())"
        )

    # line 2 reads 2,80 of the receipt's 71,35
    @parameterized.expand(
        [
            ("off_the_receipt", ["12,80"], ("81,35", [True])),
            ("back_to_the_receipt", ["12,80", "2,80"], ("71,35", [False])),
        ]
    )
    def test_the_import_review_lines_total_follows_a_typed_price(
        self, _, prices, expected
    ):
        AccountFactory()
        self.open(reverse("expenses:import"))
        self.page.locator("#id_pdf").set_input_files(FIXTURES / "barbora.pdf")
        self.page.locator("#upload button").click()
        self.wait_until_idle()

        for price in prices:
            self._type_price(1, price)

        assert self._review_totals() == expected

    # the sticky head's script overwrites the thead's class, so the arrow keys on the
    # header's own button (ticket 14 start); Bootstrap Icons' chevron-up, the name's
    def test_the_sorted_type_header_shows_its_arrow(self):
        ExpenseFactory()
        self.open(reverse("expenses:tab_types"))

        assert self.page.evaluate(
            "() => { const button = document.querySelector('th[aria-sort] > .sort-th');"
            " if (!button) return null;"
            " const arrow = getComputedStyle(button, '::before');"
            " return [arrow.content, arrow.visibility]; }"
        ) == [f'"{chr(0xF286)}"', "visible"]

    # on a phone the type table scrolls inside its own box, which sits right under
    # its Sort control, the page itself no wider than the window
    def test_the_type_table_scrolls_in_its_box_under_its_control_on_a_phone(self):
        ExpenseFactory()
        self.open_at(reverse("expenses:tab_types"), 360)

        assert self.page.evaluate(
            "() => { const box = document.querySelector('#tab_content .table-responsive');"
            " const control = document.querySelector('.sort-control');"
            " if (!box || !control) return null;"
            " const gap = box.getBoundingClientRect().top"
            "  - control.getBoundingClientRect().bottom;"
            " return [document.documentElement.scrollWidth"
            "  <= document.documentElement.clientWidth,"
            "  box.scrollWidth > box.clientWidth,"
            "  Math.abs(gap - parseFloat(getComputedStyle(control).marginBottom)) <= 1];"
            " }"
        ) == [True, True, True]

    # Q382: htmx gives the focus back by id; the sticky head's floating copy keeps none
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
