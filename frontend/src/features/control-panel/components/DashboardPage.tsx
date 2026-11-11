import { Link, useNavigate } from 'react-router-dom';
import { clearControlPanelSession } from '../utils/session';
import { useHotelContext } from '../context/HotelContext';
import '../styles/control-panel.css';

export function DashboardPage() {
  const navigate = useNavigate();
  const {
    hotels,
    selectedHotel,
    isLoading,
    errorMessage,
    selectHotel,
    clearSelectedHotel,
  } = useHotelContext();

  function handleLogout() {
    clearSelectedHotel();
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
          <div className="dashboard-header-controls">
            <label className="property-switcher-label" htmlFor="property-switcher">
              Property
            </label>
            <select
              className="property-switcher"
              id="property-switcher"
              value={selectedHotel ? String(selectedHotel.hotelID) : ''}
              disabled={isLoading || hotels.length === 0}
              onChange={(event) => selectHotel(Number(event.target.value))}
            >
              {isLoading && <option value="">Loading properties…</option>}
              {!isLoading && hotels.length === 0 && <option value="">No properties available</option>}
              {hotels.map((hotel) => (
                <option key={hotel.hotelID} value={hotel.hotelID}>
                  {hotel.hotelName || `Property ${hotel.hotelID}`}
                </option>
              ))}
            </select>
            <button className="logout-button" type="button" onClick={handleLogout}>Sign out</button>
          </div>
          {errorMessage && <p className="property-switcher-error" role="alert">{errorMessage}</p>}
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
