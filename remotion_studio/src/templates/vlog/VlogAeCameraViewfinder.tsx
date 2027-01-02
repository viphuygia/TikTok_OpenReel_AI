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
import { VlogAeCameraViewfinderProps } from './types';

loadProjectFonts();

/**
 * After-Effects Cinema Camera Viewfinder Cutout.
 * Ultra-bright clean backdrop + rule-of-thirds grid + pulsing REC ● 4K + active green AF lock box.
 */
export const VlogAeCameraViewfinder: React.FC<VlogAeCameraViewfinderProps> = ({
  bgSrc,
  fgSrc,
  headline = 'BẮT TRỌN KHOẢNH KHẮC',
  recLabel = 'REC · 4K 60P',
  lensInfo = 'F1.8 · ISO 200 · AF-C',
  accentColor = '#22C55E',
  sourceAspect,
  faceCy,
  faceCx,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp = typeof sourceAspect === 'number' && sourceAspect > 0.1 ? sourceAspect : isLandscape ? 1.7778 : 0.5625;
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const cxRaw = typeof faceCx === 'number' && faceCx > 0 ? faceCx : 50;
  const cx = orientationMismatch && isLandscape ? Math.max(36, Math.min(64, cxRaw)) : Math.max(28, Math.min(72, cxRaw));
  const cyBox = Math.max(26, Math.min(62, cy));
  const headBlocksTop = cy < (isLandscape ? 40 : 44);

  const enter = spring({ frame, fps, config: { damping: 13, stiffness: 205, mass: 0.74 } });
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

  const fgScale = interpolate(enter, [0, 1], [0.96, 1.12]) + interpolate(frame, [0, durationInFrames], [0, 0.015]);
  const recBlink = Math.floor(frame / 12) % 2 === 0 ? 1 : 0.35;
  const cleanHeadline = String(headline || 'BẮT TRỌN KHOẢNH KHẮC').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 36 : cleanHeadline.length > 14 ? 44 : 52
    : cleanHeadline.length > 22 ? 30 : cleanHeadline.length > 14 ? 38 : 46;

  const bracket = 38;
  const bColor = 'rgba(255,255,255,0.88)';
  const afSize = isLandscape ? 168 : 184;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#111827' }}>
      <AbsoluteFill style={{ filter: 'blur(5px) brightness(0.74) saturate(1.04)', transform: 'scale(1.04)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Rule-of-thirds subtle grid */}
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div style={{ position: 'absolute', left: '33.33%', top: 0, bottom: 0, width: 1, backgroundColor: 'rgba(255,255,255,0.18)' }} />
        <div style={{ position: 'absolute', left: '66.66%', top: 0, bottom: 0, width: 1, backgroundColor: 'rgba(255,255,255,0.18)' }} />
        <div style={{ position: 'absolute', top: '33.33%', left: 0, right: 0, height: 1, backgroundColor: 'rgba(255,255,255,0.18)' }} />
        <div style={{ position: 'absolute', top: '66.66%', left: 0, right: 0, height: 1, backgroundColor: 'rgba(255,255,255,0.18)' }} />
      </AbsoluteFill>

      {/* Sharp foreground cutout */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 5px rgba(255,255,255,0.85)) drop-shadow(0 18px 34px rgba(0,0,0,0.48))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Active green AF focus reticle */}
      <div
        style={{
          position: 'absolute',
          left: `${cx}%`,
          top: `${cyBox}%`,
          width: afSize,
          height: afSize,
          transform: `translate(-50%, -50%) scale(${interpolate(enter, [0, 1], [1.28, 1.0]).toFixed(3)})`,
          border: '2.5px solid #22C55E',
          borderRadius: 6,
          boxShadow: '0 0 18px rgba(34,197,94,0.45)',
          zIndex: 6,
          pointerEvents: 'none',
        }}
      >
        <div
          style={{
            position: 'absolute',
            top: -26,
            left: 0,
            padding: '2px 8px',
            borderRadius: 4,
            backgroundColor: '#22C55E',
            color: '#052E16',
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 900,
            fontSize: 11,
            letterSpacing: '0.10em',
          }}
        >
          AF LOCK
        </div>
      </div>

      {/* 4 Viewfinder corner brackets */}
      <div style={{ position: 'absolute', top: 34, left: 34, width: bracket, height: bracket, borderTop: `3px solid ${bColor}`, borderLeft: `3px solid ${bColor}`, zIndex: 7 }} />
      <div style={{ position: 'absolute', top: 34, right: 34, width: bracket, height: bracket, borderTop: `3px solid ${bColor}`, borderRight: `3px solid ${bColor}`, zIndex: 7 }} />
      <div style={{ position: 'absolute', bottom: 34, left: 34, width: bracket, height: bracket, borderBottom: `3px solid ${bColor}`, borderLeft: `3px solid ${bColor}`, zIndex: 7 }} />
      <div style={{ position: 'absolute', bottom: 34, right: 34, width: bracket, height: bracket, borderBottom: `3px solid ${bColor}`, borderRight: `3px solid ${bColor}`, zIndex: 7 }} />

      {/* Top HUD: REC & Lens specs */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 50 : 94,
          left: isLandscape ? 60 : 52,
          zIndex: 8,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '5px 14px',
          borderRadius: 999,
          backgroundColor: 'rgba(15,23,42,0.58)',
          backdropFilter: 'blur(8px)',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 800,
          fontSize: isLandscape ? 16 : 15,
          color: '#FFFFFF',
          letterSpacing: '0.12em',
        }}
      >
        <span style={{ width: 11, height: 11, borderRadius: 999, backgroundColor: '#EF4444', opacity: recBlink }} />
        <span>{recLabel}</span>
      </div>

      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 50 : 94,
          right: isLandscape ? 60 : 52,
          zIndex: 8,
          padding: '5px 14px',
          borderRadius: 999,
          backgroundColor: 'rgba(15,23,42,0.58)',
          backdropFilter: 'blur(8px)',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 700,
          fontSize: isLandscape ? 14 : 13,
          color: '#E2E8F0',
          letterSpacing: '0.10em',
        }}
      >
        {lensInfo}
      </div>

      {/* Head-safe translucent headline pill */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '10%' : '15%' } : { top: isLandscape ? '13%' : '16%' }),
          zIndex: 8,
          transform: `translate(-50%, ${((1 - enter) * 20).toFixed(1)}px)`,
          padding: isLandscape ? '10px 30px' : '10px 22px',
          borderRadius: 12,
          backgroundColor: 'rgba(15,23,42,0.68)',
          backdropFilter: 'blur(10px)',
          borderBottom: `3px solid ${accentColor}`,
          maxWidth: '86%',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.04,
            color: '#FFFFFF',
            textAlign: 'center',
            textTransform: 'uppercase',
            wordBreak: 'break-word',
          }}
        >
          {cleanHeadline}
        </div>
      </div>
    </AbsoluteFill>
  );
};
