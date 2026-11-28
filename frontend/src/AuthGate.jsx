import { useEffect, useState } from 'react';
import { api } from './api.js';
import App from './App.jsx';

function AuthForm({ status, onDone }) {
  const registering = !status.registered;
  const [f, setF] = useState({ name: '', email: '', password: '', confirm: '', setup_code: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (registering && f.password !== f.confirm) return setError('Las contraseñas no coinciden');
    setBusy(true);
    try {
      const body = registering
        ? { name: f.name, email: f.email, password: f.password, ...(status.setup_code_required ? { setup_code: f.setup_code } : {}) }
        : { email: f.email, password: f.password };
      await api('POST', registering ? '/api/auth/register' : '/api/auth/login', body);
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-wrap">
      <form className="card auth" onSubmit={submit}>
        <h1>Project Helper</h1>
        <p className="mut">
          {registering
            ? 'Primer acceso: registra al líder del equipo. Será la única persona con acceso.'
            : 'Acceso exclusivo del líder del equipo.'}
        </p>
        {registering && (
          <label>Nombre
            <input type="text" autoComplete="name" required maxLength={100} value={f.name} onChange={set('name')} />
          </label>
        )}
        <label>Correo electrónico
          <input type="email" autoComplete="email" required maxLength={200} value={f.email} onChange={set('email')} />
        </label>
        <label>Contraseña
          <input type="password" required minLength={registering ? 10 : undefined}
                 autoComplete={registering ? 'new-password' : 'current-password'}
                 value={f.password} onChange={set('password')} />
        </label>
        {registering && (
          <>
            <small className="mut">Mínimo 10 caracteres.</small>
            <label>Repite la contraseña
              <input type="password" required autoComplete="new-password" value={f.confirm} onChange={set('confirm')} />
            </label>
            {status.setup_code_required && (
              <label>Código de configuración
                <input type="password" required autoComplete="off" value={f.setup_code} onChange={set('setup_code')} />
              </label>
            )}
          </>
        )}
        {error && <div className="error" role="alert" style={{ margin: 0 }}>{error}</div>}
        <button className="pri" type="submit" disabled={busy}>
          {busy ? 'Un momento…' : registering ? 'Registrarme como líder' : 'Iniciar sesión'}
        </button>
      </form>
    </main>
  );
}

export default function AuthGate() {
  const [status, setStatus] = useState(null);
  const [fatal, setFatal] = useState('');

  const refresh = () => api('GET', '/api/auth/status').then(setStatus).catch((e) => setFatal(e.message));

  useEffect(() => {
    refresh();
    const onUnauth = () => setStatus((s) => (s ? { ...s, authenticated: false, user: null } : s));
    window.addEventListener('pulso:unauthorized', onUnauth);
    return () => window.removeEventListener('pulso:unauthorized', onUnauth);
  }, []);

  const logout = async () => {
    try { await api('POST', '/api/auth/logout'); } finally { refresh(); }
  };

  if (fatal) return <div className="error" role="alert">{fatal}</div>;
  if (!status) return <p className="loading">Cargando…</p>;
  if (!status.authenticated) return <AuthForm status={status} onDone={refresh} />;
  return <App user={status.user} onLogout={logout} />;
}
