const form = document.getElementById('loginForm');
const password = document.getElementById('password');
const button = document.getElementById('loginBtn');
const errorOutput = document.getElementById('loginError');
document.getElementById('togglePassword').onclick = event => {
  const showing = password.type === 'password';
  password.type = showing ? 'text' : 'password';
  event.currentTarget.textContent = showing ? 'Ocultar' : 'Mostrar';
  event.currentTarget.ariaPressed = String(showing);
  event.currentTarget.ariaLabel = showing ? 'Ocultar contraseña' : 'Mostrar contraseña';
};
form.onsubmit = async event => {
  event.preventDefault();
  if (button.disabled) return;
  errorOutput.textContent = '';
  button.disabled = true;
  button.textContent = 'Iniciando sesión…';
  try {
    const response = await fetch('/api/auth/login', {
      method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({email: document.getElementById('email').value.trim(), password: password.value}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Revisa el correo y la contraseña.');
    password.value = '';
    window.location.replace('/');
  } catch (error) {
    errorOutput.textContent = error.message || 'No se pudo conectar. Inténtalo de nuevo.';
    password.value = '';
    password.focus();
  } finally {
    button.disabled = false;
    button.textContent = 'Iniciar sesión';
  }
};
