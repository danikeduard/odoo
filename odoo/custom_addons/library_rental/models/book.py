from odoo import api, fields, models


class LibraryBook(models.Model):
    _name = "library.book"
    _description = "Library Book"
    _order = "name"

    name = fields.Char(string="Назва", required=True)
    author = fields.Char(string="Автор", required=True)
    isbn = fields.Char(string="ISBN")
    publish_year = fields.Char(string="Рік видання")
    copy_ids = fields.One2many("library.copy", "book_id", string="Примірники")
    available_copy_count = fields.Integer(
        string="Доступні примірники",
        compute="_compute_available_copy_count",
        store=True,
    )

    @api.depends("copy_ids.state")
    def _compute_available_copy_count(self):
        for book in self:
            book.available_copy_count = len(
                book.copy_ids.filtered(lambda copy: copy.state == "available")
            )

