// HTML injetado no index.html do Jellyfin Web servido por /web.
//
// Temas: os três temas do DriveFlin ficam em public/assets/themes/driveflin-themes.css
// e são escolhidos pelo atributo html[data-df-theme]. "padrao" = Jellyfin original.
// Ordem de escolha: preferência do aparelho (localStorage) > padrão do servidor (/setup).

export const THEMES = [
  { id: "orbita", name: "Órbita", desc: "Azul-noite e ciano (padrão DriveFlin)", swatch: "linear-gradient(135deg,#00d2ff,#7c3aed)" },
  { id: "projetor", name: "Projetor", desc: "Âmbar quente de sala de cinema", swatch: "linear-gradient(135deg,#ffb45a,#c2410c)" },
  { id: "aurora", name: "Aurora OLED", desc: "Preto puro e verde-aurora", swatch: "linear-gradient(135deg,#34e0a1,#1bc4c9)" },
  { id: "padrao", name: "Jellyfin original", desc: "Sem tema do DriveFlin", swatch: "#00a4dc" },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];
export const DEFAULT_THEME: ThemeId = "orbita";

export function isThemeId(v: unknown): v is ThemeId {
  return typeof v === "string" && THEMES.some((t) => t.id === v);
}

export function buildInjectScript(serverDefault: string): string {
  const def = isThemeId(serverDefault) ? serverDefault : DEFAULT_THEME;
  // JSON.stringify + troca de "<" impede fechar o <script> com dados.
  const themesJson = JSON.stringify(THEMES.map((t) => ({ id: t.id, name: t.name, desc: t.desc, swatch: t.swatch }))).replace(/</g, "\\u003c");
  return `
<link rel="stylesheet" href="/assets/themes/driveflin-themes.css?v=7">
<link rel="icon" type="image/svg+xml" href="/assets/brand/favicon.svg">
<link rel="apple-touch-icon" href="/assets/brand/touchicon.png">
<script>
(function () {
  var KEY = 'driveflin-theme';
  var THEMES = ${themesJson};
  var SERVER_DEFAULT = ${JSON.stringify(def)};
  function valid(id) { for (var i = 0; i < THEMES.length; i++) if (THEMES[i].id === id) return true; return false; }
  function current() {
    var saved = null;
    try { saved = localStorage.getItem(KEY); } catch (e) {}
    return valid(saved) ? saved : SERVER_DEFAULT;
  }
  function apply(id) { document.documentElement.setAttribute('data-df-theme', id); }
  apply(current());

  function choose(id) {
    if (!valid(id)) return;
    try { localStorage.setItem(KEY, id); } catch (e) {}
    apply(id);
    renderMenu();
  }

  var menu = null;
  function renderMenu() {
    if (!menu) return;
    var cur = current();
    var html = '<div class="df-theme-title">Tema do DriveFlin</div>';
    for (var i = 0; i < THEMES.length; i++) {
      var t = THEMES[i];
      html += '<button type="button" role="menuitemradio" data-id="' + t.id + '" aria-checked="' + (t.id === cur) + '" title="' + t.desc + '">' +
        '<span class="df-swatch" style="background:' + t.swatch + '"></span><span>' + t.name + '</span><span class="df-check">&#10003;</span></button>';
    }
    menu.innerHTML = html;
  }
  function isOpen() { return !!menu && !menu.hidden; }
  function items() { return menu ? Array.prototype.slice.call(menu.querySelectorAll('button[data-id]')) : []; }
  function focusItem(list, idx) {
    if (!list.length) return;
    var n = ((idx % list.length) + list.length) % list.length;
    for (var i = 0; i < list.length; i++) list[i].setAttribute('tabindex', i === n ? '0' : '-1');
    list[n].focus();
  }
  function closeMenu(restoreFocus) {
    if (!menu) return;
    menu.hidden = true;
    var btn = document.getElementById('dfThemeButton');
    if (btn) {
      btn.setAttribute('aria-expanded', 'false');
      if (restoreFocus) btn.focus();
    }
  }
  // where: 'checked' (padrão), 'first' ou 'last'
  function openMenu(anchor, where) {
    if (!menu) {
      menu = document.createElement('div');
      menu.id = 'dfThemeMenu';
      menu.setAttribute('role', 'menu');
      menu.setAttribute('aria-label', 'Tema do DriveFlin');
      menu.hidden = true;
      menu.addEventListener('click', function (ev) {
        var b = ev.target.closest('button[data-id]');
        if (b) { choose(b.getAttribute('data-id')); closeMenu(true); }
      });
      menu.addEventListener('keydown', function (ev) {
        var list = items();
        var idx = list.indexOf(document.activeElement);
        switch (ev.key) {
          case 'ArrowDown': ev.preventDefault(); focusItem(list, idx + 1); break;
          case 'ArrowUp': ev.preventDefault(); focusItem(list, idx < 0 ? list.length - 1 : idx - 1); break;
          case 'Home': ev.preventDefault(); focusItem(list, 0); break;
          case 'End': ev.preventDefault(); focusItem(list, list.length - 1); break;
          case 'Escape': ev.preventDefault(); ev.stopPropagation(); closeMenu(true); break;
          // Devolve o foco ao botão; o Tab segue dali para o próximo controle do cabeçalho.
          case 'Tab': closeMenu(true); break;
        }
      });
      document.body.appendChild(menu);
      document.addEventListener('click', function (ev) {
        if (isOpen() && !menu.contains(ev.target) && !ev.target.closest('#dfThemeButton')) closeMenu(false);
      }, true);
      document.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape' && isOpen()) closeMenu(menu.contains(document.activeElement));
      });
    }
    renderMenu();
    var r = anchor.getBoundingClientRect();
    menu.hidden = false;
    anchor.setAttribute('aria-expanded', 'true');
    var w = menu.offsetWidth;
    menu.style.top = Math.round(r.bottom + 6) + 'px';
    menu.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, Math.round(r.right - w))) + 'px';
    var list = items();
    var idx = 0;
    if (where === 'last') idx = list.length - 1;
    else if (where !== 'first') {
      for (var i = 0; i < list.length; i++) if (list[i].getAttribute('aria-checked') === 'true') idx = i;
    }
    focusItem(list, idx);
  }

  // Jellyfin 10.11 usa a barra nova (React/MUI); a .skinHeader antiga fica oculta.
  // Procura primeiro a barra MUI visível e cai na antiga se for a única visível.
  function findContainer() {
    var bar = document.querySelector('.MuiAppBar-root');
    if (bar) {
      var btns = bar.querySelectorAll('button');
      for (var i = 0; i < btns.length; i++) {
        if (btns[i].id !== 'dfThemeButton' && btns[i].getBoundingClientRect().width > 0) return btns[i].parentElement;
      }
    }
    var legacy = document.querySelector('.skinHeader .headerRight');
    if (legacy && legacy.getBoundingClientRect().width > 0) return legacy;
    return null;
  }

  function addButton() {
    var target = findContainer();
    if (!target) return;
    var btn = document.getElementById('dfThemeButton');
    if (btn && btn.parentElement === target) return;
    if (!btn) {
      btn = document.createElement('button');
      btn.id = 'dfThemeButton';
      btn.type = 'button';
      btn.className = 'df-theme-btn';
      btn.title = 'Tema do DriveFlin';
      btn.setAttribute('aria-label', 'Tema do DriveFlin');
      btn.setAttribute('aria-haspopup', 'menu');
      btn.setAttribute('aria-expanded', 'false');
      btn.setAttribute('aria-controls', 'dfThemeMenu');
      // SVG próprio: independe da fonte de ícones do Jellyfin (que muda entre versões).
      btn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="13.5" cy="6.5" r="1.2" fill="currentColor"/><circle cx="17.5" cy="10.5" r="1.2" fill="currentColor"/><circle cx="8.5" cy="7.5" r="1.2" fill="currentColor"/><circle cx="6.5" cy="12.5" r="1.2" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.93 0 1.65-.75 1.65-1.69 0-.44-.18-.84-.44-1.13-.29-.29-.44-.65-.44-1.13a1.64 1.64 0 0 1 1.67-1.67h2c3.05 0 5.56-2.5 5.56-5.55C21.97 6.01 17.46 2 12 2"/></svg>';
      btn.addEventListener('click', function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        if (isOpen()) closeMenu(false); else openMenu(btn, 'checked');
      });
      btn.addEventListener('keydown', function (ev) {
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
          ev.preventDefault();
          openMenu(btn, ev.key === 'ArrowDown' ? 'first' : 'last');
        }
      });
    }
    target.insertBefore(btn, target.firstChild);
  }

  var pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; addButton(); }, 250);
  }
  function start() {
    addButton();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();

(function () {
  var KEY = 'driveflin-alt-player-session';
  function detailItemId() {
    var hash = window.location.hash || '';
    if (hash.split('?')[0] !== '#/details') return '';
    var query = hash.indexOf('?') >= 0 ? hash.slice(hash.indexOf('?') + 1) : '';
    try { return new URLSearchParams(query).get('id') || ''; } catch (e) { return ''; }
  }
  function addPlayerButton() {
    var itemId = detailItemId();
    var button = document.getElementById('dfAltPlayerButton');
    if (!itemId) {
      if (button) button.remove();
      return;
    }
    if (button) return;
    button = document.createElement('button');
    button.id = 'dfAltPlayerButton';
    button.type = 'button';
    button.textContent = 'Player alternativo';
    button.setAttribute('aria-label', 'Player alternativo');
    button.style.cssText = 'position:fixed;right:18px;bottom:18px;z-index:10000;border:0;border-radius:999px;padding:12px 18px;background:#00c7e8;color:#06101c;font:600 14px system-ui;box-shadow:0 4px 18px #0008;cursor:pointer';
    button.addEventListener('click', function () {
      var api = window.ApiClient;
      var token = api && typeof api.accessToken === 'function' ? api.accessToken() : '';
      var currentItemId = detailItemId();
      if (!currentItemId || !token) {
        window.alert('Não consegui ler a sessão de reprodução. Entre novamente e tente outra vez.');
        return;
      }
      try {
        sessionStorage.setItem(KEY, JSON.stringify({ itemId: currentItemId, token: token, returnUrl: window.location.href }));
        window.location.href = '/player-test.html';
      } catch (e) {
        window.alert('Não foi possível preparar o player alternativo neste navegador.');
      }
    });
    document.body.appendChild(button);
  }
  var pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; addPlayerButton(); }, 250);
  }
  function start() {
    addPlayerButton();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    window.addEventListener('hashchange', schedule);
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();

(function () {
  var itemState = Object.create(null);
  var itemRequests = Object.create(null);
  var bypassMainClick = false;
  var handlingMainClick = false;
  function detailItemId() {
    var hash = window.location.hash || '';
    if (hash.split('?')[0] !== '#/details') return '';
    var query = hash.indexOf('?') >= 0 ? hash.slice(hash.indexOf('?') + 1) : '';
    try { return new URLSearchParams(query).get('id') || ''; } catch (e) { return ''; }
  }
  function accessToken() {
    var api = window.ApiClient;
    return api && typeof api.accessToken === 'function' ? api.accessToken() : '';
  }
  function loadItemState(itemId) {
    if (itemState[itemId]) return Promise.resolve(itemState[itemId]);
    if (itemRequests[itemId]) return itemRequests[itemId];
    var token = accessToken();
    if (!token) return Promise.resolve(null);
    var headers = { 'X-Emby-Token': token };
    var playbackInfo = fetch('/Items/' + encodeURIComponent(itemId) + '/PlaybackInfo', { headers: headers })
      .then(function (response) { return response.ok ? response.json() : null; })
      .catch(function () { return null; });
    var itemInfo = fetch('/Items/' + encodeURIComponent(itemId), { headers: headers })
      .then(function (response) { return response.ok ? response.json() : null; })
      .catch(function () { return null; });
    itemRequests[itemId] = Promise.all([playbackInfo, itemInfo]).then(function (results) {
      var sources = results[0] && Array.isArray(results[0].MediaSources) ? results[0].MediaSources : [];
      var isStoatHls = sources.some(function (source) {
        var protocol = String(source.TranscodingSubProtocol || '').toLowerCase();
        var url = String(source.TranscodingUrl || source.Path || '');
        return protocol === 'hls' && /\\.m3u8(?:[?#]|$)/i.test(url);
      });
      var userData = results[1] && results[1].UserData ? results[1].UserData : {};
      var state = {
        ready: true,
        isStoatHls: isStoatHls,
        resumeTicks: Math.max(0, Number(userData.PlaybackPositionTicks) || 0),
      };
      itemState[itemId] = state;
      return state;
    }).catch(function () {
      itemState[itemId] = { ready: true, isStoatHls: false, resumeTicks: 0 };
      return itemState[itemId];
    }).finally(function () { delete itemRequests[itemId]; });
    return itemRequests[itemId];
  }
  function openAlternatePlayer(itemId, resumeTicks) {
    var token = accessToken();
    if (!itemId || !token) return;
    try {
      sessionStorage.setItem('driveflin-alt-player-session', JSON.stringify({
        itemId: itemId,
        token: token,
        returnUrl: window.location.href,
        startPositionTicks: Math.max(0, Number(resumeTicks) || 0),
      }));
      window.location.href = '/player-test.html';
    } catch (e) {
      window.alert('Não foi possível abrir o player neste navegador.');
    }
  }
  function hideStoatSourceChoices() {
    var root = document.querySelector('.itemDetailPage') || document.querySelector('#itemDetailPage');
    if (!root) return;
    function labelText(value) {
      return String(value || '').trim().toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g, '');
    }
    var leaves = Array.prototype.slice.call(root.querySelectorAll('*')).filter(function (element) {
      return element.children.length === 0;
    });
    var videoLabels = leaves.filter(function (element) { return labelText(element.textContent) === 'video'; });
    var audioLabels = leaves.filter(function (element) { return labelText(element.textContent) === 'audio'; });
    for (var i = 0; i < videoLabels.length; i++) {
      for (var j = 0; j < audioLabels.length; j++) {
        var panel = videoLabels[i].parentElement;
        while (panel && panel !== root) {
          if (panel.contains(audioLabels[j])) {
            var controls = panel.querySelectorAll('select, .emby-select-withcolor, [role="combobox"]');
            var height = panel.getBoundingClientRect().height;
            if (controls.length >= 2 && height > 0 && height <= 180) {
              panel.style.display = 'none';
              return;
            }
          }
          panel = panel.parentElement;
        }
      }
    }
  }
  function refreshPlayerButton(itemId) {
    var button = document.getElementById('dfAltPlayerButton');
    if (!itemId || !button) {
      if (button && !itemId) button.remove();
      return;
    }
    button.style.display = 'none';
    loadItemState(itemId).then(function (state) {
      if (detailItemId() !== itemId || !state || !state.isStoatHls) return;
      var currentButton = document.getElementById('dfAltPlayerButton');
      if (!currentButton) return;
      currentButton.textContent = 'Player alternativo';
      currentButton.setAttribute('aria-label', 'Player alternativo');
      currentButton.style.display = '';
      hideStoatSourceChoices();
    });
  }
  function scheduleRefresh() {
    var itemId = detailItemId();
    if (!itemId) {
      var button = document.getElementById('dfAltPlayerButton');
      if (button) button.remove();
      return;
    }
    refreshPlayerButton(itemId);
  }
  document.addEventListener('click', function (event) {
    if (bypassMainClick || handlingMainClick || !event.target || !event.target.closest) return;
    var button = event.target.closest('button');
    if (!button) return;
    var labels = [button.getAttribute('aria-label'), button.title, button.innerText, button.textContent]
      .filter(Boolean).join(' ').replace(/\\s+/g, ' ').trim();
    if (!/\\b(reproduzir|retomar)\\b/i.test(labels)) return;
    var itemId = detailItemId();
    if (!itemId) return;
    var state = itemState[itemId];
    if (state && state.ready && !state.isStoatHls) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.stopImmediatePropagation) event.stopImmediatePropagation();
    handlingMainClick = true;
    loadItemState(itemId).then(function (loadedState) {
      handlingMainClick = false;
      if (detailItemId() !== itemId) return;
      if (loadedState && loadedState.isStoatHls) {
        var isResume = /\\bretomar\\b/i.test(labels);
        openAlternatePlayer(itemId, isResume ? loadedState.resumeTicks : 0);
      } else if (button.isConnected) {
        bypassMainClick = true;
        button.click();
        bypassMainClick = false;
      }
    }).catch(function () {
      handlingMainClick = false;
      if (button.isConnected) {
        bypassMainClick = true;
        button.click();
        bypassMainClick = false;
      }
    });
  }, true);
  var refreshPending = false;
  function schedule() {
    if (refreshPending) return;
    refreshPending = true;
    setTimeout(function () { refreshPending = false; scheduleRefresh(); }, 250);
  }
  function start() {
    scheduleRefresh();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    window.addEventListener('hashchange', schedule);
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();

(function () {
  var origDateParse = Date.parse;
  Date.parse = function (str) {
    if (!str || str === 'undefined' || str === 'null') return Date.now();
    var val = origDateParse.apply(this, arguments);
    return isNaN(val) ? Date.now() : val;
  };
})();

window.addEventListener('load', function () {
  setInterval(function () {
    var header = document.querySelector('.formDialogHeader');
    if (header && header.textContent.indexOf('Imagens') !== -1 && !document.querySelector('#customUrlUploader')) {
      var btn = document.createElement('button');
      btn.id = 'customUrlUploader';
      btn.className = 'emby-button raised-accent';
      btn.style.margin = '10px';
      btn.textContent = 'Upload por URL (DriveFlin)';
      btn.onclick = async function () {
        var url = prompt('Digite a URL da imagem:');
        if (!url) return;
        var match = window.location.hash.match(/id=([a-f0-9]+)/i) || window.location.hash.match(/\\/([a-f0-9]{32})/i);
        var itemId = match ? match[1] : null;
        if (itemId) {
          var res = await fetch('/Items/' + itemId + '/RemoteImages/Download?ImageUrl=' + encodeURIComponent(url) + '&Type=Primary', {
            method: 'POST',
            headers: { 'X-Emby-Token': window.ApiClient.accessToken() }
          });
          if (res.ok) {
            alert('Imagem atualizada com sucesso!');
            window.location.reload();
          } else {
            alert('Erro: ' + res.status);
          }
        } else {
          alert('Não foi possível determinar o Item ID da URL.');
        }
      };
      var content = document.querySelector('.formDialogContent');
      if (content) content.insertBefore(btn, content.firstChild);
    }
  }, 1000);
});
</script>
`;
}
