import subprocess
import os
import mysql.connector

db_config = {
    "host": "localhost",
    "user": "root",
    "password": "", 
    "database": "u196817721_nagpurallforms"
}

sql_files = [
    r"c:\Users\La F\Downloads\funds_info (2).sql",
    r"c:\Users\La F\Downloads\bdo_abdo.sql",
    r"c:\Users\La F\Downloads\Grampanchayatlist.sql",
    r"c:\Users\La F\Downloads\anganwadi_information.sql"
]

def setup_db():
    try:
        # Connect to the database
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        # Drop tables if they exist
        tables = ["funds_info", "bdo_abdo", "grampanchayatlist", "anganwadi_information"]
        for table in tables:
            cursor.execute(f"DROP TABLE IF EXISTS {table}")
            print(f"Dropped table {table} if it existed")
        
        conn.commit()
        cursor.close()
        conn.close()

        # Execute using mysql command line for perfect compatibility with phpMyAdmin exports
        for sql_file in sql_files:
            print(f"Executing {sql_file}...")
            # We assume XAMPP mysql binary is in the system PATH, or provide a command
            mysql_exe = r"C:\xampp\mysql\bin\mysql.exe"
            cmd = [mysql_exe, "-h", db_config["host"], "-u", db_config["user"], "--default-character-set=utf8mb4"]
            if db_config["password"]:
                cmd.append(f"-p{db_config['password']}")
            cmd.append(db_config["database"])
            
            with open(sql_file, 'r', encoding='utf-8') as f:
                result = subprocess.run(cmd, stdin=f, capture_output=True, text=True)
                if result.returncode != 0:
                    print(f"Error executing {sql_file}: {result.stderr}")
                
        print("Database setup complete.")
    except Exception as e:
         print(f"Connection error: {e}")
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()

if __name__ == "__main__":
    setup_db()
