from odoo import api, fields, models


class LibraryBook(models.Model):
    _name = "library.book"
    _description = "Книга"
    _order = "name"

    name = fields.Char(string="Назва", required=True)
    author = fields.Char(string="Автор", required=True)
    isbn = fields.Char(string="ISBN")
    publish_year = fields.Char(string="Рік видання")
    cover_image = fields.Image(
        string="Обкладинка",
        max_width=1024,
        max_height=1024,
    )
    cover_image_128 = fields.Image(
        string="Обкладинка (128)",
        related="cover_image",
        max_width=128,
        max_height=128,
        store=True,
    )
    cover_image_256 = fields.Image(
        string="Обкладинка (256)",
        related="cover_image",
        max_width=256,
        max_height=256,
        store=True,
    )
    copy_ids = fields.One2many("library.copy", "book_id", string="Примірники")
    available_copy_count = fields.Integer(
        string="Доступні примірники",
        compute="_compute_available_copy_count",
        store=True,
    )
    copy_count = fields.Integer(
        string="Всього примірників",
        compute="_compute_copy_count",
        store=False,
        compute_sudo=False,
    )
    available_copies_count = fields.Integer(
        string="Вільних примірників",
        compute="_compute_available_copies_info",
        store=False,
        compute_sudo=False,
    )
    available_copy_names = fields.Char(
        string="Інв. номери вільних",
        compute="_compute_available_copies_info",
        store=False,
        compute_sudo=False,
    )

    @api.depends("copy_ids.state")
    def _compute_available_copy_count(self):
        for book in self:
            book.available_copy_count = len(
                book.copy_ids.filtered(lambda copy: copy.state == "available")
            )

    @api.depends("copy_ids")
    def _compute_copy_count(self):
        for book in self:
            book.copy_count = len(book.copy_ids)

    @api.depends("copy_ids.state", "copy_ids.loan_ids.is_returned")
    def _compute_available_copies_info(self):
        all_copy_ids = self.mapped("copy_ids").ids
        active_copy_ids = set(
            self.env["library.loan.line"]
            .search(
                [
                    ("copy_id", "in", all_copy_ids),
                    ("is_returned", "=", False),
                ]
            )
            .mapped("copy_id")
            .ids
        ) if all_copy_ids else set()
        for book in self:
            avail = book.copy_ids.filtered(
                lambda copy: copy.state == "available" and copy.id not in active_copy_ids
            )
            book.available_copies_count = len(avail)
            book.available_copy_names = ", ".join(avail.mapped("name"))
