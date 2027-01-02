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
import { VlogAeNeonCyberHudProps } from './types';

loadProjectFonts();

/**
 * After-Effects Cyberpunk / RPG Character Stat Card Cutout.
 * Neon grid + scanline + orientation-safe fgSrc with electric rim glow + 3 animated stat bars + head-safe title.
 */
export const VlogAeNeonCyberHud: React.FC<VlogAeNeonCyberHudProps> = ({
  bgSrc,
  fgSrc,
  headline = 'MAIN CHARACTER',
  stat1Label = 'VIBE',
  stat1Pct = 98,
  stat2Label = 'CHARM',
  stat2Pct = 95,
  stat3Label = 'CHAOS',
  stat3Pct = 92,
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

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 210, mass: 0.72 } });
  const barProg = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: 14, stiffness: 160, mass: 0.85 } });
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

  const scanY = interpolate(frame % 45, [0, 45], [-10, 110]);
  const fgScale = interpolate(enter, [0, 1], [0.94, 1.13]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const cleanHeadline = String(headline || 'MAIN CHARACTER').trim().toUpperCase();
  const stats = [
    { label: stat1Label, pct: Math.max(10, Math.min(100, stat1Pct)), color: accentColor },
    { label: stat2Label, pct: Math.max(10, Math.min(100, stat2Pct)), color: secondaryColor },
    { label: stat3Label, pct: Math.max(10, Math.min(100, stat3Pct)), color: '#F43F5E' },
  ];

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#050811' }}>
      <AbsoluteFill style={{ filter: 'blur(7px) brightness(0.64) saturate(1.18) contrast(1.06)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Neon grid overlay */}
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${secondaryColor}22 1px, transparent 1px), linear-gradient(90deg, ${secondaryColor}22 1px, transparent 1px)`,
          backgroundSize: isLandscape ? '64px 64px' : '54px 54px',
          pointerEvents: 'none',
        }}
      />

      {/* Sweeping scanline */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          top: `${scanY}%`,
          height: 6,
          background: `linear-gradient(90deg, transparent, ${secondaryColor}, transparent)`,
          boxShadow: `0 0 24px ${secondaryColor}`,
          opacity: 0.72,
          pointerEvents: 'none',
        }}
      />

      {/* Cutout foreground with electric neon rim glow */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: `drop-shadow(0 0 8px ${secondaryColor}) drop-shadow(0 0 3px #FFFFFF) drop-shadow(0 20px 38px rgba(0,0,0,0.8))`,
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Animated 3-bar cyber stat panel */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { right: 44, bottom: 136, width: 340 }
            : { left: 32, right: 32, bottom: headBlocksTop ? 440 : 410 }),
          zIndex: 6,
          padding: isLandscape ? '16px 20px' : '14px 18px',
          borderRadius: 12,
          backgroundColor: 'rgba(12, 18, 32, 0.72)',
          backdropFilter: 'blur(10px)',
          border: `1.5px solid ${secondaryColor}`,
          boxShadow: `0 14px 36px rgba(0,0,0,0.75), inset 0 0 24px ${secondaryColor}1F`,
          transform: `translateY(${((1 - enter) * 28).toFixed(1)}px)`,
        }}
      >
        <div
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 800,
            fontSize: 13,
            letterSpacing: '0.16em',
            color: secondaryColor,
            marginBottom: 10,
          }}
        >
          SCAN // CHARACTER STATS
        </div>
        {stats.map((st) => (
          <div key={st.label} style={{ marginBottom: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}>
              <span style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 700, fontSize: 13, color: '#E2E8F0' }}>{st.label}</span>
              <span style={{ fontFamily: "'JetBrains Mono', monospace", fontWeight: 800, fontSize: 13, color: st.color }}>
                {Math.round(st.pct * barProg)}%
              </span>
            </div>
            <div style={{ height: 8, borderRadius: 999, backgroundColor: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
              <div
                style={{
                  height: '100%',
                  width: `${(st.pct * barProg).toFixed(1)}%`,
                  borderRadius: 999,
                  backgroundColor: st.color,
                  boxShadow: `0 0 12px ${st.color}`,
                }}
              />
            </div>
          </div>
        ))}
      </div>

      {/* Head-safe cyber headline */}
      <div
        style={{
          position: 'absolute',
          ...(isLandscape
            ? { left: 44, ...(headBlocksTop ? { bottom: 140 } : { top: 44 }), maxWidth: '38%' }
            : { left: '50%', ...(headBlocksTop ? { bottom: 635 } : { top: 96 }), transform: 'translateX(-50%)', maxWidth: '88%' }),
          zIndex: 7,
          padding: isLandscape ? '12px 26px' : '10px 22px',
          borderRadius: 10,
          backgroundColor: 'rgba(12, 18, 32, 0.72)',
          backdropFilter: 'blur(10px)',
          borderLeft: `6px solid ${accentColor}`,
          boxShadow: `0 12px 32px rgba(0,0,0,0.55), 0 0 22px ${accentColor}33`,
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: isLandscape
              ? cleanHeadline.length > 20 ? 28 : cleanHeadline.length > 14 ? 34 : 44
              : cleanHeadline.length > 20 ? 32 : cleanHeadline.length > 14 ? 38 : 46,
            lineHeight: 1.02,
            color: '#FFFFFF',
            textTransform: 'uppercase',
            textShadow: `0 0 18px ${accentColor}66`,
          }}
        >
          {cleanHeadline}
        </div>
      </div>
    </AbsoluteFill>
  );
};
