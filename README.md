# AnchorLab

UWB 수신기 배치를 편집하고 고정 높이 TDoA의 수평 위치 오차를 비교하는 독립 데스크톱 프로그램입니다. **0.3.0b1**은 설치 제약에 맞춰 앵커 배치를 탐색하고 이론 예측과 비선형 모의시험을 대조하는 Windows x64 로컬 베타입니다. 실제 장비의 측위 성능은 아직 검증하지 않았습니다.

[빠른 시작](docs/quickstart.md) · [수학 명세서](docs/theory/Mathematical-Model.md) · [비선형 수학 명세](docs/theory/Nonlinear-Trials.md) · [판정과 설계 수학 명세](docs/theory/Design-and-Screening.md) · [검증 결과](docs/verification/v0.3.md) · [시스템 구성도](docs/diagrams/AnchorLab_System-v03.drawio)

![고정 앵커와 설치 제약을 반영한 배치 설계](docs/images/design-constrained.png)

**배치 설계**에서 기존 배치와 탐색 후보를 비교합니다. 평가·설치·금지 다각형, 고정 앵커와 최소 간격을 지정하고 단일 고장 지도 및 설치 좌표 오차를 확인할 수 있습니다. 예제는 기본 배치 A에서 [설계 조건](examples/constrained-design.json)을 여세요. GN 검증에서 채택률이나 목표 달성률이 낮아지면 적용을 보류합니다.

![두 초기점의 판정과 목표 달성률](docs/images/trials-v03.png)

**측위 알고리즘 비교**에서 WLS 1회, Gauss–Newton, Levenberg–Marquardt에 동일한 거리차 관측과 두 초기점을 적용합니다. 목표 달성률에는 계산 실패를 반영합니다. 완료 표본의 RMSE에는 평가 영역을 벗어난 해도 들어갑니다. 시험 폴더를 다시 열어 표본별 결과를 확인할 수 있습니다.

## 실행

폴더형 배포본은 ZIP 전체를 풀고 `AnchorLab.exe`를 실행합니다. 소스에서는 아래 가상환경을 활성화한 뒤 저장소 루트에서 실행합니다. Windows Python 3.12 x64에서 시험했습니다.

```powershell
python -m pip install -r requirements/windows-py312.lock
python -m pip install --no-build-isolation -e .
python -m anchorlab
python -m anchorlab --view trials
python -m anchorlab --design-config examples/constrained-design.json
python -m pytest -q
```

Windows 실행본은 `python -m PyInstaller packaging/anchorlab.spec`으로 생성합니다. 예제와 안내 파일은 배포 폴더에 따로 복사합니다.

## 구성

| 경로 | 용도 |
| --- | --- |
| `src/anchorlab/` | 계산 엔진, 격자·통계, 저장, Qt 화면 |
| `examples/` | 직사각형과 정사각형 배치 예제 |
| `tests/`, `tools/verification/` | 자동 시험, 재현 검사, 선형·비선형 모의시험 |
| `packaging/`, `requirements/` | Windows 빌드와 의존성 고정 |
| `docs/` | 빠른 시작, 검증 범위, 도면과 화면 |
| `setup/` | 추후 설치 스크립트용 |

## Python 가상환경 설정

Python 3을 설치한 뒤 저장소 루트에서 사용하는 셸에 맞는 명령을 실행합니다. 가상환경은 처음 한 번만 만들고, 새 터미널을 열 때는 활성화 명령만 실행합니다.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Windows 명령 프롬프트

```bat
py -m venv .venv
.venv\Scripts\activate.bat
```

### macOS 및 Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
```

### 활성화 확인 및 종료

다음 명령으로 출력한 Python 실행 경로가 이 저장소의 `.venv` 내부를 가리키는지 확인합니다.

```sh
python -c "import sys; print(sys.executable)"
```

작업을 마치고 가상환경에서 나오려면 `deactivate`를 실행합니다.
