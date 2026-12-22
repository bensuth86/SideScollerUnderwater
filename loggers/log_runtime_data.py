
import csv
import os
import time
from datetime import datetime

LOG_FILE = os.path.join(
    os.path.dirname(__file__),
    "dartfish_spiral_data.csv"
)

#
with open(LOG_FILE, "w", newline="") as file:
    writer = csv.writer(file)

    writer.writerow([
        "timestamp",
        "dtheta",
        "Q",
        "vel",
    ])


def log_spiral_data(self, dtheta, Q, vel):
    """Record Dartfish spiral variables once per second."""

    current_time = time.monotonic()

    # Limit logging to one sample per second per instance
    if current_time - self._last_spiral_log_time < 0.02:
        return

    self._last_spiral_log_time = current_time

    write_header = (
        not os.path.exists(LOG_FILE)
        or os.path.getsize(LOG_FILE) == 0
    )

    with open(LOG_FILE, "a", newline="") as file:
        writer = csv.writer(file)
    #
    #     if write_header:
    #         writer.writerow([
    #             "timestamp",
    #             "dtheta",
    #             "Q",
    #             "vel",
    #         ])

        writer.writerow([
            datetime.now().isoformat(timespec="milliseconds"),
            dtheta,
            Q,
            vel,
        ])
