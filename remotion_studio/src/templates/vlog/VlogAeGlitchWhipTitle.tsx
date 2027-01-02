import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogAeGlitchWhipTitleProps } from './types';

loadProjectFonts();

/**
 * High-energy transparent RGB glitch whip-pan kinetic title card (no face required).
 * Designed to overlay live footage cleanly without covering the whole frame.
 */
export const VlogAeGlitchWhipTitle: React.FC<VlogAeGlitchWhipTitleProps> = ({
  headline = 'PLOT TWIST!',
  subheadline = '',
  tagText = 'HIGHLIGHT',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const enter = spring({ frame, fps, config: { damping: 11, stiffness: 260, mass: 0.65 } });
  const exitStart = Math.max(4, durationInFrames - 8);
  const exitProg = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const whipInX = interpolate(enter, [0, 1], [-width * 0.45, 0]);
  const whipOutX = exitProg * width * 0.48;
  const masterOpacity = Math.min(1, interpolate(frame, [0, 2], [0, 1], { extrapolateRight: 'clamp' }) * (1 - exitProg));

  const glitchAmp = frame < 7 ? Math.sin(frame * 3.4) * (10 - frame) : 0;
  const cleanHeadline = String(headline || 'PLOT TWIST!').trim().toUpperCase();
  const fontSize = isLandscape
    ? cleanHeadline.length > 22 ? 52 : cleanHeadline.length > 16 ? 64 : cleanHeadline.length > 11 ? 76 : 90
    : cleanHeadline.length > 22 ? 42 : cleanHeadline.length > 16 ? 50 : cleanHeadline.length > 11 ? 60 : 72;

  return (
    <AbsoluteFill
      style={{
        opacity: masterOpacity,
        pointerEvents: 'none',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Angled neon accent bars sweeping across behind the title */}
      <div
        style={{
          position: 'relative',
          transform: `translateX(${(whipInX + whipOutX).toFixed(1)}px) skewX(-8deg)`,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          maxWidth: '88%',
        }}
      >
        {tagText ? (
          <div
            style={{
              marginBottom: 10,
              padding: '5px 16px',
              borderRadius: 6,
              backgroundColor: accentColor,
              color: '#090B12',
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 16 : 18,
              letterSpacing: '0.16em',
              textTransform: 'uppercase',
              boxShadow: `6px 6px 0 ${secondaryColor}`,
            }}
          >
            {tagText}
          </div>
        ) : null}

        {/* Glassy high-contrast kinetic backing */}
        <div
          style={{
            position: 'relative',
            padding: isLandscape ? '18px 42px' : '16px 28px',
            borderRadius: 14,
            backgroundColor: 'rgba(12, 16, 28, 0.70)',
            backdropFilter: 'blur(10px)',
            borderLeft: `7px solid ${accentColor}`,
            borderRight: `7px solid ${secondaryColor}`,
            boxShadow: `0 20px 48px rgba(0,0,0,0.72), 0 0 28px ${accentColor}33`,
          }}
        >
          {/* RGB split echoes on entry */}
          {Math.abs(glitchAmp) > 0.5 ? (
            <>
              <div
                style={{
                  position: 'absolute',
                  inset: 0,
                  padding: isLandscape ? '18px 42px' : '16px 28px',
                  fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                  fontWeight: 900,
                  fontSize,
                  lineHeight: 0.96,
                  letterSpacing: '-0.02em',
                  color: '#FF2A5F',
                  opacity: 0.65,
                  textAlign: 'center',
                  textTransform: 'uppercase',
                  transform: `translate(${glitchAmp.toFixed(1)}px, -2px)`,
                }}
              >
                {cleanHeadline}
              </div>
              <div
                style={{
                  position: 'absolute',
                  inset: 0,
                  padding: isLandscape ? '18px 42px' : '16px 28px',
                  fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                  fontWeight: 900,
                  fontSize,
                  lineHeight: 0.96,
                  letterSpacing: '-0.02em',
                  color: '#00E5FF',
                  opacity: 0.65,
                  textAlign: 'center',
                  textTransform: 'uppercase',
                  transform: `translate(${(-glitchAmp).toFixed(1)}px, 2px)`,
                }}
              >
                {cleanHeadline}
              </div>
            </>
          ) : null}

          <div
            style={{
              position: 'relative',
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize,
              lineHeight: 0.96,
              letterSpacing: '-0.02em',
              color: '#FFFFFF',
              textAlign: 'center',
              textTransform: 'uppercase',
              textShadow: `0 6px 20px rgba(0,0,0,0.85), 3px 3px 0 ${accentColor}55`,
            }}
          >
            {cleanHeadline}
          </div>

          {subheadline ? (
            <div
              style={{
                marginTop: 8,
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 22 : 24,
                color: '#E2E8F0',
                textAlign: 'center',
                letterSpacing: '0.02em',
              }}
            >
              {subheadline}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
