const state = { user: null, avatar: null, units: [], students: [] };
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const cameraMediaByLabel = new Map([
  ['Class A', '/classA.mp4'],
  ['Class B', '/classB.mp4'],
  ['Dining room', '/cafe.mp4'],
]);
const cameraMediaVersion = '20260826-1';
const titles = {
  overview: 'Overview',
  cameras: 'Cams',
  access: 'Devices',
  students: 'Students',
};

async function api(path, options = {}) {
  const init = { credentials: 'same-origin', ...options };
  if (init.body && !(init.body instanceof FormData)) {
    init.headers = { 'Content-Type': 'application/json', ...(init.headers || {}) };
    if (typeof init.body !== 'string') init.body = JSON.stringify(init.body);
  }
  const response = await fetch(path, init);
  let data = null;
  try { data = await response.json(); } catch {}
  if (!response.ok) throw new Error(data?.error || `HTTP ${response.status}`);
  return data;
}

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.add('show');
  setTimeout(() => node.classList.remove('show'), 2600);
}

function esc(value) {
  return String(value ?? '').replace(/[&<>'"]/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;',
  }[character]));
}

function renderAvatar(avatar) {
  const image = $('#profileAvatar');
  if (avatar?.hasAvatar) {
    image.src = `/api/session/avatar?t=${avatar.updatedAt || Date.now()}`;
    image.classList.remove('hidden');
  } else {
    image.classList.add('hidden');
    image.removeAttribute('src');
  }
}

async function boot() {
  try {
    const me = await api('/api/session/me');
    await enterPanel(me.user, me.avatar);
  } catch {
    location.replace('/');
  }
}

async function enterPanel(user, avatar) {
  state.user = user;
  state.avatar = avatar;
  $('#app').classList.remove('hidden');
  $('#displayName').textContent = user.displayName;
  renderAvatar(avatar);
  await Promise.all([loadUnits(), loadStudents()]);
}

$('#logout').addEventListener('click', async () => {
  try { await api('/api/session/logout', { method: 'POST' }); } catch {}
  location.replace('/');
});

$('#nav').addEventListener('click', event => {
  const button = event.target.closest('button[data-view]');
  if (button) showView(button.dataset.view);
});

$$('[data-jump]').forEach(button => {
  button.addEventListener('click', () => showView(button.dataset.jump));
});

function showView(name) {
  $$('#nav button').forEach(button => button.classList.toggle('active', button.dataset.view === name));
  $$('.view').forEach(view => view.classList.toggle('active', view.id === `view-${name}`));
  const pageTitle = $('#pageTitle');
  if (pageTitle) pageTitle.textContent = titles[name];
}

const profileDialog = $('#profileDialog');
$('#openProfile').addEventListener('click', () => {
  const form = $('#profileForm');
  form.reset();
  form.elements.displayName.value = state.user?.displayName || '';
  $('#profileFormError').textContent = '';
  profileDialog.showModal();
});

$('#profileForm').addEventListener('submit', async event => {
  if (event.submitter?.value === 'cancel') return;
  event.preventDefault();
  const form = event.currentTarget;
  const avatarFile = form.elements.avatar.files[0];
  try {
    await api('/api/session/profile', {
      method: 'PUT',
      body: { displayName: form.elements.displayName.value },
    });
    if (avatarFile) {
      const upload = new FormData();
      upload.append('image', avatarFile);
      await api('/api/session/avatar', { method: 'POST', body: upload });
    }
    profileDialog.close();
    const me = await api('/api/session/me');
    state.user = me.user;
    state.avatar = me.avatar;
    $('#displayName').textContent = me.user.displayName;
    renderAvatar(me.avatar);
    toast('Profile updated.');
  } catch (error) {
    $('#profileFormError').textContent = error.message;
  }
});

async function loadUnits() {
  state.units = await api('/api/units');
  renderCameras();
  renderUnits();
}

function cameraMedia(unit) {
  if (unit.hasPreview && unit.previewOwned) {
    const url = `/api/units/${unit.id}/preview?v=${unit.previewUpdatedAt || Date.now()}`;
    if (String(unit.previewMime || '').startsWith('video/')) {
      return `<video class="camera-video" controls muted loop playsinline preload="metadata" aria-label="${esc(unit.label)} camera preview">
        <source src="${url}" type="${esc(unit.previewMime)}">
      </video>`;
    }
    return `<img class="camera-video" src="${url}" alt="${esc(unit.label)} camera preview">`;
  }
  const mediaPath = cameraMediaByLabel.get(unit.label);
  if (mediaPath) {
    return `<video class="camera-video" autoplay muted loop playsinline preload="auto" aria-label="${esc(unit.label)} camera feed">
        <source src="${mediaPath}?v=${cameraMediaVersion}" type="video/mp4">
      </video>`;
  }
  return `<div class="camera-placeholder" role="img" aria-label="${esc(unit.label)} preview unavailable">
        <span>Preview unavailable</span>
      </div>`;
}

