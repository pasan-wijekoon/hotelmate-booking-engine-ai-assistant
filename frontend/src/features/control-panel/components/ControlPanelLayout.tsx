import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { clearControlPanelSession } from '../utils/session';
import { useHotelContext } from '../context/HotelContext';
import { PropertySwitcher } from './PropertySwitcher';
import '../styles/control-panel.css';

// Navigation items can have optional children for grouped sections
type NavItem = {
  label: string;
  to?: string; // omitted for group headers
  children?: { label: string; to: string }[];
};

const NAVIGATION_ITEMS: NavItem[] = [
  { label: 'Overview', to: '/control-panel/dashboard' },
  { label: 'Widget Configuration', to: '/control-panel/widget-configuration' },
  { label: 'Chat Sessions', to: '/control-panel/chat-sessions' },
  { label: 'Hotel Information', to: '/control-panel/hotel-information' },
  {
    label: 'Agents',
    children: [
      { label: 'Main Agents', to: '/control-panel/agents/main' },
      { label: 'Specialized Agents', to: '/control-panel/agents/specialized' },
    ],
  },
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
          {NAVIGATION_ITEMS.map((item) => {
            if (item.children) {
              return (
                <div className="nav-group" key={item.label}>
                  <span className="nav-group-label">{item.label}</span>
                  {item.children.map((sub) => (
                    <NavLink
                      key={sub.to}
                      className={({ isActive }) =>
                        isActive
                          ? 'dashboard-navigation-link active nav-sublink'
                          : 'dashboard-navigation-link nav-sublink'
                      }
                      to={sub.to}
                    >
                      {sub.label}
                    </NavLink>
                  ))}
                </div>
              );
            }
            return (
              <NavLink
                key={item.to}
                className={({ isActive }) =>
                  isActive
                    ? 'dashboard-navigation-link active'
                    : 'dashboard-navigation-link'
                }
                to={item.to!}
                end={item.to === '/control-panel/dashboard'}
              >
                {item.label}
              </NavLink>
            );
          })}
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
