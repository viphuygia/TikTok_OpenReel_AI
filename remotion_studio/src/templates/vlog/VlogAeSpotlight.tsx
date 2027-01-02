import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeSpotlightProps } from './types';

loadProjectFonts();

/**
 * After-Effects Face-Tracked Spotlight Scanner.
 * Softly dims outside a radial spotlight locked to the tracked face coordinate,
 * overlays rotating dual HUD rings with crosshair ticks, and pops a sleek score badge.
 */
export const VlogAeSpotlight: React.FC<VlogAeSpotlightProps> = ({
  trackPoints = [],
  label = 'TÂM ĐIỂM',
  scoreText = '10/10',
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const tNorm = frame / Math.max(1, durationInFrames - 1);
  const pts = Array.isArray(trackPoints) && trackPoints.length >= 2
    ? trackPoints
    : [{ t: 0, x: 50, y: 38 }, { t: 1, x: 50, y: 38 }];

  let ax = pts[0].x;
  let ay = pts[0].y;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i];
    const p1 = pts[i + 1];
    if (tNorm >= p0.t && tNorm <= p1.t) {
      const span = Math.max(0.0001, p1.t - p0.t);
      const f = Math.max(0, Math.min(1, (tNorm - p0.t) / span));
      ax = p0.x + (p1.x - p0.x) * f;
      ay = p0.y + (p1.y - p0.y) * f;
      break;
    }
    if (tNorm > p1.t) {
      ax = p1.x;
      ay = p1.y;
    }
  }

  // Offset slightly downward from forehead anchor to center spotlight over the face
  const cx = (Math.max(12, Math.min(88, ax)) / 100) * width;
  const cy = (Math.max(16, Math.min(76, ay + 6)) / 100) * height;

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 210, mass: 0.72 } });
  const exitStart = Math.max(4, durationInFrames - 10);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, enter * exit);

  const ringR = isLandscape ? 116 : 108;
  const rotDeg = frame * 2.1;
  const pulseScale = 0.94 + 0.06 * Math.sin(frame * 0.25);

  const badgeSide = ax > 55 ? -1 : 1;
  const bx = Math.max(isLandscape ? 150 : 140, Math.min(width - (isLandscape ? 150 : 140), cx + badgeSide * (ringR + 96)));
  const by = Math.max(isLandscape ? 92 : 148, Math.min(height - (isLandscape ? 185 : 320), cy - 36));

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, pointerEvents: 'none', overflow: 'hidden', backgroundColor: 'transparent' }}>
      {/* Soft localized accent halo glow ONLY around the tracked face — ZERO dark dimming veil */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle ${Math.round(ringR * 1.25)}px at ${cx.toFixed(1)}px ${cy.toFixed(1)}px, ${accentColor}16 0%, ${accentColor}08 55%, transparent 100%)`,
        }}
      />

      {/* Rotating HUD dual-ring scanner + 4 corner focus brackets */}
      <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
        <g transform={`translate(${cx.toFixed(1)} ${cy.toFixed(1)}) scale(${(enter * pulseScale).toFixed(3)})`}>
          <circle
            r={ringR}
            fill="none"
            stroke={accentColor}
            strokeWidth={4}
            strokeDasharray="24 14"
            transform={`rotate(${rotDeg.toFixed(1)})`}
            style={{ filter: `drop-shadow(0 0 10px ${accentColor})` }}
          />
          <circle
            r={ringR - 14}
            fill="none"
            stroke="rgba(255,255,255,0.92)"
            strokeWidth={2.2}
            strokeDasharray="8 10"
            transform={`rotate(${(-rotDeg * 1.4).toFixed(1)})`}
          />
          {/* Corner focus brackets */}
          <path d={`M ${-ringR - 14} ${-ringR + 10} L ${-ringR - 14} ${-ringR - 14} L ${-ringR + 10} ${-ringR - 14}`} fill="none" stroke={accentColor} strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
          <path d={`M ${ringR - 10} ${-ringR - 14} L ${ringR + 14} ${-ringR - 14} L ${ringR + 14} ${-ringR + 10}`} fill="none" stroke={accentColor} strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
          <path d={`M ${-ringR - 14} ${ringR - 10} L ${-ringR - 14} ${ringR + 14} L ${-ringR + 10} ${ringR + 14}`} fill="none" stroke={accentColor} strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
          <path d={`M ${ringR - 10} ${ringR + 14} L ${ringR + 14} ${ringR + 14} L ${ringR + 14} ${ringR - 10}`} fill="none" stroke={accentColor} strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
          {/* Crosshair ticks */}
          <line x1={-ringR - 16} y1={0} x2={-ringR + 6} y2={0} stroke={accentColor} strokeWidth={4} strokeLinecap="round" />
          <line x1={ringR - 6} y1={0} x2={ringR + 16} y2={0} stroke={accentColor} strokeWidth={4} strokeLinecap="round" />
          <line x1={0} y1={-ringR - 16} x2={0} y2={-ringR + 6} stroke={accentColor} strokeWidth={4} strokeLinecap="round" />
          <line x1={0} y1={ringR - 6} x2={0} y2={ringR + 16} stroke={accentColor} strokeWidth={4} strokeLinecap="round" />
        </g>
        {/* Connector line from ring to badge */}
        <line
          x1={cx + badgeSide * ringR}
          y1={cy - 18}
          x2={bx}
          y2={by}
          stroke={accentColor}
          strokeWidth={2.8}
          strokeDasharray="6 5"
          opacity={Math.min(1, enter)}
        />
      </svg>

      {/* Floating verdict/score card */}
      <div
        style={{
          position: 'absolute',
          left: bx,
          top: by,
          transform: `translate(-50%, -50%) scale(${(0.75 + 0.25 * enter).toFixed(3)})`,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: isLandscape ? '10px 18px' : '9px 16px',
          borderRadius: 16,
          backgroundColor: 'rgba(10, 14, 24, 0.84)',
          border: `2px solid ${accentColor}`,
          boxShadow: `0 12px 30px rgba(0,0,0,0.58), 0 0 22px ${accentColor}44`,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 13 : 12,
              letterSpacing: '0.1em',
              color: accentColor,
              textTransform: 'uppercase',
              whiteSpace: 'nowrap',
            }}
          >
            {label}
          </span>
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 26 : 24,
              color: '#FFFFFF',
              lineHeight: 1.05,
              whiteSpace: 'nowrap',
            }}
          >
            {scoreText}
          </span>
        </div>
      </div>
    </AbsoluteFill>
  );
};
