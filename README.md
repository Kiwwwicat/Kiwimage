# Kiwimage

이미지를 배경화면 위에 스티커처럼 표시할 수 있는 Windows 데스크톱 어플리케이션입니다.

## 기능

- 이미지를 화면 위에 오버레이로 표시
- 이미지 위치를 바탕화면에 고정 또는 최상단 고정
- 이미지 크기 조절 (10% ~ 200%)
- 여러 이미지 동시 관리
- 시스템 트레이 지원 (창을 닫아도 트레이에서 계속 실행)

## 설치 및 실행

### 실행 파일 사용

`Kiwimage.exe`를 실행하면 됩니다. 시스템 트레이에 아이콘이 추가되며, 창을 닫아도 트레이에서 계속 실행됩니다.

### 소스에서 빌드
```bash
pip install -r requirements.txt
pyinstaller Kiwimage.spec
```

## 요구 사항

- Windows 10 이상
- Python 3.12+ (소스 빌드 시)

## 파일 구조

```
Kiwimage/
├── main.py              # 메인 소스 코드
├── Kiwimage.spec        # 빌드 설정
├── requirements.txt     # Python 의존성
├── assets/
│   ├── fonts/           # Pretendard 폰트
│   ├── icons/           # UI 아이콘 (SVG)
│   └── screenshots/     # 스크린샷
├── icons/               # 앱 아이콘
└── dist/                # 빌드된 실행 파일
    └── Kiwimage.exe
```

## 크레딧

- **개발**: 키위캣 (@kiwwwicat)
- **UI 디자인**: 냐하 (@nyahyanyahya)
- **도구**: Claude

## 라이선스

© 2026 Kiwicat. All rights reserved.
