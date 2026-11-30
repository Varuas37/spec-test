"""Counterexample. A retry restores the balance cached for its original receipt."""
import sys

from receiving import handle, serve


def restore_balance(db, request):
    db.execute("CREATE TABLE IF NOT EXISTS stock_snapshot (units INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS balances (supplier TEXT, reference TEXT, units INTEGER, "
               "PRIMARY KEY (supplier, reference))")
    if request["operation"] == "stock":
        row = db.execute("SELECT units FROM stock_snapshot").fetchone()
        return {"units": row[0]} if row else handle(db, request)
    response = handle(db, request)
    if response["status"] == "accepted":
        key = (request["supplier"], request["reference"])
        with db:
            db.execute("INSERT OR IGNORE INTO balances VALUES (?, ?, ?)",
                       (*key, handle(db, {"operation": "stock"})["units"]))
            db.execute("DELETE FROM stock_snapshot")
            db.execute("INSERT INTO stock_snapshot SELECT units FROM balances "
                       "WHERE supplier = ? AND reference = ?", key)
    return response


if __name__ == "__main__":
    serve(sys.argv[1], restore_balance)
