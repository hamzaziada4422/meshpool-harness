---
name: finance-reconciliation
description: Reconcile an account by comparing the ledger with a bank, payment provider, subledger or other company, explain every difference and give the journals. Use for bank and payment reconciliations, ledger to subledger, intercompany and month-end accounts that don't tie.
---

# Reconciliation

It is finished when every item has a name and the difference left is zero, or is shown as what it is.

## Match

1. Same account, same cut-off date, same currency on both sides. Take each side's closing balance from its own source, and check that opening + movements = closing on both.
2. Clean the keys (spaces, leading zeros, prefixes), keep the original beside them. Look for duplicates before matching: the same reference twice, or the same amount, date and customer.
3. Match on reference and amount, then on reference alone (the amounts differ), then on amount within a few days. One payout may stand for many orders less fees: match the group.
4. What stays on either side is your list of items. Code matches; you read what is left.

## Sort what is left

- **We just wait**: in one book now, in the other within days (payouts under way, cheques not cashed). No journal. Check it against the next month if you have it. Late is something you show, not assume: other items of the same kind were booked as late as this one. If the ledger books all the others on the day itself, this one is missing: book it.
- **We book it**: fees, interest, chargebacks, refunds, duplicates, wrong amount or account. One journal each. Fees charged this month are this month's cost, also when the payout they came off arrives next month.
- **We ask**: nobody can tell from the files. Name the item, the amount, whom to ask.

An item older than a month is not timing any more. Two errors that cancel each other out are still two items.

## The sheet

If they have last month's, copy it and keep its layout, order and names. Else: balance in our ledger, items by group with date, reference, amount and what it is, balance it should be, balance of the other side, difference left. Totals and the difference are formulas. The same item from last month that is still open is marked.

A difference you can't explain stands in its own line with its amount. Never a plug, never rounding.

## Journals

Only when asked, or when their sheet has them. Date, account, name, debit, credit, text with the reference. Each one balances. Leave out what will clear by itself. Show the balance after booking: it equals the other side plus the items you wait for.

If they want only the numbers, give the sheet and one sentence: tied or not, by how much, and what to do.
