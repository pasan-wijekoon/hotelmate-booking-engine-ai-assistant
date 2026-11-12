import { useHotelContext } from '../context/HotelContext';

export function PropertySwitcher() {
  const {
    hotels,
    selectedHotel,
    isLoading,
    errorMessage,
    selectHotel,
  } = useHotelContext();

  return (
    <div className="property-switcher-container">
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
      </div>
      {errorMessage && <p className="property-switcher-error" role="alert">{errorMessage}</p>}
    </div>
  );
}
