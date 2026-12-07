# typhoon-compare

현업 기관·모델의 태풍 예측과 우리 모델의 예측을 비교하는 사이트를 위한 자료 저장소입니다.
GitHub Actions 가 하루 4번 자동으로 자료를 받아 `data/` 에 저장합니다.

## 구조

```
collector/collect_typhoon_data.py   자료 수집 스크립트 (표준 라이브러리만 사용)
.github/workflows/collect.yml       자동 실행 설정 (하루 4번)
data/2026/index.json                태풍 목록: 이름, 기간, 최대강도, 모델별 예측 수
data/2026/wp012026.json ...         태풍별 예측·실황 자료
data/2026/summary.txt               사람이 읽는 요약표
data/2026/status.json               마지막으로 확인한 날짜
```

## 자료 형식

태풍별 파일(`wpNN2026.json`)

| 키 | 내용 |
|---|---|
| `best` | 실황 경로 `[시각, 위도, 경도, 최대풍속(kt), 중심기압(hPa), 등급]` |
| `carq` | JTWC 실시간 분석값 `[시각, 위도, 경도, 최대풍속, 중심기압]` |
| `fcst` | 예측 `{모델ID: {초기시각: [[예측시간(h), 위도, 경도, 최대풍속, 중심기압], ...]}}` |

- 시각은 UTC `YYYYMMDDHH`, 경도는 동경 0~360도, 풍속은 1분 평균 kt 입니다.
- 모델ID 는 ATCF 표기입니다 (예: `HFSA` = NOAA HAFS-A, `AVNO` = NOAA GFS).
- 앙상블 개별 멤버(AP01 등)는 기본으로 제외합니다.

## 직접 실행

```
# 자동 수집과 같은 방식
python collector/collect_typhoon_data.py --year 2026 --out data/2026 --split

# 끝난 태풍까지 전부 다시 받기
python collector/collect_typhoon_data.py --year 2026 --out data/2026 --split --refresh
```

GitHub 의 Actions 탭에서 "태풍 예측 자료 수집" 을 골라 Run workflow 를 눌러도 됩니다.

## 자료 출처

- UCAR/NCAR RAL Tropical Cyclone Guidance Project (TCGP): https://hurricanes.ral.ucar.edu/
- ATCF a-deck(예측), b-deck(실황) 파일을 가공한 것입니다.
- 이용에는 UCAR 이용약관이 적용됩니다. 사이트에 출처를 표기하고, 공개 범위를 넓히기 전에 약관을 확인하세요.
