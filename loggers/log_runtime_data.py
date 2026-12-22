
import csv
import os
import time
from datetime import datetime

LOG_FILE = os.path.join(
    os.path.dirname(__file__),
    "dartfish_spiral_data.csv"
)


def log_spiral_data(self, spiral_b, dtheta, geo_prog,
                    prev_rad, final_rad, vel):
    """Record Dartfish spiral variables once per second."""

    current_time = time.monotonic()

    # Limit logging to one sample per second per instance
    if current_time - self._last_spiral_log_time < 1.0:
        return

    self._last_spiral_log_time = current_time

    write_header = (
        not os.path.exists(LOG_FILE)
        or os.path.getsize(LOG_FILE) == 0
    )

    with open(LOG_FILE, "a", newline="") as file:
        writer = csv.writer(file)

        if write_header:
            writer.writerow([
                "timestamp",
                "spiral_b",
                "dtheta",
                "geo_prog",
                "prev_rad",
                "final_rad",
                "vel",
            ])

        writer.writerow([
            datetime.now().isoformat(timespec="milliseconds"),
            spiral_b,
            dtheta,
            geo_prog,
            prev_rad,
            final_rad,
            vel,
        ])
