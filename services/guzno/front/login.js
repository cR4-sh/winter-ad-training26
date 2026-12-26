const $ = selector => document.querySelector(selector);

async function api(path, options = {}) {
  const response = await fetch(path, { credentials: 'same-origin', ...options });
  let data = null;
  try { data = await response.json(); } catch {}
  if (!response.ok) throw new Error(data?.error || `HTTP ${response.status}`);
  return data;
}

async function redirectAuthenticatedSession() {
  try {
    await api('/api/session/me');
    location.replace('/panel.html');
  } catch {}
}

function showForm(name) {
  $('#loginForm').classList.toggle('hidden', name !== 'login');
  $('#registerForm').classList.toggle('hidden', name !== 'register');
  $('#loginError').textContent = '';
  $('#registerError').textContent = '';
}

async function authenticate(login, password) {
  await api('/api/system/auth', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      authType: 'password',
      login,
      password,
      keyCloakAccessToken: '',
    }),
  });
}

$('#showRegister').addEventListener('click', () => showForm('register'));
$('#showLogin').addEventListener('click', () => showForm('login'));

$('#loginForm').addEventListener('submit', async event => {
  event.preventDefault();
  $('#loginError').textContent = '';
  try {
    await authenticate($('#loginName').value, $('#loginPassword').value);
    location.replace('/panel.html');
  } catch (error) {
    $('#loginError').textContent = error.message;
  }
});

$('#registerForm').addEventListener('submit', async event => {
  event.preventDefault();
  $('#registerError').textContent = '';
  const login = $('#registerLogin').value.trim();
  const password = $('#registerPassword').value;
  const displayName = $('#registerDisplayName').value.trim();
  try {
    await api('/api/system/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ login, password, displayName }),
    });
    await authenticate(login, password);
    location.replace('/panel.html');
  } catch (error) {
    $('#registerError').textContent = error.message;
  }
});

redirectAuthenticatedSession();
