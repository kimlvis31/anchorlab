from __future__ import annotations

from PySide6.QtWidgets import QLabel, QPushButton

from anchorlab.observation_panel import ObservationPanel


def test_panel_constructs_without_required_arguments(qtbot):
    panel = ObservationPanel()
    qtbot.addWidget(panel)
    assert panel.objectName() == "observationPanel"
    assert panel.findChild(QPushButton, "openObservations").text() == "관측 CSV 열기…"
    assert panel.findChild(QPushButton, "analyzeObservations") is not None
    assert panel.findChild(QLabel, "observationNote") is not None


def test_panel_embedded_demo_analyzes_and_explains_synthetic_data(qtbot):
    panel = ObservationPanel()
    qtbot.addWidget(panel)
    summary = panel.load_demo()
    assert summary["samples"] == 3
    assert "현장 측정 데이터가 아닙니다" in panel.status.text()
    assert "가정 및 한계" in panel.output.toPlainText()
    assert panel.findChild(QPushButton, "exportObservationSummary").isEnabled()


def test_calibration_change_invalidates_export(qtbot):
    panel = ObservationPanel()
    qtbot.addWidget(panel)
    assert panel.load_demo()["source"]["synthetic_demo"]
    panel.clear_calibration()
    assert not panel.export_button.isEnabled() and panel.summary is None
    assert panel.output.toPlainText() == ""
