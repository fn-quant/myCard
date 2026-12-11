/*
 * 공개 카드 페이지: /api/c/{slug} 로 카드 내용을 그리고, 방문자 메시지 폼을 처리합니다.
 */
(function () {
  'use strict';

  var MyCard = window.MyCard;
  var NOT_FOUND = '카드를 찾을 수 없습니다.';
  var MAX_BODY = 200;

  var slug = (new URLSearchParams(window.location.search).get('slug') || '').trim();

  var statusEl = document.getElementById('card-status');
  var viewEl = document.getElementById('card-view');
  var titleEl = document.getElementById('card-title');
  var bodyEl = document.getElementById('card-body');
  var sigEl = document.getElementById('card-signature');
  var sectionEl = document.getElementById('message-section');
  var form = document.getElementById('message-form');
  var nameInput = document.getElementById('visitor-name');
  var bodyInput = document.getElementById('message-body');
  var websiteInput = form.querySelector('input[name="website"]');
  var counterEl = document.getElementById('body-count');
  var submitBtn = document.getElementById('message-submit');
  var resultEl = document.getElementById('message-result');

  function updateCounter() {
    counterEl.textContent = bodyInput.value.length + '/' + MAX_BODY + '자';
  }

  function render(card) {
    var title = card.title || '';
    document.title = (title || '크리스마스 카드') + ' · 크리스마스 카드';
    titleEl.textContent = title;
    bodyEl.textContent = card.body || '';
    sigEl.textContent = card.signature ? '- ' + card.signature : '';
    sigEl.hidden = !card.signature;

    MyCard.showMessage(statusEl, '');
    viewEl.hidden = false;
    sectionEl.hidden = false;
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var text = bodyInput.value.trim();

    if (!text) {
      MyCard.showMessage(resultEl, '메시지를 입력해 주세요.', 'error');
      bodyInput.focus();
      return;
    }
    if (Array.from(text).length > MAX_BODY) {
      MyCard.showMessage(resultEl, '메시지는 ' + MAX_BODY + '자 이내로 입력해 주세요.', 'error');
      bodyInput.focus();
      return;
    }

    var payload = {
      body: text,
      website: websiteInput ? websiteInput.value : ''
    };
    var name = nameInput.value.trim();
    if (name) payload.name = name;

    MyCard.setBusy(submitBtn, true, '보내는 중...');
    MyCard.showMessage(resultEl, '');

    MyCard.api('c/' + encodeURIComponent(slug) + '/messages', {
      method: 'POST',
      body: payload,
      redirectOn401: false,
      messages: {
        400: '메시지 내용을 확인해 주세요.',
        404: NOT_FOUND,
        429: '잠시 후 다시 시도해 주세요.'
      }
    })
      .then(function () {
        bodyInput.value = '';
        updateCounter();
        MyCard.showMessage(resultEl, '메시지가 전달되었습니다.', 'success');
      })
      .catch(function (err) {
        MyCard.showMessage(resultEl, err.message, 'error');
      })
      .then(function () {
        MyCard.setBusy(submitBtn, false);
      });
  });

  bodyInput.addEventListener('input', updateCounter);
  updateCounter();

  MyCard.initSnow(16);

  if (!slug) {
    MyCard.showMessage(statusEl, NOT_FOUND, 'error');
    return;
  }

  MyCard.api('c/' + encodeURIComponent(slug), {
    redirectOn401: false,
    messages: { 404: NOT_FOUND }
  })
    .then(function (card) {
      render(card || {});
    })
    .catch(function (err) {
      MyCard.showMessage(statusEl, err.message, 'error');
    });
})();
