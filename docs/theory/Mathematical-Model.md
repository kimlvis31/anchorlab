# AnchorLab 수학 명세서

> v0.2의 세 방법과 초기점 비교는 [비선형 모의시험 명세 MMS-02](Nonlinear-Trials.md)를 함께 참조한다. 본문 15절은 v0.1 검산기 기준이다.

**MMS-01 · 개정 1.0 · 2026-12-29**  
대상 제품 0.1.0b1 · .alproj 스키마 1 · 고정 높이 UWB TDoA

앵커 배치와 수신기별 거리 오차를 입력하면, 각 위치에서 수평 좌표가 얼마나 흔들릴까? 이 문서는 거리차 관측에서 시작해 계산 엔진이 반환하는 공분산, 화면의 높이와 색, 면적 비교 및 모의시험 판정까지 유도한다.

> **결과를 읽는 기준**  
> 예제 A에서 차분 전 수신기별 표준편차가 0.001 m이면 (1, 0) m의 GDOP는 37.9983, 수평 RMSE는 약 0.0380 m이다. 이 값은 참 위치 부근의 선형 예측이다. 실장비의 절대오차나 최대오차로 해석할 수 없다.

### 문서 흐름

| 절 | 확인할 질문 |
|---|---|
| 01–03 | 관측값은 무엇이고 왜 같은 기준 앵커를 쓴 오차들이 상관되는가? |
| 04–06 | 위치 공분산, GDOP, 수치적 유효성을 어떻게 계산하는가? |
| 07–09 | 기준 앵커를 바꿔도 되는가? 외부에서 어느 방향이 불리한가? |
| 10–12 | 히트맵, 면적, A−B 지도와 3D 높이는 어떻게 읽는가? |
| 13–15 | 선형 예측과 비선형 재측위는 어느 조건에서 일치하는가? |
| 16–18 | 어떤 코드와 시험으로 검토하며 원문 몇 쪽에서 확인하는가? |

### 근거 표기

**문헌**은 해당 식이나 원리를 원문에서 확인했다는 의미다. **유도**는 그 원리를 이 프로그램의 좌표·잡음 정의로 전개한 결과다. **구현 규칙**은 표시 방식, 허용 오차 등 제품에서 선택한 값이다. **검산**은 고정된 예제의 재현값이다. 문헌 부호와 페이지는 17–18절에서 대조한다.

## 01 · 입력과 관측 방정식

**M01 · 좌표계와 상태량**  
수평 위치 $p=(x,y)^\top$만 추정한다. 태그의 실제 높이 $z_t$는 알려진 상수다. 3D 보기의 세로축은 예측 지표로 사용한다. 수신기 위치와 태그 위치는 같은 직교좌표계에서 다룬다.

| 기호 | 정의 | 단위·크기 |
|---|---|---|
| $N,r$ | 활성 앵커 수, 기준 앵커 인덱스 | $3\le N\le8$, 활성 목록의 첫 항목이 기준 |
| $a_i=(x_i,y_i,z_i)^\top$ | 앵커 설치 위치 | m, 3×1 |
| $s=(x,y,z_t)^\top$ | 평가하는 태그 위치 | m, 3×1 |
| $t_0,t_i,c$ | 송신 시각, 수신 시각, 전파 속도 | s, s, m/s |
| $d_i,\epsilon_i,\sigma_i$ | 거리, 차분 전 거리 오차, 그 표준편차 | m |
| $D,H$ | 차분행렬, 수평 위치에 대한 거리차 미분 | $(N-1)\times N$, $(N-1)\times2$ |
| $\Sigma,R,C$ | 차분 전, 차분 후, 수평 위치의 공분산 | m², 각각 N차, N−1차, 2차 정방행렬 |

**구현 규칙** 앱 입력 범위는 설치 좌표와 태그 높이 ±100 m, 수신기 σ 0.000001–1,000 m, 거리 비율 0.000001–100%다. 모두 유한한 값이어야 한다.

**M02 · 시간차에서 거리차로**  
전파 시간이 거리와 비례하며 수신기 시각 기준이 동기화됐다고 둔다. 수신 시각의 잔차를 $\eta_i$라 하면

$$
d_i=\|s-a_i\|_2,\qquad t_i=t_0+d_i/c+\eta_i,\qquad \epsilon_i=c\eta_i.
$$

기준 수신기 시각을 빼면 미지의 송신 시각이 소거된다. $i\ne r$인 모든 수신기에 대해

$$
y_i=c(t_i-t_r)=(d_i-d_r)+(\epsilon_i-\epsilon_r).
$$

$D$의 각 행을 표준기저벡터의 차 $e_i^\top-e_r^\top$로 정하면 $D\mathbf1=0$이다. 거리를 열벡터 $d$로 모아 관측식을 쓴다.

$$
y=h(p)+\nu,\qquad h(p)=Dd(p),\qquad \nu=D\epsilon .
$$

