from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .observations import (
    SYNTHETIC_DEMO_CSV,
    analyze_observations,
    export_summary,
    load_calibration,
    load_gain_table,
    load_observations,
)


class ObservationPanel(QWidget):
    """Standalone Korean UI for importing and reviewing absolute range observations."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        self.calibration = None
        self.gain_table = None
        self.summary = None
        self.observation_path = None
        self.calibration_path = None
        self.gain_path = None
        self.setObjectName("observationPanel")
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        title = QLabel("현장 거리 관측 분석")
        title.setStyleSheet("font-size:18px;font-weight:700;color:#15364d")
        root.addWidget(title)
        note = QLabel(
            "절대 거리 로그와 알려진 태그 위치로 링크 오차와 2D 측위 성능을 교차 확인합니다. 입력은 m, RSSI는 dBm입니다."
        )
        note.setWordWrap(True)
        note.setObjectName("observationNote")
        root.addWidget(note)
        files = QFrame()
        line = QHBoxLayout(files)
        line.setContentsMargins(0, 0, 0, 0)
        self.obs_button = QPushButton("관측 CSV 열기…")
        self.obs_button.setObjectName("openObservations")
        self.cal_button = QPushButton("링크 보정 CSV…")
        self.cal_button.setObjectName("openCalibration")
        self.gain_button = QPushButton("방향 이득표…")
        self.gain_button.setObjectName("openGainTable")
        self.demo_button = QPushButton("합성 예시")
        self.demo_button.setObjectName("loadSyntheticDemo")
        for button in (
            self.obs_button,
            self.cal_button,
            self.gain_button,
            self.demo_button,
        ):
            line.addWidget(button)
        root.addWidget(files)
        self.file_label = QLabel("관측: 선택 안 됨 · 보정: 없음 · 이득표: 없음")
        self.file_label.setWordWrap(True)
        self.file_label.setObjectName("observationFiles")
        root.addWidget(self.file_label)
        actions = QHBoxLayout()
        self.run_button = QPushButton("분석 실행")
        self.run_button.setObjectName("analyzeObservations")
        self.run_button.setEnabled(False)
        self.export_button = QPushButton("요약 내보내기…")
        self.export_button.setObjectName("exportObservationSummary")
        self.export_button.setEnabled(False)
        actions.addWidget(self.run_button)
        actions.addWidget(self.export_button)
        self.reset_button = QPushButton("보정 해제")
        self.reset_button.clicked.connect(self.clear_calibration)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)
        root.addLayout(actions)
        self.status = QLabel("관측 CSV를 선택하거나 합성 예시를 불러오세요.")
        self.status.setObjectName("observationStatus")
        root.addWidget(self.status)
        self.output = QTextEdit()
        self.output.setObjectName("observationReport")
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("분석 결과와 적용 가정을 여기에 표시합니다.")
        root.addWidget(self.output, 1)
        self.obs_button.clicked.connect(self._choose_observations)
        self.cal_button.clicked.connect(self._choose_calibration)
        self.gain_button.clicked.connect(self._choose_gain)
        self.demo_button.clicked.connect(self.load_demo)
        self.run_button.clicked.connect(self.run_analysis)
        self.export_button.clicked.connect(self.export_report)

    def _choose_observations(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "관측 CSV 선택", "", "CSV 파일 (*.csv)"
        )
        if path:
            try:
                self.data = load_observations(path)
                self.observation_path = path
                self.run_button.setEnabled(True)
                self.status.setText(
                    f"{len(self.data['samples'])}개 위치, {self.data['row_count']}개 링크 측정을 읽었습니다."
                )
            except (ValueError, OSError) as exc:
                self.status.setText(f"입력 오류: {exc}")
            self._update_files()

    def _choose_calibration(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "링크 sigma 보정표 선택", "", "CSV 파일 (*.csv)"
        )
        if path:
            try:
                self.calibration = load_calibration(path)
                self.calibration_path = path
                self.status.setText(
                    f"{self.calibration['mode']} 링크 sigma 보정표를 읽었습니다."
                )
            except (ValueError, OSError) as exc:
                self.status.setText(f"보정 오류: {exc}")
            self._update_files()

    def _choose_gain(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "안테나 방향 이득표 선택", "", "CSV 파일 (*.csv)"
        )
        if path:
            try:
                self.gain_table = load_gain_table(path)
                self.gain_path = path
                self.status.setText("방향 이득표를 읽었습니다.")
            except (ValueError, OSError) as exc:
                self.status.setText(f"이득표 오류: {exc}")
            self._update_files()

    def clear_calibration(self):
        self.calibration = self.gain_table = None
        self.calibration_path = self.gain_path = None
        self._update_files()
        self.status.setText("보정표와 이득표를 해제했습니다. 다시 분석하세요.")

    def _update_files(self):
        self.output.clear()
        self.summary = None
        self.export_button.setEnabled(False)

        def short(path, default):
            return Path(path).name if path else default

        self.file_label.setText(
            f"관측: {short(self.observation_path, '선택 안 됨')} · 보정: {short(self.calibration_path, '없음')} · 이득표: {short(self.gain_path, '없음')}"
        )

    def load_demo(self):
        self.data = load_observations(__import__("io").StringIO(SYNTHETIC_DEMO_CSV))
        self.calibration = None
        self.gain_table = None
        self.observation_path = "내장 합성 예시"
        self.calibration_path = self.gain_path = None
        self.run_button.setEnabled(True)
        self.summary = None
        self.export_button.setEnabled(False)
        self._update_files()
        self.status.setText("합성 예시를 불러왔습니다. 현장 측정 데이터가 아닙니다.")
        return self.run_analysis()

    def run_analysis(self):
        if self.data is None:
            self.status.setText("먼저 관측 CSV를 불러오세요.")
            return None
        try:
            self.summary = analyze_observations(
                self.data, self.calibration, self.gain_table
            )
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.status.setText(f"분석 오류: {exc}")
            return None
        self.summary["source"] = {
            "observations": Path(self.observation_path).name
            if self.observation_path
            else None,
            "synthetic_demo": self.observation_path == "내장 합성 예시",
            "calibration": Path(self.calibration_path).name
            if self.calibration_path
            else None,
            "gain": Path(self.gain_path).name if self.gain_path else None,
            "gain_applied": bool(
                self.gain_table is not None
                and self.calibration
                and self.calibration["mode"] == "rssi"
            ),
        }
        self.output.setPlainText(self._format_summary(self.summary))
        self.export_button.setEnabled(True)
        if self.observation_path == "내장 합성 예시":
            self.status.setText(
                "분석 완료 · 합성 예시이며 현장 측정 데이터가 아닙니다."
            )
        else:
            self.status.setText("분석 완료 · 보정 상태와 가정을 결과에 포함했습니다.")
        return self.summary

    @staticmethod
    def _format_summary(summary):
        r = summary["range_error"]
        p = summary["position_error"]
        w = summary["predicted"]

        def fmt(value, digits=4):
            return "계산 불가" if value is None else f"{value:.{digits}f}"

        lines = [
            f"위치 샘플 {summary['samples']}개 · 절대 거리 링크 {summary['measurements']}개",
            "",
            "거리 오차 (측정 거리 − 알려진 위치에서의 기하 거리)",
            f"  편향 {r['bias_m']:.4f} m · 표준편차 {r['std_m']:.4f} m · RMSE {r['rmse_m']:.4f} m · |오차| P95 {r['p95_abs_m']:.4f} m",
            "",
            "입력 로그의 위치 오차 (비가중 2D 절대거리 최소제곱)",
            f"  평균 {fmt(p['mean_m'])} m · 표준편차 {fmt(p['std_m'])} m · RMSE {fmt(p['rmse_m'])} m · P95 {fmt(p['p95_m'])} m",
            "",
            "국소 선형 예측 (가중 GDOP / 위치 RMSE)",
            f"  가중 GDOP 평균 {fmt(w['weighted_gdop_mean'], 3)} · P95 {fmt(w['weighted_gdop_p95'], 3)}",
            f"  예측 위치 RMSE 평균 {fmt(w['position_rmse_mean_m'])} m · P95 {fmt(w['position_rmse_p95_m'])} m",
            f"  평균 링크 sigma {fmt(w['mean_link_sigma_m'])} m · 모델 {w['calibration_mode']} · 유효 정보행렬 {w['valid_prediction_samples']}/{summary['samples']} · 특이 {w['singular_prediction_samples']}",
            "",
            "가정 및 한계",
        ]
        lines.extend(f"  • {text}" for text in summary["assumptions"])
        lines.extend(["", "앵커별 거리 오차"])
        for aid, v in summary["range_error_by_anchor"].items():
            lines.append(
                f"  {aid}: bias {v['bias_m']:.4f} m · std {v['std_m']:.4f} m · RMSE {v['rmse_m']:.4f} m · n={v['count']}"
            )
        return "\n".join(lines)

    def export_report(self):
        if self.summary is None:
            self.status.setText("먼저 분석을 실행하세요.")
            return None
        path, _ = QFileDialog.getSaveFileName(
            self, "분석 요약 저장", "observation_summary.json", "JSON 파일 (*.json)"
        )
        if not path:
            return None
        try:
            export_summary(path, self.summary)
        except (OSError, ValueError) as exc:
            self.status.setText(f"저장 오류: {exc}")
            return None
        self.status.setText(f"요약 저장: {path}")
        return path
