# 절대 거리 관측 가져오기

## 관측 CSV 형식

UTF-8 CSV의 각 행은 한 태그 위치에서 한 앵커까지 측정한 절대 거리입니다. 필수 열은 `sample_id,truth_x_m,truth_y_m,anchor_id,anchor_x_m,anchor_y_m,anchor_z_m,range_m`입니다. `tag_z_m`은 선택 열이며 없으면 0 m를 사용합니다. `rssi_dbm,bearing_deg`는 RSSI 보정에 선택적으로 사용합니다. 한 `sample_id` 안의 truth 좌표는 같아야 하고 서로 다른 앵커가 3개 이상 있어야 합니다. 동일 앵커의 좌표는 파일 전체에서 고정이어야 합니다.

`examples/observations_demo.csv`는 합성 예시입니다. 실제 측정이 아니며 UI의 합성 예시 버튼은 패키지 안에 내장된 동일한 데이터로 동작합니다.

## 링크 오차 보정

선택 사항인 보정 CSV는 두 형식 중 하나를 사용합니다.

- `range_m,sigma_m`: 기하학적 앵커-태그 거리별 링크 표준편차
- `effective_rssi_dbm,sigma_m`: 유효 RSSI별 링크 표준편차

축은 중복 없이 증가하는 2개 이상의 점이어야 합니다. 표 사이 값은 선형 보간하고, 범위 밖 값은 가장 가까운 끝값으로 고정합니다. RSSI 모드에서는 모든 링크에 `rssi_dbm`이 필요합니다. 선택적으로 `examples/antenna_gain.csv`의 `bearing_deg,gain_dbi` 방향 이득표와 함께 사용하면 `effective_rssi_dbm = rssi_dbm - gain_dbi`로 보정합니다. 이때 관측 CSV의 bearing은 안테나 보어사이트 기준 상대 방위각입니다.

보정표가 없으면 예측에 sigma=0.001 m를 가정합니다. 이 값은 예시 기본값일 뿐 현장 보정 결과가 아닙니다. 예시 보정표 역시 형식 시연용 합성 설정입니다.

## 보고 지표와 가정

거리 residual은 `측정 range - truth 위치에서 계산한 기하학적 range`입니다. bias는 residual 평균, 표준편차는 표본 표준편차, RMSE는 residual 제곱평균제곱근입니다. 위치 추정은 알려진 truth 좌표를 초기값으로 쓰지 않는 비가중 2D 절대 거리 최소제곱이며, 추정 XY와 알려진 truth XY의 차이를 보고합니다.

예측 weighted GDOP와 position RMSE는 truth 위치에서 계산한 수평 단위 LOS Jacobian, 독립 링크 오차, `1/sigma²` 가중치를 쓰는 국소 선형 공분산 근사입니다. 이는 모호해가 있는 비선형 거리 위치 문제의 전역 보장을 하지 않습니다. 고도와 `tag_z_m`은 기하 거리에는 반영하지만 출력 위치는 XY입니다. RSSI 보정은 제공된 표와 방향 이득에 의존하므로, 외부 검증 및 보정 데이터의 조건을 함께 기록해야 합니다.

결과 화면의 `요약 내보내기`는 assumptions를 포함한 JSON을 저장합니다.
