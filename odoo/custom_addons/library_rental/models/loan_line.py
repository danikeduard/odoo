import logging

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


_logger = logging.getLogger(__name__)


class LibraryLoanLine(models.Model):
    _name = "library.loan.line"
    _description = "Книга у квитку на видачу"
    _order = "loan_date desc, id desc"

    LOAN_PERIOD_DAYS = 14
    FINE_RATE_PER_DAY = 5.0
    OPEN_STATES = ("issued", "overdue")
    RETURNED_STATES = ("returned", "returned_late")

    loan_id = fields.Many2one(
        "library.loan",
        string="Квиток",
        required=True,
        ondelete="cascade",
        index=True,
    )
    member_id = fields.Many2one(
        "library.member",
        string="Читач",
        related="loan_id.member_id",
        store=True,
        readonly=True,
        index=True,
    )
    member_name = fields.Char(
        related="member_id.name",
        string="ПІБ читача",
        readonly=True,
    )
    member_phone = fields.Char(
        related="member_id.phone",
        string="Телефон читача",
        readonly=True,
    )
    copy_id = fields.Many2one(
        "library.copy",
        string="Примірник",
        required=True,
        ondelete="restrict",
        domain=[("state", "=", "available")],
        index=True,
    )
    book_cover = fields.Image(
        string="Обкладинка",
        related="copy_id.book_id.cover_image_128",
        readonly=True,
    )
    loan_date = fields.Date(
        string="Дата видачі",
        required=True,
        default=fields.Date.context_today,
    )
    due_date = fields.Date(
        string="Повернути до",
        compute="_compute_due_date",
        inverse="_inverse_due_date",
        store=True,
    )
    due_date_extension_days = fields.Integer(
        string="Кількість днів продовження",
        default=0,
        copy=False,
        readonly=True,
    )
    is_returned = fields.Boolean(
        string="Книгу повернено",
        default=False,
        readonly=True,
        copy=False,
    )
    return_date = fields.Date(string="Дата повернення")
    fine_calculated_on = fields.Date(
        string="Дата останнього перерахунку",
        default=fields.Date.context_today,
        readonly=True,
        copy=False,
        groups="base.group_no_one",
    )
    state = fields.Selection(
        [
            ("issued", "Видано"),
            ("overdue", "Прострочено"),
            ("returned", "Повернено"),
            ("returned_late", "Повернено з простроченням"),
        ],
        string="Статус",
        compute="_compute_state",
        store=True,
    )
    fine_amount = fields.Float(
        string="Сума штрафу",
        compute="_compute_fine_amount",
        store=True,
    )
    fine_paid = fields.Boolean(string="Штраф сплачено", default=False)
    unpaid_fine_amount = fields.Float(
        string="Несплачений штраф",
        compute="_compute_unpaid_fine_amount",
        store=True,
    )
    overdue_days = fields.Integer(
        string="Днів прострочення",
        compute="_compute_overdue_days",
        store=False,
        compute_sudo=False,
    )

    @api.depends("loan_date", "due_date_extension_days")
    def _compute_due_date(self):
        for line in self:
            line.due_date = (
                fields.Date.add(
                    line.loan_date,
                    days=self.LOAN_PERIOD_DAYS + line.due_date_extension_days,
                )
                if line.loan_date
                else False
            )

    def _inverse_due_date(self):
        for line in self:
            if line.loan_date and line.due_date:
                regular_due_date = fields.Date.add(
                    line.loan_date,
                    days=self.LOAN_PERIOD_DAYS,
                )
                line.due_date_extension_days = (
                    line.due_date - regular_due_date
                ).days
            else:
                line.due_date_extension_days = 0

    @api.depends("is_returned", "due_date", "return_date", "fine_calculated_on")
    def _compute_state(self):
        for line in self:
            if line.is_returned:
                line.state = (
                    "returned_late"
                    if line.return_date
                    and line.due_date
                    and line.return_date > line.due_date
                    else "returned"
                )
            else:
                today = fields.Date.context_today(line)
                line.state = (
                    "overdue"
                    if line.due_date and line.due_date < today
                    else "issued"
                )

    @api.depends("due_date", "is_returned", "return_date", "fine_calculated_on")
    def _compute_fine_amount(self):
        for line in self:
            calculation_date = (
                (line.return_date or fields.Date.context_today(line))
                if line.is_returned
                else line.fine_calculated_on or fields.Date.context_today(line)
            )
            overdue_days = (
                max((calculation_date - line.due_date).days, 0)
                if line.due_date
                else 0
            )
            line.fine_amount = overdue_days * self.FINE_RATE_PER_DAY

    @api.depends("fine_amount", "fine_paid")
    def _compute_unpaid_fine_amount(self):
        for line in self:
            line.unpaid_fine_amount = 0.0 if line.fine_paid else line.fine_amount

    @api.depends("is_returned", "due_date")
    def _compute_overdue_days(self):
        today = fields.Date.context_today(self)
        for line in self:
            if not line.is_returned and line.due_date and line.due_date < today:
                line.overdue_days = (today - line.due_date).days
            else:
                line.overdue_days = 0

    @api.model_create_multi
    def create(self, vals_list):
        migration = self.env.context.get("library_rental_migration")
        demo = self.env.context.get("library_rental_demo")

        created_lines = self.browse()
        today = fields.Date.context_today(self)
        for incoming_vals in vals_list:
            vals = dict(incoming_vals)
            if vals.get("is_returned") and not (migration or demo):
                raise UserError(
                    _("Статус повернення можна встановити лише кнопкою повернення.")
                )
            loan = self.env["library.loan"].browse(vals.get("loan_id")).exists()
            if len(loan) != 1:
                raise ValidationError(_("Вкажіть квиток для рядка книги."))
            vals.setdefault("loan_date", today)
            loan_date = fields.Date.to_date(vals["loan_date"])
            if loan_date and loan_date > today:
                raise ValidationError(_("Дата видачі не може бути в майбутньому."))

            copy = self.env["library.copy"].browse(vals.get("copy_id")).exists()
            if len(copy) != 1:
                raise ValidationError(_("Виберіть примірник книги."))

            if not migration and not demo:
                member = loan.member_id
                company = self.env.company
                max_unpaid_fine = company.library_max_unpaid_fine
                max_open_loans = company.library_max_open_loans
                open_lines = self.search(
                    [
                        ("member_id", "=", member.id),
                        ("state", "in", self.OPEN_STATES),
                    ]
                )
                if member.unpaid_fine_total > max_unpaid_fine:
                    raise ValidationError(
                        _("Видачу заблоковано: несплачений штраф перевищує встановлений ліміт.")
                    )
                if len(open_lines) >= max_open_loans:
                    raise ValidationError(
                        _("Видачу заблоковано: читач досяг максимальної кількості книг на руках.")
                    )
                if not vals.get("is_returned") and copy.state != "available":
                    raise ValidationError(
                        _("Примірник %(copy)s уже недоступний.", copy=copy.display_name)
                    )

            line = super(LibraryLoanLine, self).create(vals)
            created_lines |= line
            if not migration:
                desired_copy_state = (
                    "loaned" if line.state in self.OPEN_STATES else "available"
                )
                if copy.state != desired_copy_state:
                    copy.with_context(library_rental_sync=True).write(
                        {"state": desired_copy_state}
                    )
        return created_lines

    def write(self, vals):
        if "loan_id" in vals and any(
            int(vals["loan_id"]) != line.loan_id.id
            for line in self
        ):
            raise UserError(_("Книгу не можна переносити між квитками."))
        if "copy_id" in vals and any(
            int(vals["copy_id"]) != line.copy_id.id for line in self
        ):
            raise UserError(_("Примірник у збереженому рядку квитка змінювати не можна."))
        if "state" in vals:
            raise UserError(_("Статус книги визначається прапорцем повернення та датами."))
        if "is_returned" in vals:
            raise UserError(_("Статус повернення можна змінити лише кнопкою повернення."))
        if "fine_calculated_on" in vals and not self.env.context.get(
            "library_rental_cron"
        ):
            raise UserError(_("Дату перерахунку може змінювати лише cron."))
        if "loan_date" in vals:
            requested_loan_date = fields.Date.to_date(vals["loan_date"])
            for line in self:
                if (
                    line.is_returned
                    and requested_loan_date != line.loan_date
                ):
                    raise UserError(
                        _("Дату видачі не можна змінювати після повернення книги.")
                    )
                if requested_loan_date and requested_loan_date > fields.Date.context_today(line):
                    raise ValidationError(_("Дата видачі не може бути в майбутньому."))
        if "return_date" in vals:
            requested_date = fields.Date.to_date(vals["return_date"])
            for line in self:
                if line.is_returned and requested_date != line.return_date:
                    raise UserError(
                        _("Дату повернення не можна змінювати після оформлення повернення.")
                    )
        return super().write(vals)

    def unlink(self):
        raise UserError(_("Рядки видачі не можна видаляти з історії квитка."))

    def action_open_return_wizard(self):
        self.ensure_one()
        if self.is_returned:
            raise UserError(_("Цю книгу вже повернено."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Оформити повернення"),
            "res_model": "library.return.wizard",
            "view_mode": "form",
            "view_id": self.env.ref(
                "library_rental.view_library_return_wizard_form"
            ).id,
            "target": "new",
            "context": {
                "default_loan_line_id": self.id,
                "default_return_date": self.return_date
                or fields.Date.context_today(self),
            },
        }

    def action_return(self):
        self.ensure_one()
        if not self._origin.id:
            raise UserError(_("Спочатку збережіть рядок квитка."))
        if self.is_returned:
            raise UserError(_("Книгу вже повернено."))

        if not self.return_date:
            self.write({"return_date": fields.Date.today()})

        return_date = fields.Date.to_date(self.return_date)
        loan_date = fields.Date.to_date(self.loan_date)
        today = fields.Date.today()
        if loan_date and return_date < loan_date:
            raise UserError(_("Дата повернення не може бути раніше дати видачі."))
        if return_date > today:
            raise UserError(_("Дата повернення не може бути в майбутньому."))

        self._set_returned_flag()
        self.copy_id.with_context(library_rental_sync=True).write(
            {"state": "available"}
        )
        return True

    def action_cancel_return(self):
        self.ensure_one()
        if not self.is_returned:
            raise UserError(_("Книгу ще не повернено."))

        self._set_returned_flag(False)
        self.write({"return_date": False})
        self.copy_id.write({"state": "loaned"})
        return True

    def _set_returned_flag(self, is_returned=True):
        return super(LibraryLoanLine, self).write(
            {"is_returned": is_returned}
        )

    def action_open_extend_wizard(self):
        self.ensure_one()
        if self.is_returned:
            raise UserError(_("Не можна продовжити вже повернену книгу."))
        if self.state not in self.OPEN_STATES:
            raise UserError(_("Строк можна продовжити лише для виданої книги."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Продовжити строк повернення"),
            "res_model": "library.loan.extend.wizard",
            "view_mode": "form",
            "view_id": self.env.ref(
                "library_rental.view_library_loan_extend_wizard_form"
            ).id,
            "target": "new",
            "context": {"default_line_id": self.id},
        }

    @api.constrains("copy_id", "state", "is_returned")
    def _check_active_copy_loan(self):
        for line in self.filtered(
            lambda row: row.copy_id and row.state in self.OPEN_STATES
        ):
            if self.search_count(
                [
                    ("copy_id", "=", line.copy_id.id),
                    ("state", "in", self.OPEN_STATES),
                    ("id", "!=", line.id),
                ]
            ):
                raise ValidationError(
                    _("Цей примірник уже має активну видачу.")
                )

    @api.constrains("loan_date", "due_date")
    def _check_due_date(self):
        for line in self:
            if line.loan_date and line.due_date and line.due_date <= line.loan_date:
                raise ValidationError(
                    _("Планова дата повернення має бути пізніше дати видачі.")
                )

    @api.model
    def _cron_check_overdue_lines(self):
        if not self.env.su:
            raise AccessError(_("Оновлення прострочень доступне лише системному користувачу cron."))
        today = fields.Date.context_today(self)
        overdue_lines = self.search(
            [
                ("is_returned", "=", False),
                ("state", "=", "issued"),
                ("due_date", "<", today),
            ]
        )
        for line in overdue_lines:
            try:
                with self.env.cr.savepoint():
                    line.with_context(library_rental_cron=True).write(
                        {"fine_calculated_on": today}
                    )
                    _logger.warning(
                        "Строку квитка %s переведено у прострочений стан.", line.id
                    )
            except Exception:
                _logger.exception(
                    "Не вдалося оновити прострочений рядок квитка %s", line.id
                )
        open_lines = self.search([("is_returned", "=", False)])
        for line in open_lines:
            if line.fine_calculated_on != today:
                try:
                    with self.env.cr.savepoint():
                        line.with_context(library_rental_cron=True).write(
                            {"fine_calculated_on": today}
                        )
                except Exception:
                    _logger.exception(
                        "Не вдалося перерахувати штраф для рядка квитка %s", line.id
                    )
        _logger.info(
            "Оновлено прострочені рядки квитків: %s", len(overdue_lines)
        )
        return True
