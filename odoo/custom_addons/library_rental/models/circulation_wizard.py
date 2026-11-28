from odoo import Command, api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class LibraryCirculationWizard(models.TransientModel):
    _name = "library.circulation.wizard"
    _description = "Видача та повернення книг"

    member_id = fields.Many2one(
        "library.member",
        string="Користувач (читач)",
        required=True,
    )
    unpaid_fine_total = fields.Float(
        related="member_id.unpaid_fine_total",
        string="Загальний несплачений штраф",
        readonly=True,
    )
    issue_block_message = fields.Char(
        string="Обмеження видачі",
        compute="_compute_issue_block_message",
    )
    pending_issue_count = fields.Integer(compute="_compute_action_counts")
    open_return_count = fields.Integer(compute="_compute_action_counts")
    line_ids = fields.One2many(
        "library.circulation.wizard.line",
        "wizard_id",
        string="Книги",
        copy=True,
    )

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        LoanLine = self.env["library.loan.line"]
        member_id = result.get("member_id") or self.env.context.get("default_member_id")
        if member_id:
            lines = LoanLine.search(
                [
                    ("loan_id.member_id", "=", member_id),
                    ("state", "in", ["issued", "overdue"]),
                ],
                order="loan_date, id",
            )
            result["line_ids"] = [
                Command.create(
                    {
                        "loan_line_id": line.id,
                        "book_id": line.copy_id.book_id.id,
                        "copy_id": line.copy_id.id,
                        "issue_date": line.loan_date,
                    }
                )
                for line in lines
            ]
        return result

    @api.onchange("member_id")
    def _onchange_member_id(self):
        LoanLine = self.env["library.loan.line"]
        for wizard in self:
            if not wizard.member_id:
                wizard.line_ids = [Command.clear()]
                continue
            lines = LoanLine.search(
                [
                    ("loan_id.member_id", "=", wizard.member_id.id),
                    ("state", "in", ["issued", "overdue"]),
                ],
                order="loan_date, id",
            )
            wizard.line_ids = [Command.clear()] + [
                Command.create(
                    {
                        "loan_line_id": line.id,
                        "book_id": line.copy_id.book_id.id,
                        "copy_id": line.copy_id.id,
                        "issue_date": line.loan_date,
                    }
                )
                for line in lines
            ]

    @api.depends(
        "member_id",
        "member_id.unpaid_fine_total",
        "member_id.loan_ids.line_ids.state",
    )
    def _compute_issue_block_message(self):
        company = self.env.company
        max_unpaid_fine = company.library_max_unpaid_fine
        max_open_loans = company.library_max_open_loans
        today = fields.Date.context_today(self)
        for wizard in self:
            message = False
            if wizard.member_id:
                open_lines = self.env["library.loan.line"].search(
                    [
                        ("loan_id.member_id", "=", wizard.member_id.id),
                        ("state", "in", ["issued", "overdue"]),
                    ]
                )
                if any(line.due_date and line.due_date < today for line in open_lines):
                    message = _(
                        "Видачу заблоковано: у читача є прострочені книги. Спочатку поверніть їх."
                    )
                elif wizard.unpaid_fine_total > max_unpaid_fine:
                    message = _(
                        "Видачу заблоковано: несплачений штраф перевищує ліміт %(limit)s.",
                        limit=max_unpaid_fine,
                    )
                elif len(open_lines) >= max_open_loans:
                    message = _(
                        "Видачу заблоковано: досягнуто ліміт у %(limit)s книг на руках.",
                        limit=max_open_loans,
                    )
            wizard.issue_block_message = message

    @api.depends("line_ids.loan_line_id", "line_ids.state", "line_ids.copy_id")
    def _compute_action_counts(self):
        for wizard in self:
            wizard.pending_issue_count = len(
                wizard.line_ids.filtered(lambda line: not line.loan_line_id)
            )
            wizard.open_return_count = len(
                wizard.line_ids.filtered(
                    lambda line: line.loan_line_id
                    and line.state in ("issued", "overdue")
                )
            )

    def _issue_lines(self, lines):
        self.ensure_one()
        lines = lines.filtered(lambda line: not line.loan_line_id)
        if not self.member_id:
            raise ValidationError(_("Спочатку виберіть читача."))
        if not lines:
            raise UserError(_("Немає підготовлених рядків для видачі."))

        incomplete_lines = lines.filtered(lambda line: not line.book_id or not line.copy_id)
        if incomplete_lines:
            raise ValidationError(
                _("У кожному рядку для видачі виберіть книгу та доступний примірник.")
            )
        if self.issue_block_message:
            raise ValidationError(self.issue_block_message)

        copy_ids = lines.mapped("copy_id").ids
        if len(copy_ids) != len(set(copy_ids)):
            raise ValidationError(_("Той самий примірник вибрано в кількох рядках."))

        for line in lines:
            if line.copy_id.book_id != line.book_id:
                raise ValidationError(
                    _("Серійний номер у рядку не належить вибраній книзі.")
                )
            if line.issue_date and line.issue_date > fields.Date.context_today(line):
                raise ValidationError(_("Дата видачі не може бути в майбутньому."))
            if line.copy_id.state != "available":
                raise ValidationError(
                    _("Примірник %(copy)s уже недоступний. Оновіть форму.", copy=line.copy_id.display_name)
                )

        grouped_lines = {}
        for line in lines:
            grouped_lines.setdefault(line.issue_date, self.env["library.circulation.wizard.line"])
            grouped_lines[line.issue_date] |= line

        issued_count = 0
        for issue_date, wizard_lines in grouped_lines.items():
            ticket = self.env["library.loan"].create(
                {
                    "member_id": self.member_id.id,
                    "loan_date": issue_date,
                    "line_ids": [
                        Command.create(
                            {"copy_id": line.copy_id.id, "loan_date": issue_date}
                        )
                        for line in wizard_lines
                    ],
                }
            )
            lines_by_copy = {line.copy_id.id: line for line in ticket.line_ids}
            for wizard_line in wizard_lines:
                wizard_line.loan_line_id = lines_by_copy[wizard_line.copy_id.id]
            issued_count += len(ticket.line_ids)
        return self._success_notification(
            _("Оформлено видачу книг: %(count)s.", count=issued_count)
        )

    def action_issue_all(self):
        self.ensure_one()
        return self._issue_lines(self.line_ids.filtered(lambda line: not line.loan_line_id))

    def action_return_all(self):
        self.ensure_one()
        lines = self.line_ids.filtered(
            lambda line: line.loan_line_id and line.state in ("issued", "overdue")
        )
        if not lines:
            raise UserError(_("У читача немає книг для повернення."))
        loans = lines.mapped("loan_line_id.loan_id")
        return loans.action_open_batch_return_wizard()

    @api.model
    def _success_notification(self, message):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Готово"),
                "message": message,
                "type": "success",
                "sticky": False,
            },
        }


