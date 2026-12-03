from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class LibraryLoanExtendWizard(models.TransientModel):
    _name = "library.loan.extend.wizard"
    _description = "Продовження строку видачі книги"

    line_id = fields.Many2one(
        "library.loan.line",
        string="Рядок квитка",
        required=True,
    )
    book_id = fields.Many2one(
        related="line_id.copy_id.book_id",
        string="Книга",
        readonly=True,
    )
    member_id = fields.Many2one(
        related="line_id.member_id",
        string="Читач",
        readonly=True,
    )
    current_due_date = fields.Date(
        related="line_id.due_date",
        string="Зараз повернути до",
        readonly=True,
    )
    extend_days = fields.Integer(
        string="Кількість днів продовження",
        default=7,
        required=True,
    )
    new_due_date = fields.Date(
        string="Нова дата повернення",
        required=True,
    )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        line_id = values.get("line_id") or self.env.context.get("default_line_id")
        if not line_id and self.env.context.get("active_model") == "library.loan.line":
            line_id = self.env.context.get("active_id")

        if line_id:
            line = self.env["library.loan.line"].browse(line_id).exists()
            if line:
                values["line_id"] = line.id
                if "new_due_date" in fields_list and not values.get("new_due_date"):
                    base_date = line.due_date or fields.Date.add(
                        fields.Date.context_today(self),
                        days=self.env["library.loan"].LOAN_PERIOD_DAYS,
                    )
                    values["new_due_date"] = fields.Date.to_string(
                        fields.Date.add(
                            base_date,
                            days=values.get("extend_days", 7),
                        )
                    )
        return values

    @api.onchange("extend_days")
    def _onchange_extend_days(self):
        for wizard in self:
            if wizard.current_due_date and wizard.extend_days:
                wizard.new_due_date = fields.Date.add(
                    wizard.current_due_date,
                    days=wizard.extend_days,
                )

    @api.onchange("new_due_date")
    def _onchange_new_due_date(self):
        for wizard in self:
            if wizard.current_due_date and wizard.new_due_date:
                wizard.extend_days = (
                    wizard.new_due_date - wizard.current_due_date
                ).days

    def action_confirm(self):
        self.ensure_one()
        line = self.line_id
        if line.state in line.RETURNED_STATES:
            raise UserError(_("Не можна продовжити вже повернену книгу."))
        if self.extend_days <= 0:
            raise ValidationError(_("Кількість днів продовження має бути більшою за нуль."))
        if (
            not self.current_due_date
            or not self.new_due_date
            or self.new_due_date <= self.current_due_date
        ):
            raise ValidationError(
                _("Нова дата повернення має бути пізнішою за поточну.")
            )

        line.write({"due_date": self.new_due_date})
        return {"type": "ir.actions.act_window_close"}
