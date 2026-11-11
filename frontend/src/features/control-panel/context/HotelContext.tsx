import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { getControlPanelTokens } from '../utils/session';
import { getLoggedUserHotels } from '../service/hotelService';
import type { HotelSummary } from '../service/hotelService';

const SELECTED_HOTEL_KEY = 'hotelmate-control-panel-selected-hotel-id';

interface HotelContextValue {
  hotels: HotelSummary[];
  selectedHotel: HotelSummary | null;
  isLoading: boolean;
  errorMessage: string;
  selectHotel: (hotelID: number) => void;
  clearSelectedHotel: () => void;
}

const HotelContext = createContext<HotelContextValue | undefined>(undefined);

function readStoredHotelID(): { hotelID: number | null; errorMessage: string } {
  try {
    const storedHotelID = localStorage.getItem(SELECTED_HOTEL_KEY);
    if (storedHotelID === null) return { hotelID: null, errorMessage: '' };

    const hotelID = Number(storedHotelID);
    return Number.isInteger(hotelID)
      ? { hotelID, errorMessage: '' }
      : { hotelID: null, errorMessage: 'The saved property selection was invalid.' };
  } catch {
    return { hotelID: null, errorMessage: 'Could not read the saved property selection.' };
  }
}

function persistHotelID(hotelID: number | null): boolean {
  try {
    if (hotelID === null) {
      localStorage.removeItem(SELECTED_HOTEL_KEY);
    } else {
      localStorage.setItem(SELECTED_HOTEL_KEY, String(hotelID));
    }
    return true;
  } catch {
    return false;
  }
}

export function HotelContextProvider({ children }: { children: ReactNode }) {
  const [hotels, setHotels] = useState<HotelSummary[]>([]);
  const [selectedHotel, setSelectedHotel] = useState<HotelSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState('');

  useEffect(() => {
    let isCurrent = true;
    const accessToken = getControlPanelTokens()?.accessToken;

    if (!accessToken) {
      setErrorMessage('Sign in again to load your properties.');
      setIsLoading(false);
      return () => {
        isCurrent = false;
      };
    }

    void getLoggedUserHotels(accessToken)
      .then((availableHotels) => {
        if (!isCurrent) return;

        const storedSelection = readStoredHotelID();
        const validStoredHotel = availableHotels.find(
          (hotel) => hotel.hotelID === storedSelection.hotelID,
        );
        const nextHotel = validStoredHotel ?? availableHotels[0] ?? null;

        setHotels(availableHotels);
        setSelectedHotel(nextHotel);
        setErrorMessage(storedSelection.errorMessage);

        if (!persistHotelID(nextHotel?.hotelID ?? null)) {
          setErrorMessage('Could not save your property selection on this device.');
        }
      })
      .catch((error: unknown) => {
        if (!isCurrent) return;
        setErrorMessage(error instanceof Error ? error.message : 'Could not load your properties.');
      })
      .finally(() => {
        if (isCurrent) setIsLoading(false);
      });

    return () => {
      isCurrent = false;
    };
  }, []);

  const selectHotel = useCallback((hotelID: number) => {
    const hotel = hotels.find((availableHotel) => availableHotel.hotelID === hotelID);
    if (!hotel) return;

    setSelectedHotel(hotel);
    setErrorMessage(
      persistHotelID(hotelID) ? '' : 'Could not save your property selection on this device.',
    );
  }, [hotels]);

  const clearSelectedHotel = useCallback(() => {
    setSelectedHotel(null);
    if (!persistHotelID(null)) {
      setErrorMessage('Could not clear the saved property selection on this device.');
    }
  }, []);

  useEffect(() => {
    function syncSelectedHotel(event: StorageEvent) {
      if (event.key !== SELECTED_HOTEL_KEY) return;
      if (event.newValue === null) {
        setSelectedHotel(null);
        return;
      }

      const hotelID = Number(event.newValue);
      const hotel = hotels.find((availableHotel) => availableHotel.hotelID === hotelID);
      if (hotel) setSelectedHotel(hotel);
    }

    window.addEventListener('storage', syncSelectedHotel);
    return () => window.removeEventListener('storage', syncSelectedHotel);
  }, [hotels]);

  const value = useMemo(() => ({
    hotels,
    selectedHotel,
    isLoading,
    errorMessage,
    selectHotel,
    clearSelectedHotel,
  }), [hotels, selectedHotel, isLoading, errorMessage, selectHotel, clearSelectedHotel]);

  return <HotelContext.Provider value={value}>{children}</HotelContext.Provider>;
}

export function useHotelContext(): HotelContextValue {
  const context = useContext(HotelContext);
  if (!context) throw new Error('useHotelContext must be used within HotelContextProvider.');
  return context;
}
