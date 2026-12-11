/*
 * 주인 전용 대시보드: 통계, 방문 기록, 메시지 관리, 카드 편집, 공개 URL 복사, 로그아웃.
 * 사용자 값은 모두 textContent 로만 넣습니다.
 */
(function () {
  'use strict';

  var MyCard = window.MyCard;
  var api = MyCard.api;
  var PAGE_SIZE = 50;
  var BAR_MAX_PX = 150;
  var BODY_MAX = 2000;

  function $(id) {
    return document.getElementById(id);
  }

  var els = {
    pageMessage: $('page-message'),
    ownerEmail: $('owner-email'),
    logout: $('logout-btn'),
    publicUrl: $('public-url'),
    copyBtn: $('copy-btn'),
    copyMsg: $('copy-message'),
    statTotal: $('stat-total'),
    statUnique: $('stat-unique'),
    statNew: $('stat-new'),
    statUnread: $('stat-unread'),
    chart: $('chart'),
    chartEmpty: $('chart-empty'),
    visitsBody: $('visits-body'),
    visitsCount: $('visits-count'),
    visitsEmpty: $('visits-empty'),
    visitsMore: $('visits-more'),
    unreadOnly: $('unread-only'),
    messagesList: $('messages-list'),
    messagesEmpty: $('messages-empty'),
    messagesMore: $('messages-more'),
    messagesTitle: $('messages-title'),
    cardForm: $('card-form'),
    cardTitle: $('card-title-input'),
    cardBody: $('card-body-input'),
    cardBodyCount: $('card-body-count'),
    cardSig: $('card-sig-input'),
    cardSave: $('card-save'),
    cardMsg: $('card-message'),
    cardUpdated: $('card-updated')
  };

  var state = {
    range: '7d',
    slug: '',
    statsToken: 0,
    visitsToken: 0,
    visitsOffset: 0,
    visitsTotal: 0,
    messagesToken: 0,
    messagesOffset: 0,
    messagesTotal: 0
  };

  function fmt(n) {
    return MyCard.formatNumber(n);
  }

  function showPageError(err) {
    MyCard.showMessage(els.pageMessage, err && err.message ? err.message : '문제가 발생했습니다.', 'error');
  }

  /* ---------- 통계 ---------- */

  function renderStats(s) {
    els.statTotal.textContent = fmt(s.total_visits);
    els.statUnique.textContent = fmt(s.unique_visitors);
    els.statNew.textContent = fmt(s.new_messages);
    els.statUnread.textContent = fmt(s.unread_messages);
  }

  function renderChart(daily) {
    var items = Array.isArray(daily) ? daily : [];
    els.chart.textContent = '';
    els.chartEmpty.hidden = items.length > 0;
    if (!items.length) return;

    var max = 0;
    items.forEach(function (d) {
      max = Math.max(max, Number(d.visits) || 0);
    });

    items.forEach(function (d) {
      var visits = Number(d.visits) || 0;
      var li = document.createElement('li');
      li.className = 'bar-item';
      li.title = d.date + ' · 방문 ' + fmt(visits) + ' · 고유 방문자 ' + fmt(d.unique_visitors);

      var value = document.createElement('span');
      value.className = 'bar-value';
      value.textContent = fmt(visits);

      var track = document.createElement('div');
      track.className = 'bar-track';

      var bar = document.createElement('div');
      bar.className = 'bar';
      var px = max > 0 ? Math.round((visits / max) * BAR_MAX_PX) : 0;
      bar.style.height = Math.max(3, px) + 'px';
      track.appendChild(bar);

      var label = document.createElement('span');
      label.className = 'bar-label';
      label.textContent = MyCard.formatDay(d.date);

      li.appendChild(value);
      li.appendChild(track);
      li.appendChild(label);
      els.chart.appendChild(li);
    });
  }

  function loadStats() {
    var token = ++state.statsToken;
    return api('stats?range=' + state.range).then(function (s) {
      if (token !== state.statsToken || !s) return;
      renderStats(s);
      renderChart(s.daily);
    });
  }

  /* ---------- 방문 기록 ---------- */

  function visitRow(v) {
    var tr = document.createElement('tr');

    var time = document.createElement('td');
    time.textContent = MyCard.formatDateTime(v.created_at);

    var visitor = document.createElement('td');
    visitor.textContent = String(v.visitor_id || '').slice(0, 8) || '-';

    var ref = document.createElement('td');
    ref.textContent = MyCard.referrerLabel(v.referrer);
    if (v.referrer) ref.title = v.referrer;

    var device = document.createElement('td');
    device.textContent = MyCard.deviceLabel(v.user_agent);
    if (v.user_agent) device.title = v.user_agent;

    tr.appendChild(time);
    tr.appendChild(visitor);
    tr.appendChild(ref);
    tr.appendChild(device);
    return tr;
  }

  function loadVisits(reset) {
    if (reset) {
      state.visitsToken += 1;
      state.visitsOffset = 0;
      els.visitsBody.textContent = '';
    }
    var token = state.visitsToken;
    els.visitsMore.disabled = true;

    var query = 'visits?range=' + state.range + '&limit=' + PAGE_SIZE + '&offset=' + state.visitsOffset;
    return api(query)
      .then(function (data) {
        if (token !== state.visitsToken) return;
        var items = (data && data.items) || [];
        items.forEach(function (v) {
          els.visitsBody.appendChild(visitRow(v));
        });
        state.visitsOffset += items.length;
        state.visitsTotal = Number(data && data.total) || 0;

        els.visitsCount.textContent = state.visitsTotal
          ? '총 ' + fmt(state.visitsTotal) + '건 중 ' + fmt(state.visitsOffset) + '건 표시'
          : '총 0건';
        els.visitsEmpty.hidden = els.visitsBody.children.length > 0;
        els.visitsMore.hidden = state.visitsOffset >= state.visitsTotal || items.length === 0;
      })
      .finally(function () {
        if (token === state.visitsToken) els.visitsMore.disabled = false;
      });
  }

  /* ---------- 메시지 ---------- */

  function updateMessagesState() {
    els.messagesEmpty.hidden = els.messagesList.children.length > 0;
    els.messagesMore.hidden = state.messagesOffset >= state.messagesTotal;
  }

  function buildMessageItem(m) {
    var name = m.name || '익명';
    var li = document.createElement('li');
    li.className = 'message-item' + (m.is_read ? '' : ' is-unread');

    var head = document.createElement('div');
    head.className = 'message-item__head';

    var author = document.createElement('strong');
    author.textContent = name;

    var badge = document.createElement('span');
    badge.className = 'badge ' + (m.is_read ? 'badge--read' : 'badge--unread');
    badge.textContent = m.is_read ? '읽음' : '안 읽음';

    var time = document.createElement('time');
    time.className = 'time';
    if (m.created_at) time.setAttribute('datetime', m.created_at);
    time.textContent = MyCard.formatDateTime(m.created_at);

    head.appendChild(author);
    head.appendChild(badge);
    head.appendChild(time);

    var text = document.createElement('p');
    text.className = 'message-item__body';
    text.textContent = m.body || '';

    var actions = document.createElement('div');
    actions.className = 'message-item__actions';

    var toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn btn--ghost btn--small js-toggle';
    var toggleText = m.is_read ? '안 읽음으로 표시' : '읽음으로 표시';
    toggle.textContent = toggleText;
    toggle.setAttribute('aria-label', toggleText + ': ' + name + '님의 메시지');
    toggle.addEventListener('click', function () {
      toggleRead(m, li, toggle);
    });

    var del = document.createElement('button');
    del.type = 'button';
    del.className = 'btn btn--danger btn--small js-delete';
    del.textContent = '삭제';
    del.setAttribute('aria-label', name + '님의 메시지 삭제');
    del.addEventListener('click', function () {
      deleteMessage(m, li, del);
    });

    actions.appendChild(toggle);
    actions.appendChild(del);

    li.appendChild(head);
    li.appendChild(text);
    li.appendChild(actions);
    return li;
  }

  function loadMessages(reset) {
    if (reset) {
      state.messagesToken += 1;
      state.messagesOffset = 0;
      els.messagesList.textContent = '';
    }
    var token = state.messagesToken;
    els.messagesMore.disabled = true;

    var query = 'messages?unread_only=' + (els.unreadOnly.checked ? 'true' : 'false') +
      '&limit=' + PAGE_SIZE + '&offset=' + state.messagesOffset;
    return api(query)
      .then(function (data) {
        if (token !== state.messagesToken) return;
        var items = (data && data.items) || [];
        items.forEach(function (m) {
          els.messagesList.appendChild(buildMessageItem(m));
        });
        state.messagesOffset += items.length;
        state.messagesTotal = Number(data && data.total) || 0;
        updateMessagesState();
        if (items.length === 0) els.messagesMore.hidden = true;
      })
      .finally(function () {
        if (token === state.messagesToken) els.messagesMore.disabled = false;
      });
  }

  function toggleRead(m, li, btn) {
    btn.disabled = true;
    api('messages/' + encodeURIComponent(m.id), {
      method: 'PATCH',
      body: { is_read: !m.is_read }
    })
      .then(function (res) {
        var next = res && typeof res.is_read === 'boolean'
          ? res
          : Object.assign({}, m, { is_read: !m.is_read });

        if (els.unreadOnly.checked && next.is_read) {
          // 안 읽은 메시지만 보는 중이면 목록에서 빠집니다.
          li.remove();
          state.messagesOffset = Math.max(0, state.messagesOffset - 1);
          state.messagesTotal = Math.max(0, state.messagesTotal - 1);
          updateMessagesState();
        } else {
          var fresh = buildMessageItem(Object.assign({}, m, next));
          li.replaceWith(fresh);
          fresh.querySelector('.js-toggle').focus();
        }
        return loadStats();
      })
      .catch(function (err) {
        showPageError(err);
        btn.disabled = false;
      });
  }

  function deleteMessage(m, li, btn) {
    if (!window.confirm('이 메시지를 삭제할까요?\n삭제한 메시지는 되돌릴 수 없습니다.')) return;
    btn.disabled = true;
    api('messages/' + encodeURIComponent(m.id), { method: 'DELETE' })
      .then(function () {
        li.remove();
        state.messagesOffset = Math.max(0, state.messagesOffset - 1);
        state.messagesTotal = Math.max(0, state.messagesTotal - 1);
        updateMessagesState();
        els.messagesTitle.focus();
        return loadStats();
      })
      .catch(function (err) {
        showPageError(err);
        btn.disabled = false;
      });
  }

  /* ---------- 카드 편집 / 공개 URL ---------- */

  function updateBodyCount() {
    els.cardBodyCount.textContent = els.cardBody.value.length + '/' + BODY_MAX + '자';
  }

  function fillCard(c) {
    if (c.slug) {
      state.slug = c.slug;
      els.publicUrl.value = MyCard.cardUrl(c.slug);
    }
    els.cardTitle.value = c.title || '';
    els.cardBody.value = c.body || '';
    els.cardSig.value = c.signature || '';
    els.cardUpdated.textContent = c.updated_at ? MyCard.formatDateTime(c.updated_at) : '-';
    updateBodyCount();
  }

  function loadCard() {
    return api('card').then(function (c) {
      if (c) fillCard(c);
    });
  }

  function saveCard(e) {
    e.preventDefault();
    var title = els.cardTitle.value.trim();
    if (!title) {
      MyCard.showMessage(els.cardMsg, '제목을 입력해 주세요.', 'error');
      els.cardTitle.focus();
      return;
    }

    MyCard.setBusy(els.cardSave, true, '저장 중...');
    MyCard.showMessage(els.cardMsg, '');

    api('card', {
      method: 'PUT',
      body: {
        title: title,
        body: els.cardBody.value,
        signature: els.cardSig.value.trim()
      },
      messages: { 400: '입력한 내용을 확인해 주세요.' }
    })
      .then(function (c) {
        if (c) fillCard(c);
        MyCard.showMessage(els.cardMsg, '저장되었습니다.', 'success');
      })
      .catch(function (err) {
        MyCard.showMessage(els.cardMsg, err.message, 'error');
      })
      .then(function () {
        MyCard.setBusy(els.cardSave, false);
      });
  }

  function copyPublicUrl() {
    var url = els.publicUrl.value;
    if (!url) return;
    MyCard.copyText(url)
      .then(function () {
        MyCard.showMessage(els.copyMsg, 'URL을 복사했습니다.', 'success');
      })
      .catch(function () {
        els.publicUrl.select();
        MyCard.showMessage(els.copyMsg, '복사하지 못했습니다. 주소를 선택해 직접 복사해 주세요.', 'error');
      });
  }

  /* ---------- 로그아웃 ---------- */

  function logout() {
    els.logout.disabled = true;
    api('auth/logout', { method: 'POST' })
      .catch(function () {})
      .then(function () {
        window.location.href = 'login.html';
      });
  }

  /* ---------- 초기화 ---------- */

  function bindEvents() {
    var radios = document.querySelectorAll('input[name="range"]');
    Array.prototype.forEach.call(radios, function (radio) {
      radio.addEventListener('change', function () {
        if (!radio.checked) return;
        state.range = radio.value;
        loadStats().catch(showPageError);
        loadVisits(true).catch(showPageError);
      });
    });

    els.visitsMore.addEventListener('click', function () {
      loadVisits(false).catch(showPageError);
    });

    els.unreadOnly.addEventListener('change', function () {
      loadMessages(true).catch(showPageError);
    });

    els.messagesMore.addEventListener('click', function () {
      loadMessages(false).catch(showPageError);
    });

    els.copyBtn.addEventListener('click', copyPublicUrl);
    els.cardForm.addEventListener('submit', saveCard);
    els.cardBody.addEventListener('input', updateBodyCount);
    els.logout.addEventListener('click', logout);
  }

  function init() {
    bindEvents();

    api('auth/me')
      .then(function (me) {
        if (me && me.email) els.ownerEmail.textContent = '로그인 계정: ' + me.email;
        return Promise.all([
          loadCard(),
          loadStats(),
          loadVisits(true),
          loadMessages(true)
        ]);
      })
      .catch(showPageError);
  }

  init();
})();
