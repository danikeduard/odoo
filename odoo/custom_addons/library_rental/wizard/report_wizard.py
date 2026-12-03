import base64
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class LibraryReportWizard(models.TransientModel):
    _name = "library.report.wizard"
    _description = "Майстер формування звітів"

    report_type = fields.Selection(
        selection="_selection_report_type",
        string="Тип звіту",
        required=True,
        default=lambda self: next(iter(self._get_report_config())),
    )
    member_id = fields.Many2one("library.member", string="Читач")
    loan_id = fields.Many2one("library.loan", string="Квиток")
    report_description = fields.Text(
        string="Опис звіту",
        compute="_compute_report_description",
        readonly=True,
    )

    @api.model
    def _get_report_config(self):
        return {
            "member_loan_history": {
                "name": "Історія видач читача",
                "description": "Історія видач, повернень і штрафів вибраного читача.",
                "xmlid": "library_rental.action_report_member_loan_history",
                "report_name": "library_rental.report_member_loan_history",
                "model": "library.member",
                "mode": "member",
                "filename": "istoriia_vydach_chytacha",
            },
            "loan_ticket": {
                "name": "Квиток на видачу",
                "description": "Квиток, його книги, строки видачі та штрафи.",
                "xmlid": "library_rental.action_report_loan_ticket",
                "report_name": "library_rental.report_loan_ticket",
                "model": "library.loan",
                "mode": "loan",
                "filename": "kvytok_na_vydachu",
            },
            "book_list": {
                "name": "Список книг",
                "description": "Каталог книг із авторами та кількістю примірників.",
                "xmlid": "library_rental.action_report_book_list",
                "report_name": "library_rental.report_book_list",
                "model": "library.book",
                "mode": "all",
                "filename": "spysok_knyh",
            },
            "member_list": {
                "name": "Список читачів",
                "description": "Список читачів і зведена інформація про видачі та штрафи.",
                "xmlid": "library_rental.action_report_member_list",
                "report_name": "library_rental.report_member_list",
                "model": "library.member",
                "mode": "all",
                "filename": "spysok_chytachiv",
            },
            "overdue_loans": {
                "name": "Прострочені видачі",
                "description": "Активні рядки видач із простроченою датою повернення.",
                "xmlid": "library_rental.action_report_overdue_loans",
                "report_name": "library_rental.report_overdue_loans",
                "model": "library.loan.line",
                "mode": "all",
                "filename": "prostrocheni_vydachi",
            },
            "debtors": {
                "name": "Боржники по штрафах",
                "description": "Читачі з простроченим боргом за штрафами.",
                "xmlid": "library_rental.action_report_debtors",
                "report_name": "library_rental.report_debtors",
                "model": "library.member",
                "mode": "all",
                "filename": "borzhnyky_po_shtrafah",
            },
            "copies_on_loan": {
                "name": "Книги на руках зараз",
                "description": "Примірники, які зараз видані читачам.",
                "xmlid": "library_rental.action_report_copies_on_loan",
                "report_name": "library_rental.report_copies_on_loan",
                "model": "library.copy",
                "mode": "all",
                "filename": "knyhy_na_rukah",
            },
            "available_books": {
                "name": "Вільні примірники",
                "description": "Книги, для яких доступний хоча б один примірник.",
                "xmlid": "library_rental.action_report_available_books",
                "report_name": "library_rental.report_available_books",
                "model": "library.book",
                "mode": "all",
                "filename": "vilni_prymirnyky",
            },
            "member_active_loans": {
                "name": "Активні видачі читача",
                "description": "Книги, які ще не повернув вибраний читач.",
                "xmlid": "library_rental.action_report_member_active_books",
                "report_name": "library_rental.report_member_active_loans",
                "model": "library.member",
                "mode": "member",
                "filename": "aktyvni_vydachi_chytacha",
            },
        }

    @api.model
    def _selection_report_type(self):
        return [
            (report_type, config["name"])
            for report_type, config in self._get_report_config().items()
        ]

    @api.model
    def _get_report_type_by_name(self, report_name):
        return next(
            (
                report_type
                for report_type, config in self._get_report_config().items()
                if config["report_name"] == report_name
            ),
            False,
        )

    @api.depends("report_type")
    def _compute_report_description(self):
        report_config = self._get_report_config()
        for wizard in self:
            wizard.report_description = report_config.get(
                wizard.report_type, {}
            ).get("description", False)

    def action_generate(self):
        self.ensure_one()
        config = self._get_report_config()[self.report_type]
        member = self.member_id
        loan = self.loan_id

        if config["mode"] == "all":
            domain = []
            if self.report_type == "overdue_loans":
                domain = [
                    ("is_returned", "=", False),
                    ("due_date", "<", fields.Date.context_today(self)),
                ]
            elif self.report_type == "copies_on_loan":
                domain = [("state", "=", "loaned")]
            records = self.env[config["model"]].search(domain)
        elif config["mode"] == "member":
            records = member
        else:
            records = loan

        if not records:
            raise UserError(_("Немає даних для формування звіту."))

        pdf, _report_format = self.env["ir.actions.report"].with_context(
            skip_report_history=True
        )._render_qweb_pdf(config["xmlid"], records.ids)
        filename = "%s_%s.pdf" % (
            config["filename"],
            fields.Date.context_today(self).strftime("%Y-%m-%d"),
        )
        history = self.env["library.report.history"].create(
            {
                "report_type": self.report_type,
                "report_xmlid": config["xmlid"],
                "member_id": member.id if config["mode"] == "member" else False,
                "loan_id": loan.id if config["mode"] == "loan" else False,
                "records_count": len(records),
                "report_res_ids": json.dumps(records.ids, separators=(",", ":")),
                "pdf_file": base64.b64encode(pdf),
                "pdf_filename": filename,
            }
        )
        return self.env.ref("library_rental.action_library_report_history").read()[0]
