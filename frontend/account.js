async function checkAccount() {
  try {
    const response = await fetch('/api/auth/me', {credentials: 'same-origin', cache: 'no-store'});
    if (response.status === 401) {window.location.replace('/login'); return;}
    if (response.ok) document.getElementById('accountEmail').textContent = (await response.json()).email;
  } catch {
    document.getElementById('accountEmail').textContent = 'Sin conexión';
  }
}
document.getElementById('logoutBtn').onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const response = await fetch('/api/auth/logout', {method: 'POST', credentials: 'same-origin'});
    if (!response.ok && response.status !== 401) throw new Error('No se pudo cerrar la sesión. Inténtalo de nuevo.');
    window.location.replace('/login');
  } catch (error) {
    document.getElementById('accountStatus').textContent = error.message;
    button.disabled = false;
  }
};
window.addEventListener('pageshow', checkAccount);
document.addEventListener('visibilitychange', () => {if (!document.hidden) checkAccount();});
checkAccount();
