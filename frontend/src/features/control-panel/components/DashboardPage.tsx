import { Link, useNavigate } from 'react-router-dom';
import { clearControlPanelSession } from '../session';
import '../control-panel.css';

export function DashboardPage() {
  const navigate = useNavigate();

  function handleLogout() {
    clearControlPanelSession();
    navigate('/control-panel', { replace: true });
  }

  return (
    <div className="control-panel dashboard-page">
      <aside className="dashboard-sidebar">
        <Link className="dashboard-brand" to="/control-panel/dashboard">
          <img src="/favicon.png" alt="HotelMate logo" className="brand-logo" />
          
        </Link>
        <nav className="dashboard-navigation" aria-label="Control panel navigation">
          <Link
            className="dashboard-navigation-link"
            to="/control-panel/dashboard"
            aria-current="page"
          >
            Overview
          </Link>
        </nav>
      </aside>
      <div className="dashboard-main">
        <header className="dashboard-header">
          <button className="logout-button" type="button" onClick={handleLogout}>Sign out</button>
        </header>
        <main className="dashboard-content">
          <p className="eyebrow">OVERVIEW</p>
          <h1>Welcome to your dashboard</h1>
          <p>You’re signed in to the HotelMate control panel.</p>
          <div className="dashboard-placeholder">
            <div className="dashboard-placeholder-icon" aria-hidden="true">✦</div>
            <h2>Your workspace is ready</h2>
            <p>Hotel settings and activity will appear here as they become available.</p>
          </div>
        </main>
      </div>
    </div>
  );
}
