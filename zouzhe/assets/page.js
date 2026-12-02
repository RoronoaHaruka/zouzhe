(function () {
  'use strict';
  // Every click, note and pasted image is saved as you go: on the court server when it is
  // reachable, and always mirrored to this device. Nothing is delivered until the one submit.
  var C = JSON.parse(document.getElementById('zz-config').textContent);
  var T = C.strings, API = C.api, LS = 'zouzhe:' + C.slug, MAXIMG = 6;
  var mode = 'local';            // 'server' when the court answers, else 'local' (file:// or static hosting)
  var page = { from: C.agent, reply: null };
  var notes = { sections: {}, final: {}, receipts: [] };
  var dirty = {};                // section ids saved locally but not yet on the server
  var lb = document.getElementById('lb'), lbi = lb.querySelector('img');

  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function fmt(s, o) { return s.replace(/\{(\w+)\}/g, function (_, k) { return o[k]; }); }
  function hm(iso) { var d = new Date(iso); return d.getHours() + ':' + String(d.getMinutes()).padStart(2, '0'); }
  function entry(id) { return id === '__final' ? (notes.final = notes.final || {}) : (notes.sections[id] = notes.sections[id] || {}); }
  function norm(n) { n = n || {}; n.sections = n.sections || {}; n.final = n.final || {}; n.receipts = n.receipts || []; return n; }

  function readLocal() { try { var v = JSON.parse(localStorage.getItem(LS)); return v && v.notes ? v : null; } catch (e) { return null; } }
  function writeLocal() { try { localStorage.setItem(LS, JSON.stringify({ notes: notes, dirty: dirty })); return true; } catch (e) { return false; } }

  function call(method, path, body, type) {
    var opt = { method: method, headers: {}, credentials: 'same-origin' };
    if (body !== undefined) {
      opt.headers['Content-Type'] = type || 'application/json';
      opt.body = type ? body : JSON.stringify(body);
    }
    return fetch(API + path, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) { j.status = r.status; throw j; } return j; });
    });
  }

  function show(src) { lbi.src = src; lb.classList.add('on'); lb.scrollTop = 0; }
  lb.onclick = function () { lb.classList.remove('on'); lbi.removeAttribute('src'); };
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') lb.onclick(); });
  $$('figure img').forEach(function (i) { i.onclick = function () { show(i.src); }; });

  function boxes() {
    return $$('section[data-id]').map(function (el) { return { id: el.dataset.id, el: el }; })
      .concat([{ id: '__final', el: document.getElementById('final') }]);
  }
  function touched(n) { return !!(n && (n.verdict || n.note || (n.images || []).length)); }

  function paint() {
    var done = 0;
    boxes().forEach(function (b) {
      var n = entry(b.id), ta = b.el.querySelector('textarea');
      $$('.btn', b.el).forEach(function (x) { x.classList.toggle('on', !!n.verdict && x.dataset.v === n.verdict); });
      if (document.activeElement !== ta) ta.value = n.note || '';
      var strip = b.el.querySelector('.strip'); strip.innerHTML = '';
      (n.images || []).forEach(function (src, k) {
        var th = document.createElement('div'); th.className = 'th';
        th.innerHTML = '<img alt=""><button type="button"></button>';
        th.firstChild.src = src; th.firstChild.onclick = function () { show(src); };
        var x = th.lastChild; x.textContent = '×'; x.setAttribute('aria-label', T.remove);
        x.onclick = function () { var c = entry(b.id); c.images = (c.images || []).filter(function (_, j) { return j !== k; }); save(b.id); };
        strip.appendChild(th);
      });
      if (b.id !== '__final' && touched(n)) done++;
      var a = document.querySelector('nav a[data-id="' + b.id + '"]');
      if (a) a.classList.toggle('got', touched(n));
    });
    document.getElementById('prog').textContent = fmt(T.progress, { done: done, total: C.sections });
    var ds = document.getElementById('dsaved'), rc = document.getElementById('receipt');
    var last = notes.receipts[notes.receipts.length - 1];
    if (last && !ds.dataset.busy) {
      ds.textContent = fmt(T.submitted_to, { agent: last.to, time: hm(last.at), n: last.n });
      rc.innerHTML = ''; var a = document.createElement('a');
      a.href = API + 'receipt/' + last.n; a.target = '_blank'; a.rel = 'noopener'; a.textContent = T.receipt; rc.appendChild(a);
    }
  }

  function say(id, t) {
    var el = id === '__final' ? document.getElementById('final') : document.querySelector('section[data-id="' + id + '"]');
    var s = el.querySelector('.saved'); if (s) s.textContent = t;
  }

  function push(id) {
    var cur = entry(id);
    var sent = JSON.stringify(cur);
    return call('PUT', 'notes/' + encodeURIComponent(id), cur).then(function (j) {
      // This device's edits are the truth while the page is open: never overwrite local
      // sections with a server snapshot (an older response can arrive after a newer edit).
      if (JSON.stringify(entry(id)) === sent) delete dirty[id];   // edited again meanwhile: stays dirty
      var n = norm(j.notes); notes.receipts = n.receipts; notes.submitted_at = n.submitted_at;
      writeLocal(); return true;
    });
  }

  function save(id) {
    var cur = entry(id); cur.at = new Date().toISOString();
    dirty[id] = 1; writeLocal();
    say(id, T.saving);
    if (mode !== 'server') { delete dirty[id]; writeLocal(); say(id, T.saved_local); paint(); return; }
    push(id).then(function () { say(id, T.saved_local); paint(); }, function () { say(id, T.offline); paint(); });
  }

  function flush() {
    if (mode !== 'server') return;
    Object.keys(dirty).forEach(function (id) { push(id).then(function () { say(id, T.saved_local); paint(); }, function () {}); });
  }
  window.addEventListener('online', flush);
  setInterval(function () { if (Object.keys(dirty).length) flush(); }, 8000);

  boxes().forEach(function (b) {
    $$('.btn', b.el).forEach(function (x) {
      x.onclick = function () { var c = entry(b.id); c.verdict = c.verdict === x.dataset.v ? '' : x.dataset.v; save(b.id); };
    });
    var ta = b.el.querySelector('textarea'), t;
    ta.oninput = function () { clearTimeout(t); entry(b.id).note = ta.value; dirty[b.id] = 1; writeLocal(); t = setTimeout(function () { save(b.id); }, 600); };
    ta.onblur = function () { if (dirty[b.id]) { clearTimeout(t); save(b.id); } };
    wirePaste(b, ta);
  });
  window.addEventListener('pagehide', function () { writeLocal(); });

  // ---- pasted / picked images ----
  function shrink(file) {
    return new Promise(function (ok) {
      if (file.size <= 1.5 * 1024 * 1024 || !/^image\/(png|jpeg|webp)$/.test(file.type)) return ok(file);
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () {
        var k = Math.min(1, 2000 / Math.max(im.naturalWidth, im.naturalHeight));
        var c = document.createElement('canvas'); c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
        c.getContext('2d').drawImage(im, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
        c.toBlob(function (bl) { ok(bl || file); }, 'image/jpeg', 0.9);
      };
      im.onerror = function () { URL.revokeObjectURL(url); ok(file); };
      im.src = url;
    });
  }
  function asDataURL(blob) {
    return new Promise(function (ok, no) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = no; r.readAsDataURL(blob); });
  }
  function addImages(id, files) {
    var cur = entry(id); cur.images = cur.images || [];
    files = files.filter(function (f) { return /^image\//.test(f.type); });
    if (!files.length) return;
    if (cur.images.length + files.length > MAXIMG) { say(id, fmt(T.paste_full, { n: MAXIMG })); files = files.slice(0, MAXIMG - cur.images.length); }
    say(id, T.saving);
    Promise.all(files.map(function (f) {
      return shrink(f).then(function (bl) {
        if (mode === 'server') return call('POST', 'paste', bl, bl.type || 'application/octet-stream').then(function (j) { return j.url; });
        return asDataURL(bl);
      });
    })).then(function (urls) { var c = entry(id); c.images = (c.images || []).concat(urls).slice(0, MAXIMG); save(id); },
      function () { say(id, T.paste_failed); });
  }
  function wirePaste(b, ta) {
    var box = ta.parentNode, pin = b.el.querySelector('.pin'), pick = document.createElement('input');
    pick.type = 'file'; pick.accept = 'image/*'; pick.multiple = true; pick.hidden = true; box.appendChild(pick);
    pin.onclick = function () { pick.click(); };
    pick.onchange = function () { addImages(b.id, Array.prototype.slice.call(pick.files)); pick.value = ''; };
    ta.addEventListener('paste', function (e) {
      var fs = Array.prototype.slice.call((e.clipboardData && e.clipboardData.files) || []);
      if (fs.length) { e.preventDefault(); addImages(b.id, fs); }
    });
    ta.addEventListener('dragover', function (e) { e.preventDefault(); box.classList.add('over'); });
    ta.addEventListener('dragleave', function () { box.classList.remove('over'); });
    ta.addEventListener('drop', function (e) { e.preventDefault(); box.classList.remove('over'); addImages(b.id, Array.prototype.slice.call(e.dataTransfer.files || [])); });
  }

  // ---- the one submit (朕知道了) ----
  var send = document.getElementById('dbtn'), ds = document.getElementById('dsaved');
  function exportJSON(msg) {
    var name = 'zouzhe-' + C.slug + '.json';
    var payload = { zouzhe: 1, event: 'exported', slug: C.slug, title: C.title, exported_at: new Date().toISOString(), notes: notes };
    var a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 1)], { type: 'application/json' }));
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
    return fmt(msg, { file: name });
  }
  send.onclick = function () {
    send.disabled = true; ds.dataset.busy = '1'; ds.textContent = T.submitting;
    var fin = entry('__final'); fin.note = document.getElementById('dnote').value; writeLocal();
    var end = function (t) { delete ds.dataset.busy; send.disabled = false; paint(); if (t) ds.textContent = t; };
    if (mode !== 'server') return end(exportJSON(C.agent ? T.exported : T.no_sender_export));
    Promise.all(Object.keys(dirty).filter(function (k) { return k !== '__final'; }).map(push)).then(function () {
      return call('POST', 'submit', { final_note: fin.note });
    }).then(function (j) { notes = norm(j.notes); dirty = {}; writeLocal(); end(''); },
      function (j) { end(j && j.status === 409 ? exportJSON(T.no_sender_export) : T.submit_failed); });
  };

  // ---- restore: server first, then anything this device still owes it ----
  var saved = readLocal();
  call('GET', 'notes').then(function (j) {
    if (!j || j.zouzhe !== 1) throw new Error('not a zouzhe court');
    mode = 'server'; page = j.page; notes = norm(j.notes);
    if (saved && saved.dirty) {
      Object.keys(saved.dirty).forEach(function (id) {
        var mine = id === '__final' ? saved.notes.final : saved.notes.sections[id];
        if (mine) { if (id === '__final') notes.final = mine; else notes.sections[id] = mine; dirty[id] = 1; }
      });
      flush();
    }
    writeLocal(); paint();
  }).catch(function () {
    mode = 'local'; if (saved) { notes = norm(saved.notes); } paint();
  });
})();
