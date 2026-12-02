import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ChatWidget } from './features/chat-widget';
import {
  ChatSessionsPage,
  ControlPanelLayout,
  DashboardPage,
  hasControlPanelSession,
  HotelContextProvider,
  HotelInformationPage,
  LoginPage,
  SpecializedAgentsPage,
  WidgetConfigurationPage,
} from './features/control-panel';

function ProtectedControlPanel() {
  return hasControlPanelSession()
    ? (
      <HotelContextProvider>
        <ControlPanelLayout />
      </HotelContextProvider>
    )
    : <Navigate to="/control-panel" replace />;
}

function PaymentReturnPage() {
  return (
    <main className="payment-return-page">
      <h1>Payment status is pending</h1>
      <p>
        This return page cannot confirm whether payment was completed. Please check your
        HotelMate chat for an update or contact the hotel.
      </p>
      <a href="/">Return to HotelMate</a>
    </main>
  );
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
        <Route path="/payment/return" element={<PaymentReturnPage />} />
        <Route path="/control-panel" element={<LoginPage />} />
        <Route path="/control-panel" element={<ProtectedControlPanel />}>
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="widget-configuration" element={<WidgetConfigurationPage />} />
          <Route path="hotel-information" element={<HotelInformationPage />} />
          <Route path="chat-sessions" element={<ChatSessionsPage />} />
          <Route path="agents">
            <Route index element={<Navigate to="specialized" replace />} />
            <Route path="specialized" element={<SpecializedAgentsPage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
