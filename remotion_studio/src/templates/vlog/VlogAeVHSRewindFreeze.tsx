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
import { VlogAeVHSRewindFreezeProps } from './types';

loadProjectFonts();

/**
 * After-Effects VHS Rewind Freeze Cutout.
 * Retro desaturated scanline VHS background with PAUSE / SP camcorder OSD + crisp modern HD
 * orientation-safe fgSrc popping forward + head-safe headline.
 */
export const VlogAeVHSRewindFreeze: React.FC<VlogAeVHSRewindFreezeProps> = ({
  bgSrc,
  fgSrc,
  headline = 'PAUSE LẠI!',
  timecode = '00:42:18',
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

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 215, mass: 0.72 } });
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

  const jitterX = frame < 6 ? Math.sin(frame * 4.2) * 8 : 0;
  const fgScale = interpolate(enter, [0, 1], [0.94, 1.15]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const cleanHeadline = String(headline || 'PAUSE LẠI!').trim().toUpperCase();
  const trackBandTop = interpolate(frame % 60, [0, 60], [10, 88]);

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#09090D' }}>
      {/* Desaturated retro VHS background */}
      <AbsoluteFill
        style={{
          transform: `translateX(${jitterX.toFixed(1)}px) scale(1.05)`,
          filter: 'blur(4px) grayscale(0.30) contrast(1.08) brightness(0.70)',
        }}
      >
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* CRT scanlines */}
      <AbsoluteFill
        style={{
          backgroundImage: 'repeating-linear-gradient(0deg, rgba(0,0,0,0.14) 0px, rgba(0,0,0,0.14) 2px, transparent 2px, transparent 5px)',
          pointerEvents: 'none',
        }}
      />

      {/* Moving VHS tracking noise bar */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          top: `${trackBandTop}%`,
          height: 22,
          background: 'linear-gradient(90deg, rgba(255,255,255,0.22), rgba(56,189,248,0.26), rgba(244,63,94,0.22))',
          mixBlendMode: 'screen',
          pointerEvents: 'none',
        }}
      />

      {/* Crisp HD foreground cutout popping OUT of VHS */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 18px 36px rgba(0,0,0,0.8))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Camcorder PAUSE / SP OSD */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 34 : 92,
          left: isLandscape ? 42 : 30,
          zIndex: 6,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '6px 14px',
          backgroundColor: 'rgba(0,0,0,0.65)',
          border: '1.5px solid rgba(255,255,255,0.45)',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 800,
          fontSize: isLandscape ? 22 : 20,
          color: '#FFFFFF',
          letterSpacing: '0.12em',
        }}
      >
        <span style={{ color: accentColor }}>❚❚</span> PAUSE
      </div>
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 34 : 92,
          right: isLandscape ? 42 : 30,
          zIndex: 6,
          padding: '6px 14px',
          backgroundColor: 'rgba(0,0,0,0.65)',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 800,
          fontSize: isLandscape ? 20 : 18,
          color: '#E2E8F0',
          letterSpacing: '0.12em',
        }}
      >
        SP · {timecode}
      </div>

      {/* Head-safe headline */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '10%' : '16%' } : { top: isLandscape ? '12%' : '16%' }),
          zIndex: 7,
          transform: `translate(-50%, ${((1 - enter) * 20).toFixed(1)}px)`,
          padding: isLandscape ? '12px 34px' : '10px 24px',
          borderRadius: 10,
          backgroundColor: 'rgba(14,18,30,0.74)',
          backdropFilter: 'blur(10px)',
          border: `2.5px solid ${accentColor}`,
          boxShadow: '0 14px 36px rgba(0,0,0,0.62)',
          maxWidth: '86%',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: isLandscape
              ? cleanHeadline.length > 20 ? 42 : cleanHeadline.length > 14 ? 50 : 60
              : cleanHeadline.length > 20 ? 34 : cleanHeadline.length > 14 ? 42 : 50,
            lineHeight: 1.0,
            color: accentColor,
            textTransform: 'uppercase',
            textAlign: 'center',
          }}
        >
          {cleanHeadline}
        </div>
      </div>
    </AbsoluteFill>
  );
};
