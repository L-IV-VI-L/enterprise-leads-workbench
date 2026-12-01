'use strict';

const form = document.querySelector('#login-form');
const account = document.querySelector('#account');
const password = document.querySelector('#password');
const passwordToggle = document.querySelector('#password-toggle');
const previewStatus = document.querySelector('#preview-status');
const fields = [account, password];

function setFieldValidity(field, isValid) {
  field.setAttribute('aria-invalid', String(!isValid));
  document.querySelector(`#${field.id}-error`).hidden = isValid;
}

passwordToggle.addEventListener('click', () => {
  const showPassword = password.type === 'password';
  password.type = showPassword ? 'text' : 'password';
  passwordToggle.classList.toggle('is-revealed', showPassword);
  passwordToggle.setAttribute('aria-label', showPassword ? '隐藏密码' : '显示密码');
});

fields.forEach((field) => {
  field.addEventListener('input', () => {
    previewStatus.textContent = '';
    if (field.value && field.getAttribute('aria-invalid') === 'true') {
      setFieldValidity(field, field === account ? Boolean(field.value.trim()) : true);
    }
  });
});

form.addEventListener('submit', (event) => {
  event.preventDefault();
  previewStatus.textContent = '';
  setFieldValidity(account, Boolean(account.value.trim()));
  setFieldValidity(password, Boolean(password.value));

  const invalidField = form.querySelector('[aria-invalid="true"]');
  if (invalidField) {
    invalidField.focus();
    return;
  }

  previewStatus.textContent = '表单校验通过。当前为设计预览。';
});
