import { BACKEND_API_BASE_URL } from '../../../config/backendApi';

export interface HotelInformationSource {
  id: string;
  name: string;
  language: string;
  fileName: string;
  fileType: string;
  sizeBytes: number;
  uploadedAt: string;
  status: 'draft' | 'approved';
  indexingStatus: 'not_indexed' | 'indexing' | 'indexed' | 'failed';
}

function isHotelInformationSource(value: unknown): value is HotelInformationSource {
  return (
    typeof value === 'object'
    && value !== null
    && 'id' in value
    && typeof value.id === 'string'
    && 'name' in value
    && typeof value.name === 'string'
    && 'language' in value
    && typeof value.language === 'string'
    && 'fileName' in value
    && typeof value.fileName === 'string'
    && 'fileType' in value
    && typeof value.fileType === 'string'
    && 'sizeBytes' in value
    && typeof value.sizeBytes === 'number'
    && 'uploadedAt' in value
    && typeof value.uploadedAt === 'string'
    && 'status' in value
    && (value.status === 'draft' || value.status === 'approved')
    && 'indexingStatus' in value
    && (
      value.indexingStatus === 'not_indexed'
      || value.indexingStatus === 'indexing'
      || value.indexingStatus === 'indexed'
      || value.indexingStatus === 'failed'
    )
  );
}

async function getErrorMessage(response: Response): Promise<string> {
  const result: unknown = await response.json().catch(() => null);
  return (
    typeof result === 'object'
    && result !== null
    && 'detail' in result
    && typeof result.detail === 'string'
  ) ? result.detail : `Hotel information request failed (${response.status}).`;
}

export async function getHotelInformationSources(
  hotelID: number,
  accessToken: string,
): Promise<HotelInformationSource[]> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources`,
    {
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!Array.isArray(result) || !result.every(isHotelInformationSource)) {
    throw new Error('The backend returned an invalid hotel source list.');
  }
  return result;
}

export async function uploadHotelInformationSource(
  hotelID: number,
  accessToken: string,
  name: string,
  language: string,
  file: File,
): Promise<HotelInformationSource> {
  const body = new FormData();
  body.append('name', name);
  body.append('language', language);
  body.append('file', file);

  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
      body,
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!isHotelInformationSource(result)) {
    throw new Error('The backend returned invalid hotel source metadata.');
  }
  return result;
}

export async function updateHotelInformationSourceStatus(
  hotelID: number,
  accessToken: string,
  sourceID: string,
  status: HotelInformationSource['status'],
): Promise<HotelInformationSource> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}`,
    {
      method: 'PATCH',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ status }),
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!isHotelInformationSource(result)) {
    throw new Error('The backend returned invalid hotel source metadata.');
  }
  return result;
}

export async function indexHotelInformationSource(
  hotelID: number,
  accessToken: string,
  sourceID: string,
): Promise<HotelInformationSource> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}/index`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!isHotelInformationSource(result)) {
    throw new Error('The backend returned invalid hotel source metadata.');
  }
  return result;
}

export async function deleteHotelInformationSource(
  hotelID: number,
  accessToken: string,
  sourceID: string,
): Promise<void> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}`,
    {
      method: 'DELETE',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
}

export async function downloadHotelInformationSource(
  hotelID: number,
  accessToken: string,
  sourceID: string,
): Promise<Blob> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}/download`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  );
  if (!response.ok) throw new Error(await getErrorMessage(response));
  return response.blob();
}

export interface SourceContentResponse {
  content: string;
  fileName: string;
  fileType: string;
}

export async function reuploadHotelInformationSource(
  hotelID: number,
  accessToken: string,
  sourceID: string,
  file: File,
): Promise<HotelInformationSource> {
  const body = new FormData();
  body.append('file', file);

  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}/file`,
    {
      method: 'PUT',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
      body,
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!isHotelInformationSource(result)) {
    throw new Error('The backend returned invalid hotel source metadata.');
  }
  return result;
}

export async function getHotelInformationSourceContent(
  hotelID: number,
  accessToken: string,
  sourceID: string,
): Promise<SourceContentResponse> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}/content`,
    {
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  return (await response.json()) as SourceContentResponse;
}

export async function updateHotelInformationSourceContent(
  hotelID: number,
  accessToken: string,
  sourceID: string,
  content: string,
): Promise<HotelInformationSource> {
  const response = await fetch(
    `${BACKEND_API_BASE_URL}/api/control-panel/hotels/${hotelID}/sources/${sourceID}/content`,
    {
      method: 'PUT',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ content }),
    },
  );

  if (!response.ok) throw new Error(await getErrorMessage(response));
  const result: unknown = await response.json();
  if (!isHotelInformationSource(result)) {
    throw new Error('The backend returned invalid hotel source metadata.');
  }
  return result;
}
