const datasetList = document.getElementById('datasetList');
const selectAllDatasets = document.getElementById('selectAllDatasets');
const messages = document.getElementById('messages');
const chatForm = document.getElementById('chatForm');
const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const chatTitle = document.getElementById('chatTitle');

let datasets = [];
let sessionDatasets = [];
let sessionHistory = [];
try {
  sessionDatasets = JSON.parse(sessionStorage.getItem('chatSessionDatasets') || '[]');
} catch (error) { /* An empty session can still use saved files. */ }

function appendMessage(role, content) {
  const bubble = document.createElement('div');
  bubble.className = `message ${role}`;
  bubble.textContent = content;
  messages.appendChild(bubble);
  messages.scrollTop = messages.scrollHeight;
}

async function getJson(url, options) {
  const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', ...options});
  if (response.status === 401) {
    window.location.replace('/login');
    throw new Error('Tu sesión terminó.');
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Error en la solicitud.');
  return data;
}

function selectedDatasetIds() {
  return Array.from(datasetList.querySelectorAll('input:checked')).map(input => input.value);
}

let conversationId = null;
let chatBusy = false;

function loadMessages() {
  if (chatBusy) return;
  conversationId = null;
  sessionHistory = [];
  messages.replaceChildren();
  chatTitle.textContent = 'Nuevo chat';
  appendMessage('assistant', 'Selecciona tus archivos y escribe una pregunta para comenzar.');
  datasetList.querySelectorAll('input').forEach(input => {input.disabled = false;});
  syncSelectAll();
}

async function loadConversations() {
  const list = document.getElementById('conversationList');
  try {
    const data = await getJson('/api/conversations');
    list.replaceChildren();
    if (!data.conversations.length) list.textContent = 'Tus conversaciones aparecerán aquí.';
    data.conversations.forEach(conversation => {
      const row = document.createElement('div');
      row.className = 'conversation-row';
      const open = document.createElement('button');
      open.type = 'button'; open.className = 'outline conversation-open';
      open.textContent = conversation.title;
      open.setAttribute('aria-current', String(conversation.id === conversationId));
      open.onclick = async () => {
        if (chatBusy) return;
        try {
          const chat = await getJson(`/api/conversations/${conversation.id}`);
          conversationId = chat.id;
          chatTitle.textContent = chat.title;
          messages.replaceChildren();
          appendMessage('assistant', 'Archivos de este chat: ' + chat.datasets.map(file => file.filename).join(', '));
          chat.messages.forEach(message => appendMessage(message.role, message.content));
          datasetList.querySelectorAll('input').forEach(input => {input.checked = false; input.disabled = true;});
          selectAllDatasets.checked = false; selectAllDatasets.indeterminate = false; selectAllDatasets.disabled = true;
          await loadConversations();
        } catch (error) {appendMessage('assistant', error.message);}
      };
      const rename = document.createElement('button');
      rename.type = 'button'; rename.className = 'outline'; rename.textContent = 'Renombrar';
      rename.onclick = async () => {
        if (chatBusy) return;
        const title = prompt('Nombre de la conversación', conversation.title);
        if (!title || !title.trim()) return;
        try {
          await getJson(`/api/conversations/${conversation.id}`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify({title:title.trim()})});
          if (conversationId === conversation.id) chatTitle.textContent = title.trim();
          await loadConversations();
        } catch (error) {appendMessage('assistant', error.message);}
      };
      const remove = document.createElement('button');
      remove.type = 'button'; remove.className = 'outline'; remove.textContent = 'Eliminar';
      remove.onclick = async () => {
        if (chatBusy || !confirm('¿Eliminar esta conversación y su historial?')) return;
        try {
          await getJson(`/api/conversations/${conversation.id}`, {method:'DELETE'});
          if (conversationId === conversation.id) loadMessages();
          await loadConversations();
        } catch (error) {appendMessage('assistant', error.message);}
      };
      const date = document.createElement('small');
      date.className = 'conversation-date muted';
      date.textContent = new Date(conversation.updated_at * 1000).toLocaleString('es-SV', {dateStyle: 'medium', timeStyle: 'short'});
      row.append(open, date, rename, remove); list.appendChild(row);
    });
  } catch (error) {list.textContent = error.message;}
}

function syncSelectAll() {
  const total = datasetList.querySelectorAll('input').length;
  const selected = selectedDatasetIds().length;
  selectAllDatasets.disabled = total === 0;
  selectAllDatasets.checked = total > 0 && selected === total;
  selectAllDatasets.indeterminate = selected > 0 && selected < total;
}

