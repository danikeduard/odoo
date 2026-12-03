from odoo import api, models


def _accessible_members(env, docids):
    if isinstance(docids, int):
        docids = [docids]
    docids = docids or []
    domain = [("id", "in", docids)] if docids else [("id", "=", 0)]
    return env["library.member"].search(domain)


class MemberActiveLoansReport(models.AbstractModel):
    _name = "report.library_rental.report_member_active_loans"
    _description = "Звіт про активні видачі читача"

    @api.model
    def _get_report_values(self, docids, data=None):
        members = _accessible_members(self.env, docids)
        return {
            "doc_ids": members.ids,
            "doc_model": "library.member",
            "docs": members,
        }


class MemberListReport(models.AbstractModel):
    _name = "report.library_rental.report_member_list"
    _description = "Звіт зі списком читачів"

    @api.model
    def _get_report_values(self, docids, data=None):
        members = _accessible_members(self.env, docids)
        return {
            "doc_ids": members.ids,
            "doc_model": "library.member",
            "docs": members,
        }
