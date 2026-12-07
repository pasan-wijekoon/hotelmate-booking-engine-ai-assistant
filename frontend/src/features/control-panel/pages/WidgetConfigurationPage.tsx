import { useEffect, useState } from 'react';
import { useHotelContext } from '../context/HotelContext';
import { getControlPanelTokens } from '../utils/session';
import {
  DEFAULT_WIDGET_CONFIG,
  getControlPanelWidgetConfig,
  saveControlPanelWidgetConfig,
} from '../service/widgetConfigService';
import type { WidgetConfig } from '../service/widgetConfigService';

const COLOR_FIELDS = [
  { key: 'brand_color', label: 'Brand colour' },
  { key: 'text_color', label: 'Text colour' },
  { key: 'muted_text_color', label: 'Muted text colour' },
  { key: 'soft_surface_color', label: 'Soft surface colour' },
  { key: 'border_color', label: 'Border colour' },
  { key: 'link_color', label: 'Link colour' },
  { key: 'surface_color', label: 'Widget background colour' },
  { key: 'input_border_color', label: 'Input border colour' },
  { key: 'placeholder_color', label: 'Placeholder colour' },
  { key: 'hover_surface_color', label: 'Hover background colour' },
  { key: 'selected_surface_color', label: 'Selected background colour' },
  { key: 'selected_border_color', label: 'Selected border colour' },
  { key: 'scrollbar_color', label: 'Scrollbar colour' },
  { key: 'scrollbar_hover_color', label: 'Scrollbar hover colour' },
  { key: 'scrollbar_active_color', label: 'Scrollbar active colour' },
  { key: 'danger_color', label: 'Error and destructive-action colour' },
  { key: 'danger_surface_color', label: 'Error background colour' },
  { key: 'send_button_text_color', label: 'Send button icon colour' },
  { key: 'send_button_hover_color', label: 'Send button hover colour' },
  { key: 'shadow_color', label: 'Shadow colour' },
  { key: 'overlay_color', label: 'Modal overlay colour' },
] as const satisfies readonly { key: keyof WidgetConfig; label: string }[];

type ColorKey = typeof COLOR_FIELDS[number]['key'];

