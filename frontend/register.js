const form = document.getElementById('registerForm');
const password = document.getElementById('password');
const confirmPassword = document.getElementById('confirmPassword');
const button = document.getElementById('registerBtn');
const errorOutput = document.getElementById('registerError');

const setupToggle = (btnId, inputEl, showLabel, hideLabel) => {
  document.getElementById(btnId).onclick = event => {
    const showing = inputEl.type === 'password';
    inputEl.type = showing ? 'text' : 'password';
    event.currentTarget.textContent = showing ? 'Ocultar' : 'Mostrar';
    event.currentTarget.ariaPressed = String(showing);
    event.currentTarget.ariaLabel = showing ? hideLabel : showLabel;
  };
};

setupToggle('togglePassword', password, 'Mostrar contraseña', 'Ocultar contraseña');
setupToggle('toggleConfirmPassword', confirmPassword, 'Mostrar confirmación', 'Ocultar confirmación');

form.onsubmit = async event => {
  event.preventDefault();
  if (button.disabled) return;
  errorOutput.textContent = '';

  if (password.value !== confirmPassword.value) {
    errorOutput.textContent = 'Las contraseñas no coinciden.';
    confirmPassword.focus();
    return;
  }

  if (password.value.length < 12) {
    errorOutput.textContent = 'La contraseña debe tener al menos 12 caracteres.';
    password.focus();
    return;
  }

  button.disabled = true;
  button.textContent = 'Creando cuenta…';

  try {
    const response = await fetch('/api/auth/register', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: document.getElementById('email').value.trim(),
        password: password.value
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === 'string' ? data.detail : 'No se pudo completar el registro.');
    }
    password.value = '';
    confirmPassword.value = '';
    window.location.replace('/');
  } catch (error) {
    errorOutput.textContent = error.message || 'No se pudo conectar. Inténtalo de nuevo.';
    password.value = '';
    confirmPassword.value = '';
    password.focus();
  } finally {
    button.disabled = false;
    button.textContent = 'Registrarse';
  }
};