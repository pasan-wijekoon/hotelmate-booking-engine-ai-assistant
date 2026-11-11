import { useState } from 'react';
import type { FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { loginToControlPanel } from '../authService';
import { hasControlPanelSession, saveControlPanelTokens } from '../session';
import '../control-panel.css';

export function LoginPage() {
  const navigate = useNavigate();
  const [userName, setUserName] = useState('');
  const [password, setPassword] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  if (hasControlPanelSession()) {
    return <Navigate to="/control-panel/dashboard" replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage('');
    setIsSubmitting(true);

    try {
      const tokens = await loginToControlPanel(userName, password);
      saveControlPanelTokens(tokens);
      navigate('/control-panel/dashboard', { replace: true });
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Login failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="control-panel">
      <section className="login-card" aria-labelledby="login-title">
        <div className="login-brand-header">
          <img src="/favicon.png" alt="HotelMate logo" className="brand-logo" />
          <p className="eyebrow">HOTELMATE</p>
          <h1 id="login-title">Control panel</h1>
        </div>
        <p className="login-intro">Sign in with your HotelMate PMS account to continue.</p>
        <form onSubmit={handleSubmit}>
          <label htmlFor="userName">Username</label>
          <input
            id="userName"
            name="userName"
            autoComplete="username"
            value={userName}
            onChange={(event) => setUserName(event.target.value)}
            required
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          {errorMessage && <p className="form-error" role="alert">{errorMessage}</p>}
          <button type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  );
}
