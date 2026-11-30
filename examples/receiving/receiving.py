"""One-item receiving service. Each line is one request followed by one response."""

import json
import sqlite3
import sys
from contextlib import closing

OPENING_STOCK = 10


def receive(db, supplier, reference, quantity):
    if not all(isinstance(value, str) and value for value in (supplier, reference)):
        return {"status": "invalid"}
    if type(quantity) is not int or not 0 < quantity <= 1000:
        return {"status": "invalid"}
    with db:
        db.execute(
            "INSERT INTO receipts VALUES (?, ?, ?) ON CONFLICT(supplier, reference) DO NOTHING",
            (supplier, reference, quantity),
        )
        stored, = db.execute(
            "SELECT quantity FROM receipts WHERE supplier = ? AND reference = ?",
            (supplier, reference),
        ).fetchone()
    return {"status": "accepted" if stored == quantity else "conflict"}


def stock(db):
    units, = db.execute("SELECT COALESCE(SUM(quantity), 0) FROM receipts").fetchone()
    return {"units": OPENING_STOCK + units}


def handle(db, request):
    if request["operation"] == "stock":
        return stock(db)
    if request["operation"] == "receive":
        return receive(db, request.get("supplier"), request.get("reference"), request.get("quantity"))
    raise ValueError("Unknown operation")


def serve(db_path, handler=handle):
    with closing(sqlite3.connect(db_path)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS receipts (supplier TEXT, reference TEXT, "
            "quantity INTEGER NOT NULL, PRIMARY KEY (supplier, reference))"
        )
        for line in sys.stdin:
            response = handler(db, json.loads(line))
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    serve(sys.argv[1])
