def migrate(cr, version):
    cr.execute("SELECT to_regclass('library_loan_line')")
    if not cr.fetchone()[0]:
        return

    cr.execute(
        "ALTER TABLE library_loan_line "
        "ADD COLUMN IF NOT EXISTS is_returned boolean"
    )
    cr.execute(
        """
        UPDATE library_loan_line
           SET is_returned = state IN ('returned', 'returned_late')
        """
    )
