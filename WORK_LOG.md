# Kiwimage 작업 기록

## [2026-01-23] 작업 기록

### 사용자 요청
1. GIF 추가/크기 조정 시 앱 크래시 문제 수정
2. 최상단에 위치 기능이 제대로 작동하지 않는 문제 수정
3. 최상단 이미지들끼리 겹칠 때 깜빡임 문제 해결
4. 우클릭 메뉴에 "앞으로 가져오기" / "뒤로 보내기" 버튼 추가
5. z-order 변경이 메인 창 순서에 영향 주지 않도록 수정
6. 드래그로 메인 창 이미지 순서 변경 기능 추가

### 수행한 작업

#### GIF 안정성 수정
- `load_image()` 함수에 `preview_mode` 파라미터 추가
- 크기 조정 프리뷰 시 QMovie 재생성 대신 기존 QMovie의 ScaledSize만 변경
- 수정 파일: `main.py`

#### 최상단 기능 수정
- Windows API SetWindowPos 호출 시 64비트 호환성 문제 해결
- `ctypes.c_void_p(-1)`로 HWND_TOPMOST 올바르게 전달
- argtypes 명시적 설정으로 타입 안정성 확보
- 수정 파일: `main.py`

#### 깜빡임 해결
- 개별 오버레이 타이머 제거
- 중앙 집중식 `refresh_topmost_overlays()` 함수로 변경
- 주기적 타이머 대신 필요한 시점에만 호출 (위치 변경, 크기 변경, 토글 변경 시)
- 수정 파일: `main.py`

#### Z-order 기능 추가
- config에 `z_order` 필드 추가 (배열 순서와 독립적)
- 우클릭 메뉴에 "앞으로 가져오기" / "뒤로 보내기" 버튼 추가
- `bring_overlay_to_front()`, `send_overlay_to_back()` 함수 구현
- 수정 파일: `main.py`

#### 드래그 순서 변경 기능 추가
- ImageCard에 드래그 이벤트 구현 (mousePressEvent, mouseMoveEvent, start_drag)
- MainWindow에 드롭 처리 구현 (dragEnterEvent, dragMoveEvent, dropEvent)
- 드래그 시 반투명 썸네일 표시
- 수정 파일: `main.py`

### 현재 상태
- 완료된 부분:
  - GIF 안정성 개선
  - 최상단 기능 Windows API 수정
  - 깜빡임 문제 해결
  - Z-order 기능 (앞으로/뒤로 보내기)
  - 드래그 순서 변경 기능
  - 빌드 완료 (dist/Kiwimage.exe)

- 진행 중인 부분:
  - 드래그 기능 사용자 테스트 대기

- 다음에 해야 할 작업:
  - 사용자 피드백 반영
  - 필요시 추가 버그 수정

### 주의사항/이슈
- 최상단 상태는 UAC 다이얼로그, 전체화면 앱, 다른 Always-on-top 앱에 의해 풀릴 수 있음
- 풀렸을 때 "최상단에 위치"를 다시 눌러주면 대부분 해결됨
- 고해상도 이미지/GIF는 메모리와 CPU를 더 사용함

---

## [2026-01-23] v1.0.0 릴리즈

### 완료된 작업
- 드래그로 이미지 순서 변경 기능 추가
- GIF 크기 조정 시 크래시 문제 수정
- 이미지 위치가 None일 때 크래시 문제 수정
- 이미지 카드 여백 균형 조정 (상하 12px)
- README.md 작성

### 커밋
- `aa41db1` - v1.0.0 - Add drag reorder and fix GIF stability

---
