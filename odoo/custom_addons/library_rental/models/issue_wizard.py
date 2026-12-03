from odoo import Command, api, fields, models, _
from odoo.exceptions import ValidationError


class LibraryIssueWizard(models.TransientModel):
    _name = "library.issue.wizard"
    _description = "Оформлення видачі кількох книг"

    member_id = fields.Many2one(
        "library.member",
        string="Читач",
        required=True,
    )
    line_ids = fields.One2many(
        "library.issue.wizard.line",
        "wizard_id",
        string="Книги та примірники",
        copy=True,
    )
    loan_date = fields.Date(
        string="Дата видачі",
        required=True,
        default=fields.Date.context_today,
    )

    def action_confirm(self):
        self.ensure_one()
        if not self.line_ids:
            raise ValidationError(_("Виберіть хоча б одну доступну книгу."))

        incomplete_lines = self.line_ids.filtered(
            lambda line: not line.book_id or not line.copy_id
        )
        if incomplete_lines:
            raise ValidationError(
                _("Для кожного рядка виберіть спочатку книгу, а потім її примірник.")
            )

        copies = self.line_ids.mapped("copy_id")
        if len(copies) != len(self.line_ids):
            raise ValidationError(_("Один примірник не можна додати двічі."))

        unavailable_lines = self.line_ids.filtered(
            lambda line: line.copy_id.state != "available"
            or line.copy_id.book_id != line.book_id
        )
        if unavailable_lines:
            raise ValidationError(
                _("Вибраний примірник уже недоступний або не належить вибраній книзі. Оновіть список і спробуйте ще раз.")
            )

        self.env["library.loan"].create(
            {
                "member_id": self.member_id.id,
                "loan_date": self.loan_date,
                "line_ids": [
                    Command.create({"copy_id": copy.id, "loan_date": self.loan_date})
                    for copy in copies
                ],
            }
        )
        return {"type": "ir.actions.act_window_close"}


class LibraryIssueWizardLine(models.TransientModel):
    _name = "library.issue.wizard.line"
    _description = "Рядок видачі книги"
    _order = "id"

    wizard_id = fields.Many2one(
        "library.issue.wizard",
        string="Майстер видачі",
        required=True,
        ondelete="cascade",
    )
    book_id = fields.Many2one(
        "library.book",
        string="Книга",
        required=True,
        domain=[("copy_ids.state", "=", "available")],
    )
    copy_id = fields.Many2one(
        "library.copy",
        string="Примірник / серійний код",
        required=True,
        domain="[('state', '=', 'available'), ('book_id', '=', book_id)]",
    )

    @api.onchange("book_id")
    def _onchange_book_id(self):
        self.copy_id = False
