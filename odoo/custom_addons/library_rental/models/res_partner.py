from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class ResPartner(models.Model):
    _inherit = "res.partner"

    member_ids = fields.One2many(
        "library.member",
        "partner_id",
        string="Профілі читача",
    )
    member_count = fields.Integer(
        string="Кількість профілів читача",
        compute="_compute_member_count",
        compute_sudo=True,
    )
    is_current_user_partner = fields.Boolean(
        string="Контакт поточного користувача",
        compute="_compute_is_current_user_partner",
    )

    @api.depends_context("uid")
    def _compute_is_current_user_partner(self):
        current_partner_id = self.env.user.partner_id.id
        for partner in self:
            partner.is_current_user_partner = partner.id == current_partner_id

    @api.depends("member_ids")
    def _compute_member_count(self):
        for partner in self:
            partner.member_count = len(partner.member_ids)

    def action_view_library_member(self):
        self.ensure_one()
        user = self.env.user
        if (
            user.has_group("library_rental.group_library_reader")
            and not user.has_group("library_rental.group_library_librarian")
            and self != user.partner_id
        ):
            raise AccessError("Читач може відкрити лише власний профіль бібліотеки.")
        member = self.member_ids[:1]
        if not member:
            raise UserError("Для цього контакту профіль читача не знайдено.")
        return {
            "type": "ir.actions.act_window",
            "name": "Читач",
            "res_model": "library.member",
            "view_mode": "form",
            "views": [
                (self.env.ref("library_rental.view_library_member_form").id, "form")
            ],
            "res_id": member.id,
            "target": "current",
        }
