import { ChatWidget } from './features/components/ChatWidget';

function App() {
  return (
    <div>
      <main>
        <h1>HotelMate Booking Engine</h1>
        <p>
          Welcome to the HotelMate booking preview page. The AI assistant can be
          opened from the button in the bottom-right corner.
        </p>
      </main>

      <ChatWidget />
    </div>
  );
}

export default App;
