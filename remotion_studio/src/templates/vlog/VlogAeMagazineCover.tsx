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
import { VlogAeMagazineCoverProps } from './types';

loadProjectFonts();

/**
 * After-Effects 3D Magazine Cover Subject Pop-Out (Vogue / Esquire Editorial style).
 * Layer order:
 * 1) Frozen background frame softly darkened & graded
 * 2) Editorial magazine border frame + issue badge
 * 3) Giant luxury masthead headline rendered BEHIND the cutout subject
 * 4) AI-cutout foreground subject popping forward (1.16x) IN FRONT of the masthead
 * 5) Diagonal glass sheen sweep
 */
export const VlogAeMagazineCover: React.FC<VlogAeMagazineCoverProps> = ({
  bgSrc,
  fgSrc,
  headline = 'ICONIC',
  issueText = 'ISSUE 2026 · VIP',
  accentColor = '#FACC15',
  sourceAspect,
  faceCy,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp = typeof sourceAspect === 'number' && sourceAspect > 0.1 ? sourceAspect : (isLandscape ? 1.7778 : 0.5625);
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const headBlocksTop = cy < (isLandscape ? 38 : 42);

  const enterFrame = spring({ frame, fps, config: { damping: 14, stiffness: 195, mass: 0.78 } });
  const enterTitle = spring({
    frame: Math.max(0, frame - 2),
    fps,
    config: { damping: 11, stiffness: 225, mass: 0.72 },
  });
  const enterFg = spring({
    frame: Math.max(0, frame - 1),
    fps,
    config: { damping: 10, stiffness: 205, mass: 0.74 },
  });

  const exitStart = Math.max(4, durationInFrames - 10);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const bgBlur = interpolate(enterFrame, [0, 1], [0, 6]);
  const bgBright = interpolate(enterFrame, [0, 1], [1.0, 0.74]);
  const fgScale = interpolate(enterFg, [0, 1], [1.0, 1.16]) + interpolate(frame, [0, durationInFrames], [0, 0.03]);
  const titleScale = interpolate(enterTitle, [0, 1], [1.28, 1.0]);
  const titleY = interpolate(enterTitle, [0, 1], [-40, 0]);
  const sheenX = interpolate(frame, [2, Math.max(18, durationInFrames - 6)], [-width * 0.7, width * 1.4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const cleanHeadline = String(headline || 'ICONIC').trim().toUpperCase();
  const mastheadSize = isLandscape
    ? cleanHeadline.length > 20 ? 78 : cleanHeadline.length > 14 ? 94 : cleanHeadline.length > 9 ? 118 : 148
    : cleanHeadline.length > 20 ? 60 : cleanHeadline.length > 14 ? 72 : cleanHeadline.length > 9 ? 92 : 114;

  const bgImgStyle: React.CSSProperties = {
    width: '100%',
    height: '100%',
    objectFit: 'cover',
    objectPosition: 'center center',
  };
  const fgImgStyle: React.CSSProperties = orientationMismatch
    ? { width: '100%', height: '100%', objectFit: 'contain', objectPosition: isLandscape ? 'center bottom' : 'center center' }
    : bgImgStyle;
  const fgOrigin = orientationMismatch && isLandscape ? '50% 82%' : '50% 62%';

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0A0C12' }}>
      {/* Layer 1: Frozen background */}
      <AbsoluteFill
        style={{
          filter: `blur(${bgBlur.toFixed(1)}px) brightness(${bgBright.toFixed(3)}) saturate(1.12) contrast(1.10)`,
          transform: 'scale(1.04)',
        }}
      >
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Soft editorial vignette */}
      <AbsoluteFill
        style={{
          background: 'linear-gradient(180deg, rgba(6,8,14,0.58) 0%, transparent 32%, transparent 66%, rgba(6,8,14,0.68) 100%)',
          pointerEvents: 'none',
        }}
      />

      {/* Layer 2: Magazine border frame */}
      <div
        style={{
          position: 'absolute',
          inset: '4.5%',
          border: `3px solid rgba(255,255,255,0.88)`,
          boxShadow: `inset 0 0 0 1px rgba(0,0,0,0.45), 0 0 28px rgba(0,0,0,0.45)`,
          transform: `scale(${(0.95 + 0.05 * enterFrame).toFixed(4)})`,
          pointerEvents: 'none',
        }}
      >
        {/* Top editorial issue bar */}
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? 18 : 22,
            left: isLandscape ? 24 : 20,
            right: isLandscape ? 24 : 20,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 15 : 14,
              letterSpacing: '0.20em',
              color: accentColor,
              textTransform: 'uppercase',
              textShadow: '0 2px 10px rgba(0,0,0,0.75)',
            }}
          >
            {issueText}
          </span>
          <span
            style={{
              padding: '3px 10px',
              border: `1.5px solid ${accentColor}`,
              borderRadius: 4,
              backgroundColor: 'rgba(10,12,18,0.65)',
              fontFamily: "'Montserrat', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 12 : 11,
              letterSpacing: '0.16em',
              color: '#FFFFFF',
            }}
          >
            EXCLUSIVE
          </span>
        </div>
      </div>

      {/* Layer 3: Giant luxury masthead BEHIND the subject cutout (softened when head covers top) */}
      <AbsoluteFill
        style={{
          display: 'flex',
          flexDirection: 'row',
          alignItems: 'flex-start',
          justifyContent: 'center',
          paddingTop: isLandscape ? '10%' : '14%',
          pointerEvents: 'none',
          opacity: headBlocksTop ? 0.24 : 1,
        }}
      >
        <div
          style={{
            transform: `translateY(${titleY.toFixed(1)}px) scale(${titleScale.toFixed(4)})`,
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: mastheadSize,
            lineHeight: 0.90,
            letterSpacing: '-0.02em',
            color: '#FFFFFF',
            textAlign: 'center',
            maxWidth: '90%',
            padding: '0 2%',
            textTransform: 'uppercase',
            textShadow: `0 12px 32px rgba(0,0,0,0.75), 0 0 28px ${accentColor}44`,
            opacity: Math.min(1, enterTitle),
          }}
        >
          {cleanHeadline}
        </div>
      </AbsoluteFill>

      {/* Layer 4: Foreground cutout subject popping IN FRONT of the masthead & frame */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 5px rgba(255,255,255,0.92)) drop-shadow(0 18px 38px rgba(0,0,0,0.72))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe foreground editorial lower-cover strip when head occupies masthead */}
      {headBlocksTop ? (
        <div
          style={{
            position: 'absolute',
            left: '50%',
            bottom: isLandscape ? '10%' : '16%',
            zIndex: 5,
            transform: `translate(-50%, ${((1 - enterTitle) * 24).toFixed(1)}px)`,
            padding: isLandscape ? '12px 34px' : '10px 24px',
            borderRadius: 10,
            backgroundColor: 'rgba(10,12,18,0.84)',
            borderTop: `3px solid ${accentColor}`,
            borderBottom: `1.5px solid rgba(255,255,255,0.28)`,
            boxShadow: '0 14px 36px rgba(0,0,0,0.78)',
            maxWidth: '86%',
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: Math.round(mastheadSize * 0.50),
              lineHeight: 0.96,
              letterSpacing: '0.02em',
              color: '#FFFFFF',
              textAlign: 'center',
              textTransform: 'uppercase',
              textShadow: `0 4px 18px rgba(0,0,0,0.85), 0 0 18px ${accentColor}44`,
            }}
          >
            {cleanHeadline}
          </div>
        </div>
      ) : null}

      {/* Layer 5: Subtle diagonal editorial glass sheen */}
      <div
        style={{
          position: 'absolute',
          top: '-20%',
          bottom: '-20%',
          left: sheenX,
          width: isLandscape ? 220 : 180,
          background: 'linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.22) 50%, transparent 100%)',
          transform: 'rotate(22deg)',
          pointerEvents: 'none',
        }}
      />
    </AbsoluteFill>
  );
};
