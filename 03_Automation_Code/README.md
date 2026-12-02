# Python 기반 PLAXIS 2D 자동화

최종 Wu 트렌치 해석에 사용한 `wu_trench_core.py`를 공개용으로 정리했다. 기존 입력과 수치 알고리즘은 유지하고 경로·한국어 주석·실행 진입점을 수정했다. 원본 실행 이력은 대표 사례 `results/checkpoint_public.json`에 있다. 공개 수정본을 PLAXIS에서 실행하거나 재계산하지 않았다. 따라서 신규 모델의 API 호환성·수치 재현 완료를 주장하지 않는다.

## 파일과 환경

|파일|기능|
|---|---|
|`wu_trench_config.json`|대표 사례 최종 입력·물성·가정|
|`wu_trench_core.py`|모델·메시·단계 구축, 압력 갱신, Plastic/Safety, 수위 탐색, 로그·JSON 저장|
|`run_analysis.py`|새 실행폴더 생성, 비밀번호 대화형 입력, 단일 작업 잠금|
|`postprocess.py`|저장 JSON에서 FS 표·Excel·그래프·보간 결과 생성. PLAXIS 접속 없음|
|`verify_public.py`|구문·입력·공개 결과의 경로/수치/보간 검증. PLAXIS 접속 없음|
|`requirements_postprocess.txt`|오프라인 결과 정리용 패키지 범위. 원 해석환경 잠금파일은 아님|

원 모델 이력: Windows, PLAXIS 2D Input **2025.1.3.5**(2025.1 계열), 15절점 평면변형률, PLAXIS Python V3와 Remote Scripting. 정리 작업은 Python3.12.12, openpyxl3.1.5, matplotlib3.8.4, python-docx1.2.0을 사용했다. 최종 계산 당시 모든 Python 패키지 버전은 별도 잠금 기록이 없어 동일 환경이라고 보장하지 않는다. PLAXIS 및 사용권은 사용자가 별도로 준비한다. `plxscripting`은 설치 제품과 맞는 배포본을 사용하며 이 저장소에 프로그램·SDK를 동봉하지 않는다. `pip install -r requirements_postprocess.txt`는 오프라인 결과 정리에 필요하다.

## 실행 순서

1. 상위 가이드라인을 읽고 체크리스트로 입력·단위·배수·수압·경계·가정을 검토한다.
2. PLAXIS 없이 먼저 이 폴더에서 `python verify_public.py`와 `python postprocess.py`를 실행한다. 기본 출력은 무시되는 `runs/offline_review`이다. 원 대표 결과를 덮어쓰지 않는다.
3. 새 계산을 하려면 PLAXIS Input을 열고 현재 작업을 저장한 후 Remote Scripting 서버를 켠다. 서버 포트와 API 호환성을 확인한다. 계산 중 다른 Input 스크립트를 연결하지 않는다.
4. `python run_analysis.py --run-name trial_build --port 10000`으로 **새 프로젝트 구축·메시·저장만** 수행한다. 비밀번호는 콘솔에서 입력하고 파일에 남기지 않는다. Input에서 물성·형상·메시·단계·수압을 검토한다. 이 명령은 `build()`에서 새 Input 프로젝트를 연다.
5. 검토 후 `python run_analysis.py --run-name trial_calc --port 10000 --calculate`로 별도 새 모델을 구축하고 계산한다. 구축만 한 모델을 이어 쓰는 진입점은 제공하지 않는다. 전체 계산은 수시간 이상 걸릴 수 있고 기존 실행 시간을 보장하지 않는다.
6. `python postprocess.py --state runs/trial_calc/Case1/checkpoint.json --out runs/trial_calc/results`로 결과를 정리한다. 실패 단계의 FS는 빈칸으로 남긴다.

중지 요청은 해당 작업 `runs/<작업명>/PAUSE_REQUEST` 파일을 생성한다. 이는 다음 확인 지점에서만 반영되어 진행 중 native 계산을 즉시 끊지 않는다. 긴 계산은 PLAXIS Stop 기능도 확인한다. 공개 진입점은 오류·일시정지 모델의 자동 재개를 제공하지 않는다. 실행이 끝났는지 확인하지 않고 잠금파일을 지우거나 다른 worker를 실행하지 않는다. 기존 완료 해석의 기록은 결과 비교 기준으로 사용한다.

## 알고리즘과 결과 채택

