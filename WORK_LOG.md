# Kiwimage 작업 기록

## 현재 상태 (2026-05-27)

영역: Kiwimage
스택: Python + PyQt (단일 `main.py`), QMovie GIF 재생, Windows API (ctypes)
구성: `main.py` (전체 로직), `dist/Kiwimage.exe` (PyInstaller 빌드)
마지막 배포 버전: 1.0.0

기능:
- 이미지/GIF 오버레이 표시 (다중)
- 최상단 고정 토글 (per-image)
- 우클릭 메뉴 "앞으로 가져오기" / "뒤로 보내기" (z-order 독립 제어)
- 드래그로 메인 창 이미지 카드 순서 변경
- GIF 크기 조정 프리뷰 (QMovie 재생성 없이 ScaledSize만 변경)

핵심 결정/패턴:
- 최상단 (Windows `SetWindowPos`): 64비트 호환 위해 `HWND_TOPMOST`를 `ctypes.c_void_p(-1)`로 전달 + argtypes 명시
- 깜빡임 방지: 개별 오버레이 타이머 폐기, 중앙 집중 `refresh_topmost_overlays()`를 위치/크기/토글 변경 시점에만 호출
- Z-order: 배열 인덱스와 분리된 `z_order` 필드를 config에 추가 → 화면 z-order 변경이 메인 창 순서에 영향 없음
- GIF 안정성: `load_image(preview_mode=...)` 파라미터로 프리뷰 시 QMovie 재생성 차단

알려진 제약:
- 최상단 상태가 UAC 다이얼로그, 전체화면 앱, 다른 always-on-top 앱에 의해 풀릴 수 있음 (재토글 필요)
- 고해상도 GIF는 메모리/CPU 부담

## 2026-07-27

- **요청**: 지금 상태 커밋해두고, 코드 리뷰 Fable 5 활용해서 진행한 후에 문제점 개선하고 새 배포본 만들어줘
  - 상태: 🔄 진행 중
