from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


RETURN_CONDITION_SELECTION = [
    ("available", "Доступний"),
    ("lost", "Втрачений"),
    ("damaged", "Пошкоджений"),
]


class LibraryReturnWizard(models.TransientModel):
    _name = "library.return.wizard"
    _description = "Оформлення повернення"

    loan_line_id = fields.Many2one(
        "library.loan.line",
        string="Рядок квитка",
        required=True,
    )
    return_date = fields.Date(
        string="Дата повернення",
        required=True,
        default=fields.Date.context_today,
    )
    condition_on_return = fields.Selection(
        selection=RETURN_CONDITION_SELECTION,
        string="Стан примірника",
        required=True,
        default="available",
    )
    notes = fields.Text(string="Примітки")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get("active_model") == "library.loan.line":
            res["loan_line_id"] = self.env.context.get("active_id")
        return res

    def action_confirm(self):
        self.ensure_one()
        line = self.loan_line_id
        if line.is_returned:
            line.action_return()
        line.write({"return_date": self.return_date})
        line.action_return()
        line.copy_id.with_context(library_rental_sync=True).write(
            {"state": self.condition_on_return}
        )
        return {"type": "ir.actions.act_window_close"}


class LibraryBatchReturnWizard(models.TransientModel):
    _name = "library.batch.return.wizard"
    _description = "Масове повернення книг"

    line_ids = fields.One2many(
        "library.batch.return.wizard.line",
        "wizard_id",
        string="Книги для повернення",
        copy=True,
    )

    def action_confirm(self):
        self.ensure_one()
        if not self.line_ids:
            raise ValidationError(_("Немає книг для повернення."))

        loans = self.line_ids.mapped("loan_line_id")
        if len(loans) != len(self.line_ids):
            raise ValidationError(_("Одна видача не може бути додана двічі."))
        if any(loan.is_returned for loan in loans):
            raise ValidationError(
                _("Серед вибраних є вже повернена видача. Оновіть список і повторіть дію.")
            )

        for line in self.line_ids:
            loan_line = line.loan_line_id
            loan_line.action_return()
            loan_line.copy_id.with_context(library_rental_sync=True).write(
                {"state": line.condition_on_return}
            )
        return {"type": "ir.actions.act_window_close"}


class LibraryBatchReturnWizardLine(models.TransientModel):
    _name = "library.batch.return.wizard.line"
    _description = "Книга у масовому поверненні"
    _order = "id"

    wizard_id = fields.Many2one(
        "library.batch.return.wizard",
        string="Майстер повернення",
        required=True,
        ondelete="cascade",
    )
    loan_line_id = fields.Many2one(
        "library.loan.line",
        string="Рядок квитка",
        required=True,
        ondelete="restrict",
    )
    book_id = fields.Many2one(
        related="loan_line_id.copy_id.book_id",
        string="Книга",
        readonly=True,
    )
    copy_id = fields.Many2one(
        related="loan_line_id.copy_id",
        string="Примірник / серійний код",
        readonly=True,
    )
    member_id = fields.Many2one(
        related="loan_line_id.member_id",
        string="Читач",
        readonly=True,
    )
    condition_on_return = fields.Selection(
        selection=RETURN_CONDITION_SELECTION,
        string="Стан примірника",
        required=True,
        default="available",
    )
