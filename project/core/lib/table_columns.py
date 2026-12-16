# The expense tables' own columns, beside one column per Expense type title,
# which therefore may not take these names.
DATE = "date"
SAVINGS = "savings"
TOTAL = "total"
RESERVED = (DATE, SAVINGS, TOTAL)

# The Index's series, the year's balance's columns (`SAVINGS` too): services title
# their month sums with these; the balance adds `BALANCE` and `MONEY_FLOW`.
INCOMES = "incomes"
EXPENSES = "expenses"
SAVINGS_CLOSE = "savings_close"
ACCOUNT_FEE = "savings_account_fee"
BORROW = "borrow"
BORROW_RETURN = "borrow_return"
LEND = "lend"
LEND_RETURN = "lend_return"
BALANCE = "balance"
MONEY_FLOW = "money_flow"
