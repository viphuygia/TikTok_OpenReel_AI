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
 * After-Effects Ripped-Paper Zine Collage Cutout (v120.1 redesign).
 * Real sharp scene photograph INSIDE a jagged torn-paper frame (NO blank cream slab hiding the scene!),
 * outer ambiance softly blurred + accent torn ribbon + 3D cutout popping forward + head-safe masking-tape headline.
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

  const paperX = interpolate(enter, [0, 1], [-width * 0.45, 0]);
  const fgScale = interpolate(enterFg, [0, 1], [0.95, 1.11]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'QUÁ ĐỈNH!').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 20 ? 40 : cleanHeadline.length > 14 ? 48 : 60
    : cleanHeadline.length > 20 ? 34 : cleanHeadline.length > 14 ? 42 : 52;

  const tornClip = 'polygon(0% 3%, 8% 0%, 19% 4%, 31% 1%, 44% 3%, 58% 0%, 71% 4%, 84% 1%, 96% 3%, 100% 0%, 98% 28%, 100% 56%, 97% 84%, 100% 100%, 88% 97%, 75% 100%, 61% 96%, 47% 100%, 33% 97%, 18% 100%, 4% 96%, 0% 99%, 2% 68%, 0% 38%)';

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#12100E' }}>
      {/* Soft blurred outer ambiance */}
      <AbsoluteFill style={{ filter: 'blur(8px) brightness(0.62) saturate(1.04)', transform: 'scale(1.06)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Colored torn accent ribbon tucked along outer edge behind frame */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '15%' : '18%',
          right: isLandscape ? '7%' : '2%',
          width: isLandscape ? '30%' : '42%',
          height: isLandscape ? 82 : 74,
          backgroundColor: secondaryColor,
          transform: `translateX(${(-paperX * 0.45).toFixed(1)}px) rotate(4deg)`,
          clipPath: 'polygon(4% 0%, 100% 6%, 96% 96%, 0% 90%, 3% 45%)',
          opacity: 0.9,
          boxShadow: '0 14px 28px rgba(0,0,0,0.34)',
        }}
      />

      {/* Outer cream torn-paper border containing the ACTUAL sharp scene photo inside */}
      <div
        style={{
          position: 'absolute',
          inset: isLandscape ? '8% 13%' : '11% 7%',
          backgroundColor: '#F6F0E4',
          transform: `translateX(${paperX.toFixed(1)}px) rotate(-1.8deg)`,
          clipPath: tornClip,
          padding: 12,
          boxSizing: 'border-box',
          filter: 'drop-shadow(0 24px 48px rgba(0,0,0,0.52))',
          pointerEvents: 'none',
        }}
      >
        <div
          style={{
            position: 'relative',
            width: '100%',
            height: '100%',
            overflow: 'hidden',
            clipPath: tornClip,
            backgroundColor: '#1F1B18',
          }}
        >
          {bgSrc ? (
            <Img
              src={staticFile(bgSrc)}
              style={{
                ...bgImgStyle,
                filter: 'brightness(1.02) contrast(1.05) saturate(1.08)',
              }}
            />
          ) : null}
        </div>
      </div>

      {/* Foreground cutout with crisp hand-cut white sticker rim */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 7px #FFFFFF) drop-shadow(0 0 4px #FFFFFF) drop-shadow(0 18px 34px rgba(0,0,0,0.62))',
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
          padding: isLandscape ? '12px 32px' : '10px 22px',
          maxWidth: '84%',
          borderRadius: 6,
          boxShadow: '0 14px 32px rgba(0,0,0,0.52), 6px 6px 0 rgba(17,24,39,0.92)',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.02,
            textTransform: 'uppercase',
            textAlign: 'center',
            letterSpacing: '-0.02em',
            wordBreak: 'break-word',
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
