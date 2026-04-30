import sqlite3

conn = sqlite3.connect("local_db.sqlite")
c = conn.cursor()

c.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = c.fetchall()
print("Tables:", tables)

for (table,) in tables:
    c.execute(f"PRAGMA table_info({table})")
    cols = c.fetchall()
    print(f"\n--- {table} columns ---")
    for col in cols:
        print(col)
    c.execute(f"SELECT * FROM {table} LIMIT 2")
    rows = c.fetchall()
    print(f"Sample rows: {rows}")

conn.close()
