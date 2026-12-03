from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    library_max_unpaid_fine = fields.Float(
        string="Максимальний несплачений штраф",
        default=100.0,
    )
    library_max_open_loans = fields.Integer(
        string="Максимум книг на руках",
        default=5,
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    company_id = fields.Many2one(
        "res.company",
        string="Компанія",
        required=True,
        default=lambda self: self.env.company,
    )
    library_max_unpaid_fine = fields.Float(
        string="Максимальний несплачений штраф",
        default=100.0,
        related="company_id.library_max_unpaid_fine",
        readonly=False,
    )
    library_max_open_loans = fields.Integer(
        string="Максимум книг на руках",
        default=5,
        related="company_id.library_max_open_loans",
        readonly=False,
    )

    @api.constrains("library_max_unpaid_fine", "library_max_open_loans")
    def _check_library_lending_limits(self):
        for settings in self:
            if settings.library_max_unpaid_fine < 0:
                raise ValidationError(_("Ліміт штрафу не може бути від’ємним."))
            if settings.library_max_open_loans < 1:
                raise ValidationError(_("Максимальна кількість книг має бути не меншою за 1."))
