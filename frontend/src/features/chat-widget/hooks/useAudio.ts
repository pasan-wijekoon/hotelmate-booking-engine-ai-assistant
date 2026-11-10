import { useState, useCallback, useRef } from 'react';
import { DEFAULT_CONFIG } from '../types/chat';

export const useAudio = (soundKey: string = DEFAULT_CONFIG.soundKey) => {
  const [soundOn, setSoundOn] = useState<boolean>(() => {
    try {
      return localStorage.getItem(soundKey) !== '0';
    } catch {
      return true;
    }
  });

  const audioCtxRef = useRef<AudioContext | null>(null);

  const initAudio = useCallback(() => {
    try {
      const AudioCtxClass = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!audioCtxRef.current && AudioCtxClass) {
        audioCtxRef.current = new AudioCtxClass();
      }
      if (audioCtxRef.current && audioCtxRef.current.state === 'suspended') {
        audioCtxRef.current.resume();
      }
    } catch {
      // Audio context might fail in unsupported browsers
    }
  }, []);

  const playPop = useCallback(() => {
    if (!soundOn) return;
    initAudio();
    const ctx = audioCtxRef.current;
    if (!ctx || ctx.state !== 'running') return;

    try {
      const t = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();

      osc.type = 'sine';
      osc.frequency.setValueAtTime(760, t);
      osc.frequency.exponentialRampToValueAtTime(240, t + 0.09);

      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.22, t + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);

      osc.connect(gain);
      gain.connect(ctx.destination);

      osc.start(t);
      osc.stop(t + 0.15);
    } catch {
      // Audio node failure fallback
    }
  }, [soundOn, initAudio]);

  const toggleSound = useCallback(() => {
    setSoundOn(prev => {
      const next = !prev;
      try {
        localStorage.setItem(soundKey, next ? '1' : '0');
      } catch {
        // LocalStorage fallback
      }
      if (next) {
        initAudio();
        setTimeout(playPop, 80);
      }
      return next;
    });
  }, [soundKey, initAudio, playPop]);

  return {
    soundOn,
    toggleSound,
    initAudio,
    playPop
  };
};
