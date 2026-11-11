const BACKEND_API_BASE_URL = (
  import.meta.env.VITE_BACKEND_API_BASE_URL
  || import.meta.env.VITE_BACKEND_API_URL
  || 'http://localhost:8000'
).replace(/\/+$/, '');

export interface HotelSummary {
  hotelID: number;
  hotelName: string | null;
}

export async function getLoggedUserHotels(accessToken: string): Promise<HotelSummary[]> {
  const response = await fetch(`${BACKEND_API_BASE_URL}/api/control-panel/hotels/logged-user`, {
    headers: {
      Accept: 'application/json',
      Authorization: `Bearer ${accessToken}`,
    },
  });

  const result: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const errorMessage = (
      typeof result === 'object'
      && result !== null
      && 'detail' in result
      && typeof result.detail === 'string'
    ) ? result.detail : `Could not load your properties (${response.status}).`;
    throw new Error(errorMessage);
  }

  if (
    !Array.isArray(result)
    || !result.every((hotel) => (
      typeof hotel === 'object'
      && hotel !== null
      && 'hotelID' in hotel
      && typeof hotel.hotelID === 'number'
      && Number.isInteger(hotel.hotelID)
      && 'hotelName' in hotel
      && (typeof hotel.hotelName === 'string' || hotel.hotelName === null)
    ))
  ) {
    throw new Error('The PMS returned an invalid property list.');
  }

  return result.map(({ hotelID, hotelName }) => ({ hotelID, hotelName }));
}
