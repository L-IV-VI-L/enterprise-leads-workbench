(() => {
  const apiRoot = '/api/ai-writing';
  const migrationMark = 'enterprise-leads.migration-complete.v1';
  const migrationKeys = [STORAGE_KEY, SEND_CONTENT_KEY, SEND_RATE_KEY, ...SOURCES.map(({ k }) => SOURCE_API_STATUS_PREFIX + k)];
  const profileControls = {
    name: '#aiCompanyName', products: '#aiCompanyProducts',
    advantages: '#aiCompanyAdvantages', signature: '#aiCompanySignature',
  };
  const optionControls = { target: '#aiTarget', purpose: '#aiPurpose', length_range: '#aiLengthRange' };
  const mailFields = [
    ['subject', '#aiDraftSubject', '#aiDraftSubjectError', '邮件主题'],
    ['body', '#aiDraftBody', '#aiDraftBodyError', '邮件正文'],
  ];
  const lengths = { short: [100, 180], medium: [181, 300], long: [301, 500] };
  let drafts = [];
  let loadingDrafts = false;
  let draftLoadError = '';
  let loadVersion = 0;
  let editorOpen = false;
  let draftId = '';
  let savedEditor = '';
  let savedProfile = '';
  let busy = '';
  let applyingDraft = false;

  function feedback(selector, message = '') {
    const item = $(selector);
    item.textContent = message;
    item.hidden = !message;
  }

  async function request(path, method = 'GET', value) {
    let response;
    try {
      response = await fetch(apiRoot + path, {
        method,
        cache: 'no-store',
        signal: AbortSignal.timeout(90000),
        ...(value && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }),
      });
    } catch {
      throw new Error('无法连接本地写作服务，请检查服务后重试。');
    }
    if (response.status === 401) {
      goToWorkbenchLogin();
      throw new Error('登录已过期，请重新登录。');
    }
    const result = await response.json().catch(() => null);
    if (!response.ok || (result === null && path !== '/profile')) {
      throw new Error(typeof result?.detail === 'string' ? result.detail : '写作服务暂时无法处理请求，请稍后重试。');
    }
    return result;
  }

  function readControls(controls) {
    return Object.fromEntries(Object.entries(controls).map(([key, selector]) => [key, fieldValue(selector)]));
  }

  function fillControls(controls, record) {
    for (const [key, selector] of Object.entries(controls)) $(selector).value = record[key] ?? '';
  }

  function setMailFields(fields, draft) {
    for (const [key, control, error] of fields) {
      $(control).value = draft[key] || '';
      showFieldError(control, error, false);
    }
  }

  function currentDraft() {
    return { subject: fieldValue('#aiDraftSubject'), body: fieldValue('#aiDraftBody'), options: readControls(optionControls) };
  }

  function refreshEditor() {
    const { subject, body, options } = currentDraft();
    const [minimum, maximum] = lengths[options.length_range];
    const count = Array.from(body.replace(/\s/gu, '')).length;
    $('#aiDraftCount').textContent = `${NUMBER.format(count)} 字 · 目标 ${minimum}–${maximum} 字`;
    $('#aiDraftLengthNotice').hidden = !count || (count >= minimum && count <= maximum);
    const hasDraft = Boolean(subject && body);
    $('#aiSaveDraft').classList.toggle('btn--primary', hasDraft);
    $('#aiSaveDraft').classList.toggle('btn--default', !hasDraft);
    $('#aiGenerate').classList.toggle('btn--primary', !hasDraft);
    $('#aiGenerate').classList.toggle('btn--default', hasDraft);
    $('#aiGenerate').textContent = busy === 'generate' ? '正在生成…' : hasDraft ? '重新生成' : '生成邮件';
    $('#aiEditorTitle').textContent = draftId ? '编辑文稿' : '新建文稿';
    $('#aiSaveDraft').textContent = busy === 'draft' ? '正在保存…' : draftId ? '更新文稿' : '保存新文稿';
    $('#aiSaveDraftCopy').hidden = !draftId;
    $('#aiSaveDraftCopy').textContent = busy === 'draft-copy' ? '正在另存…' : '另存为新文稿';
    $('#aiSaveProfile').textContent = busy === 'profile' ? '正在保存…' : '保存企业资料';
  }

  function setBusy(action = '') {
    busy = action;
    const editor = $('#aiDraftEditor');
    editor.setAttribute('aria-busy', String(Boolean(action)));
    for (const input of editor.querySelectorAll('input, select, textarea, button')) input.disabled = Boolean(action);
    $('#aiBackToDrafts').disabled = Boolean(action);
    refreshEditor();
  }

  function readValidProfile() {
    const profile = readControls(profileControls);
    const missing = ['name', 'products'].filter((key) => !profile[key]);
    for (const key of ['name', 'products']) {
      showFieldError(profileControls[key], `${profileControls[key]}Error`, missing.includes(key));
    }
    if (missing.length) {
      $(profileControls[missing[0]]).focus();
      return null;
    }
    return profile;
  }

  function renderDraftList() {
    const showTable = !loadingDrafts && !draftLoadError && drafts.length;
    $('#aiDraftTable').hidden = !showTable;
    $('#aiDraftLoading').hidden = !loadingDrafts;
    $('#aiDraftEmpty').hidden = loadingDrafts || Boolean(showTable);
    $('#aiDraftTotal').hidden = !showTable;
    $('#aiDraftTotal').textContent = `共 ${NUMBER.format(drafts.length)} 篇`;
    $('#aiDraftStateTitle').textContent = draftLoadError ? '文稿加载失败' : '还没有邮件文稿';
    $('#aiDraftStateDetail').textContent = draftLoadError || '新建文稿后可生成主题和正文。';
    $('#aiRetryDrafts').hidden = !draftLoadError;
    $('#aiDraftRows').innerHTML = drafts.map((draft) => `<tr>
      <td class="ellipsis" title="${escapeHtml(draft.subject)}">${escapeHtml(draft.subject)}</td>
      <td class="num">${NUMBER.format(draft.character_count)}</td>
      <td class="ellipsis">${escapeHtml(dateTime(draft.updated_at))}</td>
      <td><button class="btn btn--text btn--sm" type="button" data-ai-draft="${escapeHtml(draft.id)}">编辑文稿</button></td>
    </tr>`).join('');
  }

  function renderDraftPicker() {
    const select = $('#sendAiDraftChoice');
    const selected = select.value;
    const options = drafts.map((draft) => [draft.id, draft.subject]);
    setOptions('#sendAiDraftChoice', options, loadingDrafts ? '正在加载文稿…' : '选择文稿');
    if (drafts.some(({ id }) => id === selected)) select.value = selected;
    select.disabled = loadingDrafts || !drafts.length || Boolean(draftLoadError);
    $('#sendApplyAiDraft').disabled = applyingDraft || select.disabled || !select.value;
    feedback('#sendAiDraftFeedback', draftLoadError || (!loadingDrafts && !drafts.length ? '在 AI 写作中保存文稿后即可使用。' : ''));
  }

  function renderDraftViews() {
    renderDraftList();
    renderDraftPicker();
  }

  async function loadDrafts() {
    const version = ++loadVersion;
    loadingDrafts = true;
    draftLoadError = '';
    renderDraftViews();
    try {
      const updated = await request('/drafts');
      if (version === loadVersion) drafts = updated;
    } catch (error) {
      if (version === loadVersion) draftLoadError = error.message;
    } finally {
      if (version === loadVersion) {
        loadingDrafts = false;
        renderDraftViews();
      }
    }
  }

  function showEditor(open) {
    editorOpen = open;
    $('#aiDraftEditor').hidden = !open;
    $('#aiDraftLibrary').hidden = open;
    $('#aiBackToDrafts').hidden = !open;
    $('#aiNewDraft').hidden = open;
    $('#aiImportData').hidden = open;
    window.scrollTo(0, 0);
  }

  async function openEditor(draft = null) {
    if (busy) return;
    draftId = draft?.id || '';
    setMailFields(mailFields, draft || {});
    fillControls(optionControls, draft?.options || { purpose: '介绍产品或服务', length_range: 'medium' });
    fillControls(profileControls, {});
    showFieldError('#aiCompanyName', '#aiCompanyNameError', false);
    showFieldError('#aiCompanyProducts', '#aiCompanyProductsError', false);
    feedback('#aiDraftFeedback');
    feedback('#aiGenerateFeedback');
    savedEditor = JSON.stringify(currentDraft());
    showEditor(true);
    setBusy('loading');
    try {
      fillControls(profileControls, await request('/profile') || {});
    } catch (error) {
      feedback('#aiGenerateFeedback', error.message);
    } finally {
      savedProfile = JSON.stringify(readControls(profileControls));
      setBusy();
      $(draft ? '#aiDraftSubject' : '#aiCompanyName').focus();
    }
  }

  async function backToDrafts() {
    if (busy) return;
    if (JSON.stringify(currentDraft()) !== savedEditor || JSON.stringify(readControls(profileControls)) !== savedProfile) {
      const confirmed = await confirmWorkspaceAction('返回文稿列表', '当前文稿或企业资料有尚未保存的修改。', '返回列表');
      if (!confirmed) return;
    }
    showEditor(false);
    loadDrafts();
  }

  async function saveProfile(event) {
    event.preventDefault();
    if (busy) return;
    const profile = readValidProfile();
    if (!profile) return;
    setBusy('profile');
    try {
      await request('/profile', 'PUT', profile);
      savedProfile = JSON.stringify(profile);
      toast('已保存我方企业资料。');
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      setBusy();
    }
  }

  async function generateDraft(event) {
    event.preventDefault();
    if (busy) return;
    const profile = readValidProfile();
    if (!profile) return;
    feedback('#aiGenerateFeedback');
    feedback('#aiDraftFeedback');
    setBusy('generate');
    try {
      const draft = await request('/generate', 'POST', { profile, options: readControls(optionControls) });
      setMailFields(mailFields, draft);
      draftId = '';
      savedEditor = null;
      toast('已生成新文稿，可编辑后保存。');
    } catch (error) {
      feedback('#aiGenerateFeedback', error.message);
    } finally {
      setBusy();
    }
  }

  async function saveDraft(event) {
    event.preventDefault();
    if (busy) return;
    const draft = editedSendContent(mailFields);
    if (!draft) return;
    const saveCopy = event.submitter?.id === 'aiSaveDraftCopy';
    const updateId = saveCopy ? '' : draftId;
    feedback('#aiDraftFeedback');
    setBusy(saveCopy ? 'draft-copy' : 'draft');
    try {
      const path = updateId ? `/drafts/${encodeURIComponent(updateId)}` : '/drafts';
      const saved = await request(path, updateId ? 'PUT' : 'POST', { ...draft, options: readControls(optionControls) });
      draftId = saved.id;
      savedEditor = JSON.stringify(currentDraft());
      await loadDrafts();
      toast(updateId ? '已更新邮件文稿。' : '已保存新文稿。');
    } catch (error) {
      feedback('#aiDraftFeedback', error.message);
    } finally {
      setBusy();
    }
  }

  async function applyDraft() {
    const selected = drafts.find(({ id }) => id === $('#sendAiDraftChoice').value);
    if (!selected || applyingDraft) return;
    const content = { subject: selected.subject, body: selected.body };
    if (SEND_CONTENT_FIELDS.some(([key, control, , label]) => sendContentError(control, label, content[key]))) {
      toast('文稿超出发送设置的字段限制，请编辑后重试。', 'error');
      return;
    }
    applyingDraft = true;
    $('#sendApplyAiDraft').disabled = true;
    try {
      const defaults = readSendContent();
      if (SEND_CONTENT_FIELDS.some(([key, control]) => fieldValue(control) !== defaults[key])) {
        const confirmed = await confirmWorkspaceAction('应用 AI 文稿', '应用后将替换发送设置中尚未保存的编辑。', '应用并保存');
        if (!confirmed) return;
      }
      if (persistSendContent(content)) {
        setMailFields(SEND_CONTENT_FIELDS, content);
        toast('已应用为默认发送内容。');
      }
    } finally {
      applyingDraft = false;
      renderDraftPicker();
    }
  }

  function exportLegacyData() {
    try {
      const storage = Object.fromEntries(migrationKeys.map((key) => [key, localStorage.getItem(key)]).filter(([, value]) => value !== null));
      if (!Object.keys(storage).length) {
        toast('当前没有需要迁移的本地数据。');
        return;
      }
      const url = URL.createObjectURL(new Blob([JSON.stringify({ version: 1, storage })], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = '企业线索工作台数据.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      toast('浏览器未能导出本地数据。', 'error');
    }
  }

  function mergedRows(current, incoming) {
    if (!Array.isArray(incoming) || incoming.some((row) => typeof row?.id !== 'string' || !row.id)) throw new Error('备份数据格式无效。');
    const rows = new Map(current.map((row) => [row.id, row]));
    for (const row of incoming) if (!rows.has(row.id)) rows.set(row.id, row);
    return [...rows.values()];
  }

  async function importLegacyData(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    try {
      const { version, storage } = JSON.parse(await file.text());
      if (version !== 1 || !storage || typeof storage !== 'object') throw new Error('请选择工作台导出的数据文件。');
      const updates = new Map();
      if (typeof storage[STORAGE_KEY] === 'string') {
        const incoming = JSON.parse(storage[STORAGE_KEY]);
        updates.set(STORAGE_KEY, JSON.stringify({
          saved: mergedRows(state.saved, incoming?.saved), deliveries: mergedRows(state.deliveries, incoming?.deliveries),
        }));
      }
      if (typeof storage[SEND_CONTENT_KEY] === 'string' && localStorage.getItem(SEND_CONTENT_KEY) === null) {
        const content = JSON.parse(storage[SEND_CONTENT_KEY]);
        const valid = SEND_CONTENT_FIELDS.every(([key, control, , label]) => typeof content?.[key] === 'string'
          && !sendContentError(control, label, content[key].trim()));
        if (!valid) throw new Error('备份中的默认邮件内容无效。');
        updates.set(SEND_CONTENT_KEY, JSON.stringify({ subject: content.subject, body: content.body }));
      }
      if (SEND_RATES.includes(Number(storage[SEND_RATE_KEY])) && localStorage.getItem(SEND_RATE_KEY) === null) {
        updates.set(SEND_RATE_KEY, String(Number(storage[SEND_RATE_KEY])));
      }
      for (const key of migrationKeys.filter((key) => key.startsWith(SOURCE_API_STATUS_PREFIX))) {
        if (storage[key] === 'configured') updates.set(key, 'configured');
      }
      if (!updates.size) {
        toast('没有可导入的新设置或线索。');
        return;
      }
      const previous = new Map([...updates.keys()].map((key) => [key, localStorage.getItem(key)]));
      try {
        for (const [key, value] of updates) localStorage.setItem(key, value);
      } catch {
        for (const [key, value] of previous) {
          if (value === null) localStorage.removeItem(key);
          else localStorage.setItem(key, value);
        }
        throw new Error('浏览器存储空间不足，请检查后再导入。');
      }
      try {
        sessionStorage.setItem(migrationMark, '1');
      } finally {
        location.reload();
      }
    } catch (error) {
      toast(error instanceof SyntaxError ? '请选择工作台导出的 JSON 文件。' : error.message, 'error');
    }
  }

  if (location.protocol === 'file:') {
    $('#aiFileMode').hidden = false;
    $('#aiExportData').addEventListener('click', exportLegacyData);
    return;
  }

  $('#sendAiDrafts').hidden = false;
  showEditor(false);
  $('#aiImportData').addEventListener('click', () => $('#aiImportFile').click());
  $('#aiImportFile').addEventListener('change', importLegacyData);
  if (sessionStorage.getItem(migrationMark)) {
    sessionStorage.removeItem(migrationMark);
    toast('已导入工作台数据。');
  }
  $('#aiNewDraft').addEventListener('click', () => openEditor());
  $('#aiBackToDrafts').addEventListener('click', backToDrafts);
  $('#aiRetryDrafts').addEventListener('click', loadDrafts);
  $('#aiDraftRows').addEventListener('click', ({ target }) => {
    const action = target.closest('[data-ai-draft]');
    const draft = action && drafts.find(({ id }) => id === action.dataset.aiDraft);
    if (draft) openEditor(draft);
  });
  $('#aiProfileForm').addEventListener('submit', saveProfile);
  $('#aiGenerateForm').addEventListener('submit', generateDraft);
  $('#aiDraftForm').addEventListener('submit', saveDraft);
  $('#aiPreviewDraft').addEventListener('click', () => {
    const draft = editedSendContent(mailFields);
    if (draft) showMailPreview(draft, fieldValue('#aiCompanySignature'));
  });
  for (const selector of [profileControls.name, profileControls.products, ...mailFields.map(([, control]) => control)]) {
    $(selector).addEventListener('input', () => {
      if (fieldValue(selector)) showFieldError(selector, `${selector}Error`, false);
      refreshEditor();
    });
  }
  $('#aiLengthRange').addEventListener('change', refreshEditor);
  bindMailVariables('#aiDraftVars', '#aiDraftBody', '#aiDraftBodyError', refreshEditor);
  $('#sendAiDraftChoice').addEventListener('change', () => { $('#sendApplyAiDraft').disabled = applyingDraft || !$('#sendAiDraftChoice').value; });
  $('#sendApplyAiDraft').addEventListener('click', applyDraft);

  function refreshPage() {
    const page = currentPage();
    if (page === 'send-settings' || (page === 'ai-writing' && !editorOpen)) loadDrafts();
  }
  addEventListener('hashchange', refreshPage);
  refreshPage();
})();
