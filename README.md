# Kiwimage

바탕화면에 이미지를 스티커처럼 표시할 수 있는 Windows 데스크톱 어플리케이션입니다.

![Version](https://img.shields.io/badge/version-1.0.4-green)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2B-blue)
![Python](https://img.shields.io/badge/python-3.12%2B-yellow)

## 주요 기능

- **배경화면에 위치**: 이미지를 바탕화면 위, 다른 창 뒤에 표시
- **최상단에 위치**: 이미지를 모든 창 위에 항상 표시
- **GIF 애니메이션 지원**: 움직이는 GIF 이미지 표시 가능
- **크기 조정**: 10%~200% 범위에서 자유롭게 크기 조절
- **위치 잠금**: 이미지를 고정 위치에 잠금
- **드래그 순서 변경**: 메인 창에서 이미지 순서를 드래그로 변경
- **시스템 트레이**: 창을 닫아도 트레이에서 계속 실행
- **시작 프로그램 등록**: Windows 시작 시 자동 실행 설정

## 스크린샷

(추후 추가 예정)

## 설치 방법

### 실행 파일 다운로드
[Releases](https://github.com/Kiwwwicat/Kiwimage/releases)에서 `Kiwimage-vX.Y.Z.exe`(예: `Kiwimage-v1.0.4.exe`)를 다운로드하여 실행하세요.

### 소스에서 실행
```bash
# 의존성 설치
pip install -r requirements.txt

# 실행
python main.py
```

### 빌드
```bash
# PyInstaller로 빌드
pyinstaller Kiwimage.spec
```

빌드된 파일은 `dist/Kiwimage.exe`에 생성됩니다.

## 사용 방법

1. **이미지 추가**: `+ 이미지 추가하기` 버튼을 클릭하여 이미지 선택
2. **위치 설정**: `배경화면에 위치` 또는 `최상단에 위치` 선택
3. **크기 조정**: 돋보기 버튼을 클릭하여 크기 조절
4. **이미지 이동**: 이미지를 드래그하여 원하는 위치로 이동
5. **순서 변경**: 메인 창에서 카드를 드래그하여 순서 변경

### 우클릭 메뉴 (오버레이)
- **이 위치에 고정** / **고정 해제**: 이미지 위치 잠금
- **앞으로 가져오기** / **뒤로 보내기**: 최상단 이미지 간 순서 조정
- **크기 조정**: 빠른 크기 변경
- **메인 창 열기**: 설정 창 표시
- **이미지 비활성화**: 이미지 숨기기

### 종료 방법
메인 창을 닫으면 시스템 트레이로 최소화됩니다.
완전히 종료하려면 **트레이 아이콘 우클릭 → 종료**를 선택하세요.

## 설정 파일

설정은 `%USERPROFILE%\.kiwimage\config.json`에 저장됩니다.

## 기술 스택

- **Python 3.12+**
- **PyQt5** - GUI 프레임워크
- **Windows API (ctypes)** - 최상단 창 제어

## 크레딧

- **개발**: 키위캣 (@kiwwwicat)
- **UI 디자인**: 냐하 (@D_nhya)
- **도구**: Claude

## 라이선스

이 프로젝트는 [GNU General Public License v3.0](https://www.gnu.org/licenses/gpl-3.0.html) 라이선스를 따릅니다.

## 연락처

- Twitter(X): [@kiwwwicat](https://twitter.com/kiwwwicat)
- Email: kiwwwicat@naver.com
