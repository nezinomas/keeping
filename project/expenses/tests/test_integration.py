from datetime import date

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import CHART_ARRIVALS, Browser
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
        assert self.overview_chart_drawn(
            self._index_path(), "chart-months-container", tabs
        )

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
        account = AccountFactory()
        expense_type = ExpenseTypeFactory()
        expense_name = ExpenseNameFactory()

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

    def test_add_one_expense_and_hit_enter_key(self):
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
            "Expense Type",
            "Expense Name",
            "123,45",
        )

    @time_machine.travel("1999-12-01 10:11:12")
    def test_add_two_expenses(self):
        account = AccountFactory()
        first = ExpenseNameFactory()
        second = ExpenseNameFactory(
            title="Expense Name 1", parent=ExpenseTypeFactory(title="Expense Type 1")
        )

        self._open_add_expense(self._data_path())
        for name, total, submit in [
            (first, "123.45", "_new"),
            (second, "65.78", "_close"),
        ]:
            self._select(name.parent, name, account)
            self.page.locator("#id_total_sum").fill(total)
            self.page.locator("#add_price").click()
            self.page.locator(f"#{submit}").click()
            self.wait_until_idle()

        expenses = sorted(
            (expense["type"], expense["name"], expense["price"], expense["account"])
            for expense in self.listed_rows(COLUMNS)
        )
        assert expenses == [
            ("Expense Type", "Expense Name", "123,45", "Account1"),
            ("Expense Type 1", "Expense Name 1", "65,78", "Account1"),
        ]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_empty_required_fields(self):
        self._open_add_expense(self._index_path())

        self._press_close_submit()

        feedback = "div[@class='invalid-feedback']"
        errors = {
            field: self.page.locator(
                f"xpath=//*[@id='id_{field}']/ancestor::div[{feedback}][1]/{feedback}"
            ).inner_text()
            for field in ("expense_type", "expense_name", "price")
        }
        assert errors == {
            "expense_type": "Šis laukas yra privalomas.",
            "expense_name": "Šis laukas yra privalomas.",
            "price": "Įsitikinkite, kad reikšmė yra didesnė arba lygi 0.01.",
        }

    @parameterized.expand([("lt", "sausis"), ("en", "January")])
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_date_picker_names_its_month_in_the_journals_language(
        self, lang, month
    ):
        Journal.objects.update(lang=lang)
        self._open_add_expense(self._index_path())

        self.page.locator("#id_date").click()

        picker = self.page.locator(".litepicker .month-item-name")
        assert picker.inner_text() == month

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_reopened_form_leaves_one_date_picker(self):
        self._open_add_expense(self._index_path())
        self._press_the_close_button()
        self._press_add_expense()

        self.page.locator("#id_date").click()

        pickers = self.page.locator(".litepicker").all()
        assert [p.locator(".month-item-name").inner_text() for p in pickers] == [
            "sausis"
        ]

    @time_machine.travel("1999-1-1 10:11:12")
    def test_update_one_expense_price(self):
        ExpenseFactory()

        self._open_update_form()

        assert self.page.locator("#id_price").input_value() == "1.12"

        self.page.locator("#id_total_sum").fill("5.36")
        self.page.locator("#add_price").click()

        self._press_close_submit()

        assert not self.page.locator("#mainModal .invalid-feedback").count()
        assert [expense["price"] for expense in self.listed_rows(COLUMNS)] == ["6,48"]

    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        assert self.search_help_on_load(self._data_path()) == ("false", [False, False])

    # the search re-renders the whole tab, the form with it, so the help comes back
    # folded (the design's call)
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_search_example_clicked_shows_its_search_under_a_refolded_help(self):
        ExpenseFactory(remark="dovana")
        ExpenseFactory(remark="kita")

        box, switch = self.click_a_search_example(self._data_path(), "-r dovana")

        assert (
            box,
            [expense["remark"] for expense in self.listed_rows(COLUMNS)],
            switch,
        ) == ("-r dovana", ["dovana"], "false")

    @time_machine.travel("1999-1-1 10:11:12")
    def test_search_results_stay_after_a_save_and_a_reload(self):
        ExpenseFactory(remark="xxxx")
        ExpenseFactory(remark="yyyy")

        self._search("xxxx")
        pushed = self.page.url

        self._save_the_first_row()
        after_save = [expense["remark"] for expense in self.listed_rows(COLUMNS)]

        self.page.reload()
        self.wait_until_idle()

        assert pushed.endswith("/expenses/data/1/?search=xxxx")
        assert after_save == ["xxxx"]
        assert [expense["remark"] for expense in self.listed_rows(COLUMNS)] == ["xxxx"]
        assert self.page.locator("#id_search").input_value() == "xxxx"

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_save_on_a_later_search_page_stays_on_it(self):
        for cents in range(100, 155):
            ExpenseFactory(remark="xxxx", price=cents)

        self._search("xxxx")
        # the page's number, before the next-page arrow to the same page
        page_link = self.page.locator(".pagination a[hx-get*='page=2']").first
        # the quick-add bar is fixed over the page's foot, where the pager sits
        page_link.evaluate("link => link.scrollIntoView({block: 'center'})")
        page_link.click()
        self.wait_until_idle()
        page_two = [expense["price"] for expense in self.listed_rows(COLUMNS)]

        self._save_the_first_row()

        active = self.page.locator(".pagination .active").inner_text()
        assert active == "2"
        assert [expense["price"] for expense in self.listed_rows(COLUMNS)] == page_two

    def _search(self, text):
        self.open(self._data_path())
        search = self.page.locator("#id_search")
        search.fill(text)
        search.press("Enter")
        self.wait_until_idle()

    def _save_the_first_row(self):
        self._press_edit()
        self._press_close_submit()

    def _modal_display(self):
        return self.style_of("#mainModalContainer", "display")

    @time_machine.travel("1999-1-1 10:11:12")
    def test_delete_closes_the_modal_and_refreshes_the_table(self):
        ExpenseFactory(remark="AAAA")
        ExpenseFactory(remark="BBBB")

        self.open(self._data_path())

        # the first row's
        self.page.locator(".delete-col a").first.click()
        self.wait_until_idle()
        assert self._modal_display() == "block"

        self._press_close_submit()

        assert self._modal_display() == "none"
        assert len(self.listed_rows(COLUMNS)) == 1

    def _click_the_backdrop(self):
        # the dialog covers the container's centre, so press near its corner
        self.page.locator("#mainModalContainer").click(position={"x": 5, "y": 5})

    def _press_the_close_button(self):
        # the header's, before the footer's Close
        self.page.locator("#mainModal .modal-close").first.click()

    def _press_escape(self):
        self.page.keyboard.press("Escape")

    @parameterized.expand(
        [
            ("backdrop", _click_the_backdrop),
            ("button", _press_the_close_button),
            ("escape", _press_escape),
            ("save", _press_close_submit),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_modal_closes_by_each_way_out(self, _, close):
        ExpenseFactory()
        self._open_update_form()
        assert self._modal_display() == "block"

        close(self)
        self.wait_until_idle()

        assert self._modal_display() == "none"
        assert not self.page.locator("#mainModal .modal-form").count()

    def _submit_new(self):
        self.page.locator("#_new").click()
        self.wait_until_idle()

    def _fill_and_insert(self):
        self.page.locator("#id_total_sum").fill("123.45")
        self.page.locator("#add_price").click()
        self.page.locator("#id_remark").fill("AAAA")
        self.page.locator("#id_exception").click()
        self._submit_new()

    def _insert_form_state(self):
        def weight(field):
            return int(self.style_of(f"#id_{field}", "font-weight"))

        return {
            **{
                field: self.page.locator(f"#id_{field}").input_value()
                for field in ("price", "quantity", "remark")
            },
            "exception": self.page.locator("#id_exception").is_checked(),
            # the price reads bolder than the fields beside it
            "price bolder than quantity": weight("price") > weight("quantity"),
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
                    "price bolder than quantity": True,
                    "invalid": ["id_price"],
                    "feedback": [
                        "Įsitikinkite, kad reikšmė yra didesnė arba lygi 0.01."
                    ],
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
                    "price bolder than quantity": True,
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
        ExpenseFactory(attachment="receipt.jpg")
        # from Apžvalga, so imgModal's container arrives with the Duomenys swap
        self.open(self._index_path())
        self.click_tab("data")
        for act in acts:
            act(self)

        assert self._image_modal_state() == expected

    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_image_modal_covers_the_window_with_its_dialog_centred(self):
        ExpenseFactory(attachment="receipt.jpg")
        self.open(self._index_path())
        self.click_tab("data")
        self.page.locator('button[hx-target="#imgModal"]').click()
        self.wait_until_idle()

        box = self.page.evaluate(
            "() => { const rect = id => document.getElementById(id)"
            ".getBoundingClientRect();"
            "const shade = rect('imgModalContainer'), dialog = rect('imgModal');"
            "return {"
            "  covers: [shade.left, shade.top, shade.width - window.innerWidth,"
            "    shade.height - window.innerHeight].every(gap => Math.abs(gap) <= 2),"
            "  centred: Math.abs(dialog.left - (window.innerWidth - dialog.right)) <= 2,"
            "  narrower: dialog.width < window.innerWidth,"
            "}; }"
        )

        assert box == {"covers": True, "centred": True, "narrower": True}

    def _type_price(self, line, value):
        self.page.locator(f'[name="form-{line}-price"]').fill(value)

    def _review_totals(self):
        lines_total = self.page.locator("#review tfoot span")
        notice = self.page.locator(
            "xpath=//form[@id='review']/p[contains(., 'Sumos nesutampa')]"
        )
        return lines_total.inner_text(), notice.is_visible()

    def test_the_import_review_lines_total_follows_a_typed_price(self):
        AccountFactory()
        self.open(reverse("expenses:import"))
        self.page.locator("#id_pdf").set_input_files(FIXTURES / "barbora.pdf")
        self.page.locator("#upload button").click()
        self.wait_until_idle()

        # line 2 reads 2,80 of the receipt's 71,35
        self._type_price(1, "12,80")
        assert self._review_totals() == ("81,35", True)

        self._type_price(1, "2,80")
        assert self._review_totals() == ("71,35", False)
