(() => {
  if (location.protocol === 'file:') {
    location.replace('http://127.0.0.1:8765/login' + location.hash);
    return;
  }

  const form = document.getElementById('workbenchLoginForm');
  const account = document.getElementById('loginAccount');
  const password = document.getElementById('loginPassword');
  const toggle = document.getElementById('loginPasswordToggle');
  const failure = document.getElementById('loginFailure');
  const submit = form.querySelector('button[type="submit"]');
  const pages = new Set(['search', 'leads', 'records', 'sources', 'ai-writing', 'send-settings']);

  function showError(input, visible) {
    input.setAttribute('aria-invalid', String(visible));
    document.getElementById(input.getAttribute('aria-describedby')).hidden = !visible;
  }

  for (const input of [account, password]) {
    input.addEventListener('input', () => {
      showError(input, false);
      failure.hidden = true;
    });
  }

  toggle.addEventListener('click', () => {
    const visible = password.type === 'password';
    password.type = visible ? 'text' : 'password';
    toggle.classList.toggle('is-revealed', visible);
    toggle.setAttribute('aria-label', visible ? '隐藏密码' : '显示密码');
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const username = account.value.trim();
    failure.hidden = true;
    showError(account, !username);
    showError(password, !password.value);
    if (!username || !password.value) {
      (username ? password : account).focus();
      return;
    }

    submit.disabled = true;
    submit.textContent = '正在登录…';
    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password: password.value }),
        signal: AbortSignal.timeout(10000),
      });
      if (response.status === 204) {
        password.value = '';
        const page = location.hash.slice(1);
        location.replace('/#' + (pages.has(page) ? page : 'search'));
        return;
      }
      if (response.status === 401) {
        failure.textContent = '账号或密码错误，请重试。';
        failure.hidden = false;
        password.focus();
        password.select();
        return;
      }
      throw new Error();
    } catch {
      failure.textContent = '暂时无法登录，请稍后重试。';
      failure.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = '登录';
    }
  });
})();
