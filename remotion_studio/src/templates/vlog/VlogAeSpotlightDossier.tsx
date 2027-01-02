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
import { VlogAeSpotlightDossierProps } from './types';

loadProjectFonts();

/**
 * After-Effects Character Dossier Cutout.
 * Bright editorial backdrop + hairline frame + frosted dark-glass profile card with traits & rating.
 */
export const VlogAeSpotlightDossier: React.FC<VlogAeSpotlightDossierProps> = ({
  bgSrc,
  fgSrc,
  headline = 'NHÂN VẬT CHÍNH',
  roleTag = 'HỒ SƠ NHÂN VẬT',
  trait1 = 'Năng lượng 100%',
  trait2 = 'Tâm điểm buổi tiệc',
  ratingText = '10/10',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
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
  const cardEnter = spring({ frame: Math.max(0, frame - 3), fps, config: { damping: 12, stiffness: 205, mass: 0.76 } });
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

  const fgScale = interpolate(enter, [0, 1], [0.94, 1.14]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'NHÂN VẬT CHÍNH').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 28 : cleanHeadline.length > 14 ? 34 : 42
    : cleanHeadline.length > 22 ? 30 : cleanHeadline.length > 14 ? 38 : 46;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0F172A' }}>
      <AbsoluteFill style={{ filter: 'blur(7px) brightness(0.68) saturate(1.08)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Architectural hairline frame */}
      <div
        style={{
          position: 'absolute',
          inset: isLandscape ? '4% 3%' : '4% 4%',
          border: '1.5px solid rgba(255,255,255,0.34)',
          borderRadius: 18,
          pointerEvents: 'none',
        }}
      />

      {/* Crisp cutout with white + accent rim */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: `drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 0 18px ${accentColor}44) drop-shadow(0 18px 34px rgba(0,0,0,0.52))`,
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Frosted glass dossier card */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { right: 56, bottom: 110, width: 340 }
            : { left: 38, right: 38, bottom: 390 }),
          zIndex: 7,
          borderRadius: 16,
          overflow: 'hidden',
          backgroundColor: 'rgba(15,23,42,0.72)',
          backdropFilter: 'blur(12px)',
          border: '1.5px solid rgba(255,255,255,0.22)',
          boxShadow: '0 20px 44px rgba(0,0,0,0.44)',
          transform: `translateX(${((1 - cardEnter) * 44).toFixed(1)}px)`,
        }}
      >
        <div
          style={{
            padding: '8px 16px',
            backgroundColor: accentColor,
            color: '#0F172A',
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 900,
            fontSize: 12,
            letterSpacing: '0.16em',
            display: 'flex',
            justifyContent: 'space-between',
          }}
        >
          <span>{roleTag}</span>
          <span>ID #01</span>
        </div>
        <div style={{ padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <span
              style={{
                padding: '5px 12px',
                borderRadius: 999,
                backgroundColor: 'rgba(255,255,255,0.12)',
                border: `1px solid ${secondaryColor}88`,
                color: '#F8FAFC',
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: 13,
              }}
            >
              {trait1}
            </span>
            <span
              style={{
                padding: '5px 12px',
                borderRadius: 999,
                backgroundColor: 'rgba(255,255,255,0.12)',
                border: `1px solid ${accentColor}88`,
                color: '#F8FAFC',
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: 13,
              }}
            >
              {trait2}
            </span>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', borderTop: '1px solid rgba(255,255,255,0.14)', paddingTop: 10 }}>
            <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 12, color: '#CBD5E1', letterSpacing: '0.12em' }}>
              ĐIỂM NỔI BẬT
            </span>
            <span style={{ fontFamily: "'Montserrat', sans-serif", fontWeight: 900, fontSize: 28, color: accentColor }}>
              {ratingText}
            </span>
          </div>
        </div>
      </div>

      {/* Head-safe character headline */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { left: 44, ...(headBlocksTop ? { bottom: 112 } : { top: 54 }), maxWidth: '38%' }
            : { left: '50%', ...(headBlocksTop ? { bottom: 635 } : { top: 96 }), transform: 'translateX(-50%)', maxWidth: '88%' }),
          zIndex: 8,
          padding: isLandscape ? '12px 28px' : '10px 22px',
          borderRadius: 12,
          backgroundColor: 'rgba(15,23,42,0.72)',
          backdropFilter: 'blur(10px)',
          borderLeft: `6px solid ${secondaryColor}`,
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
