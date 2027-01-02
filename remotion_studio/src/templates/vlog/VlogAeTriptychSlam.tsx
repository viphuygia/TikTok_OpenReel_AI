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
import { VlogAeTriptychSlamProps } from './types';

loadProjectFonts();

/**
 * After-Effects 3-Panel Kinetic Split-Screen Slam.
 * Sequentially slams 3 masked highlight frames into 3 crisp panels (columns in 16:9,
 * stacked rows in 9:16) with a punchy centered banner & shutter flash.
 */
export const VlogAeTriptychSlam: React.FC<VlogAeTriptychSlamProps> = ({
  frames = [],
  headline = 'TOP 3 KHOẢNH KHẮC',
  tagText = 'HIGHLIGHT REEL',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const p0 = spring({ frame, fps, config: { damping: 12, stiffness: 230, mass: 0.7 } });
  const p1 = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: 12, stiffness: 230, mass: 0.7 } });
  const p2 = spring({ frame: Math.max(0, frame - 8), fps, config: { damping: 12, stiffness: 230, mass: 0.7 } });
  const badgeEnter = spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 11, stiffness: 240, mass: 0.68 } });

  const exitStart = Math.max(6, durationInFrames - 8);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 2], [0, 1], { extrapolateRight: 'clamp' }) * exit);
  const flash = interpolate(frame, [0, 2, 5], [0.45, 0.14, 0], { extrapolateRight: 'clamp' });

  const imgs = [frames[0] || '', frames[1] || frames[0] || '', frames[2] || frames[1] || frames[0] || ''];
  const progs = [p0, p1, p2];
  const cleanHeadline = String(headline || 'TOP 3 KHOẢNH KHẮC').trim().toUpperCase();

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, backgroundColor: '#05070E', overflow: 'hidden' }}>
      <div
        style={{
          display: 'flex',
          flexDirection: isLandscape ? 'row' : 'column',
          width: '100%',
          height: '100%',
          gap: 10,
          padding: 10,
          boxSizing: 'border-box',
        }}
      >
        {imgs.map((src, idx) => {
          const prog = progs[idx];
          const slide = interpolate(prog, [0, 1], [idx % 2 === 0 ? -120 : 120, 0]);
          const borderCol = idx === 1 ? accentColor : secondaryColor;
          return (
            <div
              key={idx}
              style={{
                flex: 1,
                position: 'relative',
                overflow: 'hidden',
                borderRadius: 14,
                border: `3px solid ${borderCol}`,
                transform: isLandscape
                  ? `translateY(${slide.toFixed(1)}%) scale(${(0.95 + 0.05 * prog).toFixed(4)})`
                  : `translateX(${slide.toFixed(1)}%) scale(${(0.95 + 0.05 * prog).toFixed(4)})`,
                boxShadow: '0 16px 36px rgba(0,0,0,0.72)',
              }}
            >
              {src ? (
                <Img
                  src={staticFile(src)}
                  style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center center' }}
                />
              ) : null}
              <div
                style={{
                  position: 'absolute',
                  top: 14,
                  left: 14,
                  padding: '4px 10px',
                  borderRadius: 6,
                  backgroundColor: 'rgba(12,16,28,0.68)',
                  backdropFilter: 'blur(6px)',
                  color: borderCol,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontWeight: 900,
                  fontSize: 16,
                }}
              >
                0{idx + 1}
              </div>
            </div>
          );
        })}
      </div>

      {/* Centered punchy banner */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: '50%',
          zIndex: 8,
          transform: `translate(-50%, -50%) scale(${interpolate(badgeEnter, [0, 1], [0.75, 1]).toFixed(4)}) rotate(-2deg)`,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 6,
          padding: isLandscape ? '14px 36px' : '12px 26px',
          borderRadius: 16,
          backgroundColor: 'rgba(12,16,28,0.74)',
          backdropFilter: 'blur(10px)',
          border: `3px solid ${accentColor}`,
          boxShadow: `0 20px 50px rgba(0,0,0,0.65), 0 0 28px ${accentColor}44`,
          maxWidth: '86%',
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 800,
            fontSize: 14,
            letterSpacing: '0.18em',
            color: secondaryColor,
            textTransform: 'uppercase',
          }}
        >
          {tagText}
        </span>
        <span
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: isLandscape
              ? cleanHeadline.length > 22 ? 36 : cleanHeadline.length > 15 ? 44 : 52
              : cleanHeadline.length > 22 ? 30 : cleanHeadline.length > 15 ? 36 : 44,
            lineHeight: 1.02,
            color: '#FFFFFF',
            textTransform: 'uppercase',
            textAlign: 'center',
          }}
        >
          {cleanHeadline}
        </span>
      </div>

      {flash > 0.02 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: flash, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
