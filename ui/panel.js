/* 澪 · 面板前端（外观沿用铃铛，功能是澪自己的） */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  window.addEventListener('error', (e) => {
    const n = document.getElementById('sb-note');
    if (n) n.textContent = 'JS 错误：' + (e.message || '') + ' @' + (e.lineno || '');
  });
  const app = $('app');
  const canvas = $('live2d');

  // ---------------------------------------------------------------- 缩放
  function fitScale() {
    const s = Math.min(window.innerWidth / 880, window.innerHeight / 1440);
    app.style.transform = 'scale(' + s + ')';
    app.style.left = Math.max(0, (window.innerWidth - 880 * s) / 2) + 'px';
  }
  fitScale();
  window.addEventListener('resize', fitScale);

  // ---------------------------------------------------------------- Live2D
  let model = null;
  let pixi = null;
  let mouthOpen = 0;
  let speaking = false;

  // 背景二进制雨（沿用铃铛的做法：一列一列随机数字往下落）
  function makeRain() {
    const box = $('model-rain');
    if (!box) return;
    const COLS = 22;
    for (let i = 0; i < COLS; i += 1) {
      const col = document.createElement('div');
      col.style.cssText =
        'position:absolute;top:-40%;left:' + (i * (100 / COLS) + 0.5) +
        '%;font:11px/1.35 Consolas,monospace;color:rgba(63,201,242,.55);' +
        'text-shadow:0 0 6px rgba(63,201,242,.45);white-space:pre;writing-mode:vertical-rl;' +
        'animation:rainfall ' + (6 + Math.random() * 8).toFixed(1) + 's linear infinite;' +
        'animation-delay:-' + (Math.random() * 8).toFixed(1) + 's;opacity:' +
        (0.35 + Math.random() * 0.5).toFixed(2);
      let txt = '';
      for (let k = 0; k < 46; k += 1) txt += Math.random() < 0.5 ? '0' : '1';
      col.textContent = txt;
      box.appendChild(col);
    }
  }

  const pixiApp = new PIXI.Application({
    view: canvas,
    width: 688,
    height: 680,
    backgroundAlpha: 0,
    antialias: true,
    autoDensity: true,
    resolution: Math.min(2, window.devicePixelRatio || 1),
  });
  pixi = pixiApp;

  function fit() {
    if (!model) return;
    const w = pixi.screen.width;
    const h = pixi.screen.height;
    const mw = model.internalModel.width || model.width;
    const mh = model.internalModel.height || model.height;
    if (!mw || !mh) return;
    // 跟铃铛一样放大铺满，底部自然裁掉（水印底板被挤出画面）
    const zoom = Number(new URLSearchParams(location.search).get('zoom')) || 1.35;
    const base = (w * zoom) / mw;
    model.scale.set(base);
    model.x = (w - mw * base) / 2;
    model.y = -h * 0.02;
  }

  async function loadModel() {
    try {
      const r = await fetch('/api/models', { cache: 'no-store' });
      const d = await r.json();
      const list = d.models || [];
      if (!list.length) return;
      const m = await PIXI.live2d.Live2DModel.from('/' + list[0]);
      model = m;
      pixi.stage.addChild(model);
      fit();
      // 每帧写参数：口型 + 关掉「试印」水印（作者留的 Param31）
      const applyParams = () => {
        const core = model.internalModel.coreModel;
        try {
          core.setParameterValueById('ParamMouthOpenY', mouthOpen);
          // 关键：这个皮套的「试印」水印用 Param31=1 关闭
          core.setParameterValueById('Param31', 1);
        } catch (e) { /* 换皮套可能没这个参数 */ }
      };
      // 动作/表情会覆盖参数，所以三个时点都写一遍
      ['beforeMotionUpdate', 'afterMotionUpdate', 'beforeModelUpdate'].forEach((ev) => {
        try { model.internalModel.on(ev, applyParams); } catch (e) { /* ignore */ }
      });
      try { model.motion('Idle'); } catch (e) { /* ignore */ }
    } catch (e) {
      console.warn('Live2D 加载失败', e);
    }
  }

  function animateMouth(ms) {
    const t0 = performance.now();
    const step = () => {
      const p = (performance.now() - t0) / ms;
      if (p >= 1) { mouthOpen = 0; return; }
      mouthOpen = Math.abs(Math.sin(p * Math.PI * 14)) * 0.55;
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // ---------------------------------------------------------------- WS
  const params = new URLSearchParams(location.search);
  const wsPort = params.get('ws') || '8766';
  let ws = null;

  function connect() {
    try {
      ws = new WebSocket('ws://127.0.0.1:' + wsPort);
      ws.onopen = () => { setStatus('●', '#7df0b8'); };
      ws.onclose = () => { setStatus('●', '#ff8a8a'); setTimeout(connect, 2500); };
      ws.onmessage = (ev) => {
        let m = null;
        try { m = JSON.parse(ev.data); } catch (e) { return; }
        if (m.type === 'bubble') {
          addMsg('her', m.text || '');
          speak(m.text || '');
          applyEmotion(m.text || '');
          thinking(false);
        } else if (m.type === 'status') {
          if (m.text && m.text !== '连上了') thinking(true, m.text);
        } else if (m.type === 'thinking') {
          thinking(true, '思考中…');
        }
      };
    } catch (e) {
      setTimeout(connect, 3000);
    }
  }

  function setStatus(ch, color) {
    const el = $('sb-status');
    if (!el) return;
    el.textContent = ch;
    el.style.color = color || '#7df0b8';
  }

  // ---------------------------------------------------------------- 聊天
  let thinkingEl = null;

  function addMsg(who, text) {
    const box = $('messages');
    const el = document.createElement('div');
    el.className = 'msg ' + who;
    el.textContent = text;
    box.appendChild(el);
    const chat = $('chat');
    chat.scrollTop = chat.scrollHeight;
    return el;
  }

  function thinking(on, text) {
    if (!on) {
      if (thinkingEl) { thinkingEl.remove(); thinkingEl = null; }
      return;
    }
    if (!thinkingEl) {
      thinkingEl = document.createElement('div');
      thinkingEl.className = 'msg her thinking';
      $('messages').appendChild(thinkingEl);
    }
    thinkingEl.textContent = text || '思考中…';
    const chat = $('chat');
    chat.scrollTop = chat.scrollHeight;
  }

  async function send() {
    const box = $('msg');
    const text = (box.value || '').trim();
    if (!text) return;
    box.value = '';
    box.style.height = 'auto';
    addMsg('me', text);
    thinking(true, '思考中…');
    try {
      await fetch('/api/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      });
    } catch (e) {
      thinking(false);
      addMsg('her', '（发送失败，服务没响应）');
    }
  }

  // ---------------------------------------------------------------- 语音
  let voiceOn = true;
  let audioEl = null;

  async function speak(text) {
    if (!voiceOn) return;
    const body = (text || '').trim();
    if (!body) return;
    try {
      if (audioEl) { audioEl.pause(); audioEl = null; }
      const r = await fetch('/api/tts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: body }),
      });
      if (!r.ok) return;
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      audioEl = new Audio(url);
      audioEl.onplaying = () => {
        speaking = true;
        try { model.motion('Idle'); } catch (e) { /* ignore */ }
        animateMouth(Math.max(1200, body.length * 180));
      };
      audioEl.onended = () => { speaking = false; mouthOpen = 0; URL.revokeObjectURL(url); };
      await audioEl.play().catch(() => {});
    } catch (e) { /* 静默 */ }
  }

  function paintVoice() {
    const b = $('voice-btn');
    if (!b) return;
    b.classList.toggle('off', !voiceOn);
    b.querySelector('.hb-label').textContent = voiceOn ? '语音' : '静音';
  }

  // 浏览器语音识别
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
      if (interim) $('msg').value = interim;
      if (finalText) {
        $('msg').value = '';
        addMsg('me', finalText);
        thinking(true, '思考中…');
        fetch('/api/chat', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: finalText }),
        }).catch(() => thinking(false));
      }
    };
    rec.onerror = (ev) => {
      recording = false;
      $('mic').classList.remove('rec');
      if (ev.error === 'not-allowed') addMsg('her', '（麦克风没权限，浏览器地址栏允许一下）');
      else if (ev.error === 'network') addMsg('her', '（语音识别要联网）');
    };
    rec.onend = () => { recording = false; $('mic').classList.remove('rec'); };
    return rec;
  }
  recognizer = setupSpeech();

  // ---------------------------------------------------------------- 情绪
  const EMOTIONS = [
    { rx: /(生气|讨厌|烦人|哼|不许)/, expr: 'anger' },
    { rx: /(哭|难过|委屈|不开心|低落)/, expr: 'cry' },
    { rx: /(喜欢你|爱你|想你|亲亲|抱抱|么么)/, expr: 'love' },
    { rx: /(开心|高兴|太好了|哈哈|笑|棒|厉害)/, expr: 'star' },
    { rx: /(害羞|脸红|不好意思|羞)/, expr: 'blush' },
    { rx: /(略略|吐舌|调皮|坏笑|才不)/, expr: 'tongueout' },
    { rx: /(无语|尴尬|呵呵)/, expr: 'blackface' },
  ];
  let exprTimer = null;

  function applyEmotion(text) {
    if (!model || !model.expression) return;
    const hit = EMOTIONS.find((e) => e.rx.test(text));
    try { if (hit) model.expression(hit.expr); } catch (e) { /* ignore */ }
    if (exprTimer) clearTimeout(exprTimer);
    exprTimer = setTimeout(() => {
      try { model.internalModel.motionManager.expressionManager.resetExpression(); } catch (e) { /* ignore */ }
    }, 7000);
  }

  // ---------------------------------------------------------------- 视图
  function showView(name) {
    document.querySelectorAll('.sb-item').forEach((b) => {
      b.classList.toggle('active', b.dataset.view === name);
    });
    $('chat').classList.toggle('hide', name !== 'chat');
    $('inputbar').classList.toggle('hide', name !== 'chat');
    ['mem', 'comp', 'rem'].forEach((v) => {
      $('view-' + v).classList.toggle('on', name === v);
    });
    if (name === 'mem') loadMemory();
    if (name === 'comp') loadComponents();
    if (name === 'rem') loadReminders();
  }

  document.querySelectorAll('.sb-item').forEach((b) => {
    b.addEventListener('click', () => showView(b.dataset.view));
  });

  // ---------------------------------------------------------------- PIN
  let state = { has_pin: false, admin: false };

  async function refreshState() {
    try {
      const d = await fetch('/api/state', { cache: 'no-store' }).then((r) => r.json());
      state = d;
      const adminBtn = $('admin-btn');
      adminBtn.classList.toggle('locked', !d.admin);
      adminBtn.querySelector('.ac-state').textContent = d.admin ? 'CLEARED' : 'LOCKED';
      adminBtn.querySelector('.ac-code').textContent = d.admin ? 'LV-3' : 'LV-0';
      $('sb-model').textContent = d.model || '—';
    } catch (e) { /* ignore */ }
  }

  function openPin() {
    const setup = !state.has_pin;
    $('pin-title').textContent = setup ? '设置 PIN' : '管理员 PIN';
    $('pin-tip').textContent = setup
      ? '第一次使用，设一个 4~12 位数字 PIN。之后改设置、装组件都要它。'
      : '输入 PIN 解锁管理员操作。';
    $('pin-input').value = '';
    $('pin-msg').textContent = '';
    $('pin-lock').style.display = state.admin ? '' : 'none';
    $('pin-win').classList.add('on');
    setTimeout(() => $('pin-input').focus(), 80);
    $('pin-go').dataset.mode = setup ? 'setup' : 'verify';
  }

  async function submitPin() {
    const pin = ($('pin-input').value || '').trim();
    if (!pin) return;
    const mode = $('pin-go').dataset.mode || 'verify';
    const url = mode === 'setup' ? '/api/pin/setup' : '/api/pin/verify';
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin }),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
    if (res.ok) {
      if (mode === 'setup') {
        $('pin-msg').textContent = '好了，再输一次确认';
        $('pin-go').dataset.mode = 'verify';
        $('pin-title').textContent = '管理员 PIN';
        $('pin-input').value = '';
      } else {
        $('pin-win').classList.remove('on');
        await refreshState();
        addMsg('her', '（管理员已解锁）');
      }
    } else {
      $('pin-msg').textContent = res.error || '失败';
    }
  }

  // ---------------------------------------------------------------- 设置
  async function openSettings() {
    if (state.has_pin && !state.admin) { openPin(); return; }
    const s = await fetch('/api/settings', { cache: 'no-store' }).then((r) => r.json()).catch(() => ({}));
    const cfg = s.settings || {};
    $('cfg-endpoint').value = cfg.endpoint || '';
    $('cfg-model').value = cfg.model || '';
    $('cfg-owner').value = cfg.owner || '爸爸';
    $('cfg-key').value = '';
    $('cfg-key').placeholder = cfg.api_key ? '（已保存，留空不改）' : 'sk-…';
    $('cfg-voice-on').checked = cfg.voice !== false;
    $('cfg-proactive').checked = cfg.proactive !== false;
    const isLocal = (cfg.endpoint || '').indexOf('11434') >= 0;
    $('cfg-local').checked = isLocal;
    $('cfg-local-model').value = isLocal ? (cfg.model || '') : 'lingdang-27b';
    try {
      const a = await fetch('/api/autostart', { cache: 'no-store' }).then((r) => r.json());
      $('cfg-autostart').checked = !!a.enabled;
    } catch (e) { $('cfg-autostart').checked = false; }
    try {
      const v = await fetch('/api/tts/voices', { cache: 'no-store' }).then((r) => r.json());
      const sel = $('cfg-voice');
      sel.innerHTML = '';
      (v.voices || []).forEach((it) => {
        const o = document.createElement('option');
        o.value = it.id; o.textContent = it.name;
        sel.appendChild(o);
      });
      sel.value = cfg.tts_voice || (v.voices && v.voices[0] && v.voices[0].id) || '';
    } catch (e) { /* ignore */ }
    $('cfg-win').classList.add('on');
  }

  async function saveSettings() {
    if ($('cfg-local').checked) {
      $('cfg-endpoint').value = 'http://127.0.0.1:11434/v1';
      $('cfg-model').value = ($('cfg-local-model').value || 'lingdang-27b').trim();
    }
    const body = { settings: {
      endpoint: $('cfg-endpoint').value.trim(),
      model: $('cfg-model').value.trim(),
      owner: $('cfg-owner').value.trim() || '爸爸',
      local_reasoning: $('cfg-local').checked,
      voice: $('cfg-voice-on').checked,
      proactive: $('cfg-proactive').checked,
      tts_voice: $('cfg-voice').value,
    } };
    const key = ($('cfg-key').value || '').trim();
    if (key) body.settings.api_key = key;
    const res = await fetch('/api/settings', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
    $('cfg-msg').textContent = res.ok ? '已保存' : (res.error || '失败');
    try {
      await fetch('/api/autostart', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ on: $('cfg-autostart').checked }),
      });
    } catch (e) { /* ignore */ }
    voiceOn = $('cfg-voice-on').checked;
    paintVoice();
  }

  // ---------------------------------------------------------------- 记忆
  async function loadMemory() {
    const box = $('mem-list');
    box.innerHTML = '<div class="sb-note">读取中…</div>';
    let facts = [];
    try {
      const d = await fetch('/api/memory/facts', { cache: 'no-store' }).then((r) => r.json());
      facts = d.facts || [];
      const st = await fetch('/api/memory', { cache: 'no-store' }).then((r) => r.json());
      if (st.stats) $('sb-note').textContent = '记忆 ' + st.stats.facts + ' 条 · 对话 ' + st.stats.messages + ' 条';
    } catch (e) { box.innerHTML = '<div class="sb-note">读取失败</div>'; return; }
    if (!facts.length) { box.innerHTML = '<div class="sb-note">还没有记住什么。多聊聊。</div>'; return; }
    box.innerHTML = '';
    facts.forEach((f) => {
      const el = document.createElement('div');
      el.className = 'mi' + (f.pinned ? ' pin' : '');
      el.innerHTML = '<span class="b"></span><span class="t"></span>' +
        '<span class="ops"><button class="p"></button><button class="d">删</button></span>';
      const b = el.querySelector('.b');
      b.textContent = f.clarity || '—';
      b.className = 'b ' + (f.clarity === '清晰' ? 'clear' : f.clarity === '模糊' ? 'blur' : 'dorm');
      const t = el.querySelector('.t');
      t.textContent = f.text;
      const meta = document.createElement('span');
      meta.className = 'm';
      meta.textContent = '保持 ' + Math.round((f.retention || 0) * 100) + '%';
      t.appendChild(meta);
      const p = el.querySelector('.p');
      p.textContent = f.pinned ? '取消' : '钉住';
      p.addEventListener('click', () => memAction('/api/memory/pin', { id: f.id, pinned: !f.pinned }));
      el.querySelector('.d').addEventListener('click', () => {
        if (confirm('删掉这条？')) memAction('/api/memory/delete', { id: f.id });
      });
      box.appendChild(el);
    });
  }

  async function memAction(url, body) {
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
    if (!res.ok && (res.error || '').indexOf('PIN') >= 0) openPin();
    loadMemory();
  }

  // ---------------------------------------------------------------- 组件
  async function loadComponents() {
    const box = $('comp-list');
    let items = [];
    try {
      const d = await fetch('/api/components', { cache: 'no-store' }).then((r) => r.json());
      items = d.components || [];
    } catch (e) { box.innerHTML = '<div class="sb-note">读取失败</div>'; return; }
    box.innerHTML = '';
    items.forEach((c) => {
      const el = document.createElement('div');
      el.className = 'ci' + (c.installed ? ' on' : '');
      el.innerHTML = '<div><b></b><small></small></div><div><button class="op"></button></div>' +
        '<div class="bar"><i></i></div>';
      el.querySelector('b').textContent = c.name;
      el.querySelector('small').textContent =
        (c.installed ? '已安装 · ' : '') + (c.size || '') + (c.desc ? ' · ' + c.desc : '');
      const btn = el.querySelector('.op');
      btn.textContent = c.busy ? (c.progress ? c.progress + '%' : '进行中') : (c.installed ? '卸载' : '安装');
      btn.disabled = !!c.busy;
      el.querySelector('.bar i').style.width = (c.progress || 0) + '%';
      btn.addEventListener('click', async () => {
        const action = c.installed ? 'remove' : 'install';
        const res = await fetch('/api/components/' + action, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: c.id }),
        }).then((r) => r.json()).catch(() => ({ ok: false, error: '请求失败' }));
        if (!res.ok) addMsg('her', '（' + (res.error || res.msg || '操作失败') + '）');
        setTimeout(loadComponents, 700);
      });
      box.appendChild(el);
    });
    if (items.some((c) => c.busy)) setTimeout(loadComponents, 1500);
  }

  // ---------------------------------------------------------------- 提醒
  async function loadReminders() {
    const box = $('rem-list');
    let items = [];
    try {
      const d = await fetch('/api/reminders', { cache: 'no-store' }).then((r) => r.json());
      items = d.reminders || [];
    } catch (e) { box.innerHTML = '<div class="sb-note">读取失败</div>'; return; }
    if (!items.length) { box.innerHTML = '<div class="sb-note">没有待办提醒。也可以直接跟她说「提醒我八点吃药」。</div>'; return; }
    box.innerHTML = '';
    items.forEach((r) => {
      const d = new Date(r.due * 1000);
      const el = document.createElement('div');
      el.className = 'ri';
      el.innerHTML = '<span class="time"></span><span class="txt"></span><button class="d">×</button>';
      el.querySelector('.time').textContent =
        (d.getMonth() + 1) + '/' + d.getDate() + ' ' +
        String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
      el.querySelector('.txt').textContent = r.text;
      el.querySelector('.d').addEventListener('click', async () => {
        await fetch('/api/reminders/delete', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: r.id }),
        }).catch(() => {});
        loadReminders();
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
    if (res.ok) { $('rem-text').value = ''; $('rem-when').value = ''; loadReminders(); }
    else addMsg('her', '（' + (res.error || '没听懂时间') + '）');
  }

  // ---------------------------------------------------------------- 事件
  $('send').addEventListener('click', send);
  $('msg').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
  $('msg').addEventListener('input', () => {
    const el = $('msg');
    el.style.height = 'auto';
    el.style.height = Math.min(120, el.scrollHeight) + 'px';
  });
  $('mic').addEventListener('click', () => {
    if (!recognizer) { addMsg('her', '（这个浏览器不支持语音识别，用 Chrome 或 Edge）'); return; }
    if (recording) { try { recognizer.stop(); } catch (e) { /* ignore */ } recording = false; $('mic').classList.remove('rec'); return; }
    try {
      recognizer.start();
      recording = true;
      $('mic').classList.add('rec');
    } catch (e) { /* ignore */ }
  });

  $('admin-btn').addEventListener('click', openPin);
  $('cfg-btn').addEventListener('click', openSettings);
  $('mem-btn').addEventListener('click', () => { showView('mem'); });
  $('comp-btn').addEventListener('click', () => { showView('comp'); });
  $('voice-btn').addEventListener('click', () => {
    voiceOn = !voiceOn;
    if (!voiceOn && audioEl) { audioEl.pause(); audioEl = null; }
    paintVoice();
  });
  $('gn-btn').addEventListener('click', async () => {
    addMsg('her', '（把灯调暗）晚安，爸爸。我在这儿，明天见。');
    await new Promise((r) => setTimeout(r, 800));
    try { await fetch('/api/quit', { method: 'POST' }); } catch (e) { /* ignore */ }
    window.close();
  });

  $('pin-go').addEventListener('click', submitPin);
  $('pin-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') submitPin(); });
  $('pin-lock').addEventListener('click', async () => {
    await fetch('/api/admin/lock', { method: 'POST' }).catch(() => {});
    $('pin-win').classList.remove('on');
    refreshState();
    addMsg('her', '（管理员已锁定）');
  });
  $('cfg-save').addEventListener('click', saveSettings);
  $('mem-compact').addEventListener('click', () => memAction('/api/memory/compact', {}));
  $('rem-add-btn').addEventListener('click', addReminder);
  document.querySelectorAll('[data-close]').forEach((b) => {
    b.addEventListener('click', () => $(b.dataset.close).classList.remove('on'));
  });

  // ---------------------------------------------------------------- 历史
  async function loadHistory() {
    try {
      const d = await fetch('/api/history', { cache: 'no-store' }).then((r) => r.json());
      const rows = d.messages || [];
      rows.forEach((m) => {
        if (m.role === 'user') addMsg('me', m.content);
        else if (m.role === 'assistant') addMsg('her', m.content);
      });
    } catch (e) { /* ignore */ }
  }

  // ---------------------------------------------------------------- 启动
  makeRain();
  loadHistory();
  loadModel();
  connect();
  refreshState();
  paintVoice();
  setInterval(refreshState, 10000);
})();
