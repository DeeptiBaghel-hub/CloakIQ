import { useState } from 'react';
import { useAuth } from '../AuthContext.jsx';
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from '../constants.js';
import ModeBanner from './ModeBanner.jsx';
import PasswordField from './PasswordField.jsx';
import ThemeToggle from './ThemeToggle.jsx';

// Demo accounts only exist when the backend seeds them (SEED_DEMO_USERS=1), so a production build hides
// them unless VITE_SHOW_DEMO_ACCOUNTS=1 is set. `npm run dev` always shows them.
const SHOW_DEMO = import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === '1';
const DEMO_PW = import.meta.env.VITE_DEMO_PASSWORD || DEMO_PASSWORD;

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      await login(email, password);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <section className="auth-intro">
        <p className="wordmark">Clearance</p>
        <div>
          <h1>Ask your company’s documents. Everyone only ever sees what their role allows.</h1>
          <p className="auth-lede">
            Access rules are applied inside the search itself, so a document you are not cleared for never reaches the
            AI at all.
          </p>
        </div>
        {SHOW_DEMO && (
          <div className="demo">
            <p className="demo-title">Demo accounts</p>
            <ul>
              {DEMO_ACCOUNTS.map(([addr, name, desc]) => (
                <li key={addr}>
                  <button type="button" className="textlink" onClick={() => { setEmail(addr); setPassword(DEMO_PW); }}>
                    {name}
                  </button>
                  <span>{desc}</span>
                </li>
              ))}
            </ul>
            <p className="demo-note">Pick one to fill the form, then compare what each person can see.</p>
          </div>
        )}
      </section>

      <section className="auth-panel">
        <ThemeToggle className="auth-theme" />
        <ModeBanner />
        <form className="auth-form" onSubmit={submit}>
          <h2>Sign in</h2>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
          </div>
          <PasswordField
            id="password"
            label="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="btn wide" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        </form>
      </section>
    </div>
  );
}
