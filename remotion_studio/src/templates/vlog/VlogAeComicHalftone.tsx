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
import { VlogAeComicHalftoneProps } from './types';

loadProjectFonts();

/**
 * After-Effects Manga / Pop-Art Comic Halftone Freeze Cutout.
 * Bright warm halftone backdrop + rotating conic sunburst + ink-outlined comic burst tag +
 * orientation-safe die-cut foreground + head-safe speech-callout headline.
 */
export const VlogAeComicHalftone: React.FC<VlogAeComicHalftoneProps> = ({
  bgSrc,
  fgSrc,
  headline = 'ỦA ALO?!',
  comicTag = 'PLOT TWIST!',
  accentColor = '#FACC15',
  secondaryColor = '#F43F5E',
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

  const enter = spring({ frame, fps, config: { damping: 11, stiffness: 225, mass: 0.70 } });
  const enterFg = spring({ frame: Math.max(0, frame - 1), fps, config: { damping: 10, stiffness: 205, mass: 0.74 } });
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

  const rayRot = frame * 0.45;
  const fgScale = interpolate(enterFg, [0, 1], [0.92, 1.15]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'ỦA ALO?!').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 42 : cleanHeadline.length > 14 ? 52 : 64
    : cleanHeadline.length > 22 ? 34 : cleanHeadline.length > 14 ? 44 : 54;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#1E1B18' }}>
      <AbsoluteFill style={{ filter: 'blur(6px) brightness(0.72) saturate(1.20)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Subtle rotating Pop-Art comic sunburst rays */}
      <AbsoluteFill
        style={{
          background: `repeating-conic-gradient(from ${rayRot.toFixed(1)}deg at 50% 50%, ${accentColor}55 0deg 10deg, transparent 10deg 24deg)`,
          opacity: 0.28,
          mixBlendMode: 'screen',
          pointerEvents: 'none',
        }}
      />

      {/* Comic halftone corner dot accents */}
      <AbsoluteFill
        style={{
          backgroundImage: 'radial-gradient(#111827 2.4px, transparent 2.6px)',
          backgroundSize: '18px 18px',
          opacity: 0.16,
          maskImage: 'radial-gradient(circle at center, transparent 42%, black 100%)',
          WebkitMaskImage: 'radial-gradient(circle at center, transparent 42%, black 100%)',
          pointerEvents: 'none',
        }}
      />

      {/* Crisp die-cut ink-rimmed foreground cutout */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 0 3px #111827) drop-shadow(0 18px 34px rgba(0,0,0,0.58))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Comic burst tag badge */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 36 : 92,
          left: isLandscape ? 46 : 30,
          zIndex: 7,
          padding: isLandscape ? '8px 20px' : '7px 16px',
          borderRadius: 10,
          backgroundColor: secondaryColor,
          color: '#FFFFFF',
          border: '4px solid #111827',
          boxShadow: '5px 5px 0 #111827',
          transform: `scale(${(0.75 + 0.25 * enter).toFixed(3)}) rotate(-5deg)`,
          fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
          fontWeight: 900,
          fontSize: isLandscape ? 18 : 16,
          letterSpacing: '0.10em',
          textTransform: 'uppercase',
        }}
      >
        {comicTag}
      </div>

      {/* Head-safe comic speech callout headline */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '9%' : '15%' } : { top: isLandscape ? '9%' : '15%' }),
          zIndex: 8,
          transform: `translate(-50%, ${((1 - enter) * 26).toFixed(1)}px) rotate(-1.5deg)`,
          backgroundColor: '#FFFDF5',
          color: '#111827',
          border: '4px solid #111827',
          borderRadius: 16,
          boxShadow: `7px 7px 0 ${accentColor}, 11px 11px 0 rgba(17,24,39,0.55)`,
          padding: isLandscape ? '14px 34px' : '12px 24px',
          maxWidth: '86%',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.05,
            textAlign: 'center',
            textTransform: 'uppercase',
            letterSpacing: '-0.02em',
            wordBreak: 'break-word',
          }}
        >
          {cleanHeadline}
        </div>
      </div>
    </AbsoluteFill>
  );
};
