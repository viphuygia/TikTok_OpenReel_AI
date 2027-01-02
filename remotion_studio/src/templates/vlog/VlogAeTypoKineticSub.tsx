import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeTypoKineticSubProps } from './types';

loadProjectFonts();

/**
 * AutoSub Typo v2 — Viral Vietnamese Mixed Kinetic Typography overlay.
 * Combines tall condensed bold uppercase (`Oswald` / `Anton`) with flowing
 * handwritten cursive (`Dancing Script`) and clean editorial sans (`Be Vietnam Pro`),
 * inspired by TikTok VN "AutoSub Typo v2" viral editing style.
 */
export const VlogAeTypoKineticSub: React.FC<VlogAeTypoKineticSubProps> = ({
  topText = 'KHÔNG CẦN PHẢI',
  scriptWord = 'diễn đâu',
  bottomLine = '',
  variant = 'stacked_script',
  positionPreset = 'center',
  accentColor = '#FACC15',
  aspectRatio = '9:16',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isPortrait = aspectRatio === '9:16' || height > width;

  const enterTop = spring({ frame, fps, config: { damping: 13, stiffness: 210, mass: 0.72 } });
  const enterScript = spring({ frame: Math.max(0, frame - 6), fps, config: { damping: 11, stiffness: 175, mass: 0.75 } });
  const enterBottom = spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 15, stiffness: 190 } });
  const exitT = interpolate(frame, [Math.max(8, durationInFrames - 9), durationInFrames - 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const containerOpacity = interpolate(exitT, [0, 1], [1, 0]);
  const exitY = interpolate(exitT, [0, 1], [0, 14]);

  const topWords = String(topText || '').trim().split(/\s+/).filter(Boolean);
  const line1 = topWords.slice(0, Math.ceil(topWords.length / 2)).join(' ').toUpperCase();
  const line2 = topWords.slice(Math.ceil(topWords.length / 2)).join(' ').toUpperCase();

  // Safe editorial placement presets (never overlap subtitles or speaker badges)
  const getPlacementStyle = (preset: string, defaultBottom: string): React.CSSProperties => {
    switch (preset) {
      case 'upper_left':
        return {
          position: 'absolute',
          top: isPortrait ? '16%' : '14%',
          left: isPortrait ? '7%' : '6%',
          maxWidth: isPortrait ? '72%' : '56%',
          alignItems: 'flex-start',
          textAlign: 'left',
        };
      case 'upper_right':
        return {
          position: 'absolute',
          top: isPortrait ? '16%' : '14%',
          right: isPortrait ? '7%' : '6%',
          maxWidth: isPortrait ? '72%' : '56%',
          alignItems: 'flex-end',
          textAlign: 'right',
        };
      case 'mid_left':
        return {
          position: 'absolute',
          bottom: isPortrait ? '35%' : '30%',
          left: isPortrait ? '7%' : '6%',
          maxWidth: isPortrait ? '74%' : '58%',
          alignItems: 'flex-start',
          textAlign: 'left',
        };
      case 'mid_right':
        return {
          position: 'absolute',
          bottom: isPortrait ? '35%' : '30%',
          right: isPortrait ? '7%' : '6%',
          maxWidth: isPortrait ? '74%' : '58%',
          alignItems: 'flex-end',
          textAlign: 'right',
        };
      case 'top_center':
        return {
          position: 'absolute',
          top: isPortrait ? '15%' : '14%',
          left: '6%',
          right: '6%',
          alignItems: 'center',
          textAlign: 'center',
        };
      default:
        return {
          position: 'absolute',
          left: '6%',
          right: '6%',
          bottom: defaultBottom,
          alignItems: 'center',
          textAlign: 'center',
        };
    }
  };

  const containerBottom = isPortrait ? '24%' : '20%';
  const placementStyle = getPlacementStyle(positionPreset, containerBottom);
  const minimalPlacementStyle = getPlacementStyle(positionPreset, isPortrait ? '28%' : '24%');

  if (variant === 'script_editorial') {
    return (
      <AbsoluteFill style={{ background: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            ...placementStyle,
            opacity: containerOpacity,
            transform: `translateY(${exitY}px)`,
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          <div
            style={{
              fontFamily: '"Dancing Script", "Pacifico", cursive',
              fontSize: isPortrait ? 86 : 70,
              fontWeight: 700,
              color: '#FFFFFF',
              lineHeight: 1.05,
              transform: `scale(${0.75 + enterScript * 0.25}) rotate(-2.5deg)`,
              opacity: Math.min(1, enterScript * 1.15),
              textShadow: `0 6px 24px rgba(0,0,0,0.88), 0 0 24px ${accentColor}55`,
              marginBottom: isPortrait ? 8 : 4,
            }}
          >
            {scriptWord || topText}
          </div>
          {bottomLine ? (
            <div
              style={{
                fontFamily: '"Be Vietnam Pro", "Inter", sans-serif',
                fontSize: isPortrait ? 34 : 28,
                fontWeight: 700,
                color: '#F4F4F5',
                letterSpacing: '0.01em',
                lineHeight: 1.25,
                maxWidth: '90%',
                padding: isPortrait ? '8px 20px' : '6px 18px',
                borderRadius: 14,
                background: 'rgba(9,9,11,0.52)',
                transform: `translateY(${(1 - enterBottom) * 16}px)`,
                opacity: enterBottom,
                textShadow: '0 3px 12px rgba(0,0,0,0.9)',
              }}
            >
              {bottomLine}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'minimal_pop') {
    return (
      <AbsoluteFill style={{ background: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            ...minimalPlacementStyle,
            opacity: containerOpacity,
            transform: `translateY(${exitY}px) scale(${0.78 + enterTop * 0.22})`,
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          <div
            style={{
              fontFamily: '"Be Vietnam Pro", "Inter", sans-serif',
              fontSize: isPortrait ? 62 : 48,
              fontWeight: 900,
              color: '#FFFFFF',
              letterSpacing: '-0.02em',
              padding: isPortrait ? '10px 24px' : '8px 20px',
              borderRadius: 14,
              background: 'rgba(10, 14, 24, 0.56)',
              borderLeft: `4px solid ${accentColor}`,
              backdropFilter: 'blur(6px)',
              boxShadow: '0 10px 26px rgba(0,0,0,0.42)',
              textShadow: `0 6px 20px rgba(0,0,0,0.75), 0 0 18px ${accentColor}33`,
            }}
          >
            {scriptWord || topText}
          </div>
          <div
            style={{
              marginTop: 8,
              height: 5,
              width: `${Math.round(enterScript * 160)}px`,
              borderRadius: 9999,
              background: accentColor,
              boxShadow: `0 0 16px ${accentColor}88`,
            }}
          />
        </div>
      </AbsoluteFill>
    );
  }

  // Default: 'stacked_script' (Giant condensed uppercase + overlapping cursive accent)
  return (
    <AbsoluteFill style={{ background: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          ...placementStyle,
          opacity: containerOpacity,
          transform: `translateY(${exitY}px)`,
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {line1 ? (
          <div
            style={{
              fontFamily: '"Oswald", "Anton", "Montserrat Black", sans-serif',
              fontSize: isPortrait ? 88 : 74,
              fontWeight: 700,
              color: '#F4F4F5',
              letterSpacing: '0.02em',
              lineHeight: 0.96,
              transform: `translateY(${(1 - enterTop) * 24}px) scale(${0.86 + enterTop * 0.14})`,
              textShadow: '0 8px 28px rgba(0,0,0,0.92), 0 2px 4px rgba(0,0,0,0.95)',
            }}
          >
            {line1}
          </div>
        ) : null}
        {line2 ? (
          <div
            style={{
              fontFamily: '"Oswald", "Anton", "Montserrat Black", sans-serif',
              fontSize: isPortrait ? 104 : 86,
              fontWeight: 700,
              color: '#FFFFFF',
              letterSpacing: '0.02em',
              lineHeight: 0.96,
              transform: `translateY(${(1 - enterTop) * 30}px) scale(${0.84 + enterTop * 0.16})`,
              textShadow: '0 10px 30px rgba(0,0,0,0.94), 0 2px 5px rgba(0,0,0,0.96)',
            }}
          >
            {line2}
          </div>
        ) : null}
        {scriptWord ? (
          <div
            style={{
              fontFamily: '"Dancing Script", "Pacifico", cursive',
              fontSize: isPortrait ? 96 : 80,
              fontWeight: 700,
              color: accentColor,
              lineHeight: 1.0,
              marginTop: isPortrait ? -24 : -20,
              transform: `scale(${0.65 + enterScript * 0.35}) rotate(-5deg)`,
              opacity: Math.min(1, enterScript * 1.15),
              textShadow: '0 6px 24px rgba(0,0,0,0.95), 0 0 24px rgba(0,0,0,0.75)',
            }}
          >
            {scriptWord}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
