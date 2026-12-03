import base64
import json
import logging

from odoo import api, fields, models


_logger = logging.getLogger(__name__)


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    @api.model
    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        result = super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)
        pdf_content, content_type = result
        if self.env.context.get("skip_report_history"):
            return result

        try:
            report = self._get_report(report_ref)
            report_type = self.env[
                "library.report.wizard"
            ]._get_report_type_by_name(report.report_name)
            if not report_type or content_type != "pdf":
                return result

            record_ids = [res_ids] if isinstance(res_ids, int) else list(res_ids or [])
            serialized_ids = json.dumps(record_ids, separators=(",", ":"))
            report_xmlid = report.get_external_id().get(report.id) or report.report_name
            filename_prefix = self.env["library.report.wizard"]._get_report_config()[
                report_type
            ]["filename"]
            generated_at = fields.Datetime.now()
            filename = "%s_%s.pdf" % (
                filename_prefix,
                fields.Date.context_today(self).strftime("%Y-%m-%d"),
            )
            # The sudo bypasses history ACLs for any user allowed to print.
            # user_id is explicitly kept as the actual printing user.
            history_model = self.env["library.report.history"].sudo()
            history_values = {
                "report_type": report_type,
                "report_xmlid": report_xmlid,
                "user_id": self.env.user.id,
                "generated_at": generated_at,
                "records_count": len(record_ids),
                "report_res_ids": serialized_ids,
                "pdf_file": base64.b64encode(pdf_content),
                "pdf_filename": filename,
            }
            if report.model == "library.member" and len(record_ids) == 1:
                history_values["member_id"] = record_ids[0]
            elif report.model == "library.loan" and len(record_ids) == 1:
                history_values["loan_id"] = record_ids[0]
            with self.env.cr.savepoint():
                history_model.create(history_values)
        except Exception:
            _logger.exception(
                "Could not save report history for %s (user %s)",
                report_ref,
                self.env.user.id,
            )
        return result
