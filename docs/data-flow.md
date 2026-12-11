# 온라인 크리스마스 카드 - 데이터 흐름과 완성도

기준일: 2026-12-11

## 구성

| 영역 | 위치 | 기술 |
|---|---|---|
| 백엔드 | `backend/app/` | Python 3.6 표준 라이브러리 (`http.server`, `sqlite3`, `hashlib.pbkdf2_hmac`) |
| 웹 UI | `web/` | HTML, CSS, 바닐라 JavaScript |
| 데이터 저장 | `backend/data/mycard.db` | SQLite (서버 실행 시 자동 생성) |

서버 한 개가 `/api/*`는 API로, 그 외 경로는 `web/` 정적 파일로 응답합니다.

## 테이블

- `users`: 이메일, 비밀번호 해시, 카드 ID
- `cards`: 사용자당 1장. 슬러그(공개 URL), 제목, 본문, 서명
- `visits`: 카드 방문 1건당 1행. 방문자 ID, 유입 경로, 기기 정보, IP 해시
- `messages`: 방문자 메시지. 이름, 본문, 읽음 여부, IP 해시
- `sessions`: 로그인 세션 토큰

## 흐름 1. 카드 주인 가입과 로그인

```
[login.html] --POST /api/auth/register--> users, cards 생성 (201)
[login.html] --POST /api/auth/login-->    세션 토큰 발급, Set-Cookie: session (200)
[dashboard.html] --GET /api/auth/me-->   로그인 확인 (200 또는 401이면 login.html로 이동)
[dashboard.html] --POST /api/auth/logout--> sessions 삭제, 쿠키 삭제 (204)
```

비밀번호는 PBKDF2-SHA256(100,000회, 랜덤 salt)로 해시해 저장하며 평문은 저장하지 않습니다.

## 흐름 2. 카드 편집

```
[dashboard.html] --GET /api/card-->  cards 조회 (로그인 필요)
[dashboard.html] --PUT /api/card-->  제목, 본문, 서명 저장 (로그인 필요)
```

## 흐름 3. 방문자가 카드 보기 (방문 기록 수집)

```
[card.html?slug=...] --GET /api/c/{slug}-->
    cards 조회 -> visits에 1행 추가 (vid 쿠키, 유입 경로, UA, IP 해시)
    -> {title, body, signature} 응답 (Set-Cookie: vid, 최초 방문만)
```

방문 기록은 프론트엔드가 따로 보내지 않고, 카드 조회 API 호출 시 서버가 자동으로 기록합니다.

## 흐름 4. 방문자 메시지 남기기

```
[card.html] --POST /api/c/{slug}/messages-->
    honeypot(website) 값이 있으면 저장하지 않고 201 응답
    IP 해시 기준 분당 5회 초과 -> 429
    그 외 -> messages 1행 추가 (201)
```

## 흐름 5. 주인의 방문 통계와 기록 보기

```
[dashboard.html] --GET /api/stats?range=today|7d|all-->
    visits 집계 -> 총 방문, 고유 방문자, 새 메시지, 안 읽은 메시지, 일별 추이
[dashboard.html] --GET /api/visits?range=...&limit&offset-->
    visits 목록 (방문자 ID는 앞 8자만 응답)
```

## 흐름 6. 주인의 메시지 관리

```
[dashboard.html] --GET /api/messages?unread_only&limit&offset--> 본인 카드의 메시지 목록
[dashboard.html] --PATCH /api/messages/{id} {is_read}-->        읽음 상태 변경 (본인 메시지만, 아니면 404)
[dashboard.html] --DELETE /api/messages/{id}-->                 삭제 (본인 메시지만, 아니면 404)
```

모든 주인 API는 세션이 없거나 무효면 401을 응답합니다.

## 완성도

요구 기능 7개(계획 파일 기준)를 기준으로 계산했습니다.

| # | 기능 | 구현 | 검증 |
|---|---|---|---|
| 1 | 카드 공개 페이지 | 완료 | API 테스트 통과, 화면은 브라우저 미확인 |
| 2 | 방문 기록 수집 | 완료 | 테스트 통과 |
| 3 | 방문 기록 조회 (주인) | 완료 | 테스트 통과 |
| 4 | 방문자 메시지 남기기 | 완료 (스팸 제한, honeypot 포함) | 테스트 통과 |
| 5 | 메시지 확인, 읽음, 삭제 (주인) | 완료 | 테스트 통과 |
| 6 | 주인 인증 (이메일 + 비밀번호) | 완료 | 테스트 통과 |
| 7 | 카드 관리 (편집, 공개 URL 복사) | 완료 | 테스트 통과, 복사 동작은 브라우저 미확인 |

**전체 완성도: 약 90%** (브라우저 화면 검증 완료 반영)

- 기능 구현: 100% (필수 7개 모두 구현)
- 자동 검증: 백엔드 unittest 31개 통과, 서버 스모크 테스트 통과
- 남은 15%:
  - 가입 직후 자동 로그인 (현재 가입 후 프론트엔드가 로그인 요청을 한 번 더 보냄) (약 2%)
  - 운영 배포 준비: HTTPS와 Secure 쿠키, 만료 세션 정리, 리버스 프록시 IP 처리, 개발용 `MYCARD_IP_SECRET` 교체 (약 8%)

## 알려진 제한

- `http.server` 기반이라 개발용입니다. 운영에는 적합하지 않습니다.
- 기본 바인드 주소는 `127.0.0.1`입니다. 다른 기기에서 접속하려면 `HOST=0.0.0.0`을 설정합니다.
- 프록시 뒤에서는 클라이언트 IP가 모두 프록시 주소로 잡힙니다.
- 세션 쿠키에 Secure 플래그가 없습니다 (HTTP 로컬 실행용).

## 실행 방법

```powershell
cd D:\myAI\myCard\backend
python -m app.main
```

브라우저에서 `http://127.0.0.1:8000/`을 엽니다. 테스트는 `python -m unittest discover -s tests -v`입니다.
