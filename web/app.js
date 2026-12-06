const el = (id) => document.getElementById(id);
const history = el('history');
const viewport = el('viewport');
const messages = el('messages');
const question = el('question');
const send = el('send');
const mode = el('mode');
const composer = el('composer');
const state = { conversations: [], active: null, turns: [], summary: '', busy: false, ready: false };
let uploadBusy = false;
let documentPoll = null;
const selectedAttachments = new Set();
let documentRows = [];

function node(tag, className, label) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (label !== undefined) item.textContent = label;
  return item;
}

async function api(path, body) {
  const response = await fetch(path, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '目前無法完成這個動作。');
  return result;
}

function canSend() {
  const pending = [...selectedAttachments].some(id => documentRows.find(d=>d.id===id)?.status !== 'ready');
  send.disabled = !state.ready || state.busy || uploadBusy || pending || !question.value.trim();
  el('new-chat').disabled = state.busy;
  mode.disabled = state.busy;
  for (const box of el('document-list').querySelectorAll('input')) box.disabled = state.busy;
  el('upload-document').disabled = state.busy || uploadBusy;
  for (const button of history.querySelectorAll('button')) button.disabled = state.busy;
}

function error(message = '') {
  el('error').hidden = !message;
  el('error').textContent = message;
}

function renderHistory() {
  history.replaceChildren();
  if (!state.conversations.length) history.append(node('p', 'no-history', '還沒有對話紀錄'));
  for (const item of state.conversations) {
    const button = node('button', 'history-entry', item.title);
    button.type = 'button';
    button.title = item.title;
    if (item.id === state.active) button.setAttribute('aria-current', 'true');
    button.addEventListener('click', () => openConversation(item.id));
    history.append(button);
  }
  canSend();
}

function message(role, text, pending = false) {
  const wrap = node('article', `message ${role}${pending ? ' pending' : ''}`);
  wrap.setAttribute('aria-label', role === 'user' ? '你的訊息' : 'cRAG 回覆');
  if (role === 'assistant') {
    const avatar = node('span', 'avatar', 'cR');
    avatar.setAttribute('aria-hidden', 'true');
    wrap.append(avatar);
  }
  const bubble = node('div', 'bubble');
  bubble.append(node('p', '', text));
  wrap.append(bubble);
  messages.append(wrap);
  return bubble;
}

