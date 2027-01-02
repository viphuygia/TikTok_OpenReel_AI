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
import { VlogSubjectPopoutProps } from './types';

loadProjectFonts();

/**
 * After-Effects-style Freeze-Frame Subject Pop-Out with Behind-Subject Depth Typography.
 * Layer order:
 * 1) Original frozen background frame (darkens + blurs rapidly)
 * 2) Giant kinetic uppercase headline slamming in BEHIND the subject
 * 3) AI-cutout foreground subject with crisp die-cut white outline popping forward (1.16x)
 * 4) Subtle corner flash badge / framing line
 */
export const VlogSubjectPopout: React.FC<VlogSubjectPopoutProps> = ({
  bgSrc,
  fgSrc,
  headline = 'PLOT TWIST!',
  sublabel = 'FRAME FREEZE',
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

  const enterBg = spring({ frame, fps, config: { damping: 16, stiffness: 180, mass: 0.8 } });
  const enterText = spring({
    frame: Math.max(0, frame - 2),
    fps,
    config: { damping: 10, stiffness: 230, mass: 0.72 },
  });
  const enterFg = spring({
    frame: Math.max(0, frame - 1),
    fps,
    config: { damping: 11, stiffness: 195, mass: 0.75 },
  });

  const exitStart = Math.max(4, durationInFrames - 10);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const bgBlur = interpolate(enterBg, [0, 1], [0, isLandscape ? 7 : 9]);
  const bgBright = interpolate(enterBg, [0, 1], [1.0, 0.72]);
  const bgScale = interpolate(frame, [0, durationInFrames], [1.0, 1.07]);

  const textScale = interpolate(enterText, [0, 1], [1.55, 1.0]);
  const textY = interpolate(enterText, [0, 1], [-55, 0]);
  const textDriftX = interpolate(frame, [0, durationInFrames], [-14, 14]);

  const fgScale = interpolate(enterFg, [0, 1], [1.0, 1.18]);
  const fgHoldScale = interpolate(frame, [0, durationInFrames], [0, 0.03]);
  const flashAlpha = interpolate(frame, [0, 2, 7], [0.55, 0.18, 0], { extrapolateRight: 'clamp' });

  const cleanHeadline = String(headline || 'PLOT TWIST!').trim().toUpperCase();
  const baseFontSize = isLandscape
    ? cleanHeadline.length > 20
      ? 86
      : cleanHeadline.length > 14
        ? 106
        : cleanHeadline.length > 9
          ? 132
          : 160
    : cleanHeadline.length > 20
      ? 68
      : cleanHeadline.length > 14
        ? 82
        : cleanHeadline.length > 9
          ? 102
          : 124;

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
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#000' }}>
      {/* Layer 1: Frozen background darkening & blurring out */}
      <AbsoluteFill
        style={{
          transform: `scale(${bgScale.toFixed(4)})`,
          filter: `blur(${bgBlur.toFixed(1)}px) brightness(${bgBright.toFixed(3)}) saturate(1.18) contrast(1.08)`,
        }}
      >
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Subtle accent vignette for dramatic magazine depth */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 44%, transparent 22%, rgba(8,10,18,0.68) 100%)`,
          pointerEvents: 'none',
        }}
      />

      {/* Layer 2: Giant kinetic typography BEHIND subject cutout (soft echo when head sits high) */}
      <AbsoluteFill
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'flex-start',
          paddingTop: isLandscape ? '6%' : '10%',
          pointerEvents: 'none',
          opacity: headBlocksTop ? 0.28 : 1,
        }}
      >
        <div
          style={{
            transform: `translate(${textDriftX.toFixed(1)}px, ${textY.toFixed(1)}px) scale(${textScale.toFixed(4)}) rotate(-2deg)`,
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: baseFontSize,
            lineHeight: 0.92,
            letterSpacing: '-0.03em',
            color: accentColor,
            textAlign: 'center',
            padding: '0 4%',
            maxWidth: '96%',
            textTransform: 'uppercase',
            textShadow: `0 12px 34px rgba(0,0,0,0.72), 0 0 38px ${accentColor}55, 6px 6px 0 rgba(10,12,20,0.92)`,
            WebkitTextStroke: isLandscape ? '3px rgba(10,12,20,0.86)' : '2.5px rgba(10,12,20,0.86)',
            opacity: Math.min(1, enterText),
          }}
        >
          {cleanHeadline}
        </div>
        {/* Echo outline line behind for layered AE look */}
        <div
          style={{
            transform: `translate(${(-textDriftX * 0.65).toFixed(1)}px, ${textY.toFixed(1)}px) scale(${(textScale * 1.02).toFixed(4)}) rotate(-2deg)`,
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: Math.round(baseFontSize * 0.72),
            lineHeight: 0.95,
            letterSpacing: '0.02em',
            color: 'transparent',
            WebkitTextStroke: '2px rgba(255,255,255,0.48)',
            marginTop: isLandscape ? 6 : 8,
            opacity: Math.min(0.85, enterText),
            textTransform: 'uppercase',
          }}
        >
          {cleanHeadline}
        </div>
      </AbsoluteFill>

      {/* Layer 3: AI cutout foreground subject popping forward with die-cut white glow */}
      <AbsoluteFill
        style={{
          transform: `scale(${(fgScale + fgHoldScale).toFixed(4)})`,
          filter: `drop-shadow(0 0 0 rgba(0,0,0,0)) drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 0 4px #FFFFFF) drop-shadow(0 18px 36px rgba(0,0,0,0.68))`,
          transformOrigin: fgOrigin,
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe readable headline IN FRONT when subject's head occupies upper frame */}
      {headBlocksTop ? (
        <div
          style={{
            position: 'absolute',
            left: '50%',
            bottom: isLandscape ? '11%' : '27%',
            zIndex: 5,
            transform: `translate(-50%, ${((1 - enterText) * 28).toFixed(1)}px) scale(${interpolate(enterText, [0, 1], [0.92, 1]).toFixed(4)}) rotate(-1.5deg)`,
            padding: isLandscape ? '14px 36px' : '12px 26px',
            borderRadius: 18,
            backgroundColor: 'rgba(8,10,18,0.82)',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 14px 34px rgba(0,0,0,0.72), 0 0 26px ${accentColor}44`,
            maxWidth: '88%',
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: Math.round(baseFontSize * 0.56),
              lineHeight: 0.98,
              letterSpacing: '-0.02em',
              color: accentColor,
              textAlign: 'center',
              textTransform: 'uppercase',
              textShadow: '0 4px 16px rgba(0,0,0,0.8)',
            }}
          >
            {cleanHeadline}
          </div>
        </div>
      ) : null}

      {/* Layer 4: Crisp corner stamp badge */}
      {sublabel ? (
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? 46 : 165,
            left: isLandscape ? 52 : 38,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '8px 18px',
            borderRadius: 999,
            backgroundColor: 'rgba(10,14,24,0.88)',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 10px 26px rgba(0,0,0,0.52), 0 0 18px ${accentColor}38`,
            transform: `translateY(${((1 - enterText) * 28).toFixed(1)}px) rotate(-2deg)`,
          }}
        >
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              backgroundColor: '#EF4444',
              boxShadow: '0 0 10px #EF4444',
            }}
          />
          <span
            style={{
              fontFamily: "'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 16 : 18,
              letterSpacing: '0.12em',
              color: '#FFFFFF',
              textTransform: 'uppercase',
            }}
          >
            {sublabel}
          </span>
        </div>
      ) : null}

      {/* Impact shutter flash */}
      {flashAlpha > 0.01 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: flashAlpha, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
