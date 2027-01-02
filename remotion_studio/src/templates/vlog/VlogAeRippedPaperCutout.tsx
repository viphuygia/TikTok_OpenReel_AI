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
import { VlogAeRippedPaperCutoutProps } from './types';

loadProjectFonts();

/**
 * After-Effects Ripped-Paper Zine Collage Cutout.
 * Darkened bgSrc + jagged torn-paper editorial panel sliding in + orientation-safe fgSrc
 * popping forward with crisp white sticker border + head-safe masking-tape headline.
 */
export const VlogAeRippedPaperCutout: React.FC<VlogAeRippedPaperCutoutProps> = ({
  bgSrc,
  fgSrc,
  headline = 'QUÁ ĐỈNH!',
  stickerTag = 'ZINE CUT',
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

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 205, mass: 0.72 } });
  const enterFg = spring({ frame: Math.max(0, frame - 1), fps, config: { damping: 10, stiffness: 195, mass: 0.76 } });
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

  const paperX = interpolate(enter, [0, 1], [-width * 0.6, 0]);
  const fgScale = interpolate(enterFg, [0, 1], [0.92, 1.15]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const cleanHeadline = String(headline || 'QUÁ ĐỈNH!').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 20 ? 44 : cleanHeadline.length > 14 ? 54 : 66
    : cleanHeadline.length > 20 ? 36 : cleanHeadline.length > 14 ? 46 : 56;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0E0D0B' }}>
      <AbsoluteFill style={{ filter: 'blur(7px) brightness(0.68) saturate(1.06)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Torn kraft/cream paper collage slab behind cutout */}
      <div
        style={{
          position: 'absolute',
          inset: isLandscape ? '9% 14%' : '12% 7%',
          backgroundColor: '#F6F0E4',
          backgroundImage: 'radial-gradient(rgba(15,15,15,0.06) 1.5px, transparent 1.6px)',
          backgroundSize: '14px 14px',
          transform: `translateX(${paperX.toFixed(1)}px) rotate(-2.2deg)`,
          clipPath: 'polygon(0% 3%, 8% 0%, 19% 4%, 31% 1%, 44% 3%, 58% 0%, 71% 4%, 84% 1%, 96% 3%, 100% 0%, 98% 28%, 100% 56%, 97% 84%, 100% 100%, 88% 97%, 75% 100%, 61% 96%, 47% 100%, 33% 97%, 18% 100%, 4% 96%, 0% 99%, 2% 68%, 0% 38%)',
          boxShadow: '0 28px 60px rgba(0,0,0,0.68)',
        }}
      />

      {/* Colored torn accent ribbon */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '18%' : '20%',
          right: isLandscape ? '8%' : '3%',
          width: isLandscape ? '34%' : '48%',
          height: isLandscape ? 92 : 84,
          backgroundColor: secondaryColor,
          transform: `translateX(${(-paperX * 0.5).toFixed(1)}px) rotate(4deg)`,
          clipPath: 'polygon(4% 0%, 100% 6%, 96% 96%, 0% 90%, 3% 45%)',
          opacity: 0.9,
        }}
      />

      {/* Foreground cutout with thick hand-cut white sticker rim */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 7px #FFFFFF) drop-shadow(0 0 5px #FFFFFF) drop-shadow(0 20px 38px rgba(0,0,0,0.75))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe masking-tape headline */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '10%' : '16%' } : { top: isLandscape ? '8%' : '12%' }),
          zIndex: 6,
          transform: `translate(-50%, ${((1 - enter) * 24).toFixed(1)}px) rotate(-2deg)`,
          backgroundColor: accentColor,
          color: '#111827',
          padding: isLandscape ? '12px 34px' : '11px 24px',
          maxWidth: '86%',
          borderRadius: 6,
          boxShadow: '0 14px 32px rgba(0,0,0,0.62), 6px 6px 0 rgba(17,24,39,0.92)',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 0.98,
            textTransform: 'uppercase',
            textAlign: 'center',
            letterSpacing: '-0.02em',
          }}
        >
          {cleanHeadline}
        </div>
      </div>

      {/* Corner zine stamp */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 38 : 96,
          left: isLandscape ? 46 : 32,
          zIndex: 7,
          padding: '6px 16px',
          backgroundColor: '#111827',
          color: '#FAF8F5',
          border: `2px solid ${accentColor}`,
          transform: 'rotate(-5deg)',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 900,
          fontSize: isLandscape ? 16 : 18,
          letterSpacing: '0.14em',
        }}
      >
        {stickerTag}
      </div>
    </AbsoluteFill>
  );
};