**문헌** [Y · IV-901, 식 1–5](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=2), [Q · PDF 2, 식 13–14](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=2), [Z · PDF 2, 식 1–3](https://arxiv.org/pdf/2204.04508#page=2). Z는 같은 순서의 앵커 쌍을 쓸 때 거리차 부호가 반대다. 관측과 모델의 부호를 함께 바꾼다. **구현** $c$를 곱하는 단계는 단위 설명이다. 엔진은 처음부터 m를 입력받는다.

## 02 · 차분 잡음과 앵커별 오차

**M03 · 공통 기준의 상관**  
차분 전에는 $E[\epsilon]=0$과 $\Sigma=\operatorname{diag}(\sigma_1^2,\ldots,\sigma_N^2)$를 가정한다. 차분 후 각 성분에는 같은 $-\epsilon_r$가 남는다. 공분산의 정의를 그대로 전개하면

$$
\begin{aligned}
R&=E[(D\epsilon)(D\epsilon)^\top]=D\Sigma D^\top,\\
R_{ij}&=E[(\epsilon_i-\epsilon_r)(\epsilon_j-\epsilon_r)]\\
&=\delta_{ij}\sigma_i^2+\sigma_r^2,\qquad i,j\ne r .
\end{aligned}
$$

여기서 $\delta_{ij}$는 두 인덱스가 같을 때 1이다. 기준을 제외한 분산을 대각선에 놓고 기준 분산을 따로 더하면 $R=\operatorname{diag}_{i\ne r}(\sigma_i^2)+\sigma_r^2\mathbf1\mathbf1^\top$를 얻는다.

**검산 · 앵커 네 개가 모두 1 mm일 때**

$$
R=10^{-6}\begin{bmatrix}2&1&1\\1&2&1\\1&1&2\end{bmatrix}\ {\rm m}^2,\quad
\operatorname{SD}(\nu_i)=\sqrt2\ {\rm mm},\quad
\operatorname{Corr}(\nu_i,\nu_j)=0.5\quad(i\ne j).
$$

> 장비 자료가 주는 값이 이미 거리차의 표준편차라면 먼저 측정 정의를 확인한다. 독립·동일 분산의 두 수신기를 차분한 경우에만 이를 $\sqrt2$로 나누어 수신기별 σ로 환산할 수 있다. 거리차 한 개의 분산만으로 서로 다른 수신기 분산을 모두 구할 수 없다.

**M04 · 입력 모델**  
공통 모드는 $\sigma_i=\sigma$, 앵커별 모드는 각 행의 $\sigma_i$를 그대로 쓴다. 거리 비례 모드는 화면에서 받은 백분율 $q$를 분율로 바꾼다.

$$
\alpha=q/100,\qquad \sigma_i(p)=\alpha d_i(p).
$$

예를 들어 0.1%와 2 m이면 0.002 m다. P의 거리 의존 분산 하한은 한 가지 물리적 동기다. 베타의 등식과 비율은 사용자가 정하는 시나리오다. 설치 좌표의 불확도, 고정 바이어스, 안테나 방향 패턴은 포함하지 않는다.

**문헌** [P · p.7, 식 21 및 25–27](https://s2.smu.edu/~mitch/ftp_dir/pubs/aero23.pdf#page=7), [Q · PDF 2, 식 15](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=2). Q에서는 공통 기준의 행렬 구조만 채택했다. 계수는 여기서 정의한 거리 분산으로 직접 구한다.

## 03 · 거리차를 위치 변화로 선형화하기

**M05 · 거리 미분**  
평가점을 $p_0$라 두고 $d_i>0$인 곳에서 미분한다. 높이는 거리에 포함되지만 미분하는 변수는 $x,y$ 두 개다.

$$
d_i^2=(x-x_i)^2+(y-y_i)^2+(z_t-z_i)^2 .
$$

양변을 $x$로 미분하면 $2d_i\,\partial_xd_i=2(x-x_i)$다. $y$에도 같은 절차를 적용해 행벡터 $u_i^\top$를 얻는다.

$$
u_i^\top=\left[\frac{x-x_i}{d_i},\,\frac{y-y_i}{d_i}\right],\qquad
U=\begin{bmatrix}u_1^\top\\ \vdots \\ u_N^\top\end{bmatrix}.
$$

평면에 투영한 방향의 길이는 $\|u_i\|_2=\sqrt{1-(z_t-z_i)^2/d_i^2}$다. 높이가 다르면 1보다 작을 수 있다. XY가 같아도 높이가 다르면 $u_i=0$이고 거리는 미분 가능하다. XYZ가 모두 일치하면 미분할 수 없다.

**M06 · 관측 잔차와 Jacobian**  
$D$는 위치와 무관하므로 미분 연산을 통과한다. 각 행은 두 방향벡터의 차이다.

$$
H=\frac{\partial h}{\partial p}=DU,\qquad H_{i,:}=u_i^\top-u_r^\top\quad(i\ne r).
$$

$p=p_0+\delta p$를 대입하여 Taylor 전개의 1차 항까지만 남긴다.

$$
\begin{aligned}
h(p_0+\delta p)&=h(p_0)+H\delta p+O(\|\delta p\|^2),\\
b&=y-h(p_0)\ \simeq H\delta p+\nu.
\end{aligned}
$$

**검산** 단위축 $e_k$로 중앙차분 $[h(p_0+te_k)-h(p_0-te_k)]/(2t)$을 만들어 $H$의 열과 비교한다. 매끄러운 점에서 절단오차는 $O(t^2)$다. V04는 높이 0.13 m, 평가점 (0.8, 0.6) m, 간격 $10^{-3},10^{-4},10^{-5}$ m를 사용한다.

**문헌** [Y · IV-902, 식 6](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=3), [Z · PDF 3, 식 5 직전](https://arxiv.org/pdf/2204.04508#page=3), [G · p.15, §6.2.1.3](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=23). **유도** Y의 방향 차를 행으로 쌓고 3차원 거리의 수평 성분만 남겼다.

## 04 · 가중 최소제곱과 위치 공분산

**M07 · 가중 최소제곱 해**  
$R$은 양의 정부호 행렬이다. 모든 $\sigma_i>0$이고 $D$의 행들이 선형 독립이므로 $v\ne0$일 때 $v^\top Rv=(D^\top v)^\top\Sigma(D^\top v)>0$이기 때문이다. 관측 간 상관을 반영하는 목적함수를 설정한다.

$$
J(w)=\tfrac12(b-Hw)^\top R^{-1}(b-Hw).
$$

$w$에 대한 미분을 0으로 놓으면 $H^\top R^{-1}Hw=H^\top R^{-1}b$다. $H$의 열 두 개가 독립이면 다음의 유일한 해를 얻는다.

$$
F=H^\top R^{-1}H,\quad K=F^{-1}H^\top R^{-1},\quad
\widehat{\delta p}=Kb .
$$

**M08 · 공분산 전파**  
$KH=I_2$이므로 선형화한 모델에서 위치 오차 $e=\widehat{\delta p}-\delta p=K\nu$다. $E[e]=0$이고

$$
\begin{aligned}
C&=E[ee^\top]=KRK^\top\\
 &=F^{-1}H^\top R^{-1}R R^{-1}HF^{-1}\\
 &=F^{-1}=(H^\top R^{-1}H)^{-1}.
\end{aligned}
$$

**M09 · Fisher 정보와 해석 범위**  
위치와 무관한 $R$ 및 가우스 잡음을 가정하면 점수함수는 $\nabla_p\log f=H^\top R^{-1}(y-h(p))$다. 점수 벡터를 $g$로 쓰면 $E[gg^\top]=H^\top R^{-1}R R^{-1}H=F$이다. 정칙조건이 성립하는 무편향 추정량에는 Cramér–Rao 하한 $\operatorname{Cov}(\hat p)\succeq F^{-1}$이 성립한다. 등호는 앞서 유도한 선형 모형의 가중 최소제곱 해에서 얻었다.

> 거리 비례 모드에서 엔진은 평가점의 $R(p_0)$을 고정한다. 위치에 대한 분산 변화가 제공하는 정보는 쓰지 않는다. 이 경우 화면값을 위치 의존 가우스 분포의 완전한 하한이라고 표현하지 않는다.

**문헌** [G · pp.15–16, 식 3 및 예 3의 식 6](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=23), [P · p.7, 식 22–24](https://s2.smu.edu/~mitch/ftp_dir/pubs/aero23.pdf#page=7), [Q · PDF 3, 식 16–17](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=3). G의 예 3은 질량 비교 문제다. 같은 선형 대수 구조만 사용했다.

## 05 · GDOP와 수평 RMSE의 관계

**M10 · 평균제곱오차의 분해**  
위치 오차 $e=\hat p-p$의 평균을 $\mu$라 하고 $e=(e-\mu)+\mu$를 전개한다. $E[e-\mu]=0$이므로 교차항이 사라진다.

$$
\begin{aligned}
E\|e\|^2&=E\|e-\mu\|^2+\|\mu\|^2\\
&=\operatorname{tr}(\operatorname{Cov}(e))+\|\mu\|^2 .
\end{aligned}
$$

베타는 국소 무편향을 가정하여 $\mathrm{RMSE}_{xy}=\sqrt{C_{xx}+C_{yy}}$를 m로 반환한다. 두 축의 제곱합으로 정의한 수평 거리이므로 2로 나누지 않는다. NLOS가 평균 오차를 유발하면 이 값만으로 총오차가 설명되지 않는다.

**M11 · 기하 지표의 정규화**  
차분 전 잡음의 공통 크기를 분리한다. $R_0=DD^\top=I_{N-1}+\mathbf1\mathbf1^\top$는 무차원이다.

$$
G_0=(H^\top R_0^{-1}H)^{-1},\qquad
\mathrm{GDOP}_{xy}=\sqrt{\operatorname{tr}G_0}.
$$

공통 $\sigma$일 때 $R=\sigma^2R_0$를 M08에 대입한다.

$$
C=\sigma^2G_0,\qquad \mathrm{RMSE}_{xy}=\sigma\,\mathrm{GDOP}_{xy}.
$$

앵커별 잡음이 다르면 $C$는 실제 $R$로 구하고 GDOP는 계속 $R_0$으로 구한다. 모든 $\sigma_i$를 동시에 $k>0$배 하면 $C$는 $k^2$배, RMSE는 $k$배, 기하 GDOP는 그대로다. 유효성 판정에는 실제 잡음도 영향을 줄 수 있다.

### 문헌 간 숫자가 달라지는 이유

[Y · IV-902, 식 6–7](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=3)은 관측 쌍의 독립 잡음을 가정한다. AnchorLab은 차분 **전** 독립을 가정하므로 Y의 $G$는 이 문서의 $H^\top$에 대응하지만 $GG^\top=H^\top H$ 대신 $H^\top R_0^{-1}H$를 사용한다. 화면의 GDOP는 고정 높이 수평 2자유도에 대한 제품 정의다. 시간 오차까지 상태에 포함한 위성항법 지표와도 정규화가 다르다.

**문헌** [Z · PDF 3, 식 4–10](https://arxiv.org/pdf/2204.04508#page=3), [P · p.7, 식 21](https://s2.smu.edu/~mitch/ftp_dir/pubs/aero23.pdf#page=7). **구현** `engine.predict`의 `rmse`, `gdop`, `cov`.

## 06 · 계산 엔진의 백색화와 특이값분해

**M12 · 실제 연산 순서**  
M08은 유도식이다. 엔진은 큰 수와 작은 수의 제곱을 줄이기 위해 $s_\sigma=\max_i\sigma_i$로 스케일을 먼저 분리한다. $\bar R=R/s_\sigma^2$에 Cholesky 분해를 적용한다.

$$
\bar R=LL^\top,\qquad A=L^{-1}H .
$$

$A$는 $LA=H$를 풀어 계산한다. $L^{-1}\nu$의 공분산은 $s_\sigma^2 I$가 된다. 얇은 특이값분해 $A=Q\operatorname{diag}(s_1,s_2)V^\top$에서 $Q^\top Q=V^\top V=I_2$이고 $s_1\ge s_2$다. 따라서

$$
\begin{aligned}
F&=A^\top A/s_\sigma^2,\\
C&=V\operatorname{diag}\big((s_\sigma/s_1)^2,(s_\sigma/s_2)^2\big)V^\top .
\end{aligned}
$$

단위 잡음용 $R_0=L_0L_0^\top$에서 $A_0=L_0^{-1}H$의 특이값을 $g_1,g_2$라 두면 $\mathrm{GDOP}_{xy}=\sqrt{g_1^{-2}+g_2^{-2}}$가 된다. 작은 특이값이 오차 확대를 지배한다.

**M13 · 무효와 경고의 구분**  
$\tau=\epsilon_{\mathrm{float64}}\max(N-1,2)$, $\epsilon_{\mathrm{float64}}\simeq2.22\times10^{-16}$이다. 아래 순서로 확인한다.

| 판정 | 조건과 결과 |
|---|---|
| 입력 거부 | 앱에서 활성 앵커 3개 미만, 비유한 좌표, 허용 범위 밖의 잡음 등 |
| `coincident_anchor` | 하나 이상의 3차원 거리 $d_i=0$ |
| `rank_deficient` | $s_1,g_1$ 중 양수가 아닌 값이 있거나 $s_2\le\tau s_1$ 또는 $g_2\le\tau g_1$ |
| `ill_conditioned` | 가중 분해 실패 또는 $\kappa=s_1/s_2\ge10^{10}$ |
| 경고 집계 | $10^6\le\kappa<10^{10}$인 평가 대상 유효 셀. 수치는 유지 |

무효점의 RMSE, GDOP, 공분산은 NaN이다. 유효점에서만 조건수 경고를 센다. 행렬 분해 예외는 같은 연산 블록의 대상 점 전체에 영향을 줄 수 있다.

**문헌** [B · 슬라이드 4](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=4), [14](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=14), [B · 23](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=23). **유도** 열들이 선형 독립인 직사각형 행렬에 특이값 비를 사용한다. **구현 규칙** 두 조건수 문턱은 베타 내부 기준이다.

## 07 · 기준 앵커를 바꿔도 같은 이유

**M14 · 차분 기저의 불변성**  
모든 기준 선택에서 $D$의 행들은 $\mathbf1$에 직교하는 동일한 $N-1$차원 공간의 기저다. 예를 들어 기준을 1에서 2로 바꾸면 $d_3-d_2=(d_3-d_1)-(d_2-d_1)$이다. 반대 변환도 가능하므로 새 차분은 가역행렬 $T$로 $D'=TD$로 나타낼 수 있다.

$$
H'=TH,\quad R'=TRT^\top,\quad
H'^\top R'^{-1}H'=H^\top R^{-1}H .
$$

따라서 같은 수신기들과 같은 $\Sigma$를 사용하면 정확한 산술에서 $C$와 기하 GDOP는 기준 선택에 무관하다. 이때 행렬 $T$가 직교일 필요는 없다. 차분 후의 비대각항을 버리거나 기준을 바꾸며 수신기를 누락하면 이 증명이 성립하지 않는다.

**M15 · 공통 송신 시각을 제거하는 독립 검산**  
차분 대신 공통 거리 오프셋 $\beta$를 포함한 선형 모형 $b_0=U\delta p+\mathbf1\beta+\epsilon$에서 시작한다. $W=\Sigma^{-1}$로 두고 잔차 제곱합을 $\beta$로 미분하여 0으로 놓는다.

$$
\widehat\beta=\frac{\mathbf1^\top W(b_0-U\delta p)}{\mathbf1^\top W\mathbf1}.
$$

이를 대입해 $\delta p$에 대한 이차항을 모은다. $w_i=1/\sigma_i^2$, $\bar u=(\sum_i w_i u_i)/\sum_i w_i$로 쓰면

$$
\begin{aligned}
F_*&=U^\top\left(W-\frac{W\mathbf1\mathbf1^\top W}{\mathbf1^\top W\mathbf1}\right)U\\
&=\sum_i w_i(u_i-\bar u)(u_i-\bar u)^\top .
\end{aligned}
$$

두 식이 같은 이유는 $B=D\Sigma^{1/2}$에서 $B^\top(BB^\top)^{-1}B$가 $\Sigma^{-1/2}\mathbf1$의 직교여공간으로 보내는 투영이기 때문이다. 이 투영을 $I-vv^\top/(v^\top v)$로 쓰고 $v=\Sigma^{-1/2}\mathbf1$을 대입하면 $D^\top R^{-1}D$가 위 괄호와 일치한다.

**문헌** [Q · PDF 3, 식 16–22](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=3). **유도·검산** `tests/test_engine.py`의 `independent_cov`는 중심화 합으로 계산한다. V03은 네 기준과 서로 다른 σ를 대조한다.

## 08 · 앵커 안팎에서 오차가 달라지는 이유

**M16 · 직사각형 중심의 해석해**  
높이가 모두 같고 네 앵커가 $(\pm a,\pm b)$, 태그가 원점이면 각 방향은 $(\pm a,\pm b)/\sqrt{a^2+b^2}$다. 대칭 때문에 $\bar u=0$이며 교차항의 합도 0이다. M15에 단위 가중치를 넣으면

$$
G_0^{-1}=\frac{4}{a^2+b^2}
\begin{bmatrix}a^2&0\\0&b^2\end{bmatrix},\qquad
\mathrm{GDOP}_{xy}=\frac{a^2+b^2}{2ab}.
$$

$(a-b)^2\ge0$이므로 이 가족의 중심 GDOP는 1 이상이고 정사각형에서 1이다. A의 $a=0.25$, $b=0.225$ m를 대입하면 $181/180$이다. 중심에서 얻은 순위를 전체 영역으로 일반화하지 않는다.

**M17 · 멀리 갈수록 약해지는 방향**  
같은 높이에서 태그 위치를 $p=\rho n$으로 두고 $n$은 원점에서 태그로 향하는 단위벡터, $t$는 그 직교방향이라 하자. 앵커 평면좌표를 $\ell_i n+b_i t$로 분해한다. $\rho$가 배열 크기에 비해 충분히 크면

$$
\begin{aligned}
u_i^\top n&=\frac{\rho-\ell_i}{\sqrt{(\rho-\ell_i)^2+b_i^2}}
=1-\frac{b_i^2}{2\rho^2}+O(\rho^{-3}),\\
u_i^\top t&=\frac{-b_i}{\sqrt{(\rho-\ell_i)^2+b_i^2}}
=-\frac{b_i}{\rho}+O(\rho^{-2}).
\end{aligned}
$$

두 수신기의 차를 취하면 방사 방향의 공통항 1이 없어진다. 방사 민감도는 보통 $O(\rho^{-2})$, 접선 민감도는 $O(\rho^{-1})$ 수준이다. 대칭으로 $b_i^2$가 모두 같으면 방사 방향의 2차 항까지 사라진다. 그래서 같은 거리에서도 방위에 따라 오차가 크게 다르다.

> **반례** A에서 직접 조회한 내부 (0, 0.220) m의 GDOP는 1.28867이고 외부 (0.251, 0) m는 1.28126이다. 이 두 점에서는 외부가 조금 더 유리하다. 볼록껍질은 통계 분류용이며 오차식에 안팎 계수를 곱하지 않는다.

**문헌** [Y · IV-902, §4와 그림 1 및 식 14](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=3)는 좁은 각도 범위의 손실을 다른 관측 가정에서 분석한다. **유도** 위 전개는 M05의 직접 전개다. Y의 수치 계수는 가져오지 않았다.

## 09 · 방향별 표준편차와 95% 오차 타원

**M18 · 특정 방향의 퍼짐**  
단위벡터 $v$ 방향의 오차는 $v^\top e$다. 선형변환의 공분산 법칙으로 $\sigma_v^2=v^\top C v$를 얻는다. 따라서 X, Y 표준편차는 $\sqrt{C_{xx}}$, $\sqrt{C_{yy}}$다.

$$
n=\frac{(x,y)^\top}{\sqrt{x^2+y^2}},\quad t=(-n_y,n_x)^\top,\quad
\sigma_r=\sqrt{n^\top Cn},\quad \sigma_t=\sqrt{t^\top Ct}.
$$

방향은 프로젝트 원점을 기준으로 잡는다. 위치 공분산의 교차항도 방향별 분산에 기여한다. 예를 들어 $\sigma_r^2=(x^2C_{xx}+2xyC_{xy}+y^2C_{yy})/(x^2+y^2)$이다. 앵커들의 무게중심이 자동으로 원점이 되지는 않는다. 원점에서는 방사·접선 방향을 정의할 수 없어 두 값을 비운다. 그 밖에서는 $\sigma_r^2+\sigma_t^2=\operatorname{tr}C$로 검산한다.

**M19 · 타원 반축과 각도**  
국소 오차를 $e\sim\mathcal N(0,C)$라 두고 대칭행렬을 $C=V\operatorname{diag}(\lambda_1,\lambda_2)V^\top$로 분해한다. 여기서는 $\lambda_1\ge\lambda_2>0$ 순이다. 고유축으로 회전한 뒤 각 축을 그 표준편차로 나누면 독립 표준정규 두 개가 된다.

$$
e^\top C^{-1}e=\sum_{j=1}^{2}\frac{(v_j^\top e)^2}{\lambda_j}\sim\chi^2_2.
$$

표준정규 두 개의 결합밀도를 극좌표 반경 $0\le r\le\sqrt q$에서 적분하면 $\int_0^{\sqrt q}r\exp(-r^2/2)\,dr$를 얻는다. 자유도 2의 누적확률은 $1-\exp(-q/2)$이므로 $q_{.95}=-2\log(0.05)=5.991464547\ldots$ 이다. 위 이차형식이 $q_{.95}$ 이하인 영역을 그린다.

$$
a_{95}=\sqrt{q_{.95}\lambda_1},\quad b_{95}=\sqrt{q_{.95}\lambda_2},\quad
\theta=\operatorname{atan2}(v_{1y},v_{1x})\pmod{\pi}.
$$

고유값이 같으면 원이므로 각도는 의미가 없다. 구현은 작은 음수 반올림을 0으로 제한한다. 배열의 고유값은 오름차순으로 반환되어 마지막 열을 장축 방향으로 쓴다.

**검산** A의 (1, 0) m에서 $\sigma=0.001$ m이면 방사 0.0379405 m, 접선 0.00209471 m, 95% 반축 0.0928688 m와 0.00512732 m다. 반축은 전체 지름의 절반이다.

**문헌** [G · p.15, 식 3](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=23), [G · p.20, 식 16–17과 p.23, 표 1](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=28). **구현** `model.ellipse`, `Window.inspect`.

## 10 · 격자와 내부·외부 통계

**M20 · 셀 중심 좌표**  
원점 기준 반폭을 $R_s$ m, 요청 간격을 $h$ m로 둔다. 구간을 같은 넓이의 정사각형으로 나눠 중심에서 평가한다. 부동소수점 오차로 정수 비가 한 칸 늘어나는 일을 줄이기 위해 올림 전에 작은 값을 뺀다.

$$
n=\left\lceil 2R_s/h-10^{-9}\right\rceil,\quad
\Delta=2R_s/n,\quad x_i=-R_s+(i+1/2)\Delta,\quad y_j=-R_s+(j+1/2)\Delta .
$$

$i,j=0,\ldots,n-1$이며 배열 접근은 `[j,i]` 순서다. $2\le n\le800$이어야 한다. 기본 ±3 m, 0.05 m에서는 120×120개이고 첫 중심은 −2.975 m다. 짝수 격자에서 원점은 셀 중심이 아니다. 직접 좌표 조회는 격자에 맞춰 반올림하지 않는다.

반폭이 바뀌면 $h$를 $\max(\lceil25R_s-10^{-9}\rceil/10^4,\min(R_s,h))$ m로 갱신한다. 입력 간격의 단위는 0.0001 m다.

**M21 · 평가 마스크와 안팎 구분**  
중앙 제외 직사각형 폭과 길이를 $w,l$로 두면 평가 마스크는 다음과 같다.

$$
M_{ji}=\neg\big(|x_i|<w/2\ \land\ |y_j|<l/2\big).
$$

경계는 평가에 남고 폭이나 길이 중 하나라도 0이면 제외 셀이 없다. 활성 앵커의 중복 XY를 제거하고 사전순으로 정렬한다. 위·아래 껍질 각각에서 마지막 세 점의 외적이 0 이하인 동안 가운데 점을 빼서 반시계 볼록다각형을 만든다. 순환 꼭짓점을 $v_k$라 하면

$$
I(p)=\bigwedge_k \left[(v_{k+1}-v_k)\times(p-v_k)\ge-10^{-12}\ {\rm m^2}\right].
$$

평면 외적은 $a_xb_y-a_yb_x$다. 허용치 안의 경계까지 내부다. 꼭짓점이 세 개 미만이면 내부·외부 통계를 생략한다. 이 분류는 각 배치의 앵커 위치에 따라 달라진다.

**M22 · 평균**  
$V=M\land\mathrm{valid}$, 셀 RMSE를 $m_k$라 한다. 내부 평균은 $S=V\cap I$에서 $\sum_{k\in S}m_k/|S|$, 외부는 $S=V\cap I^c$에 같은 식을 쓴다. 빈 집합은 미정의다.

| 기본 조건 | 내부 셀 | 내부 평균 m | 외부 셀 | 외부 평균 m |
|---|---:|---:|---:|---:|
| A | 100 | 0.00112934 | 14,300 | 0.174956 |
| B | 100 | 0.00109714 | 14,300 | 0.155867 |

**구현 규칙** `model.calc_grid`, `hull`, `inside`, `zone_stats`. 이 셀 수는 격자 근사다. 두 배치의 연속 면적이 같다는 뜻이 아니다.

## 11 · 목표 면적, 공간 P95, 배치 차이

**M23 · 목표 달성률**  
각 셀은 $\Delta^2$의 면적을 대표한다. 목표 수평 RMSE를 $T$로 정하면 달성 면적과 전체 평가 면적의 비에서 셀 면적이 약분된다.

$$
A_{\rm hit}=\Delta^2\sum_{k\in V}\mathbf1[m_k\le T],\qquad
P_{\rm hit}=100\,\frac{\sum_{k\in V}\mathbf1[m_k\le T]}{|M|}\ \%.
$$

여기서 $|M|$은 참인 셀 수다. 무효 셀은 분모에는 남고 분자에는 들어가지 않는다. $|M|=0$이면 비율은 미정의다. A의 기본 예제에서 4,776셀 × 0.0025 m² = 11.94 m²이고 전체 36 m²의 33.1667%다.

**M24 · 공간 분포**  
표본이 $K$개일 때 평균은 $\bar m=K^{-1}\sum m_k$, 최대는 $\max m_k$다. 오름차순 값 $m_{(0)},\ldots,m_{(K-1)}$에 다음 선형 보간을 쓴다.

$$
u=0.95(K-1),\quad j=\lfloor u\rfloor,\quad f=u-j,\quad
P_{95}=(1-f)m_{(j)}+f m_{(\min(j+1,K-1))}.
$$

$K=0$이면 세 지표를 비운다. **공간 P95**는 위치별 예측 RMSE 값의 95백분위다. 한 점에서 반복 측정한 거리 오차의 95백분위나 M19의 타원과 구별한다. [H · p.363, 정의 7](https://robjhyndman.com/papers/sample_quantiles.pdf#page=3)의 표본 위치 $(k-1)/(K-1)$를 0부터 시작하는 인덱스로 바꾼 식이다.

**M25 · A/B 비교**  
양쪽은 같은 범위, 태그 높이, 간격, 중앙 제외, 잡음 모드, 목표를 공유한다. 앵커별 모드의 각 수신기 σ는 달라도 된다. 비교용 평균과 공간 P95는 $V_A\cap V_B$에서 계산한다. 달성률은 공통 평가 영역 전체를 분모로 유지한다. 하단 카드는 선택 배치의 지표다.

$$
\Delta m(p)=m_A(p)-m_B(p),\qquad
\Delta g(p)=\mathrm{GDOP}_A(p)-\mathrm{GDOP}_B(p).
$$

두 값이 모두 유효해야 차이를 낸다. 음수는 A가 작고 양수는 B가 작다. 기본 (1, 0) m에서 A−B는 약 +0.00659023 m다. 직접 조회한 하단 수치는 RMSE 차이다.

**문헌과 선택** [Z · PDF 3, 식 13](https://arxiv.org/pdf/2204.04508#page=3)은 위치별 RMSE를 평균한다. 평가 영역, 공통 마스크, 임계값과 색상은 AnchorLab의 규칙이다.

## 12 · 지도 색과 3D 높이의 변환

**M26 · 표시 정규화**  
표시 지표 $v$는 RMSE(m) 또는 GDOP(무차원)다. 평가에 포함된 유한값에서 범례 하한 $l$, 상한 $u$를 정한다. 비교 지도는 두 배치의 값 범위를 합쳐 쓴다. 범례 고정은 지표·로그 여부·차이 보기별로 구간을 보존한다.

$$
f_{\rm lin}=\frac{v-l}{u-l},\qquad
f_{\rm log}=\frac{\ln(v/l)}{\ln(u/l)},\qquad
f=\min(1,\max(0,f_*)).
$$

로그는 양수에만 쓴다. 2D 색상표 인덱스는 $\operatorname{round}(1023f)$다. 3D는 꼭짓점의 높이에는 각각의 $f$, 면의 색에는 네 꼭짓점 $f$의 평균을 쓴다. A−B 지도는 $[-d,d]$의 선형 범례이며 $d$는 유효 차이의 최대 절댓값이다. 모두 0이거나 비었으면 $10^{-9}$를 쓴다.

일반 범례의 상하한이 같으면 상한에 $\max(10^{-9},0.001|l|)$를 더한다. 유효 표시값이 전혀 없을 때의 기본 구간 0.001–1은 표시용이다. 제외·무효값을 0으로 취급하지 않는다.

**M27 · 카메라와 3D 투영**  
2D의 물리 반폭 $R_s$, 사각형 픽셀 폭 $W$, 확대 배율 $m$에 대해 1 m당 $mW/(2R_s)$ 픽셀이다. 카메라 중심을 빼고 Y축의 화면 방향을 뒤집는다. 화면 확대만으로 통계가 달라지지 않는다.

곡면에서는 X, Y를 각 축의 중심에서 빼고 두 축 중 큰 셀 중심 간 전체 폭으로 나눠 $X,Y$를 얻는다. 방위각 $\phi$, 고도각 $\theta$, 높이 배율 $a_z$에 대해

$$
\begin{aligned}
Z&=0.45a_z f,\qquad X'=X\cos\phi-Y\sin\phi,\\
Y'&=X\sin\phi+Y\cos\phi,\\
(u_s,v_s)&=(u_0,v_0)+S(X',-\sin\theta\,Y'-\cos\theta\,Z).
\end{aligned}
$$

뷰포트 폭·높이가 $W_s,H_s$이면 $S=\min(0.68W_s,0.66H_s)$, 기준점은 $(0.48W_s,0.59H_s)$에 화면 이동량을 더한 값이다. 면 간격은 긴 축 셀 수를 평소 70, 드래그 중 24로 나눠 올림한다. 중간에 무효나 제외점이 있으면 그 면은 그리지 않는다.

범위 슬라이더의 정수 $k$는 $R_s=10^{k/1000}$으로 변환한다. 3D 휠은 한 눈금당 반폭에 0.85를 곱하고, 편집 지도에서 Ctrl+휠은 한 눈금당 $1/1.18$을 곱한다. 휠로 바꾼 범위는 소수점 넷째 자리까지 반올림하고 0.1–100 m로 제한한다. 높이 배율은 0.1–1.8이다.

**구현 규칙** `charts.raster`, `Map.pixel`, `Surface._project`, `Surface.paintEvent`, `Window.render`. m 표시는 원자료의 단위다. 높이는 시각화를 위해 정규화하며 실제 등축척 지형이 아니다.

## 13 · 해석해와 격자 수렴 검산

**V01–04 · 직접 조회 기준**  
A의 앵커 순서는 $(-0.25,-0.225),(0.25,-0.225),(0.25,0.225),(-0.25,0.225)$ m다. B는 Y의 절댓값을 0.25 m로 바꾼다. 높이는 모두 0 m, 첫 번째 앵커가 기준이며 제외 영역은 없다. 차분 전 수신기별 독립 표준편차는 0.001 m다.

| A의 좌표 m | 기하 GDOP | 선형 RMSE m | V09 표본 RMSE m |
|---|---:|---:|---:|
| (0, 0) | 1.005556 | 0.00100556 | 0.00100699 |
| (0.25, 0) | 1.276885 | 0.00127689 | 0.00127889 |
| (0.5, 0) | 4.761410 | 0.00476141 | 0.00477370 |
| (0.8, 0.6) | 20.283927 | 0.02028393 | 0.02019198 |
| (1, 0) | 37.998310 | 0.03799831 | 0.03797145 |
| (3, 0) | 1060.998834 | 1.06099883 | 1.06118447 |

**예제 A의 (1, 0) m 손계산**  
좌우 두 열까지의 수평 X 차이는 $s_L=1.25$, $s_R=0.75$ m다. $b=0.225$ m에 대해 $c_k=s_k/\sqrt{s_k^2+b^2}$, $t_k=b/\sqrt{s_k^2+b^2}$라 둔다. M15에서 평균 방향은 $((c_L+c_R)/2,0)$이다. 대칭인 위·아래 항을 합치면

$$
G_0^{-1}=\operatorname{diag}\left((c_L-c_R)^2,\ 2(t_L^2+t_R^2)\right).
$$

역수를 취해 합한 뒤 제곱근을 구하면 37.998310이다. $\sigma$만 0.002 m로 바꾸면 0.07599662 m가 된다. 유효한 단일점에서 공통 σ에 선형으로 비례하는지 확인할 수 있다.

**V07 · ±3 m, 목표 0.1 m, 격자 세분화**

| 간격 m | 평가 셀 수 | A 달성률 % | B 달성률 % |
|---:|---:|---:|---:|
| 0.1000 | 3,600 | 33.44444 | 36.55556 |
| 0.0500 | 14,400 | 33.16667 | 36.80556 |
| 0.0250 | 57,600 | 33.08333 | 36.80556 |
| 0.0125 | 230,400 | 33.09201 | 36.76736 |

마지막 두 간격의 달성률 변화는 A 0.00868%p, B 0.03819%p다. 각 변화가 0.5%p 이하이고 마지막 두 순위가 같으면 통과하는 내부 시험이다. 이 조건에서 B의 목표 달성률이 높다.

## 14 · 선형 몬테카를로와 허용 오차

**M28 · V09의 표본 생성**  
검산 대상은 선형 오차 전파다. 수신기별 잡음을 독립 생성하고, 같은 표본 안에서 기준 수신기 잡음을 공유하도록 직접 뺀다. 실제 차분 공분산을 $R=L_RL_R^\top$로 분해한다.

$$
\begin{aligned}
\epsilon^{(k)}&\sim \mathcal N(0,\sigma^2 I_N),\qquad \nu^{(k)}=D\epsilon^{(k)},\\
A_R&=L_R^{-1}H,\qquad e_k=A_R^\dagger L_R^{-1}\nu^{(k)}.
\end{aligned}
$$

$A_R$의 열들이 선형 독립이면 $A_R^\dagger=(A_R^\top A_R)^{-1}A_R^\top$이다. $L_R^{-1}\nu$의 공분산은 단위행렬이므로 $E[e_ke_k^\top]=(A_R^\top A_R)^{-1}=C$가 된다. 검산기는 `pinv`를 사용한다. 이 시험은 구현과 통계적 예측의 일관성을 확인한다. 비선형 실제 관측의 정확도는 별도 문제다.

**M29 · RMSE 표준오차**  
$M$개의 독립 표본에서 $q_k=\|e_k\|^2$를 만든다. $\bar q$와 $s_q$는 각각 이 값의 평균과 표본표준편차다.

$$
\widehat m=\sqrt{\bar q},\qquad
s_q^2=\frac{\sum_k(q_k-\bar q)^2}{M-1},\qquad
\operatorname{SE}(\bar q)\simeq s_q/\sqrt M .
$$

$g(x)=\sqrt x$의 도함수는 $1/(2\sqrt x)$이다. 평균 근방에서 일차로 전파하면

$$
\widehat{\operatorname{SE}}(\widehat m)=\frac{s_q}{2\widehat m\sqrt M},\qquad
|\widehat m-m_{\rm theory}|\le 4\,\widehat{\operatorname{SE}}(\widehat m).
$$

마지막 부등식은 **내부 합격 기준**이다. 표본이 한 개 이하이거나 RMSE가 0이면 근사 표준오차를 해석하지 않는다. 극단값이 지배적인 분포에서도 신뢰구간으로 단정하지 않는다.

**시험 설정** 예제 A의 6점, PCG64, `SeedSequence([seed,j])`에서 $j$는 0부터 시작하는 지점 번호다. 20261229부터 20261233까지 시드별 10,000개를 합쳐 점당 50,000개, 총 300,000개다. 6점 모두 기준 이내였다.

**문헌** [G · pp.24–27, §7.1–7.6](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=32), [N · p.8, 식 A-3–A-5](https://www.nist.gov/system/files/documents/2017/05/09/tn1297s.pdf#page=13), [B · 슬라이드 14](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=14). **유도** N의 평균 표준오차와 1차 전파를 제곱근에 적용했다.

## 15 · 비선형 재측위와 실패 판정

**M30 · V10의 거리차 재추정**  
참 위치 $p_*$에서 $y^{(k)}=h(p_*)+D\epsilon^{(k)}$를 만든다. 검산기는 관측과 앵커를 받아 추정점 $w$에서 거리를 다시 계산한다. 같은 관측을 두 초기값으로 풀어 초기값 영향을 분리한다.

$$
r_k(w)=L_R^{-1}(h(w)-y^{(k)}),\qquad
J_k(w)=\tfrac12\|r_k(w)\|_2^2 .
$$

초기점에서 $J_k$를 국소 최소화한 결과를 $\widehat p_k$로 쓴다. 잔차 Jacobian은 $L_R^{-1}H(w)$다. `scipy.optimize.least_squares`의 `trf`를 경계 없이 사용한다. 함수 평가 상한은 200이고 `ftol`, `xtol`, `gtol`은 모두 $10^{-10}$이다. 수치 종료 성공, 유한한 해·잔차, 양의 최소 특이값, 최종 Jacobian의 조건수 $<10^{10}$을 만족해야 `ok`다.

**M31 · 집계 규칙**  
한 조건의 시도 수를 $M$, `ok` 집합을 $S$, $e_k=\widehat p_k-p_*$라 둔다. 두 초기점 결과가 모두 유효할 때만 두 해 사이 거리 $>0.01$ m인 횟수를 따로 센다.

$$
\widehat b=\frac1{|S|}\sum_{k\in S}e_k,\quad
m_S=\sqrt{\frac1{|S|}\sum_{k\in S}\|e_k\|^2},\quad
f=1-|S|/M .
$$

$S$가 비면 편향과 RMSE를 비운다. $f>0.01$, RMSE 미정의 또는 $|m_S/m_{\rm theory}-1|>0.10$ 중 하나면 해당 행에 주의 표시를 한다. M29의 표준오차는 유효 표본에 한해 적용한다.

**시험 설정과 결과** A의 6점 × σ 3종(0.0001, 0.001, 0.005 m) × 2,000개로 독립 관측은 36,000개다. PCG64의 시드는 `[20261229, 지점, σ번호, 반복번호]`다. 초기점 (0, 0), (0.8, 0.8) m로 각각 풀어 72,000회 시도했다. 15회는 식별 불가였고 36개 행 중 9개에 주의가 붙었다.

> 중심, σ 0.001 m에서 외부 초기값으로 시작한 조건은 2,000회 모두 수치적으로 종료했지만 한 쌍의 해가 크게 갈라져 조건부 RMSE가 약 $2.65\times10^7$ m였다. 이 값은 무경계 추정기의 극단해를 포함한 진단 결과다. 실장비의 물리적 오차로 해석하지 않는다.

**문헌** [C · pp.1–3](https://arxiv.org/pdf/1402.1530#page=2)는 수신기 세 개의 평면 모호성 사례다. 네 앵커 시험의 원인을 입증하지는 않는다. [Z · PDF 2–3, 식 1–6](https://arxiv.org/pdf/2204.04508#page=2)은 거리차·편향 모형의 근거다.

## 16 · 코드와 시험의 대응 관계

문서 기준은 0.1.0b1이다. `src/anchorlab/` 아래 모듈은 제품 코드이고 `tools/verification/`은 검증 도구다. V 번호는 제품의 시험 식별자다. 파일과 함수 이름으로 대응시켜 줄 번호가 바뀌어도 추적할 수 있게 했다.

| 식 | 구현 위치 | 확인할 시험·관찰 |
|---|---|---|
| M01–04 | `storage.validate_project`, `model.parameters`, `engine.predict` | V02–04, 입력 단위·거리 가중치 |
| M05–09 | `engine.predict`, `tests/test_engine.py` | V01–04, 중앙차분과 별도 정보행렬 |
| M10–13 | `engine.predict`, `model.stats` | V01–05, σ 배율·특이점·조건수 |
| M14–17 | `tests/test_engine.py`의 `independent_cov`, `model.direct` | V01–03, 기준 변경·해석해. M17은 해석용 유도 |
| M18–19 | `model.ellipse`, `Window.inspect` | `tests/test_model.py`, 95% 반축과 방향 |
| M20–22 | `model.calc_grid`, `hull`, `inside`, `zone_stats` | V04–07, 좌표축·중앙 제외·내외부 |
| M23–25 | `model.stats`, `Window.compare_stats`, `Window.render` | V05–08, 분모·공통 유효 셀·부호 |
| M26–27 | `charts.py`, `surface.py`, `window.py` | V05–06, 원자료 불변·시점·무효 셀 |
| M28–29 | `linear_mc.run`, `common.DEFAULT` | V09, 시드·표본 수·4SE |
| M30–31 | `nonlinear_mc.solve_observation`, `scenario`, `summarize` | V10, 상태별 실패와 초기값 분리 |

### 저장·검증에서 주의할 점

- **V08** `replay.py`는 설정 해시와 버전을 확인하고 다른 프로세스에서 재계산한다. 수치 비교는 $|a-b|\le a_{\rm tol}+10^{-9}|b|$를 쓴다. 절대 허용치는 GDOP $10^{-10}$, RMSE $10^{-12}$ m, 공분산 $10^{-15}$ m²다. 같은 위치의 NaN은 허용한다.
- **경고의 범위** `model.warning`은 V10에서 주의가 발생한 예제 A의 좌표와 조건을 대조한다. 높이 0, 같은 활성 앵커 순서, 공통 σ에서 0.001 m는 (0,0)·(3,0), 0.005 m는 (0,0)·(0.25,0)·(1,0)·(3,0)에 해당한다. 경고가 없다는 사실만으로 검증되었다고 판단하지 않는다.
- **재현 경로** [검증표와 실행 명령](../verification/beta-matrix.md), [조작과 저장 형식](../quickstart.md). V11 독립 PC 설치와 V12 실화면 성능은 수학 검산과 구분한다. 현장 데이터에서는 편향, 반복 정밀도, 독립 검증점 절대오차를 따로 기록한다.

## 17 · 원문 대조표 — 측위 논문

페이지는 링크한 판본 기준이다. PDF 쪽수는 표지 포함 1부터 센다. 인쇄 번호가 없는 논문은 PDF 번호만 기재했다. 링크가 첫 쪽에서 열리면 표시한 PDF 번호와 식 번호를 찾는다.

### Y · 관측과 각도 분포

B. Yang, J. Scheuing (2006). *A Theoretical Analysis of 2D Sensor Arrays for TDOA Based Localization*. IEEE ICASSP, IV-901–IV-904. 저자 제공본 첫 장은 저작권 안내다.

- [IV-901 · PDF 2 · §2, 식 (1)–(5)](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=2) — 거리차, 파속, 공통 기준의 관측쌍. M02.
- [IV-902 · PDF 3 · §3, 식 (6)–(7), §4, 그림 1·식 (14)](https://www.iss.uni-stuttgart.de/en/research/publications/yang_icassp2006.pdf#page=3) — 방향벡터 차와 기하 민감도. M05, M11, M17. 관측쌍 독립 가정을 구분한다.

### Q · 공통 기준과 송신 시각

Y. Qi, H. Kobayashi (2003). *An Optimum Positioning Receiver for Non-synchronized Mobile Systems*. Conference on Information Sciences and Systems, Johns Hopkins University.

- [PDF 2 · §III, 식 (13)–(15)](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=2) — TOA를 차분한 TDoA와 공통 기준 상관. M02–03.
- [PDF 3 · 식 (16)–(22)](https://hp.hisashikobayashi.com/wp-content/uploads/2015/12/13-8-Y.Qi-2003.pdf#page=3) — 정보행렬과 공통 시각을 소거한 결과의 관계. M08–09, M14–15. 본문과 행렬 전치 관례가 다르다.

### P · 수신기 분산과 거리 의존성

C. Peters, M. A. Thornton (2023). *Cooperative UAS Geolocation of Emitters with Multi-Sensor-Bounded Timing and Localization Error*. IEEE Aerospace Conference.

- [p.7 · PDF 7 · 식 (21)–(24), (25)–(27)](https://s2.smu.edu/~mitch/ftp_dir/pubs/aero23.pdf#page=7) — 수신기별 시간 분산, 공통 기준, 정보행렬 및 거리 의존 하한. M03–04, M09. 이 논문의 UAS 환경을 UWB 실측 보정값으로 사용하지 않는다.

### Z · UWB 실내 배치와 편향

W. Zhao, A. Goudar, A. P. Schoellig (2022). *Finding the Right Place: Sensor Placement for UWB Time Difference of Arrival Localization in Cluttered Indoor Environments*. arXiv:2204.04508v1.

- [PDF 2 · 식 (1)–(3)](https://arxiv.org/pdf/2204.04508#page=2), [PDF 3 · 식 (4)–(10), (13)](https://arxiv.org/pdf/2204.04508#page=3) — UWB 거리차, NLOS 편향, MSE 분해, 선형화와 위치별 RMSE 평균. M02, M06, M10, M24, M30. 베타는 논문의 NLOS 모형이나 배치 최적화 알고리즘을 구현하지 않는다.

### C · 국소 해와 전역 모호성

M. Compagnoni, R. Notari (2014). *TDOA-Based Localization in Two Dimensions: The Bifurcation Curve*. arXiv:1402.1530v1. [pp.1–2 · 도입부](https://arxiv.org/pdf/1402.1530#page=1), [p.3 · 식 (1)–(3)](https://arxiv.org/pdf/1402.1530#page=3). 평면 세 수신기에서 가능한 복수 해를 설명한다. M30–31 해석의 한계에 사용한다.

## 18 · 원문 대조표 — 통계와 수치 계산

### G · 공분산, 타원, 몬테카를로 전파

JCGM 102:2011. *Evaluation of measurement data – Supplement 2 to the “Guide to the expression of uncertainty in measurement” – Extension to any number of output quantities*. BIPM 공개본. 인쇄 쪽수에 8을 더하면 PDF 뷰어 번호가 된다.

- [p.15 · PDF 23 · §6.2.1.3, 식 (3)](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=23) — 감도행렬을 사용한 다변량 공분산 전파. M06, M08, M18.
- [p.16 · PDF 24 · §6.2.2 예 3, 식 (6)과 바로 뒤의 공분산](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=24) — 선형 가중 최소제곱의 구조. M07–08.
- [p.20 · PDF 28 · §6.5.2.3(a), 식 (16)–(17)](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=28), [p.23 · PDF 31 · 표 1](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=31) — 2변량 정규분포와 카이제곱 타원. 표의 계수 2.45는 반올림값이며 구현은 그 제곱을 반올림하기 전의 분위수 5.991464547을 쓴다. M19.
- [pp.24–27 · PDF 32–35 · §7.1–7.6](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=32) — 난수 실험의 흐름과 출력 통계량. M28–29. 이 문헌이 베타의 시드나 표본 수를 지정하지 않는다.

### N · 1차 오차 전파와 평균의 표준오차

B. N. Taylor, C. E. Kuyatt (1994). *Guidelines for Evaluating and Expressing the Uncertainty of NIST Measurement Results*. NIST Technical Note 1297, 1994 Edition. [p.8 · PDF 13 · 부록 A, 식 (A-3)–(A-5)](https://www.nist.gov/system/files/documents/2017/05/09/tn1297s.pdf#page=13). M29. 로컬 원문 묶음의 06번과 같은 판본이다.

### B · SVD와 수치적 민감도

S. Boyd, S. Lall (2015). *Singular Value Decomposition*. Stanford EE263, Autumn 2015. [슬라이드 4](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=4), [14–15](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=14), [23–24](https://ee263.stanford.edu/lectures/svd-v2.pdf#page=23). 얇은 SVD, 의사역행렬, 상대오차와 조건수. M12–13, M28. 수치 선형대수 강의 자료로 사용했다.

### H · 표본 분위수

R. J. Hyndman, Y. Fan (1996). *Sample Quantiles in Statistical Packages*. The American Statistician 50(4), 361–365. [p.363 · PDF 3 · §3, Definition 7](https://robjhyndman.com/papers/sample_quantiles.pdf#page=3). M24의 보간 정의를 확인할 수 있다. 여러 정의 중 프로그램이 택한 방식이다.

> **적용 한계**  
> 시뮬레이션은 가정한 측정 모형의 계산 일관성을 확인한다. 장비 시험에서는 실제 수신기별 잡음과 상관, 동기 잔차, 안테나 방향, 차폐, 설치 좌표, 태그 높이의 불확도를 별도로 확인해야 한다. 이 명세는 논문이나 기관의 제품 인증을 의미하지 않는다.
