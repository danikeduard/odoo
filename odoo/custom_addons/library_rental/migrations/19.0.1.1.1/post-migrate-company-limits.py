from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    parameters = env["ir.config_parameter"]
    env["res.company"].search([]).write(
        {
            "library_max_unpaid_fine": float(
                parameters.get_param("library_rental.max_unpaid_fine", "100")
            ),
            "library_max_open_loans": int(
                parameters.get_param("library_rental.max_open_loans", "5")
            ),
        }
    )
