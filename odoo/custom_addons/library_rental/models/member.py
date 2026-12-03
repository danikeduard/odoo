from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class LibraryMember(models.Model):
    _name = "library.member"
    _description = "Читач"
    _order = "name"
    _rec_names_search = ["name", "card_number", "email"]

    name = fields.Char(
        related="partner_id.name",
        string="ПІБ",
        store=True,
        readonly=False,
    )
    card_number = fields.Char(string="Номер читацького квитка", required=True)
    email = fields.Char(
        related="partner_id.email",
        string="Електронна пошта",
        readonly=False,
    )
    phone = fields.Char(
        related="partner_id.phone",
        string="Телефон",
        readonly=False,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Контакт",
        ondelete="restrict",
        copy=False,
    )
    user_id = fields.Many2one(
        "res.users",
        string="Користувач Odoo",
        ondelete="set null",
        copy=False,
    )
    loan_ids = fields.One2many("library.loan", "member_id", string="Видачі")
    active_loan_ids = fields.Many2many(
        "library.loan",
        string="Активні квитки",
        compute="_compute_active_loan_summary",
        store=False,
        compute_sudo=False,
    )
    active_loan_count = fields.Integer(
        string="Кількість активних квитків",
        compute="_compute_active_loan_summary",
        store=False,
        compute_sudo=False,
    )
    report_history_count = fields.Integer(
        string="Кількість сформованих звітів",
        compute="_compute_report_history_count",
        groups="library_rental.group_library_librarian",
    )
    active_fine_total = fields.Float(
        string="Штрафи за активними квитками",
        compute="_compute_active_loan_summary",
        store=False,
        compute_sudo=False,
    )
    unpaid_fine_total = fields.Float(
        string="Загальний несплачений штраф",
        compute="_compute_unpaid_fine_total",
    )
    total_fine = fields.Float(
        string="Загальна сума штрафів",
        compute="_compute_total_fine",
    )
    overdue_books_count = fields.Integer(
        string="Прострочених книг",
        compute="_compute_overdue_summary",
        store=False,
        compute_sudo=False,
    )
    overdue_fine_total = fields.Float(
        string="Сума простроченого боргу",
        compute="_compute_overdue_summary",
        store=False,
        compute_sudo=False,
    )

    @api.depends("loan_ids.line_ids.unpaid_fine_amount")
    def _compute_unpaid_fine_total(self):
        for member in self:
            member.unpaid_fine_total = sum(
                member.loan_ids.mapped("line_ids.unpaid_fine_amount")
            )

    @api.depends("loan_ids.total_fine")
    def _compute_total_fine(self):
        for member in self:
            member.total_fine = sum(member.loan_ids.mapped("total_fine"))

    def _compute_report_history_count(self):
        history = self.env["library.report.history"]
        for member in self:
            member.report_history_count = history.search_count(
                [("member_id", "=", member.id)]
            )

    def action_view_report_history(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Історія звітів"),
            "res_model": "library.report.history",
            "view_mode": "list,form",
            "domain": [("member_id", "=", self.id)],
        }

    @api.depends(
        "loan_ids.line_ids.is_returned",
        "loan_ids.line_ids.due_date",
        "loan_ids.line_ids.fine_amount",
    )
    def _compute_overdue_summary(self):
        today = fields.Date.context_today(self)
        LoanLine = self.env["library.loan.line"]
        overdue_lines = (
            LoanLine.search(
                [
                    ("member_id", "in", self.ids),
                    ("is_returned", "=", False),
                    ("due_date", "<", today),
                ]
            )
            if self
            else LoanLine
        )
        lines_by_member = {}
        for line in overdue_lines:
            member_id = line.member_id.id
            lines_by_member.setdefault(member_id, LoanLine)
            lines_by_member[member_id] |= line

        for member in self:
            member_lines = lines_by_member.get(member.id, LoanLine)
            member.overdue_books_count = len(member_lines)
            member.overdue_fine_total = sum(member_lines.mapped("fine_amount"))

    @api.depends("loan_ids.line_ids.is_returned", "loan_ids.total_fine")
    def _compute_active_loan_summary(self):
        Loan = self.env["library.loan"]
        active_loans = Loan.search(
            [
                ("member_id", "in", self.ids),
                ("line_ids.is_returned", "=", False),
            ]
        ) if self else Loan
        loans_by_member = {}
        for loan in active_loans:
            member_id = loan.member_id.id
            loans_by_member.setdefault(member_id, Loan)
            loans_by_member[member_id] |= loan

        for member in self:
            member_loans = loans_by_member.get(member.id, Loan)
            member.active_loan_ids = member_loans
            member.active_loan_count = len(member_loans)
            member.active_fine_total = sum(member_loans.mapped("total_fine"))

    def action_view_active_loans(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Активні квитки"),
            "res_model": "library.loan",
            "view_mode": "list,form",
            "domain": [
                ("member_id", "=", self.id),
                ("line_ids.is_returned", "=", False),
            ],
            "context": {"default_member_id": self.id},
        }

    _card_number_unique = models.Constraint(
        "UNIQUE(card_number)",
        "Номер читацького квитка має бути унікальним.",
    )
    _user_unique = models.Constraint(
        "UNIQUE(user_id)",
        "Цей користувач Odoo уже привʼязаний до іншого читача.",
    )
    _partner_unique = models.Constraint(
        "UNIQUE(partner_id)",
        "Цей контакт уже привʼязаний до іншого читача.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals_list = []
        for incoming_vals in vals_list:
            vals = dict(incoming_vals)
            partner = self.env["res.partner"].browse(vals.get("partner_id")).exists()
            user = self.env["res.users"].browse(vals.get("user_id")).exists()
            if not partner and vals.get("user_id"):
                partner = user.partner_id if user else self.env["res.partner"]
            if partner and not user:
                user = self.env["res.users"].search(
                    [("partner_id", "=", partner.id)],
                    limit=1,
                )
                if user:
                    vals["user_id"] = user.id
            if not partner:
                partner_name = vals.get("name")
                if not partner_name:
                    raise ValidationError(
                        _("Не вдалося визначити контакт або імʼя читача.")
                    )
                partner = self.env["res.partner"].create(
                    {
                        "name": partner_name,
                        "email": vals.get("email"),
                        "phone": vals.get("phone"),
                    }
                )
            vals["partner_id"] = partner.id
            prepared_vals_list.append(vals)
        return super().create(prepared_vals_list)

    def write(self, vals):
        vals = dict(vals)
        if vals.get("partner_id") and not vals.get("user_id"):
            user = self.env["res.users"].search(
                [("partner_id", "=", vals["partner_id"])],
                limit=1,
            )
            if user:
                vals["user_id"] = user.id
        return super().write(vals)

    @api.constrains("user_id", "partner_id")
    def _check_user_partner(self):
        for member in self:
            if (
                member.user_id
                and member.partner_id
                and member.partner_id != member.user_id.partner_id
            ):
                raise ValidationError(
                    "Контакт читача має збігатися з контактом привʼязаного користувача"
                )

    @api.onchange("user_id")
    def _onchange_user_id(self):
        if self.user_id and not self.partner_id:
            self.partner_id = self.user_id.partner_id

    @api.onchange("partner_id")
    def _onchange_partner_id(self):
        if self.partner_id and not self.user_id:
            self.user_id = self.env["res.users"].search(
                [("partner_id", "=", self.partner_id.id)],
                limit=1,
            )
