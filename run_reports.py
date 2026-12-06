"""Run every query in sql/reports.sql and print the rows. Usage: python run_reports.py"""
import sqlite3

with open("sql/reports.sql", encoding="utf-8") as f:
    text = f.read()

conn = sqlite3.connect("seatdesk.db")
for query in [q.strip() for q in text.split(";") if q.strip()]:
    label = query.splitlines()[0]
    cur = conn.execute(query)
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    print(f"\n{label}\n{cols}")
    for row in rows:
        print(row)
    print(f"({len(rows)} rows)")