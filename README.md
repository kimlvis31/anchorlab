# AnchorLab

AnchorLab은 UWB 앵커 배치에 따라 측위 오차가 어떻게 달라지는지 비교하기 위한 독립 데스크톱 프로그램입니다.

## 개발 범위

첫 단계에서는 태그 높이를 고정하고 TDoA로 수평 위치를 추정할 때의 기하학적 정밀도 저하 계수(GDOP)와 예상 수평 위치 오차(RMSE)를 계산할 예정입니다. 같은 계산 결과를 2D 히트맵과 3D 곡면으로 표시해 앵커 배치별 차이를 비교합니다.

현재는 초기 저장소 구조만 준비된 상태입니다. 실행 프로그램과 자동 설치 스크립트는 아직 제공하지 않습니다.

## 디렉터리

| 경로 | 용도 |
| --- | --- |
| `docs/` | 저장소와 함께 관리하는 설계 문서, 사용 안내, README에 삽입할 이미지 |
| `setup/` | 추후 추가할 Windows용 `setup.bat`과 셸용 `setup.sh` |
| `.venv/` | 각 개발자가 로컬에서 생성하는 Python 가상환경. Git 추적 대상에서 제외합니다. |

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