초기 K0 → 무굴착 평형 → 가이드 설치 → 단계 굴착 → GL0 Safety → 수위 저하이다. 각 수위의 정상강도 Plastic이 성공한 경우에만 Safety를 분기한다. 다음 수위 Plastic은 정상강도 Plastic에서 연결한다. 좌측 qx<0, 우측 qx>0, 저면 qy<0이며 `p=12.2625 max(H-y,0)` kPa이다. 제거 토체 inactive+Dry는 공동 내 수압을 제거하기 위한 처리다. 주변 지반의 GW−11 정수압은 유지한다.

수위는 0.10 m씩 낮춘다. 목표 교차 시 coarse 하측점은 `adopted_path=False`로 보존하고 상측 성공 Plastic에서 0.01 m 연속 경로를 계산한다. FS 1.50~1.55에 접근하면 교차 전에도 0.01 m로 전환한다. 인접 채택점에서 `Hrisk=Ha+(1.5-Fa)*(Hb-Ha)/(Fb-Fa)`를 계산하고 이후 0.10 m로 복귀한다. 따라서 정밀 탐색 후 수위가 −0.18, −0.28, −0.38처럼 이어질 수 있다.

native result=1과 목표부하 도달률(일반 단계 Mstage≥0.999)이 성공 기준이다. Safety는 마지막 10개 ΣMsf>1이고 마지막 값 대비 범위≤2%일 때 잠정 채택한다. 기본 80단계, 한 번의 240단계 연장이 가능하다. 이는 엄밀한 수렴 판정이 아니며 기구·메시·이력 검토가 필요하다. 첫 Plastic 실패, 원시 Safety≤1, Safety 미채택, GL−1.5 하한에서 종료한다. 초기 FS<1.5 또는 교차 없음은 외삽하지 않는다. 계산 실패나 Plastic의 SumMsf=1을 FS=1로 해석하지 않는다.

## 다른 지반에 적용할 때 수정할 곳

이 코드는 **5개 층·수평 지하수·동일 가이드 형상**을 전제로 한 최종 사례 코드이며 범용 입력 도구가 아니다. JSON에 값이 있어도 아래 상수는 엔진에 남아 있다. JSON만 바꾸면 전체 해석조건이 바뀐다고 가정하지 않는다.

|검토·수정 항목|실제 수정 위치|
|---|---|
|층별 γunsat/γsat/E/ν/c/φ/K0, N·출처|JSON `cases.1.layers`; K0는 φ를 바꿔도 자동 재산정되지 않음|
|깊이·순폭·영역·굴착 단계|JSON `depth_m,width_m,domain,excavation_depths_m`; 엔진 `build()`의 최하층 −2D 연장과 5층 분기 `i<4`도 검토|
|지하수위·단위중량|JSON 설명 외 **엔진 `build()` 수위선 −11 및 `pressure_audit()`의 −11/9.81**도 함께 수정|
|안정액 밀도·단위중량|JSON 설명 외 **`build()` 초기 하중, `apply()`의 모든 12.2625**를 일관되게 수정|
|가이드·접촉면|JSON 설명 외 **`build()`의 1.5/.6/.3, RC E/ν/γ, Rinter=.8 및 `pressure_audit()` 가이드 영역 식** 수정|
|배수·초기응력·인장·팽창·공극비|`build()` 재료 설정의 Drained/Manual K0/인장0/ψ0와 eInit 기본값 검토|
|측면·바닥 구속|`build()`의 Boundary 설정; 영역과 함께 민감도 검토|
|Plastic 제어·메시|JSON `solver`, `mesh_factor`; Safety 허용 제어는 `settings()`에서 분리|
|목표 FS·0.10/0.01·하한|JSON은 기록용. **`run()`의 1.5/.1/.01/1.55, `postprocess.py`의 기본 목표**도 수정|
|Safety 선별·연장|JSON 설명 외 `safety()`의 10/2%/80/240 및 `settings()` 기본값 수정|
|압력 선분·층수 변경|`build()`의 상부1.5 m 1 cm 분할·심부1 m 분할, 토체 매핑과 적분 assert까지 재검증|

입력 가정과 실제 API readback을 대조하고, 새 조건의 메시·경계·배수 민감도를 검토해야 한다. JSON의 `search`, `guide`, `assumptions` 등은 원 계산의 설명 기록으로 일부는 엔진 구동 인자가 아니다.
