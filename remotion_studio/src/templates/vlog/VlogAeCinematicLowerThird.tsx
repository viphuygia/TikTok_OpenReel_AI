import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeCinematicLowerThirdProps } from './types';

loadProjectFonts();

/**
 * Pro Netflix / Documentary Animated Lower-Third (transparent background, zero full-screen dimming).
 * Safely positioned in the upper-left editorial zone so it never collides with bottom subtitles or speaker badges.
 */
export const VlogAeCinematicLowerThird: React.FC<VlogAeCinematicLowerThirdProps> = ({
  kicker = 'BEHIND THE SCENES',
  title = 'CẢNH ĐẮT GIÁ',
  subtitle = '',
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const barEnter = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 240, mass: 0.7 },
  });
  const cardEnter = spring({
    frame: Math.max(0, frame - 3),
    fps,
    config: { damping: 16, stiffness: 190, mass: 0.8 },
  });
  const lineEnter = spring({
    frame: Math.max(0, frame - 7),
    fps,
    config: { damping: 15, stiffness: 180, mass: 0.75 },
  });

  const exitStart = Math.max(8, durationInFrames - 12);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const barScaleY = Math.max(0, Math.min(1, barEnter));
  const wipeRightPct = interpolate(cardEnter, [0, 1], [100, 0]) + interpolate(exit, [0, 1], [100, 0]);
  const clampedWipe = Math.max(0, Math.min(100, wipeRightPct));
  const textShiftX = interpolate(cardEnter, [0, 1], [-18, 0]);
  const underlineScaleX = Math.max(0, Math.min(1, lineEnter));
  const opacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const cleanKicker = String(kicker || 'HIGHLIGHT').trim().toUpperCase();
  const cleanTitle = String(title || '').trim();
  const cleanSub = String(subtitle || '').trim();

  if (!cleanTitle) {
    return null;
  }

  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '13%' : '16%',
          left: isLandscape ? '4.5%' : '5%',
          maxWidth: isLandscape ? '46%' : '82%',
          display: 'flex',
          alignItems: 'stretch',
          opacity,
        }}
      >
        {/* Glowing vertical accent bar */}
        <div
          style={{
            width: isLandscape ? 6 : 5,
            borderRadius: 4,
            backgroundColor: accentColor,
            boxShadow: `0 0 18px ${accentColor}AA, 0 0 6px ${accentColor}`,
            transformOrigin: '50% 0%',
            transform: `scaleY(${barScaleY.toFixed(4)})`,
            flexShrink: 0,
          }}
        />

        {/* Glassmorphic dark-slate editorial card wiping open horizontally */}
        <div
          style={{
            marginLeft: 10,
            padding: isLandscape ? '14px 24px 14px 20px' : '12px 20px 12px 16px',
            borderRadius: '4px 14px 14px 4px',
            backgroundColor: 'rgba(10, 14, 24, 0.82)',
            border: '1px solid rgba(255, 255, 255, 0.16)',
            boxShadow: '0 14px 36px rgba(0, 0, 0, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.08)',
            backdropFilter: 'blur(10px)',
            clipPath: `inset(0 ${clampedWipe.toFixed(1)}% 0 0)`,
            overflow: 'hidden',
          }}
        >
          <div style={{ transform: `translateX(${textShiftX.toFixed(1)}px)` }}>
            {/* Uppercase kicker */}
            <div
              style={{
                fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 13 : 12,
                letterSpacing: '0.22em',
                color: accentColor,
                textTransform: 'uppercase',
                marginBottom: 4,
              }}
            >
              {cleanKicker}
            </div>

            {/* Bold title */}
            <div
              style={{
                fontFamily: "'Be Vietnam Pro', 'Montserrat', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 30 : 26,
                lineHeight: 1.15,
                color: '#F8FAFC',
                letterSpacing: '-0.01em',
                textShadow: '0 2px 10px rgba(0,0,0,0.45)',
              }}
            >
              {cleanTitle}
            </div>

            {/* Animated accent underline */}
            <div
              style={{
                height: 3,
                width: '72%',
                marginTop: 7,
                borderRadius: 2,
                background: `linear-gradient(90deg, ${accentColor} 0%, rgba(255,255,255,0.22) 100%)`,
                transformOrigin: '0% 50%',
                transform: `scaleX(${underlineScaleX.toFixed(4)})`,
              }}
            />

            {/* Optional short subtitle */}
            {cleanSub ? (
              <div
                style={{
                  fontFamily: "'Be Vietnam Pro', sans-serif",
                  fontWeight: 600,
                  fontSize: isLandscape ? 15 : 14,
                  lineHeight: 1.3,
                  color: 'rgba(226, 232, 240, 0.9)',
                  marginTop: 6,
                }}
              >
                {cleanSub}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
