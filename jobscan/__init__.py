"""Deterministic Singapore job scanner.

The package deliberately uses only the Python standard library.  One command,
``python3 scan.py run``, fetches every enabled company board, stores each
posting in SQLite, computes new/closed roles by database diff, and prints a
report.  No model is involved in the scan.
"""

__version__ = "2.0.0"
