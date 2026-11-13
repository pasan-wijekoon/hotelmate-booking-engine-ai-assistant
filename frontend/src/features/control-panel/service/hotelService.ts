const PMS_API_BASE_URL = (import.meta.env.VITE_PMS_API_BASE_URL || '').replace(/\/+$/, '');

export interface HotelSummary {
  hotelID: number;
  hotelName: string | null;
}

export async function getLoggedUserHotels(accessToken: string): Promise<HotelSummary[]> {
  if (!PMS_API_BASE_URL) {
    throw new Error('The PMS API URL is not configured.');
  }

  const response = await fetch(`${PMS_API_BASE_URL}/api/hotel/logged-user-hotels`, {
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
