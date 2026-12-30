import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { ProductProofCardSpec } from '../types';

export const ProductProofCard: React.FC<{
  card: ProductProofCardSpec;
  fontHeading?: string;
}> = ({ card, fontHeading = 'Baloo 2' }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!card?.enabled || !card.productName) {
    return null;
  }

  const startF = Math.max(0, Math.round(card.startSec * fps));
  const endF = Math.max(startF + 12, Math.round(card.endSec * fps));
  if (frame < startF || frame > endF) {
    return null;
  }

  const localF = frame - startF;
  const durF = Math.max(12, endF - startF);
  const enter = spring({ frame: localF, fps, config: { damping: 16, stiffness: 170, mass: 0.7 } });
  const exitOpacity = interpolate(localF, [Math.max(0, durF - 10), durF], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const opacity = Math.min(enter, exitOpacity);
  const tx = interpolate(enter, [0, 1], [-42, 0]);
  const accent = card.accentColor || '#FACC15';
  const usps = (card.usps || []).filter(Boolean).slice(0, 2);

  return (
    <div
      style={{
        position: 'absolute',
        top: '9.5%',
        left: '4.5%',
        maxWidth: '58%',
        zIndex: 36,
        pointerEvents: 'none',
        opacity,
        transform: `translate3d(${tx}px, 0, 0)`,
      }}
    >
      <div
        style={{
          background: 'linear-gradient(135deg, rgba(10, 12, 18, 0.68), rgba(10, 12, 18, 0.44))',
          backdropFilter: 'blur(10px)',
          border: '1px solid rgba(255, 255, 255, 0.16)',
          borderLeft: `4px solid ${accent}`,
          borderRadius: 12,
          padding: '10px 14px',
          boxShadow: '0 10px 26px rgba(0, 0, 0, 0.42)',
          fontFamily: `"${fontHeading}", "Montserrat", sans-serif`,
        }}
      >
        <div
          style={{
            display: 'inline-block',
            fontSize: 15,
            fontWeight: 800,
            letterSpacing: 0.8,
            color: accent,
            marginBottom: 4,
            textTransform: 'uppercase',
          }}
        >
          {card.badge || '✓ ĐIỂM NỔI BẬT THỰC TẾ'}
        </div>
        <div
          style={{
            fontSize: 24,
            fontWeight: 900,
            color: '#FFFFFF',
            lineHeight: 1.15,
            marginBottom: usps.length ? 4 : 0,
            textShadow: '0 2px 8px rgba(0,0,0,0.65)',
          }}
        >
          {card.productName}
        </div>
        {usps.map((line, i) => (
          <div
            key={i}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 19,
              fontWeight: 700,
              color: 'rgba(241, 245, 249, 0.94)',
              lineHeight: 1.24,
              marginTop: 2,
            }}
          >
            <span style={{ color: accent, fontWeight: 900 }}>·</span>
            <span>{line}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
