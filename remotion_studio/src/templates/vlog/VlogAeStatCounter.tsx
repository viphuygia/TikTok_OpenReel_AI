import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeStatCounterProps } from './types';

loadProjectFonts();

/**
 * Pro Animated Viral HUD Stat Ring (transparent background, zero full-screen dimming).
 * Safely anchored upper-right so it never collides with bottom subtitles, speaker badges, or left lower-thirds.
 */
export const VlogAeStatCounter: React.FC<VlogAeStatCounterProps> = ({
  label = 'ĐỘ LẦY HỘI NÀY',
  valueNum = 99,
  suffix = '%',
  subtext = 'Kèo giữ nết: 0%',
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 220, mass: 0.72 } });
  const ringProg = spring({
    frame: Math.max(0, frame - 3),
    fps,
    config: { damping: 18, stiffness: 130, mass: 0.9 },
  });
  const exitStart = Math.max(10, durationInFrames - 10);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const opacity = Math.min(1, interpolate(frame, [0, 4], [0, 1], { extrapolateRight: 'clamp' }) * exit);
  const shiftX = interpolate(enter, [0, 1], [34, 0]) + interpolate(exit, [0, 1], [24, 0]);
  const scale = interpolate(enter, [0, 1], [0.86, 1.0]);

  const targetVal = Math.max(0, Math.min(999, Math.round(Number(valueNum) || 0)));
  const fillFrac = Math.max(0, Math.min(1, (targetVal <= 100 ? targetVal / 100 : 1) * Math.min(1, ringProg)));
  const shownVal = Math.round(targetVal * Math.max(0, Math.min(1, ringProg)));

  const ringSize = isLandscape ? 78 : 70;
  const strokeW = 7;
  const r = (ringSize - strokeW) / 2;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ * (1 - fillFrac);

  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '13%' : '15%',
          right: isLandscape ? '4.5%' : '4.5%',
          display: 'flex',
          alignItems: 'center',
          gap: isLandscape ? 14 : 11,
          padding: isLandscape ? '12px 20px 12px 14px' : '10px 16px 10px 12px',
          borderRadius: 16,
          backgroundColor: 'rgba(10, 14, 24, 0.84)',
          border: `1.5px solid ${accentColor}88`,
          boxShadow: `0 14px 34px rgba(0,0,0,0.52), 0 0 22px ${accentColor}28`,
          backdropFilter: 'blur(10px)',
          opacity,
          transform: `translateX(${shiftX.toFixed(1)}px) scale(${scale.toFixed(4)})`,
        }}
      >
        {/* Radial SVG gauge with rolling odometer counter */}
        <div style={{ position: 'relative', width: ringSize, height: ringSize, flexShrink: 0 }}>
          <svg width={ringSize} height={ringSize} style={{ transform: 'rotate(-90deg)' }}>
            <circle
              cx={ringSize / 2}
              cy={ringSize / 2}
              r={r}
              fill="none"
              stroke="rgba(255,255,255,0.14)"
              strokeWidth={strokeW}
            />
            <circle
              cx={ringSize / 2}
              cy={ringSize / 2}
              r={r}
              fill="none"
              stroke={accentColor}
              strokeWidth={strokeW}
              strokeLinecap="round"
              strokeDasharray={circ}
              strokeDashoffset={dashOffset}
              style={{ filter: `drop-shadow(0 0 6px ${accentColor})` }}
            />
          </svg>
          <div
            style={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 21 : 18,
              color: '#FFFFFF',
              letterSpacing: '-0.02em',
            }}
          >
            {shownVal}
            <span style={{ fontSize: isLandscape ? 13 : 11, color: accentColor, marginLeft: 1 }}>{suffix}</span>
          </div>
        </div>

        {/* Stat copy */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxWidth: isLandscape ? 210 : 175 }}>
          <div
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 14 : 13,
              letterSpacing: '0.12em',
              color: accentColor,
              textTransform: 'uppercase',
              lineHeight: 1.15,
            }}
          >
            {label}
          </div>
          {subtext ? (
            <div
              style={{
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 16 : 14,
                color: '#F8FAFC',
                lineHeight: 1.2,
              }}
            >
              {subtext}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
