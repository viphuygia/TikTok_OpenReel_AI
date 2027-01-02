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
import { VlogAeScrapbookTapeProps } from './types';

loadProjectFonts();

/**
 * After-Effects Scrapbook Washi Tape Collage Cutout (Memories / Family / Travel style).
 * Bright warm backdrop + tilted archival cream card pinned with translucent Washi tape strips +
 * cutout popping forward + hand-drawn SVG highlighter underline.
 */
export const VlogAeScrapbookTape: React.FC<VlogAeScrapbookTapeProps> = ({
  bgSrc,
  fgSrc,
  headline = 'KỶ NIỆM KHÓ QUÊN',
  memoryTag = 'SCRAPBOOK',
  dateStamp = '2026',
  accentColor = '#F59E0B',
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

  const enter = spring({ frame, fps, config: { damping: 13, stiffness: 205, mass: 0.74 } });
  const penProg = interpolate(frame, [4, 18], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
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

  const fgScale = interpolate(enter, [0, 1], [0.94, 1.15]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'KỶ NIỆM KHÓ QUÊN').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 40 : cleanHeadline.length > 14 ? 48 : 58
    : cleanHeadline.length > 22 ? 32 : cleanHeadline.length > 14 ? 40 : 50;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#262019' }}>
      <AbsoluteFill style={{ filter: 'blur(6px) brightness(0.72) saturate(1.10)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Tilted archival cream scrapbook sheet */}
      <div
        style={{
          position: 'absolute',
          inset: isLandscape ? '8% 12%' : '11% 7%',
          backgroundColor: '#FDFBF7',
          backgroundImage: 'radial-gradient(rgba(120,100,70,0.08) 1px, transparent 1.2px)',
          backgroundSize: '22px 22px',
          borderRadius: 8,
          boxShadow: '0 26px 56px rgba(0,0,0,0.42)',
          transform: `scale(${(0.92 + 0.08 * enter).toFixed(4)}) rotate(-1.8deg)`,
          pointerEvents: 'none',
        }}
      >
        {/* Two diagonal translucent Washi tape strips */}
        <div
          style={{
            position: 'absolute',
            top: -18,
            left: '6%',
            width: 150,
            height: 36,
            backgroundColor: accentColor,
            opacity: 0.72,
            transform: 'rotate(-16deg)',
            boxShadow: '0 3px 8px rgba(0,0,0,0.18)',
          }}
        />
        <div
          style={{
            position: 'absolute',
            top: -16,
            right: '7%',
            width: 150,
            height: 36,
            backgroundColor: secondaryColor,
            opacity: 0.72,
            transform: 'rotate(14deg)',
            boxShadow: '0 3px 8px rgba(0,0,0,0.18)',
          }}
        />
      </div>

      {/* Foreground cutout popping out of scrapbook */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 18px 34px rgba(38,32,25,0.48))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Date / memory sticker */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 88 : 98,
          right: isLandscape ? 32 : 36,
          zIndex: 7,
          padding: '6px 16px',
          borderRadius: 999,
          backgroundColor: '#FDFBF7',
          border: `2px solid ${accentColor}`,
          color: '#1F2937',
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 900,
          fontSize: isLandscape ? 14 : 13,
          letterSpacing: '0.14em',
          boxShadow: '0 8px 18px rgba(0,0,0,0.22)',
          transform: 'rotate(3deg)',
        }}
      >
        {memoryTag} · {dateStamp}
      </div>

      {/* Head-safe headline with animated hand-drawn highlighter underline */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          ...(headBlocksTop ? { bottom: isLandscape ? '10%' : '15%' } : { top: isLandscape ? '10%' : '14%' }),
          zIndex: 8,
          transform: `translate(-50%, ${((1 - enter) * 20).toFixed(1)}px) rotate(-1deg)`,
          backgroundColor: 'rgba(253,251,247,0.92)',
          backdropFilter: 'blur(8px)',
          borderRadius: 12,
          padding: isLandscape ? '12px 32px 18px' : '10px 24px 16px',
          boxShadow: '0 14px 32px rgba(0,0,0,0.28)',
          maxWidth: '86%',
        }}
      >
        <div
          style={{
            position: 'relative',
            fontFamily: "'Be Vietnam Pro', 'Montserrat', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.05,
            color: '#1C1917',
            textAlign: 'center',
            textTransform: 'uppercase',
            wordBreak: 'break-word',
          }}
        >
          {cleanHeadline}
        </div>
        <svg
          viewBox="0 0 320 14"
          style={{ width: '100%', height: 12, marginTop: 2, overflow: 'visible' }}
          preserveAspectRatio="none"
        >
          <path
            d="M4 9 Q 80 3, 160 8 T 316 6"
            fill="none"
            stroke={accentColor}
            strokeWidth="7"
            strokeLinecap="round"
            pathLength={1}
            strokeDasharray={1}
            strokeDashoffset={1 - penProg}
          />
        </svg>
      </div>
    </AbsoluteFill>
  );
};
