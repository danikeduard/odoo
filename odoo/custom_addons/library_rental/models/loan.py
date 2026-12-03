import logging

from odoo import Command, api, fields, models, _
from odoo.exceptions import UserError, ValidationError


_logger = logging.getLogger(__name__)


class LibraryLoan(models.Model):
    _name = "library.loan"
    _description = "Квиток на видачу"
    _order = "create_date desc, id desc"

    LOAN_PERIOD_DAYS = 14
    FINE_RATE_PER_DAY = 5.0

    name = fields.Char(
        string="Номер квитка",
        required=True,
        readonly=True,
        copy=False,
        default=lambda self: self.env["ir.sequence"].next_by_code("library.loan") or _("Новий"),
    )
    member_id = fields.Many2one(
        "library.member",
        string="Читач",
        required=True,
        ondelete="restrict",
        index=True,
    )
    member_name = fields.Char(related="member_id.name", string="ПІБ читача")
    ticket_date = fields.Date(
        string="Дата створення квитка",
        compute="_compute_ticket_date",
        default=fields.Date.context_today,
        readonly=True,
    )
    loan_date = fields.Date(
        string="Дата видачі за замовчуванням",
        required=True,
        default=fields.Date.context_today,
    )
    line_ids = fields.One2many(
        "library.loan.line",
        "loan_id",
        string="Книги квитка",
        copy=False,
    )
    line_count = fields.Integer(
        string="Кількість книг",
        compute="_compute_line_count",
        store=False,
    )
    total_fine = fields.Float(
        string="Загальна сума штрафу",
        compute="_compute_total_fine",
        store=True,
    )
    unpaid_fine_total = fields.Float(
        string="Несплачений штраф за квитком",
        compute="_compute_unpaid_fine_total",
        store=True,
    )
    state = fields.Selection(
        [
            ("draft", "Чернетка"),
            ("issued", "Книги видані"),
            ("overdue", "Є прострочені книги"),
            ("returned", "Усі книги повернені"),
        ],
        string="Стан квитка",
        compute="_compute_state",
        store=True,
    )

    # These hidden compatibility fields hold old loan data until the ORM
    # post-migration moves it into library.loan.line and clears the values.
    copy_id = fields.Many2one(
        "library.copy",
        string="Старий примірник (міграція)",
        ondelete="restrict",
        readonly=True,
        copy=False,
        groups="base.group_no_one",
    )
    return_date = fields.Date(
        string="Стара дата повернення (міграція)",
        readonly=True,
        copy=False,
        groups="base.group_no_one",
    )
    fine_paid = fields.Boolean(
        string="Старий стан сплати штрафу (міграція)",
        readonly=True,
        copy=False,
        groups="base.group_no_one",
    )

    @api.depends("line_ids.fine_amount")
    def _compute_total_fine(self):
        for loan in self:
            loan.total_fine = sum(loan.line_ids.mapped("fine_amount"))

    @api.depends("line_ids")
    def _compute_line_count(self):
        for loan in self:
            loan.line_count = len(loan.line_ids)

    @api.depends("line_ids.unpaid_fine_amount")
    def _compute_unpaid_fine_total(self):
        for loan in self:
            loan.unpaid_fine_total = sum(loan.line_ids.mapped("unpaid_fine_amount"))

    @api.depends("create_date")
    def _compute_ticket_date(self):
        for loan in self:
            loan.ticket_date = (
                fields.Date.context_today(loan, timestamp=loan.create_date)
                if loan.create_date
                else fields.Date.context_today(loan)
            )

    @api.depends("line_ids.is_returned", "line_ids.state")
    def _compute_state(self):
        for loan in self:
            lines = loan.line_ids
            if not lines:
                loan.state = "draft"
            elif all(line.is_returned for line in lines):
                loan.state = "returned"
            elif any(line.state == "overdue" for line in lines):
                loan.state = "overdue"
            else:
                loan.state = "issued"

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals_list = []
        for incoming_vals in vals_list:
            vals = dict(incoming_vals)
            if not vals.get("name") or vals["name"] in ("New", _("Новий")):
                vals["name"] = self.env["ir.sequence"].next_by_code("library.loan") or _("Новий")
            prepared_vals_list.append(vals)
        return super().create(prepared_vals_list)

    def write(self, vals):
        if "member_id" in vals and any(self.mapped("line_ids")):
            raise UserError(_("Не можна змінити читача квитка після додавання книг."))
        if "loan_date" in vals and any(self.mapped("line_ids")):
            raise UserError(
                _("Не можна змінити дату видачі квитка після додавання книг. Змініть дату в рядку книги.")
            )
        return super().write(vals)

    def unlink(self):
        if any(self.mapped("line_ids")):
            raise UserError(_("Не можна видалити квиток, у якому є книги."))
        return super().unlink()

    def action_open_batch_return_wizard(self):
        lines = self.mapped("line_ids").filtered(
            lambda line: line.state in ("issued", "overdue")
        )
        if not lines:
            raise UserError(_("У вибраних квитках немає книг для повернення."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Повернути вибрані книги"),
            "res_model": "library.batch.return.wizard",
            "view_mode": "form",
            "view_id": self.env.ref(
                "library_rental.view_library_batch_return_wizard_form"
            ).id,
            "target": "new",
            "context": {
                "default_line_ids": [
                    (0, 0, {"loan_line_id": line.id}) for line in lines
                ]
            },
        }

    @api.model
    def _update_overdue_state(self):
        return self.env["library.loan.line"]._cron_check_overdue_lines()

    @api.model
    def _cron_check_overdue_loans(self):
        return self.env["library.loan.line"]._cron_check_overdue_lines()

    @api.model
    def get_available_copies(self, book_id):
        copies = self.env["library.copy"].search(
            [("book_id", "=", book_id), ("state", "=", "available")]
        )
        return [
            {
                "id": copy.id,
                "serial_number": copy.name,
                "display_name": copy.display_name,
            }
            for copy in copies
        ]

    @api.model
    def get_member_unpaid_fine_total(self, member_id):
        member = self.env["library.member"].browse(member_id).exists()
        return member.unpaid_fine_total if member else 0.0

    @api.model
    def issue_copy(self, member_id, copy_id, issue_date=None):
        issue_date = issue_date or fields.Date.context_today(self)
        loan = self.create(
            {
                "member_id": member_id,
                "loan_date": issue_date,
                "line_ids": [
                    Command.create({"copy_id": copy_id, "loan_date": issue_date})
                ],
            }
        )
        line = loan.line_ids[:1]
        return {
            "loan_id": loan.id,
            "loan_line_id": line.id,
            "due_date": fields.Date.to_string(line.due_date),
        }

    @api.model
    def return_copy(self, loan_id, return_date=None):
        loan = self.browse(loan_id).exists()
        if len(loan) != 1:
            raise ValidationError(_("Квиток не знайдено."))
        lines = loan.line_ids.filtered(lambda line: line.state in ("issued", "overdue"))
        if len(lines) != 1:
            raise ValidationError(
                _("Для повернення виберіть конкретний рядок книги в квитку.")
            )
        lines.write({"return_date": return_date or fields.Date.today()})
        lines.action_return()
        return {
            "loan_id": loan.id,
            "loan_line_id": lines.id,
            "return_date": fields.Date.to_string(lines.return_date),
            "fine_amount": lines.fine_amount,
            "unpaid_fine_total": loan.member_id.unpaid_fine_total,
        }

    @api.model
    def _cron_check_overdue_lines(self):
        return self.env["library.loan.line"]._cron_check_overdue_lines()