function addTurn(turn) {
  message('user', turn.question);
  const bubble = message('assistant', turn.answer);
  const memory = [];
  if (turn.prior_turns) memory.push(`參考 ${turn.prior_turns} 則對話記憶`);
  if (turn.uses_summary) memory.push('使用較早的對話摘要');
  if (memory.length) bubble.append(node('div', 'message-meta', memory.join(' · ')));
  if (turn.memory_ranking) {
    const ranking=turn.memory_ranking;
    const details=node('details','sources memory-trace');
    details.append(node('summary','',`記憶相關性 · 門檻 ${ranking.threshold.toFixed(2)}`));
    if (ranking.status==='fallback') {
      details.append(node('p','message-meta','相似度服務暫時不可用，沿用近期對話與摘要。'));
    } else {
      details.append(node('p','message-meta',`主要 ${ranking.primary_count} 則 · 次要 ${ranking.secondary_count} 則 · ${ranking.duration_ms} ms`));
      for (const item of ranking.scores.filter(item=>item.group!=='omitted')) {
        const name=item.kind==='summary'?'較早摘要':`對話記憶 ${item.id.split(':')[1]}`;
        details.append(node('p','message-meta',`${name} · cosine ${item.similarity.toFixed(3)} · ${item.group==='primary'?'主要':'次要'} · 配額權重 ${(item.weight*100).toFixed(1)}%`));
      }
    }
    bubble.append(details);
  }
  if (turn.query === null) bubble.append(node('div', 'message-meta', '這輪未執行知識庫檢索'));
  const allSources = [...(turn.attachment_sources || []), ...turn.sources];
  if (allSources.length || turn.query) {
    const details = node('details', 'sources');
    const legacy = !turn.attachment_sources && turn.sources.some(source=>source.document_id);
    details.append(node('summary', '', legacy ? `${turn.sources.length} 則歷史文件來源（舊版）` : `${turn.sources.length} 則知識庫證據 · ${(turn.attachment_sources || []).length} 則附件片段`));
    if (turn.query && turn.query !== turn.question) details.append(node('div', 'query-label', `搜尋問題　${turn.query}`));
    for (const source of allSources) {
      const section = node('div', 'source');
      section.append(node('strong', '', `[${source.label}] ${source.name}`), node('p', '', source.text));
      if (typeof source.url === 'string' && /^\/api\/documents\/[A-Za-z0-9_-]{22}\/original(?:#page=\d+)?$/.test(source.url)) {
        const link = node('a', 'original-link', source.kind === 'image' ? '查看原始圖片 ↗' : '開啟原始文件 ↗');
        link.href = source.url; link.target = '_blank'; link.rel = 'noopener'; section.append(link);
        if (source.kind === 'image') {
          const image = node('img', 'source-image'); image.src = source.url; image.alt = source.name; image.loading = 'lazy'; section.append(image);
        }
      }
      details.append(section);
    }
    bubble.append(details);
  }
  if (turn.agents?.length) {
    const trace = node('details', 'sources agent-trace'); trace.append(node('summary', '', `檢索流程 · ${turn.agents.length} 個專責代理`));
    const names = {knowledge:'FiQA 知識庫代理',text:'文字代理',pdf:'PDF 代理',image:'圖片代理'};
    for (const agent of turn.agents) trace.append(node('p','message-meta',`${names[agent.kind] || agent.kind} · ${agent.status === 'failed' ? '失敗，未採用' : `${agent.candidates} 則候選`} · ${(agent.duration_ms/1000).toFixed(2)} 秒`));
    trace.append(node('p','message-meta',`主管規劃 ${((turn.planning_ms || 0)/1000).toFixed(2)} 秒 · 生成 ${((turn.generation_ms || 0)/1000).toFixed(2)} 秒`)); bubble.append(trace);
  }
}

function renderMessages(pendingQuestion = '') {
  const hasMessages = state.turns.length > 0 || !!pendingQuestion;
  el('welcome').hidden = hasMessages;
  messages.hidden = !hasMessages;
  messages.replaceChildren();
  for (const turn of state.turns) addTurn(turn);
  if (pendingQuestion) {
    message('user', pendingQuestion);
    message('assistant', '正在搜尋資料並準備回覆⋯', true);
  }
  el('memory-state').textContent = state.summary ? '記憶開啟 · 已有摘要' : '記憶開啟';
  requestAnimationFrame(() => { viewport.scrollTop = hasMessages ? viewport.scrollHeight : 0; });
}

function setActive(id) {
  state.active = id;
  try {
    if (id) localStorage.setItem('crag-active-conversation', id);
    else localStorage.removeItem('crag-active-conversation');
  } catch { /* Browser storage is optional. */ }
}

async function listConversations() {
  const info = await api('/api/state');
  state.conversations = info.conversations;
  state.ready = true;
  el('model-name').textContent = `Ollama · ${info.model}`;
  el('connection').dataset.state = 'online';
  el('connection').lastElementChild.textContent = '本機已連線';
  renderHistory();
}

async function openConversation(id) {
  if (state.busy) return;
  state.busy = true;
  canSend();
  error();
  try {
    const conversation = await api(`/api/conversations/${id}`);
    setActive(conversation.id);
    state.turns = conversation.turns;
    state.summary = conversation.summary;
    selectedAttachments.clear();
    loadDocuments();
    question.value = '';
    renderMessages();
    renderHistory();
  } catch (failure) {
    error(failure.message);
  } finally {
    state.busy = false;
    canSend();
  }
}

el('new-chat').addEventListener('click', () => {
  setActive(null);
  state.turns = [];
  state.summary = '';
  selectedAttachments.clear();
  loadDocuments();
  question.value = '';
  error();
  renderMessages();
  renderHistory();
  question.focus();
});

for (const button of document.querySelectorAll('.suggestion')) {
  button.addEventListener('click', () => {
    question.value = button.dataset.question;
    canSend();
    question.focus();
  });
}

question.addEventListener('input', canSend);
question.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    if (!send.disabled) composer.requestSubmit();
  }
});

