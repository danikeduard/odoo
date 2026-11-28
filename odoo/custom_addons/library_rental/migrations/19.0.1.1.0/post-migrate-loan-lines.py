from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Loan = env["library.loan"]
    Line = env["library.loan.line"]
    today = fields.Date.context_today(Loan)

    for loan in Loan.search([("copy_id", "!=", False)]):
        if not loan.line_ids:
            Line.with_context(library_rental_migration=True).create(
                {
                    "loan_id": loan.id,
                    "copy_id": loan.copy_id.id,
                    "loan_date": loan.loan_date,
                    "return_date": loan.return_date,
                    "fine_paid": loan.fine_paid,
                    "fine_calculated_on": today,
                }
            )
        if not loan.name or loan.name in ("New", "Новий"):
            loan.name = env["ir.sequence"].next_by_code("library.loan") or "Новий"
        loan.write(
            {
                "copy_id": False,
                "return_date": False,
                "fine_paid": False,
            }
        )


