'use strict';
const $ = selector => document.querySelector(selector);
const login = $('#login');
let toastTimer;
function toast(message) {
  clearTimeout(toastTimer);
  $('#toast').textContent = message;
  $('#toast').hidden = false;
  toastTimer = setTimeout(() => $('#toast').hidden = true, 3500);
}
async function api(path, method='GET', data) {
  const response = await fetch('/v1/' + path, {
    method, cache:'no-store', signal:AbortSignal.timeout(9000),
    headers: data ? {'Content-Type':'application/json'} : {},
    body: data ? JSON.stringify(data) : undefined
  });
  if (response.status === 401 && !login) location.replace('/');
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const messages = {400:'Revisa los campos del formulario.',401:'Usuario o contraseña incorrectos.',
      403:'Acceso restringido.',429:'Demasiados intentos. Espera cinco minutos.'};
    throw Error(messages[response.status] || result.error || 'Servicio no disponible.');
  }
  return result;
}
function handle(form, action) {
  form.onsubmit = async event => {
    event.preventDefault();
    const error = form.querySelector('.error');
    const submit = form.querySelector('.primary');
    if (submit.disabled) return;
    error.textContent = '';
    submit.disabled = true;
    try {
      await action(Object.fromEntries(new FormData(form)));
    } catch (e) {
      error.textContent = e.message;
    } finally {
      submit.disabled = false;
    }
  };
}
document.querySelectorAll('.eye').forEach(button => {
  button.onclick = () => {
    const input = button.previousElementSibling;
    input.type = input.type === 'password' ? 'text' : 'password';
    button.setAttribute('aria-label',input.type === 'text' ? 'Ocultar contraseña':'Mostrar contraseña');
  };
});
if (login) {
  let setup = false;
  login.elements.password.autocomplete = 'current-password';
  if ($('#setup')) $('#setup').onclick = () => {
    setup = !setup;
    $('#nameField').hidden = !setup;
    login.elements.display_name.required = setup;
    login.elements.password.autocomplete = setup ? 'new-password':'current-password';
    $('h1').textContent = setup ? 'Crear administrador':'Iniciar sesión';
    $('#submit').textContent = setup ? 'Crear cuenta y entrar':'Entrar al panel →';
    $('#setup').textContent = setup ? 'Volver al inicio de sesión':'Crear el primer administrador';
    $('.error').textContent = '';
  };
  handle(login,async data => {
    if (setup) {
      await api('control/setup','POST',data);
      $('#setup').click();
    }
    await api('control/login','POST',data);
    location.replace('/');
  });
} else {
  const menu = $('#menu');
  document.addEventListener('click', e => {
    menu.hidden = !$('#profile').contains(e.target) || !menu.hidden;
    $('#profile').setAttribute('aria-expanded', String(!menu.hidden));
  });
  $('#logout').onclick = async () => {
    try {
      await api('control/logout','POST',{});
      location.replace('/');
    } catch { toast('Error al cerrar sesión. Inténtalo de nuevo.'); }
  };
  if ($('#newUser')) {
    $('#newUser').onclick = () => {
      $('#add form').reset();
      $('#add .error').textContent = '';
      $('#add').showModal();
    };
    handle($('#add form'), async data => {
      await api('control/users','POST',data);
      $('#add').close();
      toast('Usuario creado');
    });
    document.querySelectorAll('.cancel').forEach(button => {
      button.onclick = () => button.closest('dialog').close();
    });
  }
  window.addEventListener('pageshow',event => { if (event.persisted) location.reload(); });
}
