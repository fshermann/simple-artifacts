"""Initialize only the bundled demo database, never an external source."""
import sqlite3
import sys

with sqlite3.connect(sys.argv[1]) as db:
    db.execute('CREATE TABLE IF NOT EXISTS sales (id INTEGER PRIMARY KEY, region TEXT, amount INTEGER)')
    db.executemany('INSERT OR IGNORE INTO sales VALUES (?, ?, ?)', [(1,'North',3200),(2,'West',2100),(3,'South',1750),(4,'North',200)])