composer.addEventListener('submit', async (event) => {
  event.preventDefault();
  const text = question.value.trim();
  if (!text || state.busy || !state.ready) return;
  const retrievalMode = mode.value;
  state.busy = true;
  error();
  question.value = '';
  canSend();
  renderMessages(text);
  try {
    if (!state.active) {
      const conversation = await api('/api/conversations', {});
      setActive(conversation.id);
    }
    const turn = await api(`/api/conversations/${state.active}/turns`, { question: text, mode: retrievalMode, attachment_ids: [...selectedAttachments] });
    state.turns.push(turn);
    selectedAttachments.clear();
    loadDocuments();
    if (turn.uses_summary) state.summary = state.summary || 'available';
    renderMessages();
    try { await listConversations(); } catch { /* The reply has already been saved. */ }
  } catch (failure) {
    if (!question.value) question.value = text;
    error(failure.message || '連線中斷，請重試。');
    renderMessages();
  } finally {
    state.busy = false;
    canSend();
  }
});

async function initialize() {
  try {
    await listConversations();
    await loadDocuments();
    let saved = null;
    try { saved = localStorage.getItem('crag-active-conversation'); } catch { /* Optional. */ }
    if (state.conversations.some((item) => item.id === saved)) await openConversation(saved);
    canSend();
  } catch {
    el('connection').dataset.state = 'offline';
    el('connection').lastElementChild.textContent = '連線中斷';
    error('無法連到本機服務。請確認 cRAG Studio 終端仍在執行，再重新整理。');
  }
}

initialize();

async function loadDocuments() {
  clearTimeout(documentPoll);
  try {
    const info = await api('/api/documents');
    documentRows = info.documents;
    const labels = {queued:'等待處理',parsing:'解析中',waiting_model:'等待本機模型',rewriting:'改寫中',ready:'可附加',failed:'處理失敗'};
    el('document-count').textContent = `本次附件 ${selectedAttachments.size} / 3`;
    el('document-list').replaceChildren();
    if (!info.documents.length) el('document-list').append(node('p','', 'PDF、圖片、Markdown 僅作為提問附件，不加入 FiQA 知識庫。'));
    for (const doc of info.documents) {
      const row = node('label','document-entry');
      const name = node('span','attachment-name');
      const checkbox = document.createElement('input'); checkbox.type='checkbox'; checkbox.checked=selectedAttachments.has(doc.id); checkbox.disabled=state.busy;
      checkbox.addEventListener('change',()=>{
        if (checkbox.checked && selectedAttachments.size>=3) {checkbox.checked=false; error('每則問題最多附加 3 份檔案。'); return;}
        if (checkbox.checked) selectedAttachments.add(doc.id); else selectedAttachments.delete(doc.id);
        el('document-count').textContent=`本次附件 ${selectedAttachments.size} / 3`;canSend();
      });
      name.append(checkbox,node('strong','',doc.name));
      row.append(name,node('span','',labels[doc.status] || doc.status));
      if (doc.error) row.append(node('p','document-error',doc.error));
      el('document-list').append(row);
    }
    el('parser-status').textContent = info.parser.configured ? '附件解析：PDF／圖片送至 LlamaParse；Markdown 在本機處理。附件不建立向量索引。單檔 10 MiB，PDF 最多前 100 頁。' : 'Markdown 可直接附加；PDF／圖片需設定 LlamaParse API key。附件不加入知識庫。';
    const pending = info.documents.filter(d=>selectedAttachments.has(d.id) && !['ready','failed'].includes(d.status));
    el('upload-status').textContent = pending.length ? `${pending.length} 份附件處理中` : '';
    canSend();
    if (pending.length) documentPoll = setTimeout(loadDocuments,2500);
  } catch (failure) { error(failure.message); documentPoll = setTimeout(loadDocuments,5000); }
}

el('upload-document').addEventListener('click',()=>el('document-file').click());
el('document-file').addEventListener('change',async event=>{
  const file = event.target.files[0]; if (!file) return;
  if (selectedAttachments.size >= 3) {error('每則問題最多附加 3 份檔案。');event.target.value='';return;}
  uploadBusy = true; canSend(); error();
  try {
    if (file.size > 10*1024*1024) throw new Error('單檔上限為 10 MiB。');
    el('upload-status').textContent='正在上傳⋯';
    const encoded = await new Promise((resolve,reject)=>{const reader = new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error('無法讀取檔案。'));reader.readAsDataURL(file);});
    const attachment=await api('/api/documents',{name:file.name,content_base64:encoded});
    selectedAttachments.add(attachment.id);
    el('document-library').open=true; await loadDocuments();
  } catch (failure) { error(failure.message || '上傳失敗。'); el('upload-status').textContent=''; }
  finally { event.target.value=''; uploadBusy=false;canSend(); }
});
