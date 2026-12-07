# 자동 수집 켜기 (10분)

GitHub 가 하루 4번 자료를 받아 저장소에 쌓아 둡니다. PC 를 켜 둘 필요가 없습니다.

## 1. 저장소 만들기

1. https://github.com/new 에서 저장소를 만듭니다. 이름은 `typhoon-compare` 추천.
2. **Public(공개) 로 만드세요.** 이유는 아래 "공개로 만드는 이유" 참고.
3. README 등 초기 파일 추가 체크박스는 모두 비워 둡니다.

## 2. 파일 올리기

이 폴더 안의 파일들(`collector/`, `.github/`, `.gitignore`, `README.md`)을 올립니다.

**방법 A — 명령줄**

```
cd typhoon-compare
git init
git add .
git commit -m "태풍 예측 자료 자동 수집"
git branch -M main
git remote add origin https://github.com/<내아이디>/typhoon-compare.git
git push -u origin main
```

**방법 B — 웹에서 끌어다 놓기**

저장소 첫 화면의 "uploading an existing file" 을 누르고 폴더째 끌어다 놓습니다.
단, `.github` 처럼 점으로 시작하는 폴더는 탐색기에서 숨겨져 있을 수 있으니
`.github/workflows/collect.yml` 이 올라갔는지 꼭 확인하세요.

## 3. 첫 실행 확인

올리면 곧바로 한 번 실행됩니다. 저장소의 **Actions** 탭에서 "태풍 예측 자료 수집" 을 확인하세요.

- 초록 체크 → 성공. `data/2026/summary.txt` 를 열어 보면 어떤 기관·모델이 들어왔는지 표로 나옵니다.
- 빨간 X → 로그를 열어 마지막 줄을 Claude 에게 알려 주세요.
- 아무 것도 안 보이면 Actions 탭에서 "I understand my workflows, go ahead and enable them" 을 눌러야 할 수 있습니다.

이후로는 한국시간 05:23 / 11:23 / 17:23 / 23:23 에 자동으로 돌아갑니다.
직접 돌리고 싶으면 Actions 탭 → "태풍 예측 자료 수집" → Run workflow.

## 4. Claude 에 연결

claude.ai 설정 → 커넥터에서 **GitHub 를 연결**해 주세요.
연결하면 제가 이 저장소의 `data/` 를 직접 읽어 사이트를 만들고, 나중에 자료가 쌓인 뒤에도
새로 첨부하실 필요 없이 바로 갱신할 수 있습니다.

---

## 공개로 만드는 이유

- 무료 개인 계정의 **비공개** 저장소에서는 예약 실행(cron)이 동작하지 않는다는 보고가 많습니다.
  비공개로 쓰려면 GitHub Pro 가 필요할 수 있습니다.
- 공개 저장소에서는 60일 동안 저장소에 아무 변화가 없으면 예약 실행이 자동으로 멈추는데,
  이 작업은 매번 자료를 커밋하므로 그 조건에 걸리지 않습니다.
- 공개 저장소는 Actions 사용 시간이 무료입니다.

## 주의

- 여기 쌓이는 자료는 **UCAR TCGP** 에서 받은 것입니다. 이용에는 UCAR 이용약관이 적용되므로
  사이트에 출처를 표기하세요.
- **우리 모델 결과를 공개 저장소에 올릴지는 따로 판단하세요.** 공개 저장소에 넣으면 누구나 볼 수 있습니다.
  비공개로 두고 싶으면 우리 모델 자료는 다른 곳에 두고 사이트에서 합치는 방식으로 바꿀 수 있습니다.
- 내려받은 원본 `.dat` 파일은 `.gitignore` 로 제외되어 저장소에 쌓이지 않습니다.
