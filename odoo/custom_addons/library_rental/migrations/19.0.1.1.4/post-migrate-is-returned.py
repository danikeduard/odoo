from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    lines = env["library.loan.line"].search(
        [("return_date", "!=", False), ("is_returned", "=", False)]
    )
    lines._set_returned_flag()
