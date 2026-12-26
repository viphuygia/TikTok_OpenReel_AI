import React from 'react';
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogStakesTrackerProps } from './types';

loadProjectFonts();

export const VlogStakesTracker: React.FC<VlogStakesTrackerProps> = ({
  label = 'ĐỘ BẤT ỔN',
  emoji = '🔥',
  valueText = '68%',
  prevPct = 20,
  targetPct = 68,
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 210, mass: 0.72 } });
  const exit = interpolate(
    frame,
    [Math.max(18, durationInFrames - 12), durationInFrames],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.in(Easing.cubic) }
  );

  const safePrev = Math.max(0, Math.min(100, Number(prevPct) || 0));
  const safeTarget = Math.max(0, Math.min(100, Number(targetPct) || 0));
  const barPct = interpolate(frame, [6, 30], [safePrev, safeTarget], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.back(1.35)),
  });
  const valPop = spring({ frame: Math.max(0, frame - 8), fps, config: { damping: 9, stiffness: 240, mass: 0.65 } });
  const pulse = 1 + Math.sin(frame * 0.25) * 0.06;
  const barW = isLandscape ? 236 : 204;

  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 28 : 92,
          right: isLandscape ? 32 : 24,
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          padding: isLandscape ? '10px 16px 12px' : '9px 14px 11px',
          borderRadius: 16,
          backgroundColor: 'rgba(9, 13, 22, 0.76)',
          backdropFilter: 'blur(12px)',
          border: `1.5px solid ${accentColor}88`,
          boxShadow: `0 12px 28px rgba(0,0,0,0.48), 0 0 20px ${accentColor}33, inset 0 1px 0 rgba(255,255,255,0.22)`,
          transform: `translateX(${interpolate(enter, [0, 1], [68, 0]).toFixed(1)}px) scale(${(0.92 + 0.08 * enter).toFixed(3)})`,
          opacity: enter * exit,
          minWidth: barW,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 14 }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ fontSize: isLandscape ? 19 : 18, transform: `scale(${pulse.toFixed(3)})`, display: 'inline-block' }}>
              {emoji}
            </span>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 13 : 12,
                letterSpacing: '0.1em',
                color: '#E2E8F0',
                textTransform: 'uppercase',
              }}
            >
              {String(label || '').slice(0, 22)}
            </span>
          </div>
          <span
            style={{
              fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 19 : 17,
              color: accentColor,
              textShadow: `0 0 12px ${accentColor}88`,
              transform: `scale(${interpolate(valPop, [0, 1], [0.6, 1]).toFixed(3)})`,
              display: 'inline-block',
              whiteSpace: 'nowrap',
            }}
          >
            {String(valueText || '').slice(0, 14)}
          </span>
        </div>

        <div
          style={{
            width: '100%',
            height: 8,
            borderRadius: 999,
            backgroundColor: 'rgba(255,255,255,0.14)',
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              width: `${Math.max(0, Math.min(100, barPct)).toFixed(1)}%`,
              height: '100%',
              borderRadius: 999,
              background: `linear-gradient(90deg, ${accentColor}CC 0%, ${accentColor} 100%)`,
              boxShadow: `0 0 12px ${accentColor}AA`,
            }}
          />
        </div>
      </div>
    </AbsoluteFill>
  );
};
