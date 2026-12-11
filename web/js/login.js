/*
 * 로그인 / 회원가입 폼 동작.
 * - 이미 로그인된 상태면 dashboard.html 로 이동
 * - 가입 성공 시 자동 로그인을 시도하고, 실패하면 로그인 탭으로 전환
 */
(function () {
  'use strict';

  var MyCard = window.MyCard;
  var MIN_PASSWORD = 8;

  var titleEl = document.getElementById('auth-title');
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.tab'));
  var form = document.getElementById('auth-form');
  var emailInput = document.getElementById('email');
  var passwordInput = document.getElementById('password');
  var passwordHint = document.getElementById('password-hint');
  var submitBtn = document.getElementById('auth-submit');
  var msgEl = document.getElementById('form-message');

  var mode = 'login';

  function goDashboard() {
    window.location.replace('dashboard.html');
  }

  function requestLogin(email, password) {
    return MyCard.api('auth/login', {
      method: 'POST',
      body: { email: email, password: password },
      redirectOn401: false,
      messages: { 401: '이메일 또는 비밀번호가 올바르지 않습니다.' }
    });
  }

  function login(email, password) {
    return requestLogin(email, password).then(goDashboard);
  }

  function register(email, password) {
    return MyCard.api('auth/register', {
      method: 'POST',
      body: { email: email, password: password },
      redirectOn401: false,
      messages: {
        400: '이메일 또는 비밀번호 형식을 확인해 주세요.',
        409: '이미 가입된 이메일입니다.'
      }
    }).then(function () {
      // 가입 후 자동 로그인. 실패하면 로그인 탭으로 옮겨 안내합니다.
      return requestLogin(email, password).then(goDashboard, function () {
        setMode('login');
        emailInput.value = email;
        passwordInput.value = '';
        MyCard.showMessage(msgEl, '가입이 완료되었습니다. 로그인해 주세요.', 'success');
      });
    });
  }

  function setMode(next) {
    mode = next === 'register' ? 'register' : 'login';
    var isRegister = mode === 'register';

    tabs.forEach(function (tab) {
      var selected = tab.getAttribute('data-mode') === mode;
      tab.setAttribute('aria-selected', String(selected));
      tab.classList.toggle('is-active', selected);
    });

    titleEl.textContent = isRegister ? '회원가입' : '로그인';
    submitBtn.textContent = isRegister ? '가입하고 시작하기' : '로그인';
    passwordHint.hidden = !isRegister;
    passwordInput.setAttribute('autocomplete', isRegister ? 'new-password' : 'current-password');
    MyCard.showMessage(msgEl, '');

    try {
      window.history.replaceState(null, '', isRegister ? 'login.html?mode=register' : 'login.html');
    } catch (e) {
      // 주소 표시만 바뀌지 않는 환경이면 무시합니다.
    }
  }

  function showError(text) {
    MyCard.showMessage(msgEl, text, 'error');
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    MyCard.showMessage(msgEl, '');

    var email = emailInput.value.trim();
    var password = passwordInput.value;

    if (!email || !emailInput.checkValidity()) {
      showError('올바른 이메일 주소를 입력해 주세요.');
      emailInput.focus();
      return;
    }
    if (!password) {
      showError('비밀번호를 입력해 주세요.');
      passwordInput.focus();
      return;
    }
    if (mode === 'register' && password.length < MIN_PASSWORD) {
      showError('비밀번호는 ' + MIN_PASSWORD + '자 이상이어야 합니다.');
      passwordInput.focus();
      return;
    }

    MyCard.setBusy(submitBtn, true, '처리 중...');
    var request = mode === 'register' ? register(email, password) : login(email, password);
    request
      .catch(function (err) {
        showError(err.message);
      })
      .then(function () {
        MyCard.setBusy(submitBtn, false);
      });
  });

  tabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      setMode(tab.getAttribute('data-mode'));
    });
  });

  MyCard.initSnow(14);

  setMode(new URLSearchParams(window.location.search).get('mode') === 'register' ? 'register' : 'login');

  // 이미 로그인되어 있으면 대시보드로 보냅니다. 401 은 정상 흐름이므로 무시합니다.
  MyCard.api('auth/me', { redirectOn401: false })
    .then(goDashboard)
    .catch(function () {});
})();