export function WidgetConfigurationPage() {
  // Drag-and-drop state for quick prompts
  const [draggedIndex, setDraggedIndex] = useState<number | null>(null);
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);

  // Helper to move chip up/down via buttons
  const moveChip = (index: number, direction: 'up' | 'down') => {
    const newChips = [...cfg.chips];
    const targetIdx = direction === 'up' ? index - 1 : index + 1;
    if (targetIdx < 0 || targetIdx >= newChips.length) return;
    const [moved] = newChips.splice(index, 1);
    newChips.splice(targetIdx, 0, moved);
    set('chips', newChips);
    setSaved(false);
  };

  const handleDragStart = (index: number, e: React.DragEvent<HTMLLIElement>) => {
    setDraggedIndex(index);
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(index));
  };

  const handleDragOver = (index: number, e: React.DragEvent<HTMLLIElement>) => {
    e.preventDefault();
    setDragOverIndex(index);
  };

  const handleDragEnd = () => {
    setDraggedIndex(null);
    setDragOverIndex(null);
  };

  const handleDrop = (index: number, e: React.DragEvent<HTMLLIElement>) => {
    e.preventDefault();
    const fromIdx = draggedIndex ?? Number(e.dataTransfer.getData('text/plain'));
    if (fromIdx === index || fromIdx < 0) return;
    const newChips = [...cfg.chips];
    const [moved] = newChips.splice(fromIdx, 1);
    newChips.splice(index, 0, moved);
    set('chips', newChips);
    setSaved(false);
    setDraggedIndex(null);
    setDragOverIndex(null);
  };

  const { selectedHotel, isLoading: isHotelLoading } = useHotelContext();
  const [cfg, setCfg] = useState<WidgetConfig>(DEFAULT_WIDGET_CONFIG);
  const [colorDrafts, setColorDrafts] = useState<Record<ColorKey, string>>(
    () => Object.fromEntries(COLOR_FIELDS.map(({ key }) => [key, DEFAULT_WIDGET_CONFIG[key]])) as Record<ColorKey, string>,
  );
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [saved, setSaved] = useState(false);
  const [newChip, setNewChip] = useState('');
  const hasInvalidColor = COLOR_FIELDS.some(({ key }) => !/^#[0-9a-fA-F]{6}$/.test(colorDrafts[key]));

  useEffect(() => {
    let isCurrent = true;
    if (isHotelLoading) return () => { isCurrent = false; };
    if (!selectedHotel) {
      setCfg(DEFAULT_WIDGET_CONFIG);
      setIsLoading(false);
      return () => { isCurrent = false; };
    }

    setIsLoading(true);
    setErrorMessage('');
    const accessToken = getControlPanelTokens()?.accessToken;
    if (!accessToken) {
      setErrorMessage('Sign in again to load widget configuration.');
      setIsLoading(false);
      return () => { isCurrent = false; };
    }

    void getControlPanelWidgetConfig(selectedHotel.hotelID, accessToken)
      .then(config => {
        if (!isCurrent) return;
        setCfg(config);
        setColorDrafts(Object.fromEntries(COLOR_FIELDS.map(({ key }) => [key, config[key]])) as Record<ColorKey, string>);
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          setErrorMessage(error instanceof Error ? error.message : 'Could not load widget configuration.');
        }
      })
      .finally(() => {
        if (isCurrent) setIsLoading(false);
      });

    return () => { isCurrent = false; };
  }, [selectedHotel?.hotelID, isHotelLoading, selectedHotel]);

  function set<K extends keyof WidgetConfig>(key: K, value: WidgetConfig[K]) {
    setCfg(prev => ({ ...prev, [key]: value }));
    setSaved(false);
  }

  function setColor(key: ColorKey, value: string) {
    set(key, value);
    setColorDrafts(prev => ({ ...prev, [key]: value }));
  }

  function updateColorDraft(key: ColorKey, value: string) {
    setColorDrafts(prev => ({ ...prev, [key]: value }));
    setSaved(false);
    if (/^#[0-9a-fA-F]{6}$/.test(value)) {
      set(key, value);
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (hasInvalidColor || !selectedHotel) return;
    const accessToken = getControlPanelTokens()?.accessToken;
    if (!accessToken) {
      setErrorMessage('Sign in again to save widget configuration.');
      return;
    }

    setIsSaving(true);
    setErrorMessage('');
    setSaved(false);
    try {
      const savedConfig = await saveControlPanelWidgetConfig(
        selectedHotel.hotelID,
        accessToken,
        cfg,
      );
      setCfg(savedConfig);
      setSaved(true);
    } catch (error: unknown) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not save widget configuration.');
    } finally {
      setIsSaving(false);
    }
  }

  function addChip() {
    const trimmed = newChip.trim();
    if (!trimmed || cfg.chips.includes(trimmed)) return;
    set('chips', [...cfg.chips, trimmed]);
    setNewChip('');
  }

  function removeChip(chip: string) {
    set('chips', cfg.chips.filter(c => c !== chip));
  }

  return (
    <>
      <h1>Widget Configuration</h1>
      {selectedHotel && <p>Settings for {selectedHotel.hotelName || 'selected property'}.</p>}
      {isHotelLoading && <p role="status">Loading properties…</p>}
      {!isHotelLoading && !selectedHotel && <p role="alert">Select a property to configure its widget.</p>}
      {isLoading && selectedHotel && <p role="status">Loading widget configuration…</p>}
      {errorMessage && <p role="alert">{errorMessage}</p>}

      <form className="wc-form" onSubmit={handleSave} noValidate>

          {/* ── Section: Hotel branding ────────────────────────────────── */}
          <section className="wc-section">
            <h2 className="wc-section-title">Hotel branding</h2>
            <p className="wc-section-desc">Set the hotel name and image used for widget branding.</p>

            <div className="wc-field">
              <label className="wc-label" htmlFor="wc-hotel-name">Hotel name</label>
              <input
                id="wc-hotel-name"
                type="text"
                className="wc-input"
                value={cfg.hotel_name}
                onChange={e => set('hotel_name', e.target.value)}
              />
            </div>

            <div className="wc-field">
              <label className="wc-label" htmlFor="wc-hotel-image-url">Hotel image URL</label>
              <input
                id="wc-hotel-image-url"
                type="url"
                className="wc-input"
                placeholder="https://example.com/hotel-image.jpg"
                value={cfg.logo_url}
                onChange={e => set('logo_url', e.target.value)}
              />
            </div>
          </section>

          <section className="wc-section">
            <h2 className="wc-section-title">Chat launcher</h2>
            <p className="wc-section-desc">Choose how the launcher appears to guests.</p>
            <div className="wc-field">
              <label className="wc-label" htmlFor="wc-launcher-style">Launcher style</label>
              <select
                id="wc-launcher-style"
                className="wc-input"
                value={cfg.launcher_style}
                onChange={e => set('launcher_style', e.target.value as WidgetConfig['launcher_style'])}
              >
                <option value="icon">Logo only</option>
                <option value="icon_text">Logo with Text</option>
              </select>
            </div>
          </section>

          <section className="wc-section">
            <h2 className="wc-section-title">Widget position</h2>
            <p className="wc-section-desc">Choose which side of the screen the chat widget uses.</p>
            <div className="wc-field">
              <label className="wc-label" htmlFor="wc-widget-position">Screen side</label>
              <select
                id="wc-widget-position"
                className="wc-input"
                value={cfg.widget_position}
                onChange={e => set('widget_position', e.target.value as WidgetConfig['widget_position'])}
              >
                <option value="right">Bottom right</option>
                <option value="left">Bottom left</option>
              </select>
            </div>
          </section>

          {/* ── Section: Appearance ─────────────────────────────────────── */}
          <section className="wc-section">
            <h2 className="wc-section-title">Appearance</h2>
            <p className="wc-section-desc">Customise the widget's colour scheme.</p>

            {COLOR_FIELDS.map(({ key, label }) => {
              const isValidColor = /^#[0-9a-fA-F]{6}$/.test(colorDrafts[key]);
              const colorHintId = `wc-${key}-hint`;
              return (
                <div className="wc-field" key={key}>
                  <label className="wc-label" htmlFor={`wc-${key}`}>{label}</label>
                  <div className="wc-color-row">
                    <input
                      id={`wc-${key}`}
                      type="color"
                      className="wc-color-swatch"
                      value={cfg[key]}
                      onChange={e => setColor(key, e.target.value)}
                    />
                    <input
                      type="text"
                      className="wc-input wc-input-sm"
                      value={colorDrafts[key]}
                      onChange={e => updateColorDraft(key, e.target.value)}
                      maxLength={7}
                      pattern="^#[0-9a-fA-F]{6}$"
                      aria-invalid={!isValidColor}
                      aria-describedby={colorHintId}
                      aria-label={`${label} hex value`}
                    />
                  </div>
                  <span className="wc-hint" id={colorHintId} aria-live="polite">
                    {!isValidColor && 'Enter a six-digit hex color, such as #00aeef.'}
                  </span>
                </div>
              );
            })}

           
          </section>

          {/* ── Section: Behaviour ──────────────────────────────────────── */}
          <section className="wc-section">
            <h2 className="wc-section-title">Behaviour</h2>

            <div className="wc-field">
              <label className="wc-label" htmlFor="wc-greeting">Greeting message</label>
              <textarea
                id="wc-greeting"
                className="wc-textarea"
                rows={3}
                value={cfg.greeting}
                onChange={e => set('greeting', e.target.value)}
                maxLength={300}
              />
              <span className="wc-hint">{cfg.greeting.length}/300 characters</span>
            </div>
          </section>

          {/* ── Section: Quick prompts ──────────────────────────────────── */}
          <section className="wc-section">
            <h2 className="wc-section-title">Quick prompts</h2>
            <p className="wc-section-desc">Chips shown to guests at the start of a conversation.</p>

            <ul className="wc-chips-list">
              {cfg.chips.map((chip, idx) => (
                <li
                  key={chip}
                  className={
                    `wc-chip-item${idx === draggedIndex ? " is-dragging" : ""}${idx === dragOverIndex ? " is-drag-over" : ""}`
                  }
                  draggable
                  onDragStart={e => handleDragStart(idx, e)}
                  onDragOver={e => handleDragOver(idx, e)}
                  onDragEnd={handleDragEnd}
                  onDrop={e => handleDrop(idx, e)}
                >
                  <span className="wc-chip-drag-handle" aria-label="Drag chip" title="Drag to reorder">⋮⋮</span>
                  <span className="wc-chip-label">{chip}</span>
                  <button
                    type="button"
                    className="wc-chip-reorder-btn"
                    onClick={() => moveChip(idx, 'up')}
                    disabled={idx === 0}
                    aria-label="Move chip up"
                  >▲</button>
                  <button
                    type="button"
                    className="wc-chip-reorder-btn"
                    onClick={() => moveChip(idx, 'down')}
                    disabled={idx === cfg.chips.length - 1}
                    aria-label="Move chip down"
                  >▼</button>
                  <button
                    type="button"
                    className="wc-chip-remove"
                    onClick={() => removeChip(chip)}
                    aria-label={`Remove "${chip}"`}
                  >✕</button>
                </li>

              ))}
            </ul>

            <div className="wc-chip-add-row">
              <input
                type="text"
                className="wc-input"
                placeholder="Add a quick prompt…"
                value={newChip}
                onChange={e => setNewChip(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addChip(); } }}
                maxLength={80}
              />
              <button
                type="button"
                className="wc-btn-secondary"
                onClick={addChip}
                disabled={!newChip.trim()}
              >
                Add
              </button>
            </div>
          </section>

          {/* Save bar */}
          <div className="wc-actions">
            {saved && <span className="wc-saved-badge">✓ Changes saved</span>}
            <button type="submit" className="wc-btn-primary" disabled={hasInvalidColor || isLoading || isSaving || !selectedHotel}>
              {isSaving ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </form>
    </>
  );
}
