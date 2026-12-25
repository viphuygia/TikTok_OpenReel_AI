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
        top: '13%',
        left: '4.5%',
        maxWidth: '66%',
        zIndex: 36,
        pointerEvents: 'none',
        opacity,
        transform: `translate3d(${tx}px, 0, 0)`,
      }}
    >
      <div
        style={{
          background: 'rgba(15, 23, 42, 0.80)',
          backdropFilter: 'blur(10px)',
          border: `2px solid ${accent}88`,
          borderRadius: 18,
          padding: '12px 16px',
          boxShadow: '0 12px 28px rgba(0, 0, 0, 0.45)',
          fontFamily: `"${fontHeading}", "Montserrat", sans-serif`,
        }}
      >
        <div
          style={{
            display: 'inline-block',
            fontSize: 18,
            fontWeight: 800,
            letterSpacing: 0.4,
            color: '#0F172A',
            backgroundColor: accent,
            borderRadius: 999,
            padding: '2px 10px',
            marginBottom: 6,
            textTransform: 'uppercase',
          }}
        >
          {card.badge || '✓ ĐIỂM NỔI BẬT THỰC TẾ'}
        </div>
        <div
          style={{
            fontSize: 28,
            fontWeight: 800,
            color: '#FFFFFF',
            lineHeight: 1.18,
            marginBottom: usps.length ? 6 : 0,
            textShadow: '0 2px 6px rgba(0,0,0,0.45)',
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
              gap: 8,
              fontSize: 21,
              fontWeight: 700,
              color: '#E2E8F0',
              lineHeight: 1.25,
              marginTop: 2,
            }}
          >
            <span style={{ color: accent, fontWeight: 900 }}>▸</span>
            <span>{line}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
