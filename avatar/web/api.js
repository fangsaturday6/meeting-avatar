// 接口与状态：两个页面共用。视图只读 state，不直接碰网络。

export async function call(method, path, body) {
  try {
    const r = await fetch(path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (r.ok) return { ok: true, data };
    const d = data.detail;
    return { ok: false, message: typeof d === 'string' ? d : '填写的内容不对，请检查后再试' };
  } catch {
    return { ok: false, message: '连不上数字人的后台，请确认它还在运行' };
  }
}

// 取一段纯文本（会议记录是 Markdown 文本，不是 JSON）
export async function callText(path) {
  try {
    const r = await fetch(path);
    if (r.ok) return { ok: true, data: await r.text() };
    const data = await r.json().catch(() => ({}));
    return { ok: false, message: typeof data.detail === 'string' ? data.detail : '没读到' };
  } catch {
    return { ok: false, message: '连不上数字人的后台，请确认它还在运行' };
  }
}

export const api = {
  state: () => call('GET', '/api/state'),
  start: () => call('POST', '/api/meeting/start'),
  stop: () => call('POST', '/api/meeting/stop'),
  utterance: (speaker, text) => call('POST', '/api/utterance', { speaker, text }),
  say: (text) => call('POST', '/api/say', { text }),
  hush: () => call('POST', '/api/hush'),
  mute: (muted) => call('POST', '/api/mute', { muted }),
  record: (on) => call('POST', '/api/record', { on }),
  renameSpeaker: (id, name) => call('PATCH', `/api/speakers/${id}`, { name }),
  createTask: (kind, brief) => call('POST', '/api/tasks', { kind, brief }),
  showOnBoard: (task_id) => call('POST', '/api/board', { task_id }),
  settings: (patch) => call('PATCH', '/api/settings', patch),
  meetings: () => call('GET', '/api/meetings'),
  meeting: (id) => callText(`/api/meetings/${encodeURIComponent(id)}`),
  makeMinutes: (id) => call('POST', `/api/meetings/${encodeURIComponent(id)}/minutes`),
  setPrivate: (id, isPrivate) => call('PATCH', `/api/meetings/${encodeURIComponent(id)}`, { private: isPrivate }),
  setPeople: (id, people) => call('POST', `/api/meetings/${encodeURIComponent(id)}/people`, { people }),
  figures: () => call('GET', '/api/figures'),
  agents: () => call('GET', '/api/agents'),
  connectAgent: (id, connected) => call('PUT', `/api/agents/${encodeURIComponent(id)}`, { connected }),
  glossary: () => call('GET', '/api/glossary'),
  saveGlossary: (text) => call('PUT', '/api/glossary', { text }),
  saveCloudKey: (provider, key) => call('PUT', '/api/cloud-asr/key', { provider, key }),
  saveClaudeToken: (token) => call('PUT', '/api/claude-login/token', { token }),
  importGlossary: (name, text) => call('POST', '/api/glossary/import', { name, text }),
};

// 正在说的那段话先认出来的字。两路同时有人说时取线上那一路（麦克风那一路多半是附和）
export const hearingText = (state) => (state.hearing && (state.hearing.system || state.hearing.mic)) || '';

function upsert(list, item) {
  const i = list.findIndex((x) => x.id === item.id);
  if (i >= 0) list[i] = item; else list.push(item);
}

// 把一条事件应用到状态上（原地修改），返回受影响的部分，供视图决定重画哪一块
export function reduce(state, ev) {
  switch (ev.type) {
    case 'snapshot': Object.assign(state, ev.state); return 'all';
    case 'status': state.status = ev.status; return 'status';
    case 'flag': state[ev.name] = ev.value; return 'status';
    case 'ready': state.ready = ev.ready; return 'status';
    case 'line': upsert(state.lines, ev.line); return 'lines';
    case 'hearing': state.hearing = ev.hearing; return 'hearing';
    case 'speaker':
      upsert(state.speakers, ev.speaker);
      for (const l of state.lines) if (l.who === 'human' && l.speaker_id === ev.speaker.id) l.speaker = ev.speaker.name;
      return 'speakers';
    case 'task': upsert(state.tasks, ev.task); return 'tasks';
    case 'board': state.board_task_id = ev.task_id; return 'tasks';
    case 'settings': state.settings = ev.settings; return 'settings';
    case 'meetings': state.meetings = ev.meetings; return 'meetings';
    case 'projects': state.projects = ev.projects; return 'settings';
    case 'agents': if (state.agents) state.agents.clients = ev.clients; return 'agents';
    case 'glossary': state.glossary = { text: ev.text, count: ev.count }; return 'glossary';
    case 'cloud_asr': state.cloud_asr = { provider: ev.provider, has_key: ev.has_key, source: ev.source, error: ev.error }; return 'settings';
    case 'polishing': state.polishing = ev.polishing; return 'settings';
    case 'minutes':     // 一场会的纪要开始整理 / 整理完了
      state.minuting = state.minuting.filter((id) => id !== ev.id);
      if (ev.state === 'running') state.minuting.push(ev.id);
      state.minutes_result = { id: ev.id, state: ev.state };
      return 'meetings';
    default: return null;
  }
}

export function emptyState() {
  return {
    status: 'off', started_at: 0, muted: false, brain_ok: true, stage_online: false, humans_speaking: false,
    login_ok: true,     // 当前会议大脑的登录是否有效
    hearing: {},        // 正在说、还没说完的那段话先认出来的字（mic / system 各一份），说完了就收起来
    mic_online: true,   // 接通声音的窗口有没有把麦克风的声音送到后台；后台没报之前先当它有
    mic_health: 'ok',   // silent = 送来的一直是数字静音（麦克风被关了、没权限）
    system_health: 'ok',   // 「我在开线上会」时这台电脑放出的声音；silent = 一分钟都是零
    recording: true,    // 假 = 有人说了「这段别记」：照样听，但不进记录、不录音
    settings: {}, speakers: [], lines: [], tasks: [], board_task_id: null,
    meetings: [], record_id: '', minuting: [], polishing: [], minutes_result: null, projects: { root: '', names: [] },
    agents: null,      // 会议记录接给了哪些智能体。要去问本机的 Claude Code / Codex，慢，所以不在全量状态里，由设置窗口单独取
    glossary: null,    // 常用词表（原文和词数）。可能有几百行，也不在全量状态里，由设置窗口单独取
    ready: { ears: false, speakers: false, local_voice: false },
    voices: {}, scenes: {}, roles: {}, engagements: {}, keep_audio_options: {}, task_kinds: [],
    cloud_asr: { has_key: false, error: '' },   // 云端重听：填没填密钥（密钥本身不回到页面）、上一回为什么没认成
    claude_login: { has_token: false },        // 填没填 claude setup-token 给的长期令牌（令牌本身不回到页面）
    connected: false,
  };
}

// 事件流：断了自动重连，重连后服务端会先发全量快照
export function connectEvents(state, onChange) {
  let ws, timer;
  const open = () => {
    ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/events`);
    ws.onopen = () => { state.connected = true; onChange('status'); };
    ws.onmessage = (e) => { const part = reduce(state, JSON.parse(e.data)); if (part) onChange(part); };
    ws.onclose = () => {
      state.connected = false; onChange('status');
      clearTimeout(timer); timer = setTimeout(open, 1500);
    };
  };
  open();
}

export const STATUS_TEXT = {
  off: '未开会', starting: '正在入会', listening: '在听', thinking: '在想', waiting: '想发言', speaking: '在说',
};

// 开了多久：不到一小时写成 47:05，过了一小时写成 1:07:05
export function clockText(seconds) {
  const s = Math.max(0, Math.floor(seconds)), pad = (n) => String(n).padStart(2, '0');
  const rest = `${pad(Math.floor(s / 60) % 60)}:${pad(s % 60)}`;
  return s >= 3600 ? `${Math.floor(s / 3600)}:${rest}` : rest;
}

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
