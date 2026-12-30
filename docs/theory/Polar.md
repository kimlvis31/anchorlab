# 방위각별 수평 오차 예측

## 좌표와 지표

측정 반경 $R$은 좌표 원점부터 태그까지의 수평 거리(m)다. 태그 높이 $z_t$는 프로젝트 값을 사용한다. 각도는 +X축에서 반시계 방향으로 잰다. 고정 반경에서 원주를 균등하게 나눈다.

$$
\theta_k=2\pi k/3600,\quad
p_k=(R\cos\theta_k, R\sin\theta_k,z_t),\quad
k=0,\ldots,3599.
$$

[수학 명세서 04~06절](Mathematical-Model.md)의 수평 공분산 $C$와 단위 잡음 기하 행렬 $G_0$를 각 점에서 직접 구한다. 앱이 그리는 극좌표의 동경 $\rho_k$는 다음 두 값 중 선택한다.

$$
\rho_k=\sqrt{\operatorname{tr} C(p_k)}\quad(\mathrm{RMSE},\,\mathrm{m})
\qquad\text{또는}\qquad
\rho_k=\sqrt{\operatorname{tr} G_0(p_k)}\quad(\mathrm{GDOP}).
$$

각도는 태그가 놓인 방향을 뜻한다. 표시하는 오차는 X, Y 두 성분을 합친 수평 RMSE이며 방사 방향 성분만을 구한 값과 구분한다. 모든 앵커의 차분 전 거리 표준편차가 $\sigma$로 같으면 RMSE는 $\sigma$와 GDOP의 곱이다. 앵커별 또는 거리 비례 잡음에서는 실제 잡음 공분산을 따로 적용한다.

## 방향 비교와 해석

- 정반대 방향의 인덱스는 $j=(k+1800)\bmod 3600$이다. 선택 방향과의 차이는 $\rho_k-\rho_j$로 표시한다.
- 지도 격자와 중앙 제외 영역은 사용하지 않는다. 앵커 일치점 등 계산 불가 위치에서 선을 끊는다. 각도별 최솟값, 최댓값, 평균, P95는 유효한 원주 표본만 사용한다. P95는 한 지점에서 반복 측위한 오차 분포의 95% 분위수와 다르다.
- 극값의 각도는 0.1° 표본 기준이다. 상대 허용차 $10^{-10}$ 이내의 동률에서는 작은 각도를 표시한다. 무효 지점은 원래 각도 인덱스를 유지한다.
- 반경을 바꾸면 그래프 눈금도 바뀐다. A/B를 겹친 화면은 공통 눈금을 사용한다. 선형은 중심에서 0으로 시작한다. 로그는 양의 하한을 표시한다.
- 결과는 참 위치 주변의 선형 예측이다. 원거리의 다른 해, 수신 실패, 안테나 방향성, 반사에 따른 편향은 반영하지 않는다. 실제 탐지 거리나 실측 정확도를 보증하지 않는다.

## 재현

```powershell
python -m anchorlab --view polar --project examples/polar-triangle.alproj --polar-radius 30 --polar-angle 90 --polar-both
```

화면을 자동 저장하려면 위 명령에 `--smoke polar.png --polar-output reports`를 덧붙인다. 내보낸 폴더의 `project.alproj`에 입력 조건, `polar.json`에 반경·각도·원점·표시 설정과 요약, `azimuth.csv`에 방향별 좌표·두 배치의 지표·유효성·사유, `workspace.png`에 작업 화면이 담긴다. 계산 불가 지표는 CSV에서 빈칸으로 표시한다.
