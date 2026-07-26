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
  - 상태: ✅ 완료
  - 결과: v1.0.2 릴리스. 전체 코드 리뷰 후 수정 - (1) 이미지 ID를 uuid4로 변경 (PID*1000+len 방식은 충돌 시 이미지 2개 동시 삭제 위험), (2) GIF 오버레이 우클릭 크기 변경이 무시되던 aliasing 버그 수정 (overlay.image_data가 config dict와 동일 객체라 "프리뷰 적용됨" 분기가 항상 참), (3) autostart 레지스트리 exe 경로 따옴표 처리, (4) config 원자적 저장 + 손상 시 .bak 보존, (5) 정적 이미지 프리뷰 pixmap 캐시, (6) autostart 실패 시 경고 표시, (7) 단일 인스턴스 핸들러 GUI 블로킹 제거, (8) top 이미지 재활성화 시 z-order 갱신, (9) 죽은 코드 제거. ruff/ruff-format 첫 적용으로 전체 포맷팅됨
  - 수정 파일: `main.py`, `.gitignore`
  - 이슈: 프로젝트 CLAUDE.md가 존재하지 않는 TRAY_MODE/main_taskbar.py/Kiwimage_Tray.spec을 문서화 중 (문서 드리프트). 우클릭 메뉴 "이미지 비활성화" 빨간색은 Qt QSS per-item 한계로 미적용 상태 유지
  - 다음: 배포본 `배포/Kiwimage/dist/Kiwimage-v1.0.2.exe(+zip)` 업로드 시 public-repo-check 수행
