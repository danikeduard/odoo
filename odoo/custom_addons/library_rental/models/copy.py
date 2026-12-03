from odoo import api, fields, models
from odoo.exceptions import ValidationError


class LibraryCopy(models.Model):
    _name = "library.copy"
    _description = "Примірник книги"
    _order = "book_id, name"
    _rec_names_search = ["book_id.name", "name"]

    name = fields.Char(string="Серійний код", required=True)
    book_id = fields.Many2one("library.book", string="Книга", required=True, ondelete="restrict")
    book_cover = fields.Image(
        string="Обкладинка",
        related="book_id.cover_image_128",
    )
    state = fields.Selection(
        [
            ("available", "В наявності"),
            ("loaned", "Виданий"),
            ("reserved", "Заброньований"),
            ("lost", "Втрачений"),
            ("damaged", "Пошкоджений"),
        ],
        string="Стан",
        required=True,
        default="available",
    )
    loan_ids = fields.One2many("library.loan.line", "copy_id", string="Історія видач")
    current_member_id = fields.Many2one(
        "library.member",
        string="Хто тримає",
        compute="_compute_current_loan_info",
        store=False,
        compute_sudo=False,
    )
    current_member_name = fields.Char(
        string="Хто тримає (ПІБ)",
        compute="_compute_current_loan_info",
        store=False,
        compute_sudo=False,
    )
    current_due_date = fields.Date(
        string="До коли",
        compute="_compute_current_loan_info",
        store=False,
        compute_sudo=False,
    )

    @api.depends("book_id.name", "name")
    def _compute_display_name(self):
        for copy in self:
            parts = [part for part in (copy.book_id.name, copy.name) if part]
            copy.display_name = " — ".join(parts)

    @api.depends("state", "loan_ids.is_returned", "loan_ids.due_date", "loan_ids.member_id")
    def _compute_current_loan_info(self):
        LoanLine = self.env["library.loan.line"]
        active_lines = (
            LoanLine.search(
                [
                    ("copy_id", "in", self.ids),
                    ("is_returned", "=", False),
                ],
                order="loan_date desc, id desc",
            )
            if self
            else LoanLine
        )
        line_by_copy = {}
        for line in active_lines:
            if line.copy_id.id not in line_by_copy:
                line_by_copy[line.copy_id.id] = line
        for copy in self:
            active_line = line_by_copy.get(copy.id)
            copy.current_member_id = active_line.member_id if active_line else False
            copy.current_member_name = active_line.member_name if active_line else False
            copy.current_due_date = active_line.due_date if active_line else False

    _name_unique = models.Constraint(
        "UNIQUE(name)",
        "Інвентарний номер примірника має бути унікальним.",
    )

    def write(self, vals):
        requested_state = vals.get("state")
        if requested_state and not self.env.context.get("library_rental_sync"):
            for copy in self:
                has_open_loan = self.env["library.loan.line"].search_count(
                    [
                        ("copy_id", "=", copy.id),
                        ("state", "in", ["issued", "overdue"]),
                    ]
                )
                if requested_state == "loaned" and not has_open_loan:
                    raise ValidationError(
                        "Примірник можна позначити виданим лише за наявності активної видачі."
                    )
                if requested_state != "loaned" and has_open_loan:
                    raise ValidationError(
                        "Не можна змінити стан примірника з активною видачею."
                    )
        return super().write(vals)

    @api.constrains("book_id")
    def _check_book(self):
        if any(not copy.book_id for copy in self):
            raise ValidationError("Для кожного примірника потрібно вказати книгу.")
