/*
 * 공통 유틸: API 래퍼, 메시지 표시, 날짜/기기 포맷, 눈 장식.
 * 프레임워크 없이 전역 객체 MyCard 로 노출합니다.
 * 사용자 입력은 항상 textContent 로만 출력합니다 (innerHTML 사용 금지).
 */
(function (global) {
  'use strict';

  var API_PREFIX = 'api/';
  var LOGIN_PAGE = 'login.html';

  var STATUS_MESSAGES = {
    400: '입력한 내용을 확인해 주세요.',
    401: '로그인이 필요합니다.',
    404: '요청한 내용을 찾을 수 없습니다.',
    409: '이미 사용 중인 정보입니다.',
    422: '입력한 내용을 확인해 주세요.',
    429: '잠시 후 다시 시도해 주세요.'
  };

  var ApiError = function (status, message) {
    this.name = 'ApiError';
    this.status = status;
    this.message = message;
  };
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  function messageForStatus(status) {
    if (STATUS_MESSAGES[status]) return STATUS_MESSAGES[status];
    if (status >= 500) return '서버에 문제가 발생했습니다. 잠시 후 다시 시도해 주세요.';
    return '요청을 처리하지 못했습니다.';
  }

  /**
   * 같은 서버의 /api 아래를 상대 경로로 호출합니다.
   * path: 'auth/me' 처럼 api/ 뒤의 경로 (쿼리 문자열 포함 가능)
   * options:
   *   method            HTTP 메서드 (기본 GET)
   *   body              JSON 으로 직렬화할 본문
   *   messages          { 상태코드: '표시할 문구' } 기본 문구 덮어쓰기
   *   redirectOn401     false 이면 401 에도 로그인 페이지로 이동하지 않음 (기본 true)
   * 반환: 파싱된 JSON, 본문이 없으면 null. 실패 시 ApiError 를 reject 합니다.
   */
  function api(path, options) {
    var opts = options || {};
    var headers = { 'Accept': 'application/json' };
    var init = {
      method: opts.method || 'GET',
      headers: headers,
      credentials: 'same-origin',
      cache: 'no-store'
    };
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }

    return fetch(API_PREFIX + path, init)
      .catch(function () {
        throw new ApiError(0, '네트워크 연결을 확인해 주세요.');
      })
      .then(function (res) {
        if (res.status === 401 && opts.redirectOn401 !== false) {
          global.location.href = LOGIN_PAGE;
        }
        if (!res.ok) {
          var custom = opts.messages && opts.messages[res.status];
          throw new ApiError(res.status, custom || messageForStatus(res.status));
        }
        if (res.status === 204) return null;
        return res.text().then(function (text) {
          if (!text) return null;
          try {
            return JSON.parse(text);
          } catch (e) {
            return null;
          }
        });
      });
  }

  /** 메시지 영역에 문구를 표시합니다. kind: 'error' | 'success' | 'info' | 빈 값 */
  function showMessage(el, text, kind) {
    if (!el) return;
    el.textContent = text || '';
    el.className = 'message' + (kind ? ' message--' + kind : '');
    el.hidden = !text;
  }

  /** 버튼을 처리 중 상태로 바꾸거나 원래 문구로 되돌립니다. */
  function setBusy(button, busy, busyText) {
    if (!button) return;
    if (busy) {
      if (!button.dataset.label) button.dataset.label = button.textContent;
      button.textContent = busyText || '처리 중...';
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
    } else {
      if (button.dataset.label) button.textContent = button.dataset.label;
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  }

  /** ISO 시각을 사용자 로컬 시간의 보기 좋은 문자열로 바꿉니다. */
  function formatDateTime(value) {
    if (!value) return '-';
    var d = new Date(value);
    if (isNaN(d.getTime())) return String(value);
    return d.toLocaleString('ko-KR', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  /** 'YYYY-MM-DD' 또는 ISO 문자열을 'M/D' 로 바꿉니다 (로컬 날짜 기준). */
  function formatDay(value) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''));
    var d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(value);
    if (isNaN(d.getTime())) return String(value || '');
    return (d.getMonth() + 1) + '/' + d.getDate();
  }

  function formatNumber(n) {
    return Number(n || 0).toLocaleString('ko-KR');
  }

  /** User-Agent 문자열을 기기 종류 문구로 요약합니다. */
  function deviceLabel(ua) {
    if (!ua) return '알 수 없음';
    if (/bot|crawl|spider|slurp/i.test(ua)) return '봇';
    if (/iPad|Tablet|PlayBook|Silk/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) return '태블릿';
    if (/Mobi|iPhone|Android|Windows Phone/i.test(ua)) return '모바일';
    return '데스크톱';
  }

  /** 유입 경로를 호스트 이름 중심으로 짧게 보여 줍니다. */
  function referrerLabel(ref) {
    if (!ref) return '직접 방문';
    try {
      return new URL(ref).hostname || ref;
    } catch (e) {
      return ref;
    }
  }

  /** 카드 공개 주소 (절대 URL). */
  function cardUrl(slug) {
    return global.location.origin + '/card.html?slug=' + encodeURIComponent(slug);
  }

  /** 클립보드에 텍스트를 복사합니다. 보안 컨텍스트가 아니면 execCommand 로 대체합니다. */
  function copyText(text) {
    if (global.navigator.clipboard && global.isSecureContext) {
      return global.navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try {
        ok = document.execCommand('copy');
      } catch (e) {
        ok = false;
      }
      document.body.removeChild(ta);
      if (ok) resolve();
      else reject(new Error('copy failed'));
    });
  }

  /**
   * 눈 장식. 장식용이므로 aria-hidden 이고, 동작 줄이기 설정이면 아무것도 만들지 않습니다.
   * count: 눈송이 개수
   */
  function initSnow(count) {
    if (global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var layer = document.createElement('div');
    layer.className = 'snow-layer';
    layer.setAttribute('aria-hidden', 'true');
    for (var i = 0; i < count; i++) {
      var flake = document.createElement('span');
      var size = 4 + Math.random() * 5;
      flake.className = 'flake';
      flake.style.left = (Math.random() * 100).toFixed(1) + '%';
      flake.style.width = size.toFixed(1) + 'px';
      flake.style.height = size.toFixed(1) + 'px';
      flake.style.animationDuration = (10 + Math.random() * 10).toFixed(1) + 's';
      flake.style.animationDelay = (-Math.random() * 20).toFixed(1) + 's';
      layer.appendChild(flake);
    }
    document.body.insertBefore(layer, document.body.firstChild);
  }

  global.MyCard = {
    api: api,
    ApiError: ApiError,
    showMessage: showMessage,
    setBusy: setBusy,
    formatDateTime: formatDateTime,
    formatDay: formatDay,
    formatNumber: formatNumber,
    deviceLabel: deviceLabel,
    referrerLabel: referrerLabel,
    cardUrl: cardUrl,
    copyText: copyText,
    initSnow: initSnow
  };
})(window);
