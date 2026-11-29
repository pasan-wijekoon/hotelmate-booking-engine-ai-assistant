import { useEffect, useRef, useState } from 'react';
import { useHotelContext } from '../context/HotelContext';
import {
  deleteHotelInformationSource,
  downloadHotelInformationSource,
  getHotelInformationSources,
  indexHotelInformationSource,
  reuploadHotelInformationSource,
  updateHotelInformationSourceStatus,
  uploadHotelInformationSource,
} from '../service/hotelInformationService';
import type { HotelInformationSource } from '../service/hotelInformationService';
import { getControlPanelTokens } from '../utils/session';

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024;
const ACCEPTED_FILE_TYPES = '.pdf,.docx,.md,.markdown';
const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'si', label: 'Sinhala' },
  { value: 'ta', label: 'Tamil' },
] as const;
const SOURCE_STATUSES = [
  { value: 'draft', label: 'Draft' },
  { value: 'approved', label: 'Approved' },
] as const;

function formatFileSize(sizeBytes: number): string {
  return sizeBytes < 1024 * 1024
    ? `${Math.max(1, Math.round(sizeBytes / 1024))} KB`
    : `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatUploadedAt(uploadedAt: string): string {
  const date = new Date(uploadedAt);
  return Number.isNaN(date.getTime()) ? uploadedAt : date.toLocaleString();
}

export function HotelInformationPage() {
  const { selectedHotel, isLoading: isHotelLoading } = useHotelContext();
  const [sources, setSources] = useState<HotelInformationSource[]>([]);
  const [loadedHotelID, setLoadedHotelID] = useState<number | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [sourceName, setSourceName] = useState('');
  const [language, setLanguage] = useState<(typeof LANGUAGES)[number]['value']>('en');
  const [isUploading, setIsUploading] = useState(false);
  const [indexingSourceIDs, setIndexingSourceIDs] = useState<Set<string>>(new Set());
  const [updatingSourceIDs, setUpdatingSourceIDs] = useState<Set<string>>(new Set());
  const [deletingSourceIDs, setDeletingSourceIDs] = useState<Set<string>>(new Set());
  const [errorMessage, setErrorMessage] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);
  const sourceDialogRef = useRef<HTMLDialogElement>(null);
  const reuploadFileInputRef = useRef<HTMLInputElement>(null);
  const reuploadDialogRef = useRef<HTMLDialogElement>(null);
  const [reuploadSource, setReuploadSource] = useState<HotelInformationSource | null>(null);
  const [reuploadFile, setReuploadFile] = useState<File | null>(null);
  const [isReuploading, setIsReuploading] = useState(false);
  const accessToken = getControlPanelTokens()?.accessToken;
  const isLoading = isHotelLoading
    || Boolean(selectedHotel && accessToken && loadedHotelID !== selectedHotel.hotelID);

  useEffect(() => {
    let isCurrent = true;
    if (isHotelLoading || !selectedHotel || !accessToken) {
      return () => { isCurrent = false; };
    }

    void getHotelInformationSources(selectedHotel.hotelID, accessToken)
      .then((loadedSources) => {
        if (isCurrent) {
          setSources(loadedSources);
          setLoadedHotelID(selectedHotel.hotelID);
          setErrorMessage('');
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setSources([]);
          setErrorMessage(error instanceof Error ? error.message : 'Could not load hotel information sources.');
          setLoadedHotelID(selectedHotel.hotelID);
        }
      });

    return () => { isCurrent = false; };
  }, [selectedHotel?.hotelID, isHotelLoading, selectedHotel, accessToken]);

  function handleFileChange(file: File | null) {
    setSelectedFile(file);
    setErrorMessage('');
    setSuccessMessage('');
    if (file && file.size > MAX_FILE_SIZE_BYTES) {
      setErrorMessage('Files must be 10 MB or smaller.');
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  function openSourceDialog() {
    setErrorMessage('');
    setSuccessMessage('');
    sourceDialogRef.current?.showModal();
  }

  function closeSourceDialog() {
    sourceDialogRef.current?.close();
  }

  function openReuploadDialog(source: HotelInformationSource) {
    setErrorMessage('');
    setSuccessMessage('');
    setReuploadSource(source);
    setReuploadFile(null);
    if (reuploadFileInputRef.current) reuploadFileInputRef.current.value = '';
    reuploadDialogRef.current?.showModal();
  }

  function closeReuploadDialog() {
    reuploadDialogRef.current?.close();
    setReuploadSource(null);
    setReuploadFile(null);
    if (reuploadFileInputRef.current) reuploadFileInputRef.current.value = '';
  }

  function handleReuploadFileChange(file: File | null) {
    setReuploadFile(file);
    setErrorMessage('');
    setSuccessMessage('');
    if (file && file.size > MAX_FILE_SIZE_BYTES) {
      setErrorMessage('Files must be 10 MB or smaller.');
      setReuploadFile(null);
      if (reuploadFileInputRef.current) reuploadFileInputRef.current.value = '';
    }
  }

  async function handleReupload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedHotel || !reuploadSource || !reuploadFile) return;

    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to reupload a hotel information source.');
      return;
    }

    setIsReuploading(true);
    setErrorMessage('');
    setSuccessMessage('');
    try {
      const updated = await reuploadHotelInformationSource(
        selectedHotel.hotelID,
        currentAccessToken,
        reuploadSource.id,
        reuploadFile,
      );
      setSources((currentSources) =>
        currentSources.map((item) => (item.id === updated.id ? updated : item)),
      );
      closeReuploadDialog();
      setSuccessMessage('Source file reuploaded successfully.');
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not reupload the source.');
    } finally {
      setIsReuploading(false);
    }
  }

  async function handleUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedHotel || !selectedFile || !sourceName.trim()) return;

    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to upload a hotel information source.');
      return;
    }

    setIsUploading(true);
    setErrorMessage('');
    setSuccessMessage('');
    try {
      const source = await uploadHotelInformationSource(
        selectedHotel.hotelID,
        currentAccessToken,
        sourceName.trim(),
        language,
        selectedFile,
      );
      setSources((currentSources) => [source, ...currentSources]);
      setSelectedFile(null);
      setSourceName('');
      setLanguage('en');
      if (fileInputRef.current) fileInputRef.current.value = '';
      closeSourceDialog();
      setSuccessMessage('Source added successfully.');
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not upload the source.');
    } finally {
      setIsUploading(false);
    }
  }

  async function handleStatusChange(sourceID: string, status: HotelInformationSource['status']) {
    if (!selectedHotel) return;
    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to change a source status.');
      return;
    }

    setUpdatingSourceIDs((currentIDs) => new Set(currentIDs).add(sourceID));
    setErrorMessage('');
    try {
      const updatedSource = await updateHotelInformationSourceStatus(
        selectedHotel.hotelID,
        currentAccessToken,
        sourceID,
        status,
      );
      setSources((currentSources) => currentSources.map(
        (source) => source.id === sourceID ? updatedSource : source,
      ));
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not update the source status.');
    } finally {
      setUpdatingSourceIDs((currentIDs) => {
        const nextIDs = new Set(currentIDs);
        nextIDs.delete(sourceID);
        return nextIDs;
      });
    }
  }

  async function handleIndexSource(source: HotelInformationSource) {
    if (!selectedHotel || source.status !== 'approved') return;
    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to index a hotel information source.');
      return;
    }

    setIndexingSourceIDs((currentIDs) => new Set(currentIDs).add(source.id));
    setSources((currentSources) => currentSources.map(
      (item) => item.id === source.id ? { ...item, indexingStatus: 'indexing' } : item,
    ));
    setErrorMessage('');
    setSuccessMessage('');
    try {
      const indexedSource = await indexHotelInformationSource(
        selectedHotel.hotelID,
        currentAccessToken,
        source.id,
      );
      setSources((currentSources) => currentSources.map(
        (item) => item.id === source.id ? indexedSource : item,
      ));
      setSuccessMessage(`"${source.name}" was indexed successfully.`);
    } catch (error: unknown) {
      setSources((currentSources) => currentSources.map(
        (item) => item.id === source.id ? { ...item, indexingStatus: 'failed' } : item,
      ));
      setErrorMessage(error instanceof Error ? error.message : 'Could not index the source.');
    } finally {
      setIndexingSourceIDs((currentIDs) => {
        const nextIDs = new Set(currentIDs);
        nextIDs.delete(source.id);
        return nextIDs;
      });
    }
  }

  async function handleDeleteSource(source: HotelInformationSource) {
    if (!selectedHotel || !window.confirm(`Delete "${source.name}" and its uploaded file?`)) return;
    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to delete a hotel information source.');
      return;
    }

    setDeletingSourceIDs((currentIDs) => new Set(currentIDs).add(source.id));
    setErrorMessage('');
    setSuccessMessage('');
    try {
      await deleteHotelInformationSource(selectedHotel.hotelID, currentAccessToken, source.id);
      setSources((currentSources) => currentSources.filter((item) => item.id !== source.id));
      setSuccessMessage(`"${source.name}" was deleted.`);
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not delete the source.');
    } finally {
      setDeletingSourceIDs((currentIDs) => {
        const nextIDs = new Set(currentIDs);
        nextIDs.delete(source.id);
        return nextIDs;
      });
    }
  }

  async function handleDownloadSource(source: HotelInformationSource) {
    if (!selectedHotel) return;
    const currentAccessToken = getControlPanelTokens()?.accessToken;
    if (!currentAccessToken) {
      setErrorMessage('Sign in again to download a hotel information source.');
      return;
    }
    setErrorMessage('');
    try {
      const blob = await downloadHotelInformationSource(selectedHotel.hotelID, currentAccessToken, source.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = source.fileName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not download the source.');
    }
  }

  const visibleSources = loadedHotelID === selectedHotel?.hotelID ? sources : [];

  return (
    <>
      <h1>Hotel Information</h1>
      {selectedHotel && <p>Sources for {selectedHotel.hotelName || 'selected property'}.</p>}
      {isHotelLoading && <p role="status">Loading properties…</p>}
      {!isHotelLoading && !selectedHotel && <p role="alert">Select a property to manage its sources.</p>}
      {!isHotelLoading && selectedHotel && !accessToken && (
        <p role="alert">Sign in again to load hotel information sources.</p>
      )}
      {errorMessage && <p role="alert">{errorMessage}</p>}
      {successMessage && <p role="status">{successMessage}</p>}

      <div className="wc-actions hotel-source-toolbar">
        <button
          type="button"
          className="wc-btn-primary"
          disabled={!selectedHotel || isHotelLoading || !accessToken}
          onClick={openSourceDialog}
        >
          Add source
        </button>
      </div>

      <dialog
        ref={sourceDialogRef}
        className="hotel-source-dialog"
        aria-labelledby="hotel-source-dialog-heading"
      >
        <form className="wc-form" onSubmit={handleUpload}>
          <section className="wc-section">
            <h2 className="wc-section-title" id="hotel-source-dialog-heading">Add a source</h2>
            <p className="wc-section-desc">
              Upload PDF, DOCX, or Markdown files. Maximum file size is 10 MB.
            </p>
            <div className="wc-field">
              <label className="wc-label" htmlFor="hotel-source-name">Source name</label>
              <input
                id="hotel-source-name"
                type="text"
                className="wc-input"
                value={sourceName}
                onChange={(event) => setSourceName(event.target.value)}
                maxLength={120}
                required
                disabled={isUploading}
              />
            </div>
            <div className="wc-field">
              <label className="wc-label" htmlFor="hotel-source-language">Language</label>
              <select
                id="hotel-source-language"
                className="wc-input"
                value={language}
                onChange={(event) => setLanguage(event.target.value as typeof language)}
                disabled={isUploading}
              >
                {LANGUAGES.map((option) => (
                  <option value={option.value} key={option.value}>{option.label}</option>
                ))}
              </select>
            </div>
            <div className="wc-field">
              <label className="wc-label" htmlFor="hotel-information-file">File</label>
              <input
                ref={fileInputRef}
                id="hotel-information-file"
                type="file"
                className="wc-input"
                accept={ACCEPTED_FILE_TYPES}
                onChange={(event) => handleFileChange(event.target.files?.[0] ?? null)}
                disabled={isUploading}
                required
              />
            </div>
            <div className="wc-actions">
              <button
                type="button"
                className="wc-btn-secondary"
                onClick={closeSourceDialog}
                disabled={isUploading}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="wc-btn-primary"
                disabled={!selectedHotel || !selectedFile || !sourceName.trim() || isUploading}
              >
                {isUploading ? 'Uploading…' : 'Add to sources'}
              </button>
            </div>
          </section>
        </form>
      </dialog>

      <dialog
        ref={reuploadDialogRef}
        className="hotel-source-dialog"
        aria-labelledby="hotel-source-reupload-heading"
      >
        <form className="wc-form" onSubmit={handleReupload}>
          <section className="wc-section">
            <h2 className="wc-section-title" id="hotel-source-reupload-heading">
              Reupload {reuploadSource?.name ?? 'source'}
            </h2>
            <p className="wc-section-desc">
              Upload a replacement PDF, DOCX, or Markdown file. Maximum file size is 10 MB.
            </p>
            <div className="wc-field">
              <label className="wc-label" htmlFor="hotel-information-reupload-file">Replacement file</label>
              <input
                ref={reuploadFileInputRef}
                id="hotel-information-reupload-file"
                type="file"
                className="wc-input"
                accept={ACCEPTED_FILE_TYPES}
                onChange={(event) => handleReuploadFileChange(event.target.files?.[0] ?? null)}
                disabled={isReuploading}
                required
              />
            </div>
            <div className="wc-actions">
              <button
                type="button"
                className="wc-btn-secondary"
                onClick={closeReuploadDialog}
                disabled={isReuploading}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="wc-btn-primary"
                disabled={!selectedHotel || !reuploadFile || isReuploading}
              >
                {isReuploading ? 'Reuploading…' : 'Reupload'}
              </button>
            </div>
          </section>
        </form>
      </dialog>

      <section className="wc-section" aria-labelledby="hotel-sources-heading">
        <h2 className="wc-section-title" id="hotel-sources-heading">Sources</h2>
        {isLoading && selectedHotel && <p role="status">Loading sources…</p>}
        {!isLoading && selectedHotel && visibleSources.length === 0 && (
          <p className="wc-section-desc">No sources have been uploaded for this property yet.</p>
        )}
        {visibleSources.length > 0 && (
          <ul className="hotel-source-list">
            {visibleSources.map((source) => (
              <li className="hotel-source-item" key={source.id}>
                <div className="hotel-source-details">
                  <strong className="hotel-source-name">{source.name}</strong>
                  <span>{source.fileName} · {LANGUAGES.find((item) => item.value === source.language)?.label ?? source.language}</span>
                  <span>{source.fileType.toUpperCase()} · {formatFileSize(source.sizeBytes)}</span>
                  <span>Uploaded {formatUploadedAt(source.uploadedAt)}</span>
                  <span className={`hotel-source-index-status hotel-source-index-status-${source.indexingStatus}`}>
                    {source.indexingStatus === 'indexing'
                      ? 'Indexing…'
                      : `Index: ${source.indexingStatus.replace('_', ' ')}`}
                  </span>
                </div>
                <div className="hotel-source-actions">
                  <label className="hotel-source-status-control">
                    <span className="sr-only">Status for {source.name}</span>
                    <select
                      className={`hotel-source-status hotel-source-status-${source.status}`}
                      value={source.status}
                      onChange={(event) => {
                        void handleStatusChange(
                          source.id,
                          event.target.value as HotelInformationSource['status'],
                        );
                      }}
                      disabled={
                        indexingSourceIDs.has(source.id)
                        || updatingSourceIDs.has(source.id)
                        || deletingSourceIDs.has(source.id)
                      }
                    >
                      {SOURCE_STATUSES.map((status) => (
                        <option value={status.value} key={status.value}>{status.label}</option>
                      ))}
                    </select>
                  </label>
                  <button
                    type="button"
                    className="wc-btn-secondary hotel-source-action hotel-source-index"
                    onClick={() => { void handleIndexSource(source); }}
                    disabled={
                      source.status !== 'approved'
                      || indexingSourceIDs.has(source.id)
                      || updatingSourceIDs.has(source.id)
                      || deletingSourceIDs.has(source.id)
                    }
                    aria-label={`${source.indexingStatus === 'indexed' ? 'Re-index' : 'Index'} ${source.name}`}
                  >
                    {indexingSourceIDs.has(source.id)
                      ? 'Indexing…'
                      : source.indexingStatus === 'indexed' ? 'Re-index' : 'Index'}
                  </button>
                  <button
                    type="button"
                    className="wc-btn-secondary hotel-source-action"
                    onClick={() => { void handleDownloadSource(source); }}
                    aria-label={`Download ${source.name}`}
                  >
                    Download
                  </button>
                  <button
                    type="button"
                    className="wc-btn-secondary hotel-source-action"
                    onClick={() => openReuploadDialog(source)}
                    disabled={
                      indexingSourceIDs.has(source.id)
                      || updatingSourceIDs.has(source.id)
                      || deletingSourceIDs.has(source.id)
                    }
                    aria-label={`Reupload ${source.name}`}
                  >
                    Reupload
                  </button>
                  <button
                    type="button"
                    className="wc-btn-secondary hotel-source-action hotel-source-delete"
                    onClick={() => { void handleDeleteSource(source); }}
                    disabled={
                      indexingSourceIDs.has(source.id)
                      || updatingSourceIDs.has(source.id)
                      || deletingSourceIDs.has(source.id)
                    }
                    aria-label={`Delete ${source.name}`}
                  >
                    {deletingSourceIDs.has(source.id) ? 'Deleting…' : 'Delete'}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="wc-hint">Only approved sources can be indexed. Changing an indexed source back to draft removes it from the vector index.</p>
      </section>
    </>
  );
}
