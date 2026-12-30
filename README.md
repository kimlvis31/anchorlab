# AnchorLab

[MIT License](LICENSE)

AnchorLab 1.0.0은 Windows x64용 UWB 앵커 배치 분석 프로그램입니다. TDoA 작업 공간과 독립 절대거리 연구실을 제공합니다. 모든 기본 예제와 오차 지도는 모의실험이며 장비 성능은 실측 전입니다.

## 저장소에서 설치하고 실행하기

**Windows에서는 처음 한 번 [setup/setup.bat](setup/setup.bat)을 실행하고, 설치가 끝나면 [run.bat](run.bat)을 더블클릭하세요.** 이후에는 `run.bat`만 실행하면 됩니다.

| 단계 | Windows PowerShell | macOS · Linux |
| --- | --- | --- |
| 최초 설치 및 의존성 갱신 | `.\setup\setup.bat` | `sh setup/setup.sh` |
| 일반 실행 | `.\run.bat` | `sh run.sh` |
| 절대거리 연구실 열기 | `.\run.bat --view research` | `sh run.sh --view research` |
| 절대거리 3D 지도 열기 | `.\run.bat --view ranges` | `sh run.sh --view ranges` |

저장소 루트에서 위 명령을 사용합니다. 설치에는 Python 3.11 이상 64비트와 venv, 인터넷 연결이 필요합니다. GUI는 Windows에서 검증했습니다.

- **setup**은 저장소의 `.venv`를 만들거나 재사용해 AnchorLab과 실행 의존성을 설치합니다. 앱을 열지 않습니다. Python 버전을 직접 지정하려면 최초 설치 때 `py -3.12 setup/install.py`처럼 실행하세요.
- **run**은 기존 `.venv`로만 앱을 엽니다. 가상환경이 없으면 설치 안내 후 종료합니다. 의존성이 바뀌거나 패키지가 누락된 경우 setup을 다시 실행하세요. 가상환경을 별도로 활성화할 필요는 없습니다.
- 다른 PC의 `.venv`를 가져왔다면 해당 폴더 이름을 바꾸고 setup을 실행하세요. Windows 배포 ZIP 사용자는 압축을 모두 풀고 `_internal` 폴더와 같은 위치에 있는 `AnchorLab.exe`를 실행합니다.


## 사용법과 예제


[빠른 시작](docs/quickstart.md) · [수학 명세서](docs/theory/Mathematical-Model.md) · [비선형 수학 명세](docs/theory/Nonlinear-Trials.md) · [판정과 설계 수학 명세](docs/theory/Design-and-Screening.md) · [방위각 수식](docs/theory/Polar.md) · [검증 결과](docs/verification/v1.0.md) · [시스템 구성도](docs/diagrams/AnchorLab_System-v1.drawio) · [절대거리와 역전 경계](docs/theory/Range-Reversal.md) · [관측 CSV와 보정표](docs/observations.md)

![정규 및 균등잡음의 오차 역전 영역](docs/images/reversal-v1.png)

**절대거리 연구실**에서 지도 셀을 선택하고 시드와 표본 수를 바꿔 재계산할 수 있습니다. 단면의 극점과 기울기, 3D RMSE와 실험 로그를 확인합니다.

![방위각별 국소 오차 예측](docs/images/polar.png)

**방위각** 탭에서 [4앵커 예제](examples/polar-triangle.alproj)를 열고 반경을 바꿔 보세요. 측정 반경을 0.001~100 m로 지정하면 0.1° 간격으로 3,600개 방향의 RMSE와 GDOP를 계산합니다. 그래프에서 선택한 방향과 정반대 방향을 비교하거나 A/B 곡선을 겹쳐 볼 수 있습니다.

![고정 앵커와 설치 제약을 반영한 배치 설계](docs/images/design-constrained.png)

**배치 설계**에서 기존 배치와 탐색 후보를 비교합니다. 평가·설치·금지 다각형, 고정 앵커와 최소 간격을 지정하고 단일 고장 지도 및 설치 좌표 오차를 확인할 수 있습니다. 예제는 기본 배치 A에서 [설계 조건](examples/constrained-design.json)을 여세요. GN 검증에서 채택률이나 목표 달성률이 낮아지면 적용을 보류합니다.

![두 초기점의 판정과 목표 달성률](docs/images/trials-v03.png)

**측위 알고리즘 비교**에서 WLS 1회, Gauss–Newton, Levenberg–Marquardt에 동일한 거리차 관측과 두 초기점을 적용합니다. 목표 달성률에는 계산 실패를 반영합니다. 완료 표본의 RMSE에는 평가 영역을 벗어난 해도 들어갑니다. 시험 폴더를 다시 열어 표본별 결과를 확인할 수 있습니다.

## 개발 및 테스트

기본 실행에는 개발용 패키지가 필요 없습니다. 아래 명령은 저장소 루트의 PowerShell에서 실행합니다.

```powershell
.\setup\setup.bat
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m PyInstaller packaging/anchorlab.spec
```

기존 Windows Python 3.12 빌드 환경을 재현하려면 3.12 가상환경에서 `python -m pip install -r requirements/windows-py312.lock`과 `python -m pip install --no-build-isolation -e .`을 차례대로 실행하세요. 배포 시 예제와 안내 파일은 별도로 복사합니다.

추가 실행 예시

```powershell
.\run.bat --view trials
.\run.bat --project examples/polar-triangle.alproj --view polar --polar-radius 30
.\run.bat --design-config examples/constrained-design.json
```


## 구성

| 경로 | 용도 |
| --- | --- |
| `src/anchorlab/` | 계산 엔진, 격자·통계, 저장, Qt 화면 |
| `examples/` | 직사각형과 정사각형 배치 예제 |
| `tests/`, `tools/verification/` | 자동 시험, 재현 검사, 선형·비선형 모의시험 |
| `packaging/`, `requirements/` | Windows 빌드와 의존성 고정 |
| `docs/` | 빠른 시작, 검증 범위, 도면과 화면 |
| `run.bat`, `run.sh` | 설치된 가상환경에서 앱 실행 |
| `setup/` | 가상환경 생성 및 패키지 설치 |

## 라이선스

AnchorLab에는 [MIT 라이선스](LICENSE)가 적용됩니다. 함께 사용하는 외부 라이브러리에는 각 라이브러리의 라이선스가 적용됩니다.
