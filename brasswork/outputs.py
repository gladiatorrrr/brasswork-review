"""Write the pipeline's output files."""

import csv


def write_csv(path, columns, rows):
    """Write `rows` (a list of dicts) to a CSV file with the given column order.

    The header row is always written, even when there are no rows, so every
    output file exists and has the expected columns.
    """
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
