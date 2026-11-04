"""Ruled tables in report pages: PyMuPDF's finder gives the grid, PDF words give the text (Test 4).

The finder's own cell text dropped decimal points (0.976g became 0976g), so only its grid is used.
A row split across a page break is joined.
"""


def cell_text(words, cell):
    x0, y0, x1, y1 = cell
    return " ".join(w[4] for w in words if x0 <= (w[0] + w[2]) / 2 <= x1 and y0 <= (w[1] + w[3]) / 2 <= y1)


def table_rows(doc, number):
    """Rows of every ruled table on a page, plus whether a table reaches the page bottom."""
    page = doc[number - 1]
    rows, reaches_bottom = [], False
    words = page.get_text("words", sort=True)
    for table in page.find_tables(strategy="lines").tables:
        for row in table.rows:
            rows.append([cell_text(words, cell) for cell in row.cells if cell])
        reaches_bottom = reaches_bottom or table.bbox[3] > page.rect.height * 0.8
    return rows, reaches_bottom


def joined_rows(doc, number):
    """Rows of a page, repairing a row split across a page break in either direction.

    A row is split when the table reaches the page bottom and the next page's table starts with
    a row whose value cell is empty.
    """
    rows, bottom = table_rows(doc, number)
    if bottom and number < len(doc):
        following = table_rows(doc, number + 1)[0]
        if following and rows and len(following[0]) == len(rows[-1]) and not following[0][-1]:
            rows[-1] = [" ".join(pair).strip() for pair in zip(rows[-1], following[0])]
    if number > 1 and rows and len(rows[0]) > 1 and not rows[0][-1]:
        before, before_bottom = table_rows(doc, number - 1)
        if before_bottom and before and len(before[-1]) == len(rows[0]):
            rows[0] = [" ".join(pair).strip() for pair in zip(before[-1], rows[0])]
    return rows
