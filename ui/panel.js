/* 澪 · 面板前端 */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const wsPort = params.get('ws') || '8766';
  let ws = null;
  let state = { admin: false, has_pin: false, name: '澪' };

  // ---------------- Live2D
  async function bootLive2D() {
    try {
      const r = await fetch('/api/models', { cache: 'no-store' });
      const d = await r.json();
      const list = d.models || [];
      if (!list.length) return;
      const url = '/' + list[0];
      const app = new PIXI.Application({
        view: $('live2d'), transparent: true, autoStart: true,
        resizeTo: $('stage'), antialias: true,
      });
      const model = await PIXI.live2d.Live2DModel.from(url);
      app.stage.addChild(model);
      const fit = () => {
        const w = app.screen.width, h = app.screen.height;
        const s = Math.min(w / model.width, h / model.height) * 0.95;
        model.scale.set(s);
        model.x = (w - model.width * s) / 2;
        model.y = h - model.height * s;
      };
      fit();
      app.renderer.on('resize', fit);
      $('hint').classList.add('hide');
      model.on('hit', (areas) => {
        if (areas.length) model.motion('tap_body') || model.motion('Idle');
      });
      window.__model = model;
    } catch (e) {
      console.warn('Live2D 加载失败', e);
    }
  }

  // ---------------- 聊天
  function addMsg(kind, text) {
    const div = document.createElement('div');
    div.className = 'msg ' + kind;
    div.textContent = text;
    $('log').appendChild(div);
    $('log').scrollTop = $('log').scrollHeight;
    return div;
  }

  function send() {
    const box = $('input');
    const text = (box.value || '').trim();
    if (!text) return;
    box.value = '';
    box.style.height = 'auto';
    addMsg('me', text);
    fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    }).catch(() => addMsg('sys', '发送失败'));
  }

  function connect() {
    try {
      ws = new WebSocket('ws://127.0.0.1:' + wsPort);
      ws.onmessage = (ev) => {
        let m = null;
        try { m = JSON.parse(ev.data); } catch (e) { return; }
        if (m.type === 'bubble') { addMsg('her', m.text); speak(m.text); applyEmotion(m.text); }
        else if (m.type === 'status') { /* 可显示进度 */ }
        else if (m.type === 'thinking') { /* 可加动画 */ }
      };
      ws.onclose = () => setTimeout(connect, 2000);
    } catch (e) { setTimeout(connect, 3000); }
  }

  // ---------------- 弹窗
  function open(id) { $(id).classList.add('show'); }
  function close(id) { $(id).classList.remove('show'); }
  document.querySelectorAll('[data-close]').forEach((b) =>
    b.addEventListener('click', () => close(b.dataset.close)));

  // ---------------- 组件
  async function renderComponents() {
    const r = await fetch('/api/components', { cache: 'no-store' });
    const d = await r.json();
    const box = $('comp-list');
    box.innerHTML = '';
    (d.components || []).forEach((c) => {
      const el = document.createElement('div');
      el.className = 'comp' + (c.installed ? ' on' : '');
      el.innerHTML =
        '<div><b></b><small></small></div>' +
        '<div class="acts"><button class="op"></button></div>' +
        '<div class="bar"><i></i></div>';
      el.querySelector('b').textContent = c.name;
      el.querySelector('small').textContent =
        (c.installed ? '已安装 · ' : '') + (c.size || '') + ' · ' + (c.desc || '');
      const btn = el.querySelector('.op');
      btn.textContent = c.busy ? (c.progress ? c.progress + '%' : '安装中') :
        (c.installed ? '卸载' : '安装');
      btn.disabled = !!c.busy;
      el.querySelector('.bar i').style.width = (c.progress || 0) + '%';
      btn.addEventListener('click', async () => {
        const action = c.installed ? 'remove' : 'install';
        const res = await fetch('/api/components/' + action, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: c.id }),
        }).then((x) => x.json()).catch(() => ({ ok: false, error: '请求失败' }));
        if (!res.ok) addMsg('sys', res.error || res.msg || '操作失败');
        setTimeout(renderComponents, 600);
      });
      box.appendChild(el);
    });
    if ((d.components || []).some((c) => c.busy)) setTimeout(renderComponents, 1500);
  }

  // ---------------- 设置
  async function loadSettings() {
    const d = await fetch('/api/settings', { cache: 'no-store' }).then((r) => r.json());
    const s = d.settings || {};
    $('cfg-endpoint').value = s.endpoint || '';
    $('cfg-key').value = '';
    $('cfg-key').placeholder = s.api_key ? '（已保存，留空不改）' : 'sk-…';
    $('cfg-model').value = s.model || '';
    $('cfg-owner').value = s.owner || '爸爸';
    $('cfg-voice-on').checked = s.voice !== false;
    $('cfg-proactive').checked = s.proactive !== false;
    try {
      const v = await fetch('/api/tts/voices', { cache: 'no-store' }).then((r) => r.json());
      const sel = $('cfg-voice');
      sel.innerHTML = '';
      (v.voices || []).forEach((it) => {
        const o = document.createElement('option');
        o.value = it.id;
        o.textContent = it.name;
        sel.appendChild(o);
      });
      sel.value = s.tts_voice || (v.voices && v.voices[0] && v.voices[0].id) || '';
    } catch (e) { /* ignore */ }
  }

  async function saveSettings() {
    const body = { settings: {
      endpoint: $('cfg-endpoint').value.trim(),
      model: $('cfg-model').value.trim(),
      owner: $('cfg-owner').value.trim() || '爸爸',
      voice: $('cfg-voice-on').checked,
      proactive: $('cfg-proactive').checked,
      tts_voice: $('cfg-voice').value,
    } };
    const key = $('cfg-key').value.trim();
    if (key) body.settings.api_key = key;
    const res = await fetch('/api/settings', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json());
    $('cfg-msg').textContent = res.ok ? '已保存' : (res.error || '失败');
  }

  // ---------------- PIN
  let pinMode = 'verify';

  function refreshAdmin() {
    fetch('/api/state', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
      state = d;
      $('btn-admin').querySelector('b').textContent = d.admin ? '已解锁' : '管理员';
    });
  }

  function openPin() {
    pinMode = state.has_pin ? 'verify' : 'setup';
    $('pin-title').textContent = pinMode === 'setup' ? '设置 PIN' : '输入 PIN';
    $('pin-tip').textContent = pinMode === 'setup'
      ? '第一次使用，先设一个 4~12 位数字 PIN。设好后才能改设置、装组件。'
      : '管理员模式需要 PIN。连续错 5 次会锁定。';
    $('pin-input').value = '';
    $('pin-msg').textContent = '';
    $('pin-lock').style.display = state.admin ? '' : 'none';
    open('m-pin');
    setTimeout(() => $('pin-input').focus(), 60);
  }

  async function submitPin() {
    const pin = $('pin-input').value.trim();
    if (!pin) return;
    const url = pinMode === 'setup' ? '/api/pin/setup' : '/api/pin/verify';
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin }),
    }).then((r) => r.json());
    if (res.ok) {
      $('pin-msg').textContent = pinMode === 'setup' ? '设置好了，现在输入一次' : '已解锁';
      if (pinMode === 'setup') { pinMode = 'verify'; $('pin-title').textContent = '输入 PIN'; $('pin-input').value = ''; }
      else { close('m-pin'); refreshAdmin(); }
    } else {
      $('pin-msg').textContent = res.error || '失败';
    }
  }

  // ---------------- 绑定
  $('send').addEventListener('click', send);
  $('input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
  $('input').addEventListener('input', () => {
    const el = $('input');
    el.style.height = 'auto';
    el.style.height = Math.min(120, el.scrollHeight) + 'px';
  });
  $('btn-comp').addEventListener('click', () => { open('m-comp'); renderComponents(); });
  $('btn-cfg').addEventListener('click', () => {
    if (state.has_pin && !state.admin) { openPin(); return; }
    open('m-cfg'); loadSettings();
  });
  $('btn-admin').addEventListener('click', openPin);
  $('cfg-save').addEventListener('click', saveSettings);
  $('pin-go').addEventListener('click', submitPin);
  $('pin-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') submitPin(); });
  $('pin-lock').addEventListener('click', async () => {
    await fetch('/api/admin/lock', { method: 'POST', body: '{}' });
    close('m-pin'); refreshAdmin();
  });
  $('mic').addEventListener('click', () => {
    if (!recognizer) {
      addMsg('sys', '这个浏览器不支持语音识别，用 Chrome 或 Edge 打开');
      return;
    }
    if (recording) {
      try { recognizer.stop(); } catch (e) { /* ignore */ }
      recording = false;
      $('mic').classList.remove('rec');
      return;
    }
    try {
      recognizer.start();
      recording = true;
      $('mic').classList.add('rec');
      addMsg('sys', '听着呢…（再点一下结束）');
    } catch (e) {
      addMsg('sys', '麦克风启动失败：' + e.message);
    }
  });


  // ---------------- 记忆
  const KIND_CN = { episodic: '日常', promise: '约定', profile: '画像', canon: '设定' };

  function relTime(ts) {
    const days = (Date.now() / 1000 - ts) / 86400;
    if (days < 1) return '今天';
    if (days < 2) return '昨天';
    if (days < 30) return Math.round(days) + ' 天前';
    return Math.round(days / 30) + ' 个月前';
  }

  async function renderMemory() {
    const box = $('mem-list');
    box.textContent = '读取中…';
    let data = null;
    try {
      data = await fetch('/api/memory/facts', { cache: 'no-store' }).then((r) => r.json());
    } catch (e) { box.textContent = '读取失败'; return; }
    const facts = (data && data.facts) || [];
    const stats = await fetch('/api/memory', { cache: 'no-store' })
      .then((r) => r.json()).catch(() => null);
    if (stats && stats.stats) {
      $('mem-tip').textContent = '共 ' + stats.stats.facts + ' 条 · 对话 ' +
        stats.stats.messages + ' 条。清晰度会随时间变淡；钉住的永远不会忘。';
    }
    if (!facts.length) { box.innerHTML = '<p class="tip">还没有记住什么。多聊聊。</p>'; return; }
    box.innerHTML = '';
    facts.forEach((f) => {
      const el = document.createElement('div');
      el.className = 'mem-item' + (f.pinned ? ' pinned' : '');
      el.innerHTML =
        '<div class="mem-top"><span class="badge"></span><span class="mem-text"></span></div>' +
        '<div class="mem-meta"><span class="when"></span><span class="acts">' +
        '<button class="pin"></button><button class="del ghost">删除</button></span></div>';
      const badge = el.querySelector('.badge');
      badge.textContent = f.clarity;
      badge.className = 'badge ' + (f.clarity === '清晰' ? 'clear' : f.clarity === '模糊' ? 'blur' : 'dorm');
      el.querySelector('.mem-text').textContent = f.text;
      el.querySelector('.when').textContent =
        (KIND_CN[f.kind] || f.kind) + ' · 保持 ' + Math.round((f.retention || 0) * 100) + '% · ' + relTime(f.ts);
      const pin = el.querySelector('.pin');
      pin.textContent = f.pinned ? '取消钉住' : '钉住';
      pin.addEventListener('click', () => memAction('/api/memory/pin', { id: f.id, pinned: !f.pinned }));
      el.querySelector('.del').addEventListener('click', () => {
        if (!confirm('删掉这条？')) return;
        memAction('/api/memory/delete', { id: f.id });
      });
      box.appendChild(el);
    });
  }

  async function memAction(url, body) {
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
    $('mem-msg').textContent = res.ok ? '' : (res.error || '需要管理员 PIN');
    if (!res.ok && (res.error || '').indexOf('PIN') >= 0) openPin();
    renderMemory();
  }

  $('btn-mem').addEventListener('click', () => { open('m-mem'); renderMemory(); renderReminders(); });
  $('rem-add').addEventListener('click', addReminder);
  $('mem-compact').addEventListener('click', () => memAction('/api/memory/compact', {}));


  // ---------------- 语音
  let voiceOn = true;
  let currentAudio = null;

  function stopAudio() {
    if (currentAudio) {
      try { currentAudio.pause(); } catch (e) { /* ignore */ }
      currentAudio = null;
    }
  }

  async function speak(text) {
    if (!voiceOn) return;
    const body = (text || '').trim();
    if (!body) return;
    stopAudio();
    try {
      const r = await fetch('/api/tts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: body }),
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        addMsg('sys', '语音失败：' + (err.error || r.status));
        return;
      }
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      currentAudio = new Audio(url);
      currentAudio.onended = () => URL.revokeObjectURL(url);
      await currentAudio.play().catch(() => {});
    } catch (e) {
      /* 静默：语音不是必须的 */
    }
  }

  function setVoiceButton() {
    const btn = $('btn-voice');
    if (!btn) return;
    btn.classList.toggle('off', !voiceOn);
    btn.querySelector('b').textContent = voiceOn ? '语音开' : '语音关';
  }

  // ---------------- 浏览器语音识别（不用装东西）
  let recognizer = null;
  let recording = false;

  function setupSpeech() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return null;
    const rec = new SR();
    rec.lang = 'zh-CN';
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (ev) => {
      let finalText = '';
      let interim = '';
      for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
        const r = ev.results[i];
        if (r.isFinal) finalText += r[0].transcript;
        else interim += r[0].transcript;
      }
      const box = $('input');
      if (interim) box.value = interim;
      if (finalText) {
        box.value = '';
        addMsg('me', finalText);
        fetch('/api/chat', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: finalText }),
        }).catch(() => {});
      }
    };
    rec.onerror = (ev) => {
      recording = false;
      $('mic').classList.remove('rec');
      if (ev.error === 'not-allowed') addMsg('sys', '麦克风没权限（浏览器地址栏里允许一下）');
      else if (ev.error === 'network') addMsg('sys', '语音识别需要联网（浏览器自带的）');
      else if (ev.error !== 'no-speech' && ev.error !== 'aborted') addMsg('sys', '语音识别出错：' + ev.error);
    };
    rec.onend = () => {
      recording = false;
      $('mic').classList.remove('rec');
    };
    return rec;
  }

  recognizer = setupSpeech();

  $('btn-voice').addEventListener('click', () => {
    voiceOn = !voiceOn;
    if (!voiceOn) stopAudio();
    setVoiceButton();
  });
  setVoiceButton();


  // ---------------- 情绪 → 表情
  const EMOTIONS = [
    { rx: /(生气|讨厌|烦人|哼[！!]?|不许)/, expr: 'anger' },
    { rx: /(哭|难过|委屈|难过死|不开心|低落)/, expr: 'cry' },
    { rx: /(喜欢你|爱你|想你|亲亲|抱抱|么么)/, expr: 'love' },
    { rx: /(开心|高兴|太好了|哈哈|笑|棒|厉害)/, expr: 'star' },
    { rx: /(害羞|脸红|不好意思|羞)/, expr: 'blush' },
    { rx: /(略略|吐舌|调皮|坏笑|才不)/, expr: 'tongueout' },
    { rx: /(无语|尴尬|……|呵呵)/, expr: 'blackface' },
  ];
  let exprTimer = null;

  function applyEmotion(text) {
    const model = window.__model;
    if (!model || !model.expression) return;
    const hit = EMOTIONS.find((e) => e.rx.test(text || ''));
    try {
      if (hit) model.expression(hit.expr);
    } catch (e) { /* 模型没有这个表情就跳过 */ }
    if (exprTimer) clearTimeout(exprTimer);
    exprTimer = setTimeout(() => {
      try {
        const mgr = model.internalModel && model.internalModel.motionManager;
        if (mgr && mgr.expressionManager) mgr.expressionManager.resetExpression();
      } catch (e) { /* ignore */ }
    }, 6000);
  }

  // ---------------- 提醒
  async function renderReminders() {
    let data = null;
    try {
      data = await fetch('/api/reminders', { cache: 'no-store' }).then((r) => r.json());
    } catch (e) { return; }
    const box = $('rem-list');
    if (!box) return;
    const items = (data && data.reminders) || [];
    if (!items.length) { box.innerHTML = '<span class="tip">没有待办的提醒</span>'; return; }
    box.innerHTML = '';
    items.forEach((r) => {
      const d = new Date(r.due * 1000);
      const el = document.createElement('div');
      el.className = 'rem-item';
      el.innerHTML = '<span class="rem-time"></span><span class="rem-text"></span>' +
        '<button class="del ghost">×</button>';
      el.querySelector('.rem-time').textContent =
        (d.getMonth() + 1) + '/' + d.getDate() + ' ' +
        String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
      el.querySelector('.rem-text').textContent = r.text;
      el.querySelector('.del').addEventListener('click', async () => {
        await fetch('/api/reminders/delete', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: r.id }),
        }).catch(() => {});
        renderReminders();
      });
      box.appendChild(el);
    });
  }

  async function addReminder() {
    const text = ($('rem-text').value || '').trim();
    const when = ($('rem-when').value || '').trim();
    if (!text || !when) return;
    const res = await fetch('/api/reminders/add', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, when }),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
    $('rem-msg').textContent = res.ok ? '' : (res.error || '失败');
    if (res.ok) {
      $('rem-text').value = '';
      $('rem-when').value = '';
      renderReminders();
    }
  }

  // ---------------- 启动
  bootLive2D();
  connect();
  refreshAdmin();
  setInterval(refreshAdmin, 8000);
})();
