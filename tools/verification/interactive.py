"""Local GUI timing diagnostic. A physical display test remains separate."""

import argparse
from pathlib import Path
import json
import time
import math
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from anchorlab.window import Window


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    import faulthandler

    faulthandler.dump_traceback_later(45, exit=True)
    app = QApplication([])
    app.setStyle("Fusion")
    w = Window()
    w.show()

    def wait():
        start = time.perf_counter()
        while w.busy:
            if time.perf_counter() - start > 15:
                raise TimeoutError
            app.processEvents()
            time.sleep(0.005)
        assert all(x is not None for x in w.results)

    wait()
    times = []
    for step in range(33):
        w.change_view(0)
        start = time.perf_counter()
        w.fields["sigma"].setValue(0.001 if step % 2 else 0.0011)
        wait()
        w.map.grab()
        w.change_view(1)
        w.surface.grab()
        times.append(time.perf_counter() - start)
        print("sample", step, round(times[-1], 3), flush=True)
    app.processEvents()
    surf = w.surface
    QTest.mousePress(surf, Qt.MouseButton.LeftButton, pos=QPoint(150, 150))
    start = time.perf_counter()
    frames = 0
    while (t := time.perf_counter() - start) < 10:
        pos = QPoint(200 + int(110 * math.sin(t * 3)), 150 + int(55 * math.cos(2 * t)))
        QTest.mouseMove(surf, pos, delay=1)
        app.processEvents()
        frames += 1
    elapsed = time.perf_counter() - start
    QTest.mouseRelease(surf, Qt.MouseButton.LeftButton, pos=pos)
    w.shutdown()
    faulthandler.cancel_dump_traceback_later()
    result = dict(
        platform=app.platformName(),
        warmups=times[:3],
        seconds=times[3:],
        p95_s=float(np.percentile(times[3:], 95)),
        duration_s=elapsed,
        drag_events=frames,
        events_per_second=frames / elapsed,
        scope="QTest synthetic input, event throughput, not physical display FPS",
    )
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result["p95_s"], result["events_per_second"])


if __name__ == "__main__":
    main()
