import argparse
import os
import sys
from . import __version__


def main():
    parser = argparse.ArgumentParser(prog="AnchorLab")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--project")
    parser.add_argument("--smoke", metavar="OUTPUT", help="Save a test capture and close")
    parser.add_argument(
        "--view", choices=["map", "surface", "compare", "trials", "design"], default="map"
    )
    parser.add_argument("--trial-folder", help="Load an exported trial directory")
    parser.add_argument("--trial-output", help="Export trial bundle during --smoke testing")
    parser.add_argument("--design-config")
    parser.add_argument("--design-output", help="Export a design study together with --smoke")
    args = parser.parse_args()
    if args.design_config or args.design_output:
        args.view = "design"
    if args.trial_folder:
        args.view = "trials"
    if args.smoke:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from .window import Window

    app = QApplication(sys.argv[:1])
    from PySide6.QtGui import QFontDatabase, QFont

    if sys.platform == "win32":
        for face in ("malgun.ttf", "malgunbd.ttf", "segoeui.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(
                os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", face)
            )
    app.setFont(QFont("Malgun Gothic", 10))
    app.setApplicationName("AnchorLab")
    app.setStyle("Fusion")
    w = Window()
    if args.project and not w.open_file(args.project):
        w.shutdown()
        return 4
    trials = args.view == "trials"
    design = args.view == "design"
    if design:
        from .design_dialog import DesignDialog
        from .design_io import load_config

        dialog = DesignDialog(w.project, auto=False)
        dialog.setWindowIcon(w.windowIcon())
        w.shutdown()
        w = dialog
        if args.design_config:
            w.set_config(load_config(args.design_config))
        w.run()
    elif trials:
        from .trial_dialog import TrialDialog

        dialog = TrialDialog(w.project, auto=False)
        dialog.setWindowIcon(w.windowIcon())
        w.shutdown()
        w = dialog
        if args.trial_folder:
            w.read_run(args.trial_folder)
        else:
            w.start()
    else:
        w.change_view(["map", "surface", "compare"].index(args.view))
    if not args.smoke:
        size = app.primaryScreen().availableGeometry()
        w.resize(min(1360, size.width() - 20), min(900, size.height() - 48))
    w.show()
    if args.smoke:

        def capture():
            if w.busy:
                QTimer.singleShot(90, capture)
                return
            ready = (
                w.result is not None if trials or design else w.results[w.project["active"]] is not None
            )
            app.processEvents()
            ok = ready and w.grab().save(args.smoke)
            if ok and design and args.design_output:
                w.write_run(args.design_output)
            if ok and trials and args.trial_output:
                w.write_run(args.trial_output)
            w.shutdown()
            app.exit(0 if ok else 2)

        QTimer.singleShot(300, capture)
        QTimer.singleShot(90000, lambda: (w.shutdown(), app.exit(3)))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