selectAllDatasets.onchange = () => {
  datasetList.querySelectorAll('input').forEach(input => {
    input.checked = selectAllDatasets.checked;
  });
  syncSelectAll();
  loadMessages();
};

async function loadDatasets() {
  try {
    const data = await getJson('/api/datasets');
    datasets = await mergeChatDatasets(sessionDatasets, data.datasets);
    datasetList.replaceChildren();
    syncSelectAll();
    if (!datasets.length) {
      datasetList.textContent = 'Carga archivos desde el dashboard para iniciar un nuevo chat.';
      appendMessage('assistant', 'Carga archivos o abre una conversación del historial.');
      return;
    }
    datasets.forEach(dataset => {
      const label = document.createElement('label');
      label.className = 'dataset-choice';
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = dataset.id;
      checkbox.onchange = () => {
        syncSelectAll();
        loadMessages();
      };
      const name = document.createElement('span');
      name.textContent = `${dataset.filename}${dataset.temporary ? ' · Esta sesión' : dataset.inSession ? ' · Guardado y en esta sesión' : ' · Guardado'}`;
      label.append(checkbox, name);
      datasetList.appendChild(label);
    });
    syncSelectAll();
    appendMessage('assistant', 'Selecciona uno o más archivos para comenzar.');
  } catch (error) {
    appendMessage('assistant', error.message);
  }
}

// Compare data independently of the order of object keys, preserving row order.
function datasetKey(dataset) {
  return JSON.stringify([dataset.filename, dataset.rows.map(row =>
    Object.keys(row).sort().map(key => [key, row[key]]))]);
}

async function mergeChatDatasets(sessionFiles, savedFiles) {
  const sessionNames = new Set(sessionFiles.map(file => file.filename));
  const matches = await Promise.all(savedFiles.map(async file => {
    if (!sessionNames.has(file.filename)) return null;
    try {
      return {id: file.id, key: datasetKey(await getJson(`/api/datasets/${encodeURIComponent(file.id)}`))};
    } catch (error) {return null;}
  }));
  const savedByKey = new Map(matches.filter(Boolean).map(match => [match.key, match.id]));
  const inSession = new Set();
  const seen = new Set();
  const temporary = [];
  sessionFiles.forEach((file, index) => {
    const key = datasetKey(file);
    if (seen.has(key)) return;
    seen.add(key);
    const savedId = savedByKey.get(key);
    if (savedId) inSession.add(savedId);
    else temporary.push({...file, id: `session:${index}`, temporary: true});
  });
  return [...temporary, ...savedFiles.map(file => ({...file, inSession: inSession.has(file.id)}))];
}

chatForm.addEventListener('submit', async event => {
  event.preventDefault();
  const message = chatInput.value.trim();
  const datasetIds = selectedDatasetIds();
  if (chatBusy || !message || (!conversationId && !datasetIds.length)) return;
  chatBusy = true;
  chatInput.value = '';
  sendBtn.disabled = true;
  appendMessage('user', message);
  appendMessage('assistant', 'Analizando los datos…');
  try {
    if (!conversationId) {
      const created = await getJson('/api/conversations', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message,
          dataset_ids: datasetIds.filter(id => !id.startsWith('session:')),
          session_datasets: datasets.filter(dataset => dataset.temporary && datasetIds.includes(dataset.id))
            .map(dataset => ({filename: dataset.filename, rows: dataset.rows})),
        }),
      });
      conversationId = created.id;
      chatTitle.textContent = message.slice(0, 120);
    }
    datasetList.querySelectorAll('input').forEach(input => {input.disabled = true;});
    selectAllDatasets.disabled = true;
    const data = await getJson('/api/chat', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message, conversation_id: conversationId}),
    });
    messages.lastElementChild.remove();
    appendMessage('assistant', data.answer);
    sessionHistory.push({role: 'user', content: message}, {role: 'assistant', content: data.answer});
  } catch (error) {
    messages.lastElementChild.remove();
    appendMessage('assistant', error.message);
  } finally {
    chatBusy = false;
    sendBtn.disabled = false;
    await loadConversations();
    chatInput.focus();
  }
});

document.getElementById('newChatBtn').onclick = () => {
  if (chatBusy) return;
  loadMessages(); loadConversations();
};

document.getElementById('clearViewBtn').onclick = () => {
  if (chatBusy) return;
  messages.replaceChildren();
  appendMessage('assistant', 'Vista limpiada. El historial guardado no fue eliminado.');
};

loadConversations();
loadDatasets();
