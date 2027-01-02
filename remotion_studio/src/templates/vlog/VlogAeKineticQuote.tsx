import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeKineticQuoteProps } from './types';

loadProjectFonts();

/**
 * After-Effects Kinetic Typography Quote Slam.
 * Placed cleanly in the upper-mid safe zone (never covering faces or bottom subtitles).
 * Words stagger in with crisp spring overshoot and an animated highlighter sweep on the last phrase.
 */
export const VlogAeKineticQuote: React.FC<VlogAeKineticQuoteProps> = ({
  quoteText = 'Sập kèo giữ nết nhưng hội này khó bỏ.',
  tagText = 'CHỐT HẠ',
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const words = String(quoteText || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 12);
  if (words.length === 0) {
    return null;
  }

  const exitStart = Math.max(8, durationInFrames - 12);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const tagEnter = spring({ frame, fps, config: { damping: 14, stiffness: 220 } });
  const highlightStart = Math.min(Math.max(6, Math.round(words.length * 2.2)), durationInFrames - 16);
  const brushProg = interpolate(frame, [highlightStart, highlightStart + 12], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const fontSize = isLandscape
    ? words.length > 10 ? 38 : words.length > 7 ? 44 : 52
    : words.length > 10 ? 34 : words.length > 7 ? 40 : 48;

  // Highlight last 2-3 words as emotional/punchline payoff
  const hlFrom = Math.max(0, words.length - (words.length >= 6 ? 3 : 2));

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', opacity: exit, overflow: 'hidden' }}>
      {/* Soft top-mid scrim for cinematic readability without darkening the whole frame */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '7%' : '12%',
          left: '50%',
          transform: 'translateX(-50%)',
          width: isLandscape ? '78%' : '90%',
          maxWidth: isLandscape ? 1120 : 940,
          padding: isLandscape ? '18px 34px 22px' : '16px 26px 20px',
          borderRadius: 24,
          background: 'linear-gradient(180deg, rgba(12,16,28,0.58) 0%, rgba(12,16,28,0.40) 100%)',
          border: `1.5px solid ${accentColor}66`,
          backdropFilter: 'blur(10px)',
          boxShadow: '0 16px 40px rgba(0,0,0,0.45)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 10,
        }}
      >
        {tagText ? (
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              padding: '4px 14px',
              borderRadius: 999,
              backgroundColor: accentColor,
              transform: `scale(${(0.7 + 0.3 * tagEnter).toFixed(3)})`,
            }}
          >
            <span
              style={{
                fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 13 : 12,
                letterSpacing: '0.14em',
                color: '#0A0D16',
                textTransform: 'uppercase',
              }}
            >
              {`“ ${tagText} ”`}
            </span>
          </div>
        ) : null}

        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'center',
            alignItems: 'baseline',
            columnGap: isLandscape ? 12 : 10,
            rowGap: isLandscape ? 6 : 6,
            textAlign: 'center',
          }}
        >
          {words.map((w, idx) => {
            const wDelay = Math.round(idx * 2.1);
            const wSpring = spring({
              frame: Math.max(0, frame - wDelay),
              fps,
              config: { damping: 12, stiffness: 240, mass: 0.65 },
            });
            const isPayoff = idx >= hlFrom;
            return (
              <span
                key={`${idx}-${w}`}
                style={{
                  position: 'relative',
                  display: 'inline-block',
                  fontFamily: "'Be Vietnam Pro', 'Montserrat', sans-serif",
                  fontWeight: 900,
                  fontSize,
                  lineHeight: 1.15,
                  color: isPayoff ? accentColor : '#FFFFFF',
                  textShadow: '0 4px 14px rgba(0,0,0,0.72)',
                  transform: `translateY(${((1 - wSpring) * 26).toFixed(1)}px) scale(${(0.84 + 0.16 * wSpring).toFixed(3)})`,
                  opacity: Math.min(1, wSpring),
                }}
              >
                {w}
                {isPayoff ? (
                  <span
                    style={{
                      position: 'absolute',
                      left: -2,
                      right: -2,
                      bottom: 0,
                      height: isLandscape ? 6 : 5,
                      borderRadius: 99,
                      backgroundColor: accentColor,
                      transformOrigin: 'left center',
                      transform: `scaleX(${brushProg.toFixed(3)})`,
                      opacity: 0.9,
                    }}
                  />
                ) : null}
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
