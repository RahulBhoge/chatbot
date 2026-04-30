"""
Seed script: reads anganwadi.sql and loads all data into local_db.sqlite
Run once: python seed_sqlite.py
"""
import sqlite3
import re

DB_PATH = "local_db.sqlite"
SQL_FILE = "anganwadi.sql"

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS anganwadi_information (
    id INTEGER PRIMARY KEY,
    date TEXT,
    project_name TEXT,
    beat_name TEXT,
    anganwadi_center_name TEXT,
    anganwadi_number TEXT,
    anganwadi_worker_name TEXT,
    worker_mobile_number TEXT,
    worker_service_duration_years TEXT,
    worker_responsibility TEXT,
    beneficiaries_0_6_months INTEGER,
    beneficiaries_6_months_3_years INTEGER,
    beneficiaries_3_6_years INTEGER,
    beneficiaries_pregnant_mothers INTEGER,
    beneficiaries_lactating_mothers INTEGER,
    beneficiaries_total INTEGER,
    food_supply_6_months_3_years TEXT,
    food_supply_3_6_years TEXT,
    food_supply_pregnant_mothers TEXT,
    food_supply_lactating_mothers TEXT,
    drinking_water_facility TEXT,
    educational_material_available TEXT,
    toy_material_available TEXT,
    medical_checkup_facility TEXT,
    remarks TEXT,
    userId TEXT,
    record_timestamp TEXT
)
"""

def parse_value(v):
    """Strip surrounding quotes from a SQL value string."""
    v = v.strip()
    if v.startswith("'") and v.endswith("'"):
        return v[1:-1].replace("\\'", "'")
    if v.upper() == "NULL":
        return None
    return v

def split_row(row_str):
    """Split a SQL row string into individual values, respecting quoted strings."""
    values = []
    current = ""
    in_quote = False
    escape = False
    for char in row_str:
        if escape:
            current += char
            escape = False
        elif char == "\\":
            escape = True
            current += char
        elif char == "'" and not in_quote:
            in_quote = True
            current += char
        elif char == "'" and in_quote:
            in_quote = False
            current += char
        elif char == "," and not in_quote:
            values.append(parse_value(current))
            current = ""
        else:
            current += char
    if current.strip():
        values.append(parse_value(current))
    return values

def main():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(CREATE_TABLE)

    with open(SQL_FILE, "r", encoding="utf-8") as f:
        sql = f.read()

    # Extract all row tuples from INSERT ... VALUES (...), (...);
    row_pattern = re.compile(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)", re.DOTALL)
    matches = row_pattern.findall(sql)

    inserted = 0
    skipped = 0
    for match in matches:
        values = split_row(match)
        if len(values) != 27:
            skipped += 1
            continue
        try:
            c.execute(
                "INSERT OR IGNORE INTO anganwadi_information VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                values
            )
            inserted += 1
        except Exception as e:
            print(f"  Skip row: {e}")
            skipped += 1

    conn.commit()
    total = c.execute("SELECT COUNT(*) FROM anganwadi_information").fetchone()[0]
    conn.close()
    print(f"Done! Inserted: {inserted}, Skipped: {skipped}, Total in DB: {total}")

if __name__ == "__main__":
    main()
