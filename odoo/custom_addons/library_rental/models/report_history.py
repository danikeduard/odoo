from odoo import api, fields, models, _
from odoo.exceptions import UserError


class LibraryReportHistory(models.Model):
    _name = "library.report.history"
    _description = "Історія звітів бібліотеки"
    _order = "generated_at desc"

    name = fields.Char(string="Звіт", compute="_compute_name", store=True)
    report_type = fields.Selection(
        selection="_selection_report_type",
        string="Тип звіту",
        required=True,
        readonly=True,
    )
    report_xmlid = fields.Char(
        string="Технічна назва звіту",
        readonly=True,
        required=True,
    )
    user_id = fields.Many2one(
        "res.users",
        string="Хто сформував",
        default=lambda self: self.env.user,
        readonly=True,
        required=True,
        ondelete="restrict",
    )
    generated_at = fields.Datetime(
        string="Дата формування",
        default=fields.Datetime.now,
        readonly=True,
        required=True,
    )
    member_id = fields.Many2one(
        "library.member",
        string="Читач",
        readonly=True,
        ondelete="set null",
    )
    loan_id = fields.Many2one(
        "library.loan",
        string="Квиток",
        readonly=True,
        ondelete="set null",
    )
    records_count = fields.Integer(string="Кількість записів", readonly=True)
    report_res_ids = fields.Char(string="ID записів звіту", readonly=True, copy=False)
    pdf_file = fields.Binary(
        string="PDF-звіт",
        attachment=True,
        readonly=True,
        copy=False,
    )
    pdf_filename = fields.Char(
        string="Ім'я файлу PDF",
        readonly=True,
        required=True,
    )

    @api.model
    def _selection_report_type(self):
        return self.env["library.report.wizard"]._selection_report_type()

    @api.depends("report_type", "generated_at")
    def _compute_name(self):
        report_labels = dict(self._selection_report_type())
        for report in self:
            generated_at = fields.Datetime.to_string(report.generated_at)
            report.name = _(
                "%(report)s від %(date)s",
                report=report_labels.get(
                    report.report_type,
                    report.report_type or "",
                ),
                date=generated_at or "",
            )

    def _get_download_action(self):
        self.ensure_one()
        if not self.pdf_file:
            raise UserError(_("Для цього запису історії PDF-файл відсутній."))
        return {
            "type": "ir.actions.act_url",
            "url": (
                f"/web/content/{self._name}/{self.id}/pdf_file/"
                f"{self.pdf_filename}?download=true"
            ),
            "target": "self",
        }

    def action_download_pdf(self):
        self.ensure_one()
        return self._get_download_action()

    def action_open_pdf(self):
        self.ensure_one()
        if not self.pdf_file:
            raise UserError(_("Для цього запису історії PDF-файл відсутній."))
        return {
            "type": "ir.actions.act_url",
            "url": (
                f"/web/content/{self._name}/{self.id}/pdf_file/"
                f"{self.pdf_filename}"
            ),
            "target": "new",
        }

    def action_generate_again(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Створити звіт"),
            "res_model": "library.report.wizard",
            "view_mode": "form",
            "view_id": self.env.ref(
                "library_rental.view_library_report_wizard_form"
            ).id,
            "target": "new",
            "context": {
                "default_report_type": self.report_type,
                "default_member_id": self.member_id.id,
                "default_loan_id": self.loan_id.id,
            },
        }