function cameraCard(unit) {
  return `<article class="feed-card" data-camera="${unit.id}">
    <div class="feed-screen">
      ${cameraMedia(unit)}
      <div class="scanline"></div>
      <div class="camera-overlay">
        <span class="cam-id">CAM-${String(unit.id).padStart(2, '0')}</span>
        <time class="camera-clock"></time>
      </div>
    </div>
    <div class="feed-meta">
      <div><strong>${esc(unit.label)}</strong><small>${esc(unit.zone)}</small></div>
      <div class="feed-meta-actions">
        <button class="row-button" data-upload-preview="${unit.id}">Media</button>
        <button class="row-button" data-shot="${unit.id}">Snapshot</button>
      </div>
    </div>
  </article>`;
}

function renderCameras() {
  const cameras = state.units.filter(unit => unit.type === 'camera');
  $('#cameraFeeds').innerHTML = cameras.map(cameraCard).join('');
  $('#overviewFeeds').innerHTML = cameras.slice(0, 2).map(cameraCard).join('');
  $$('.camera-video').forEach(video => {
    if (video.tagName === 'VIDEO') {
      video.defaultMuted = true;
      video.muted = true;
      video.playsInline = true;
      video.load();
      video.play().catch(() => {});
    }
  });
  updateCameraClocks();
  $$('[data-shot]').forEach(button => {
    button.addEventListener('click', () => takeSnapshot(Number(button.dataset.shot)));
  });
  $$('[data-upload-preview]').forEach(button => {
    button.addEventListener('click', () => choosePreview(Number(button.dataset.uploadPreview)));
  });
}

const previewFileInput = $('#previewFileInput');
let previewTargetId = null;
function choosePreview(unitId) {
  previewTargetId = unitId;
  previewFileInput.value = '';
  previewFileInput.click();
}

previewFileInput.addEventListener('change', async () => {
  const file = previewFileInput.files[0];
  if (!file || !previewTargetId) return;
  const upload = new FormData();
  upload.append('preview', file);
  try {
    await api(`/api/units/${previewTargetId}/preview`, { method: 'POST', body: upload });
    toast('Camera preview updated.');
    await loadUnits();
  } catch (error) {
    toast(error.message);
  } finally {
    previewTargetId = null;
  }
});

