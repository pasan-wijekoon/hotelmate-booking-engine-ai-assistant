import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ChatWidget } from './features/chat-widget';
import { DashboardPage } from './features/control-panel/components/DashboardPage';
import { LoginPage } from './features/control-panel/components/LoginPage';
import { HotelContextProvider } from './features/control-panel/context/HotelContext';
import { hasControlPanelSession } from './features/control-panel/utils/session';

function ProtectedDashboard() {
  return hasControlPanelSession()
    ? <HotelContextProvider><DashboardPage /></HotelContextProvider>
    : <Navigate to="/control-panel" replace />;
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={
            <div>
              <main>
                <h1>HotelMate Booking Engine</h1>
                <p>Welcome to the HotelMate booking preview page.</p>
              </main>
              <ChatWidget />
            </div>
          }
        />
        <Route path="/control-panel" element={<LoginPage />} />
        <Route path="/control-panel/dashboard" element={<ProtectedDashboard />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
