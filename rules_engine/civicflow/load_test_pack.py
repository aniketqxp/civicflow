"""Load Arpit's test pack: preload purchase orders and invoices into SQLite."""
import sys
from openpyxl import load_workbook
from engine import connect, clean_date, clean_quantity, clean_text, clean_unit, DB_PATH


def rows(sheet, ncols):
    """Data rows start under the header on row 5 and stop at the first blank ID."""
    for r in sheet.iter_rows(min_row=6, max_col=ncols, values_only=True):
        if not r[0] or not str(r[0]).strip()[:2].isalpha() or " " in str(r[0]).strip():
            break
        yield r


def load(xlsx_path, fresh=True):
    if fresh and DB_PATH.exists():
        DB_PATH.unlink()                      # start from an empty database each run
    conn = connect()
    wb = load_workbook(xlsx_path, data_only=True)
    for po, issued, mat, qty, unit in rows(wb["Purchase Orders"], 5):
        conn.execute("INSERT INTO purchase_orders (po_ref, issue_date, material, planned_qty, unit) "
                     "VALUES (?,?,?,?,?)",
                     (po, clean_date(issued), clean_text(mat), clean_quantity(qty), clean_unit(unit)))
    for inv, idate, tref, po, mat, qty, unit in rows(wb["Invoices"], 7):
        conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, "
                     "material, qty_billed, unit) VALUES (?,?,?,?,?,?,?,?)",
                     (inv, 1, clean_date(idate), tref, po, clean_text(mat), clean_quantity(qty), clean_unit(unit)))
    conn.commit()
    return conn, wb


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "CivicFlow_Sprint5_Test_Pack.xlsx"
    conn, _ = load(path)
    print("Purchase orders:", conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0])
    print("Invoices:", conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0])
