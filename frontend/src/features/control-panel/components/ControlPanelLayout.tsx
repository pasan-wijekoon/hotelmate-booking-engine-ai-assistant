import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { clearControlPanelSession } from '../utils/session';
import { useHotelContext } from '../context/HotelContext';
import { PropertySwitcher } from './PropertySwitcher';
import '../styles/control-panel.css';

const NAVIGATION_ITEMS = [
  { label: 'Overview', to: '/control-panel/dashboard' },
  { label: 'Widget Configuration', to: '/control-panel/widget-configuration' },
  { label: 'Chat Sessions', to: '/control-panel/chat-sessions' },
  { label: 'Hotel Information', to: '/control-panel/hotel-information' },
];

export function ControlPanelLayout() {
  const navigate = useNavigate();
  const { clearSelectedHotel } = useHotelContext();

  function handleLogout() {
    clearSelectedHotel();
    clearControlPanelSession();
    navigate('/control-panel', { replace: true });
  }

  return (
    <div className="control-panel dashboard-page">
      <aside className="dashboard-sidebar">
        <NavLink className="dashboard-brand" to="/control-panel/dashboard">
          <img src="/favicon.png" alt="HotelMate logo" className="brand-logo" />
        </NavLink>
        <nav className="dashboard-navigation" aria-label="Control panel navigation">
          {NAVIGATION_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              className={({ isActive }) =>
                isActive
                  ? 'dashboard-navigation-link active'
                  : 'dashboard-navigation-link'
              }
              to={item.to}
              end={item.to === '/control-panel/dashboard'}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="dashboard-main">
        <header className="dashboard-header">
          <PropertySwitcher />
          <button className="logout-button" type="button" onClick={handleLogout}>
            Sign out
          </button>
        </header>
        <main className="dashboard-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
