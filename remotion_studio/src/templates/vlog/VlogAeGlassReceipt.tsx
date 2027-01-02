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
import { VlogAeGlassReceiptProps } from './types';

loadProjectFonts();

/**
 * After-Effects Frosted Glass Receipt Card Cutout (Food / YEP / Lifestyle style).
 * Bright frosted backdrop + crisp cutout + white frosted-glass monospace receipt with stamp seal.
 */
export const VlogAeGlassReceipt: React.FC<VlogAeGlassReceiptProps> = ({
  bgSrc,
  fgSrc,
  headline = 'HÓA ĐƠN KỶ NIỆM',
  item1Label = 'ĐỘ VUI HỘI NÀY',
  item1Val = '99%',
  item2Label = 'ĐỘ BẤT ỔN',
  item2Val = '100%',
  totalLabel = 'TỔNG KẾT',
  totalVal = 'VÔ GIÁ',
  stampText = 'ĐÃ CHỐT!',
  accentColor = '#F59E0B',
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

  const enter = spring({ frame, fps, config: { damping: 13, stiffness: 210, mass: 0.74 } });
  const stampEnter = spring({ frame: Math.max(0, frame - 8), fps, config: { damping: 9, stiffness: 260, mass: 0.60 } });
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

  const fgScale = interpolate(enter, [0, 1], [0.95, 1.13]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'HÓA ĐƠN KỶ NIỆM').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 28 : cleanHeadline.length > 14 ? 34 : 42
    : cleanHeadline.length > 22 ? 30 : cleanHeadline.length > 14 ? 38 : 46;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#111827' }}>
      <AbsoluteFill style={{ filter: 'blur(7px) brightness(0.70) saturate(1.06)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Crisp die-cut foreground */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 18px 34px rgba(0,0,0,0.52))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Frosted white glass receipt card */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { right: 44, bottom: 110, width: 350 }
            : { left: 36, right: 36, bottom: 390 }),
          zIndex: 7,
          padding: '18px 22px',
          borderRadius: 16,
          backgroundColor: 'rgba(255,255,255,0.92)',
          backdropFilter: 'blur(12px)',
          border: '1.5px solid rgba(17,24,39,0.14)',
          boxShadow: '0 20px 44px rgba(0,0,0,0.34)',
          color: '#111827',
          fontFamily: "'JetBrains Mono', monospace",
          transform: `translateY(${((1 - enter) * 42).toFixed(1)}px) rotate(1.5deg)`,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
          <span style={{ fontWeight: 900, fontSize: 13, letterSpacing: '0.16em' }}>MIHU // RECEIPT</span>
          <span style={{ fontSize: 11, color: '#6B7280', fontWeight: 700 }}>#2026</span>
        </div>
        <div style={{ borderTop: '2px dashed rgba(17,24,39,0.28)', marginBottom: 10 }} />
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 14, fontWeight: 700, marginBottom: 6 }}>
          <span>{item1Label}</span>
          <span>{item1Val}</span>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 14, fontWeight: 700, marginBottom: 10 }}>
          <span>{item2Label}</span>
          <span>{item2Val}</span>
        </div>
        <div style={{ borderTop: '2px dashed rgba(17,24,39,0.28)', marginBottom: 10 }} />
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', fontSize: 18, fontWeight: 900 }}>
          <span>{totalLabel}</span>
          <span style={{ color: '#DC2626' }}>{totalVal}</span>
        </div>

        {/* Stamp seal */}
        <div
          style={{
            position: 'absolute',
            bottom: -14,
            right: 18,
            padding: '4px 10px',
            border: `2.5px solid ${accentColor === '#FACC15' ? '#DC2626' : accentColor}`,
            borderRadius: 6,
            backgroundColor: 'rgba(255,255,255,0.94)',
            color: accentColor === '#FACC15' ? '#DC2626' : accentColor,
            fontWeight: 900,
            fontSize: 12,
            letterSpacing: '0.12em',
            transform: `rotate(-8deg) scale(${interpolate(stampEnter, [0, 1], [1.9, 1.0]).toFixed(3)})`,
            opacity: Math.min(0.96, stampEnter),
          }}
        >
          {stampText}
        </div>
      </div>

      {/* Head-safe headline pill */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { left: 44, ...(headBlocksTop ? { bottom: 112 } : { top: 44 }), maxWidth: '38%' }
            : { left: '50%', ...(headBlocksTop ? { bottom: 635 } : { top: 96 }), transform: 'translateX(-50%)', maxWidth: '88%' }),
          zIndex: 8,
          padding: isLandscape ? '12px 28px' : '10px 22px',
          borderRadius: 12,
          backgroundColor: 'rgba(15,23,42,0.72)',
          backdropFilter: 'blur(10px)',
          borderLeft: `6px solid ${accentColor}`,
          boxShadow: '0 14px 32px rgba(0,0,0,0.42)',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.04,
            color: '#FFFFFF',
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