class LibraryCirculationWizardLine(models.TransientModel):
    _name = "library.circulation.wizard.line"
    _description = "Рядок видачі та повернення книги"
    _order = "id"

    wizard_id = fields.Many2one(
        "library.circulation.wizard",
        required=True,
        ondelete="cascade",
    )
    loan_line_id = fields.Many2one("library.loan.line", readonly=True, ondelete="restrict")
    book_id = fields.Many2one("library.book", string="Назва книги")
    copy_id = fields.Many2one(
        "library.copy",
        string="Серійний номер примірника",
        domain="[('state', '=', 'available'), ('book_id', '=', book_id), ('id', 'not in', selected_copy_ids)]",
    )
    selected_copy_ids = fields.Many2many(
        "library.copy",
        compute="_compute_selected_copy_ids",
    )
    issue_date = fields.Date(
        string="Дата видачі",
        required=True,
        default=fields.Date.context_today,
    )
    due_date = fields.Date(string="Планова дата повернення", compute="_compute_loan_values")
    return_date = fields.Date(
        related="loan_line_id.return_date",
        string="Дата повернення",
        readonly=True,
    )
    state = fields.Selection(
        [
            ("draft", "Не видана"),
            ("issued", "Видана"),
            ("overdue", "Прострочена"),
            ("returned", "Повернена"),
            ("returned_late", "Повернена з простроченням"),
        ],
        string="Статус книги",
        compute="_compute_loan_values",
    )
    fine_amount = fields.Float(string="Поточний штраф", compute="_compute_loan_values")
    availability_message = fields.Char(
        string="Наявність примірників",
        compute="_compute_availability_message",
    )
    issue_block_message = fields.Char(
        related="wizard_id.issue_block_message",
        string="Обмеження видачі",
        readonly=True,
    )

    @api.depends("wizard_id.line_ids.copy_id")
    def _compute_selected_copy_ids(self):
        for line in self:
            siblings = line.wizard_id.line_ids.filtered(
                lambda sibling: sibling != line and sibling.copy_id
            )
            line.selected_copy_ids = siblings.mapped("copy_id")

    @api.depends("loan_line_id.state", "loan_line_id.due_date", "loan_line_id.fine_amount", "issue_date")
    def _compute_loan_values(self):
        for line in self:
            if line.loan_line_id:
                line.due_date = line.loan_line_id.due_date
                line.state = line.loan_line_id.state
                line.fine_amount = line.loan_line_id.fine_amount
            else:
                line.due_date = (
                    fields.Date.add(
                        line.issue_date,
                        days=self.env["library.loan"].LOAN_PERIOD_DAYS,
                    )
                    if line.issue_date
                    else False
                )
                line.state = "draft"
                line.fine_amount = 0.0

    @api.depends(
        "book_id",
        "book_id.copy_ids.state",
        "wizard_id.line_ids.copy_id",
        "loan_line_id",
    )
    def _compute_availability_message(self):
        Copy = self.env["library.copy"]
        for line in self:
            line.availability_message = False
            if not line.book_id or line.loan_line_id:
                continue
            siblings = line.wizard_id.line_ids.filtered(
                lambda sibling: sibling != line and sibling.copy_id
            )
            domain = [
                ("book_id", "=", line.book_id.id),
                ("state", "=", "available"),
            ]
            if siblings:
                domain.append(("id", "not in", siblings.mapped("copy_id").ids))
            if not Copy.search_count(domain):
                line.availability_message = _("Немає доступних примірників")

    @api.onchange("book_id")
    def _onchange_book_id(self):
        for line in self:
            if line.copy_id and line.copy_id.book_id != line.book_id:
                line.copy_id = False
            selected_ids = line.wizard_id.line_ids.filtered(
                lambda sibling: sibling != line and sibling.copy_id
            ).mapped("copy_id").ids
            copy_domain = [("state", "=", "available")]
            if line.book_id:
                copy_domain.append(("book_id", "=", line.book_id.id))
            if selected_ids:
                copy_domain.append(("id", "not in", selected_ids))
            if line.book_id and not self.env["library.copy"].search_count(copy_domain):
                line.availability_message = _("Немає доступних примірників")
            else:
                line.availability_message = False
            return {"domain": {"copy_id": copy_domain}}

    @api.onchange("copy_id")
    def _onchange_copy_id(self):
        for line in self:
            if not line.copy_id:
                continue
            duplicate = line.wizard_id.line_ids.filtered(
                lambda sibling: sibling != line and sibling.copy_id == line.copy_id
            )
            if duplicate:
                line.copy_id = False
                return {
                    "warning": {
                        "title": _("Примірник уже вибрано"),
                        "message": _("Виберіть інший серійний номер."),
                    }
                }
            selected_ids = line.wizard_id.line_ids.filtered(
                lambda sibling: sibling != line and sibling.copy_id
            ).mapped("copy_id").ids
            domain = [
                ("state", "=", "available"),
                ("book_id", "=", line.book_id.id),
            ]
            if selected_ids:
                domain.append(("id", "not in", selected_ids))
            return {"domain": {"copy_id": domain}}

    @api.onchange("issue_date")
    def _onchange_issue_date(self):
        for line in self:
            if line.issue_date and line.issue_date > fields.Date.context_today(line):
                line.issue_date = fields.Date.context_today(line)
                return {
                    "warning": {
                        "title": _("Неприпустима дата"),
                        "message": _("Дата видачі не може бути в майбутньому."),
                    }
                }

    def action_issue(self):
        self.ensure_one()
        return self.wizard_id._issue_lines(self)

    def action_return(self):
        self.ensure_one()
        if not self.loan_line_id or self.state not in ("issued", "overdue"):
            raise UserError(_("Цю книгу вже повернено або ще не видано."))
        return self.loan_line_id.action_open_return_wizard()

    def action_remove_row(self):
        wizard = self.wizard_id
        self.unlink()
        return wizard._success_notification(_("Рядок видалено."))
