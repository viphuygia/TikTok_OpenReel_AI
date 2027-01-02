import React from 'react';
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAePolaroidScatterProps } from './types';

loadProjectFonts();

/**
 * After-Effects Polaroid Scrapbook Freeze-Frame.
 * Blurred darkened bgSrc + floating tilted glossy white Polaroid frame with translucent
 * masking tape strip, HDR-safe photo inside, and caption + date stamp strictly inside
 * the white bottom chin (zero head occlusion possible).
 */
export const VlogAePolaroidScatter: React.FC<VlogAePolaroidScatterProps> = ({
  bgSrc,
  headline = 'KỶ NIỆM ĐẮT!',
  dateStamp = 'DEC 2026',
  locationTag = 'SNAPSHOT',
  accentColor = '#FACC15',
  sourceAspect,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp =
    typeof sourceAspect === 'number' && sourceAspect > 0.1
      ? sourceAspect
      : isLandscape
        ? 1.7778
        : 0.5625;
  const isPortraitSrc = srcAsp < 0.95;

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 195, mass: 0.78 } });
  const exitStart = Math.max(4, durationInFrames - 10);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const driftRot = interpolate(frame, [0, durationInFrames], [-3.2, -1.6]);
  const cardScale = interpolate(enter, [0, 1], [1.28, 1.0]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const cardY = interpolate(enter, [0, 1], [65, 0]);
  const flashAlpha = interpolate(frame, [0, 2, 6], [0.55, 0.16, 0], { extrapolateRight: 'clamp' });

  const photoW = isLandscape ? (isPortraitSrc ? 460 : 760) : 760;
  const photoH = isLandscape ? (isPortraitSrc ? 620 : 470) : isPortraitSrc ? 880 : 540;
  const cleanHeadline = String(headline || 'KỶ NIỆM ĐẮT!').trim().toUpperCase();

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0A0B10' }}>
      {/* Blurred editorial backdrop */}
      <AbsoluteFill
        style={{
          filter: 'blur(14px) brightness(0.62) saturate(1.16)',
          transform: 'scale(1.10)',
        }}
      >
        {bgSrc ? (
          <Img
            src={staticFile(bgSrc)}
            style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center center' }}
          />
        ) : null}
      </AbsoluteFill>

      {/* Soft warm corner vignette */}
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(circle at 50% 48%, transparent 25%, rgba(8,10,16,0.72) 100%)',
          pointerEvents: 'none',
        }}
      />

      {/* Centered floating glossy Polaroid card */}
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div
          style={{
            position: 'relative',
            backgroundColor: '#FAF8F5',
            padding: isLandscape ? '24px 24px 26px' : '28px 28px 34px',
            borderRadius: 10,
            boxShadow: '0 32px 72px rgba(0,0,0,0.72), 0 0 0 1px rgba(255,255,255,0.65)',
            transform: `translateY(${cardY.toFixed(1)}px) rotate(${driftRot.toFixed(2)}deg) scale(${cardScale.toFixed(4)})`,
          }}
        >
          {/* Translucent masking tape strip at top */}
          <div
            style={{
              position: 'absolute',
              top: -18,
              left: '50%',
              width: isLandscape ? 164 : 184,
              height: 36,
              transform: 'translateX(-50%) rotate(2.4deg)',
              backgroundColor: 'rgba(254, 243, 199, 0.72)',
              border: '1px solid rgba(255,255,255,0.45)',
              boxShadow: '0 4px 12px rgba(0,0,0,0.28)',
              borderRadius: 2,
            }}
          />

          {/* Photo window */}
          <div
            style={{
              width: photoW,
              height: photoH,
              overflow: 'hidden',
              borderRadius: 4,
              backgroundColor: '#14151A',
              position: 'relative',
            }}
          >
            {bgSrc ? (
              <Img
                src={staticFile(bgSrc)}
                style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center center' }}
              />
            ) : null}
            {/* Subtle glossy sheen */}
            <div
              style={{
                position: 'absolute',
                inset: 0,
                background: 'linear-gradient(135deg, rgba(255,255,255,0.18) 0%, transparent 45%, rgba(0,0,0,0.12) 100%)',
                pointerEvents: 'none',
              }}
            />
          </div>

          {/* Caption & date strictly inside the white bottom chin */}
          <div
            style={{
              marginTop: isLandscape ? 16 : 22,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 14,
              padding: '0 6px',
              maxWidth: photoW,
            }}
          >
            <div
              style={{
                fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape
                  ? (cleanHeadline.length > 18 ? 22 : cleanHeadline.length > 14 ? 26 : 32)
                  : (cleanHeadline.length > 18 ? 26 : 34),
                lineHeight: 1.08,
                color: '#111827',
                textTransform: 'uppercase',
                letterSpacing: '-0.02em',
                whiteSpace: 'normal',
                wordBreak: 'break-word',
              }}
            >
              {cleanHeadline}
            </div>
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'flex-end',
                shrink: 0,
              } as React.CSSProperties}
            >
              <span
                style={{
                  fontFamily: "'JetBrains Mono', 'Courier New', monospace",
                  fontWeight: 800,
                  fontSize: isLandscape ? 13 : 15,
                  letterSpacing: '0.12em',
                  color: '#FFFFFF',
                  backgroundColor: '#111827',
                  borderBottom: `2px solid ${accentColor}`,
                  padding: '3px 8px',
                  borderRadius: 4,
                }}
              >
                {locationTag}
              </span>
              <span
                style={{
                  marginTop: 4,
                  fontFamily: "'JetBrains Mono', 'Courier New', monospace",
                  fontWeight: 700,
                  fontSize: isLandscape ? 12 : 14,
                  letterSpacing: '0.10em',
                  color: '#6B7280',
                }}
              >
                {dateStamp}
              </span>
            </div>
          </div>
        </div>
      </AbsoluteFill>

      {/* Camera shutter flash */}
      {flashAlpha > 0.01 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: flashAlpha, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
