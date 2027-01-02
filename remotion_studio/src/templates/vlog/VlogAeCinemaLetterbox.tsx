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
import { VlogAeCinemaLetterboxProps } from './types';

loadProjectFonts();

/**
 * After-Effects Cinema Letterbox 2.39:1 Pop-Out Cutout.
 * Bright cinematic backdrop + animated letterbox bars + horizontal anamorphic flare streak +
 * foreground subject breaking in front of the cinema bars for true 3D depth.
 */
export const VlogAeCinemaLetterbox: React.FC<VlogAeCinemaLetterboxProps> = ({
  bgSrc,
  fgSrc,
  headline = 'CAO TRÀO ĐIỆN ẢNH',
  sceneTag = 'ACT II · 2.39:1',
  accentColor = '#FACC15',
  sourceAspect,
  faceCy,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp = typeof sourceAspect === 'number' && sourceAspect > 0.1 ? sourceAspect : isLandscape ? 1.7778 : 0.5625;
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const headBlocksTop = cy < (isLandscape ? 40 : 44);

  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 195, mass: 0.78 } });
  const exitStart = Math.max(4, durationInFrames - 9);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const bgImgStyle: React.CSSProperties = { width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center center' };
  const fgImgStyle: React.CSSProperties = orientationMismatch
    ? { width: '100%', height: '100%', objectFit: 'contain', objectPosition: isLandscape ? 'center bottom' : 'center center' }
    : bgImgStyle;
  const fgOrigin = orientationMismatch && isLandscape ? '50% 82%' : '50% 62%';

  const barPct = isLandscape ? 11 : 13;
  const barSlide = interpolate(enter, [0, 1], [-barPct, 0]);
  const flareX = interpolate(frame, [0, Math.max(16, durationInFrames)], [-40, 140], { extrapolateRight: 'clamp' });
  const fgScale = interpolate(enter, [0, 1], [0.96, 1.14]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const cleanHeadline = String(headline || 'CAO TRÀO ĐIỆN ẢNH').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 42 : cleanHeadline.length > 14 ? 52 : 62
    : cleanHeadline.length > 22 ? 32 : cleanHeadline.length > 14 ? 42 : 52;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0A0B0F' }}>
      <AbsoluteFill style={{ filter: 'blur(5px) brightness(0.72) contrast(1.08)', transform: 'scale(1.04)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Soft horizontal anamorphic lens flare streak */}
      <div
        style={{
          position: 'absolute',
          left: `${flareX - 35}%`,
          top: '46%',
          width: '70%',
          height: 6,
          borderRadius: 999,
          background: `linear-gradient(90deg, transparent, ${accentColor}, #FFFFFF, ${accentColor}, transparent)`,
          boxShadow: `0 0 36px 10px ${accentColor}66`,
          opacity: 0.45,
          pointerEvents: 'none',
        }}
      />

      {/* Top & bottom 2.39:1 cinema letterbox bars */}
      <div
        style={{
          position: 'absolute',
          top: `${barSlide.toFixed(2)}%`,
          left: 0,
          right: 0,
          height: `${barPct}%`,
          backgroundColor: '#050608',
          zIndex: 4,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: isLandscape ? '0 48px' : '0 32px',
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 700,
            fontSize: isLandscape ? 14 : 13,
            letterSpacing: '0.26em',
            color: accentColor,
          }}
        >
          {sceneTag}
        </span>
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 700,
            fontSize: isLandscape ? 13 : 12,
            letterSpacing: '0.20em',
            color: 'rgba(255,255,255,0.62)',
          }}
        >
          CINEMA FREEZE
        </span>
      </div>

      <div
        style={{
          position: 'absolute',
          bottom: `${barSlide.toFixed(2)}%`,
          left: 0,
          right: 0,
          height: `${barPct}%`,
          backgroundColor: '#050608',
          zIndex: 4,
        }}
      />

      {/* Foreground cutout breaking IN FRONT of the cinema bars (3D pop-out) */}
      <AbsoluteFill
        style={{
          zIndex: 6,
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 5px rgba(255,255,255,0.88)) drop-shadow(0 18px 34px rgba(0,0,0,0.62))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe editorial cinema title */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '13%' : '16%' } : { top: isLandscape ? '13%' : '16%' }),
          zIndex: 8,
          transform: `translate(-50%, ${((1 - enter) * 18).toFixed(1)}px)`,
          padding: isLandscape ? '10px 36px' : '10px 24px',
          borderRadius: 8,
          backgroundColor: 'rgba(8,10,16,0.62)',
          backdropFilter: 'blur(8px)',
          borderTop: `2px solid ${accentColor}`,
          borderBottom: `2px solid rgba(255,255,255,0.28)`,
          maxWidth: '86%',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.05,
            letterSpacing: '0.06em',
            color: '#FFFFFF',
            textAlign: 'center',
            textTransform: 'uppercase',
            textShadow: `0 4px 18px rgba(0,0,0,0.75)`,
            wordBreak: 'break-word',
          }}
        >
          {cleanHeadline}
        </div>
      </div>
    </AbsoluteFill>
  );
};