function cameraTimestamp(date) {
  const pad = value => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function updateCameraClocks() {
  const now = new Date();
  const timestamp = cameraTimestamp(now);
  $$('.camera-clock').forEach(clock => {
    clock.dateTime = now.toISOString();
    clock.textContent = timestamp;
  });
}

setInterval(updateCameraClocks, 1000);

function renderUnits() {
  const devices = state.units.filter(unit => unit.type !== 'camera');
  $('#unitRows').innerHTML = devices.map(unit => `<tr>
    <td>#${unit.id}</td>
    <td><strong>${esc(unit.label)}</strong><br><small>${esc(unit.address)}</small></td>
    <td>${esc(unit.type)}</td>
    <td>${esc(unit.zone)}</td>
    <td><button class="row-button" data-pulse="${unit.id}">Toggle</button></td>
  </tr>`).join('');

  $$('[data-pulse]').forEach(button => {
    button.addEventListener('click', async () => {
      try {
        await api(`/api/units/${button.dataset.pulse}/pulse`, { method: 'POST' });
        toast('Command sent to the field device.');
      } catch (error) {
        toast(error.message);
      }
    });
  });
}

function initials(name) {
  return String(name || '').split(/\s+/).filter(Boolean).slice(0, 2)
    .map(part => part[0].toUpperCase()).join('');
}

function directoryPhoto(kind, item, name) {
  const hasImage = item.hasAvatar;
  const canRender = String(item.avatarType || '').startsWith('image/');
  const endpoint = `/api/students/${item.id}/avatar`;
  const image = hasImage && canRender
    ? `<img src="${endpoint}?v=${item.updatedAt}" alt="${esc(name)}">`
    : '';
  return `<div class="directory-photo">
    <span>${esc(initials(name))}</span>${image}
  </div>`;
}

function bindDirectoryImageFallbacks() {
  $$('.directory-photo img').forEach(image => {
    image.addEventListener('error', () => image.remove(), { once: true });
  });
}

async function loadStudents() {
  state.students = await api('/api/students');
  renderStudents();
}

function renderStudents() {
  const query = ($('#studentSearch')?.value || '').trim().toLowerCase();
  const students = state.students.filter(student =>
    [student.fullName, student.cohort, student.email, student.phone]
      .some(value => String(value).toLowerCase().includes(query))
  );
  $('#studentGrid').innerHTML = students.map(student => `<article class="student-card">
    ${directoryPhoto('student', student, student.fullName)}
    <div class="student-details">
      <span class="cohort-badge">${esc(student.cohort)}</span>
      <strong>${esc(student.fullName)}</strong>
      <small>${esc(student.email)}</small>
      <small>${esc(student.phone)}</small>
    </div>
    <button class="row-button" data-edit-student="${student.id}">Edit profile</button>
  </article>`).join('');
  bindDirectoryImageFallbacks();
}

$('#studentSearch').addEventListener('input', renderStudents);

const studentDialog = $('#studentDialog');
$('#studentGrid').addEventListener('click', event => {
  const button = event.target.closest('[data-edit-student]');
  if (!button) return;
  const student = state.students.find(item => item.id === Number(button.dataset.editStudent));
  if (!student) return;
  const form = $('#studentForm');
  form.reset();
  form.elements.id.value = student.id;
  form.elements.fullName.value = student.fullName;
  form.elements.cohort.value = student.cohort;
  form.elements.email.value = student.email;
  form.elements.phone.value = student.phone;
  form.elements.image.accept = student.legacyProfile
    ? 'image/png,image/jpeg,text/html,application/xhtml+xml,application/xml,text/xml,.html,.htm,.xml'
    : 'image/png,image/jpeg';
  $('#studentUploadNote').textContent = student.legacyProfile
    ? 'PNG, JPEG, HTML, or XML, up to 2 MB.'
    : 'PNG or JPEG, up to 2 MB.';
  $('#studentFormError').textContent = '';
  studentDialog.showModal();
});

$('#studentForm').addEventListener('submit', async event => {
  if (event.submitter?.value === 'cancel') return;
  event.preventDefault();
  const form = event.currentTarget;
  const id = Number(form.elements.id.value);
  const image = form.elements.image.files[0];
  try {
    await api(`/api/students/${id}`, {
      method: 'PUT',
      body: {
        fullName: form.elements.fullName.value,
        cohort: form.elements.cohort.value,
        email: form.elements.email.value,
        phone: form.elements.phone.value,
      },
    });
    if (image) {
      const upload = new FormData();
      upload.append('image', image);
      await api(`/api/students/${id}/avatar`, { method: 'POST', body: upload });
    }
    studentDialog.close();
    await loadStudents();
    toast('Student profile updated.');
  } catch (error) {
    $('#studentFormError').textContent = error.message;
  }
});

const unitDialog = $('#unitDialog');
$('#openAddCamera').addEventListener('click', () => openUnitDialog('camera'));
$('#openAddUnit').addEventListener('click', () => openUnitDialog('door'));

function openUnitDialog(type) {
  $('#unitForm').reset();
  $('#unitForm [name=type]').value = type;
  $('#dialogTitle').textContent = type === 'camera' ? 'Add camera' : 'Add device';
  $('#unitFormError').textContent = '';
  unitDialog.showModal();
}

$('#unitForm').addEventListener('submit', async event => {
  if (event.submitter?.value === 'cancel') return;
  event.preventDefault();
  const form = event.currentTarget;
  const previewFile = form.elements.preview.files[0];
  const body = {
    label: form.elements.label.value,
    type: form.elements.type.value,
    address: form.elements.address.value,
    zone: form.elements.zone.value,
  };
  try {
    const unit = await api('/api/units', { method: 'POST', body });
    await api(`/api/units/${unit.id}/activate`, { method: 'POST' });
    if (previewFile) {
      const upload = new FormData();
      upload.append('preview', previewFile);
      await api(`/api/units/${unit.id}/preview`, { method: 'POST', body: upload });
    }
    unitDialog.close();
    toast('Device added to the registry.');
    await loadUnits();
  } catch (error) {
    $('#unitFormError').textContent = error.message;
  }
});

async function takeSnapshot(id) {
  let socket;
  try {
    const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
    socket = new WebSocket(`${protocol}://${location.host}/api/ws`);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Media bus subscription timed out.')), 9000);
      socket.onerror = () => reject(new Error('WebSocket connection failed.'));
      socket.onmessage = event => {
        const packet = JSON.parse(event.data);
        if (packet.uid) {
          socket.send(JSON.stringify({ subscribe: 'ws_sysserver' }));
        }
        if (packet.from === 'ws_sysserver' && packet.subscribe === 'success') {
          clearTimeout(timer);
          resolve();
        }
      };
    });
    socket.send(JSON.stringify({
      to: 'ws_sysserver',
      message: { Cmd: 'camera_live_init', DeviceID: id, TemplateID: 1001, PointID: `ui-${Date.now()}`, isStream: false },
    }));
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('The camera did not respond.')), 9000);
      socket.onmessage = event => {
        const packet = JSON.parse(event.data);
        const message = packet.message || {};
        if (message.status === 'camera_image') {
          socket.send(JSON.stringify({ to: 'ws_sysserver', message: { Cmd: 'camera_ack', DeviceID: id } }));
        }
        if (message.status === 'camera_ready') {
          socket.send(JSON.stringify({ to: 'ws_sysserver', message: { Cmd: 'camera_photo', DeviceID: id, RecordID: `manual-${Date.now()}` } }));
        }
        if (message.status === 'camera_photo_saved') {
          clearTimeout(timer);
          resolve();
        }
        if (message.status === 'camera_message') {
          clearTimeout(timer);
          reject(new Error(message.message || 'The media operation was rejected.'));
        }
      };
    });
    toast('Snapshot saved to the video archive.');
  } catch (error) {
    toast(error.message);
  } finally {
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ to: 'ws_sysserver', message: { Cmd: 'camera_live_close', DeviceID: id } }));
      setTimeout(() => socket.close(), 80);
    }
  }
}

boot();
