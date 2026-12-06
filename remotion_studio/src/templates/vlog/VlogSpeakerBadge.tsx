import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { SharedLottieSticker, resolveLottieStem } from '../../components/SharedLottieSticker';
import { VlogSpeakerBadgeProps } from './types';

loadProjectFonts();

export const VlogSpeakerBadge: React.FC<VlogSpeakerBadgeProps> = ({
  name = 'Người A',
  emoji = '🎙️',
  side = 'left',
  accentColor = '#F59E0B',
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  // Seamless periodic cycle so looping at any window duration never jumps
  const phase = (frame / Math.max(1, durationInFrames)) * Math.PI * 2;
  const bobY = Math.sin(phase) * 5;
  const ringScale = 1 + 0.045 * Math.sin(phase * 2);
  const lottieStem = resolveLottieStem(emoji, `${emoji} ${name}`);
  const stickerSize = isLandscape ? 56 : 50;

  const isRight = side === 'right';
  const anchorStyle: React.CSSProperties = isRight
    ? {
        bottom: isLandscape ? 128 : 490,
        right: isLandscape ? 44 : 180,
      }
    : {
        bottom: isLandscape ? 128 : 490,
        left: isLandscape ? 44 : 56,
      };

  const bars = [0, 1, 2].map((bi) => 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(phase * 3 + bi * 1.4)));

  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          ...anchorStyle,
          transform: `translateY(${bobY}px) scale(${ringScale})`,
          display: 'flex',
          flexDirection: isRight ? 'row-reverse' : 'row',
          alignItems: 'center',
          gap: isLandscape ? 10 : 8,
          padding: isLandscape ? '7px 16px 7px 10px' : '6px 13px 6px 8px',
          borderRadius: 999,
          backgroundColor: 'rgba(15, 23, 42, 0.80)',
          border: `2px solid ${accentColor}`,
          boxShadow: `0 10px 26px rgba(0, 0, 0, 0.45), 0 0 18px ${accentColor}55`,
          backdropFilter: 'blur(8px)',
        }}
      >
        <div
          style={{
            width: stickerSize,
            height: stickerSize,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
            filter: `drop-shadow(0 4px 10px ${accentColor}66)`,
          }}
        >
          <SharedLottieSticker stem={lottieStem} size={stickerSize} startFrame={0} />
        </div>
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: isRight ? 'flex-end' : 'flex-start',
            gap: 2,
          }}
        >
          <span
            style={{
              fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 22 : 19,
              lineHeight: 1.1,
              color: '#F8FAFC',
              letterSpacing: 0.3,
              whiteSpace: 'nowrap',
              textShadow: `0 2px 8px rgba(0,0,0,0.85)`,
            }}
          >
            {name}
          </span>
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 3, height: 11 }}>
            {bars.map((val, bi) => (
              <div
                key={bi}
                style={{
                  width: 4,
                  height: Math.max(3, Math.round(val * 11)),
                  borderRadius: 2,
                  backgroundColor: accentColor,
                }}
              />
            ))}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
