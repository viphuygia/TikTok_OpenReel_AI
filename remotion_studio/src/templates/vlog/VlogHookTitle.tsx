import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogHookTitleProps } from './types';

loadProjectFonts();

export const VlogHookTitle: React.FC<VlogHookTitleProps> = ({
  title = 'VLOG HÀNH TRÌNH',
  subtitle = '',
  mode = 'flash_cut',
  accentColor = '#4ADE80',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;
  const isFlash = mode === 'flash_cut';

  const enter = spring({
    frame,
    fps,
    config: { damping: isFlash ? 14 : 16, stiffness: isFlash ? 210 : 145 },
  });

  const subEnter = spring({
    frame: Math.max(0, frame - 5),
    fps,
    config: { damping: 16, stiffness: 160 },
  });

  const fadeOutStart = Math.max(10, durationInFrames - 8);
  const exitOpacity = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const titleScale = interpolate(enter, [0, 1], [0.88, 1]);
  const titleY = interpolate(enter, [0, 1], [22, 0]);
  const subY = interpolate(subEnter, [0, 1], [14, 0]);

  const titleFs = isLandscape ? Math.round(height * 0.056) : Math.round(width * 0.068);
  const subFs = isLandscape ? Math.round(height * 0.032) : Math.round(width * 0.042);

  const subChars = subtitle ? Array.from(subtitle) : [];
  const typeStart = 4;
  const typeEnd = Math.max(typeStart + 8, Math.round(durationInFrames * 0.56));
  const typedCount = subChars.length
    ? Math.max(
        0,
        Math.min(
          subChars.length,
          Math.round(
            interpolate(frame, [typeStart, typeEnd], [0, subChars.length], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            })
          )
        )
      )
    : 0;
  const typedSubtitle = subChars.slice(0, typedCount).join('');
  const isTyping = subChars.length > 0 && frame >= typeStart && typedCount < subChars.length;
  const showCaret = isTyping && Math.floor(frame / 4) % 2 === 0;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        pointerEvents: 'none',
        opacity: exitOpacity,
      }}
    >
      {/* Subtle top readability scrim (no visible box edges) */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: isLandscape ? '38%' : '32%',
          background: 'linear-gradient(180deg, rgba(6,10,18,0.68) 0%, rgba(6,10,18,0.34) 55%, rgba(6,10,18,0) 100%)',
        }}
      />

      {/* Centered Boxless Kinetic Hook Title */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '10%' : '12.5%',
          left: '6%',
          right: '6%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          gap: isLandscape ? 10 : 8,
        }}
      >
        <div
          style={{
            transform: `translateY(${titleY}px) scale(${titleScale})`,
            opacity: enter,
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', 'Montserrat Black', sans-serif",
            fontWeight: 900,
            fontSize: titleFs,
            lineHeight: 1.15,
            letterSpacing: '0.015em',
            color: '#FFFFFF',
            WebkitTextStroke: `${isLandscape ? 3 : 2.5}px rgba(10, 14, 24, 0.85)`,
            paintOrder: 'stroke fill',
            textShadow: '0 4px 16px rgba(0, 0, 0, 0.65), 0 1px 3px rgba(0, 0, 0, 0.85)',
            maxWidth: '100%',
            wordBreak: 'break-word',
          }}
        >
          {title}
        </div>

        {subtitle ? (
          <div
            style={{
              transform: `translateY(${subY}px)`,
              opacity: subEnter,
              fontFamily: "'Baloo 2', 'Quicksand', 'Be Vietnam Pro', sans-serif",
              fontWeight: 800,
              fontSize: subFs,
              lineHeight: 1.2,
              color: accentColor,
              WebkitTextStroke: `${isLandscape ? 2.8 : 2.5}px rgba(8, 12, 22, 0.94)`,
              paintOrder: 'stroke fill',
              textShadow: '0 3px 14px rgba(0, 0, 0, 0.85), 0 1px 4px rgba(0, 0, 0, 0.95)',
              maxWidth: '92%',
            }}
          >
            {typedSubtitle}
            {showCaret ? <span style={{ opacity: 0.9 }}>|</span> : null}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
