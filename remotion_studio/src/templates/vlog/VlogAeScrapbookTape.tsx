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
 * After-Effects Scrapbook Washi Tape Collage Cutout (v120.1 redesign).
 * Real sharp scene photograph INSIDE a Polaroid/archival paper frame pinned with translucent Washi
 * tape strips (NO blank white slab covering the room!), plus subtle 3D cutout pop-out & highlighter underline.
 */
export const VlogAeScrapbookTape: React.FC<VlogAeScrapbookTapeProps> = ({
  bgSrc,
  fgSrc,
  headline = 'KỶ NIỆM KHÓ QUÊN',
  memoryTag = 'SCRAPBOOK',
  dateStamp = '2027',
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

  const fgScale = interpolate(enter, [0, 1], [0.96, 1.09]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const cleanHeadline = String(headline || 'KỶ NIỆM KHÓ QUÊN').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 36 : cleanHeadline.length > 14 ? 44 : 52
    : cleanHeadline.length > 22 ? 30 : cleanHeadline.length > 14 ? 38 : 46;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#1E1B16' }}>
      {/* Soft blurred outer room ambiance */}
      <AbsoluteFill style={{ filter: 'blur(8px) brightness(0.62) saturate(1.06)', transform: 'scale(1.06)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Tilted archival photo frame containing the ACTUAL sharp scene photograph */}
      <div
        style={{
          position: 'absolute',
          inset: isLandscape ? '8% 12%' : '11% 7%',
          backgroundColor: '#FDFBF7',
          borderRadius: 10,
          padding: isLandscape ? '14px 14px 48px' : '12px 12px 44px',
          boxSizing: 'border-box',
          boxShadow: '0 26px 56px rgba(0,0,0,0.45)',
          transform: `scale(${(0.93 + 0.07 * enter).toFixed(4)}) rotate(-1.6deg)`,
          pointerEvents: 'none',
        }}
      >
        {/* Sharp vibrant real photo INSIDE the frame */}
        <div
          style={{
            position: 'relative',
            width: '100%',
            height: '100%',
            borderRadius: 4,
            overflow: 'hidden',
            backgroundColor: '#1F1B16',
          }}
        >
          {bgSrc ? (
            <Img
              src={staticFile(bgSrc)}
              style={{
                width: '100%',
                height: '100%',
                objectFit: orientationMismatch ? 'cover' : 'cover',
                objectPosition: 'center center',
                filter: 'brightness(1.02) contrast(1.04) saturate(1.06)',
              }}
            />
          ) : null}
        </div>

        {/* Two diagonal translucent Washi tape strips pinning the photo frame */}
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
            boxShadow: '0 3px 8px rgba(0,0,0,0.22)',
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
            boxShadow: '0 3px 8px rgba(0,0,0,0.22)',
          }}
        />

        {/* Minimal handwritten date stamp on bottom white Polaroid margin */}
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? 12 : 10,
            right: isLandscape ? 20 : 16,
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 800,
            fontSize: isLandscape ? 13 : 12,
            letterSpacing: '0.16em',
            color: '#57534E',
          }}
        >
          {memoryTag} · {dateStamp}
        </div>
      </div>

      {/* Subtle 3D foreground cutout popping gently past the frame border */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px rgba(255,255,255,0.92)) drop-shadow(0 16px 32px rgba(20,16,12,0.46))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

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
          padding: isLandscape ? '12px 30px 16px' : '10px 22px 14px',
          boxShadow: '0 14px 32px rgba(0,0,0,0.32)',
          maxWidth: '84%',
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
