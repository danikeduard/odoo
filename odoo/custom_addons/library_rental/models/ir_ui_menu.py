from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def remove_obsolete_library_report_menus(self):
        for xmlid in (
            "menu_library_report_create",
            "menu_library_report_history",
            "menu_library_report_overdue_loans",
        ):
            menu = self.env.ref(
                f"library_rental.{xmlid}",
                raise_if_not_found=False,
            )
            if menu:
                menu.unlink()
