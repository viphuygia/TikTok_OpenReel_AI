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
import { VlogAeSplitCutoutProps } from './types';

loadProjectFonts();

/**
 * After-Effects Comic Split-Panel Cutout (Spider-Verse / Editorial Pop style).
 * Diagonal split background with halftone dots, slanted ribbon headline across mid-frame,
 * chromatic-offset silhouette behind AI-cutout foreground subject popping forward.
 */
export const VlogAeSplitCutout: React.FC<VlogAeSplitCutoutProps> = ({
  bgSrc,
  fgSrc,
  headline = 'LÊN ĐỒ CHÁY!',
  sublabel = 'SPLIT CUT',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
  sourceAspect,
  faceCy,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp = typeof sourceAspect === 'number' && sourceAspect > 0.1 ? sourceAspect : (isLandscape ? 1.7778 : 0.5625);
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const headBlocksTop = cy < (isLandscape ? 46 : 48);

  const enterBg = spring({ frame, fps, config: { damping: 14, stiffness: 200, mass: 0.78 } });
  const enterRibbon = spring({
    frame: Math.max(0, frame - 2),
    fps,
    config: { damping: 11, stiffness: 240, mass: 0.7 },
  });
  const enterFg = spring({
    frame: Math.max(0, frame - 1),
    fps,
    config: { damping: 10, stiffness: 210, mass: 0.72 },
  });

  const exitStart = Math.max(4, durationInFrames - 9);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const panelSlide = interpolate(enterBg, [0, 1], [100, 0]);
  const ribbonX = interpolate(enterRibbon, [0, 1], [-width * 0.85, 0]);
  const fgScale = interpolate(enterFg, [0, 1], [0.88, 1.12]) + interpolate(frame, [0, durationInFrames], [0, 0.03]);
  const fgY = interpolate(enterFg, [0, 1], [36, 0]);
  const glitchOff = frame < 6 ? Math.sin(frame * 2.8) * 9 : Math.sin(frame * 0.28) * 2.2;

  const cleanHeadline = String(headline || 'LÊN ĐỒ CHÁY!').trim().toUpperCase();
  const ribbonFont = isLandscape
    ? cleanHeadline.length > 14 ? 76 : 96
    : cleanHeadline.length > 14 ? 62 : 80;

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
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0A0D16' }}>
      {/* Blurred frozen original frame peeking softly behind */}
      <AbsoluteFill style={{ filter: 'blur(9px) brightness(0.45) contrast(1.18) saturate(1.25)', transform: 'scale(1.06)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Diagonal comic split panel */}
      <AbsoluteFill
        style={{
          background: `linear-gradient(135deg, ${accentColor}E8 0%, ${accentColor}C8 46%, transparent 46.4%)`,
          transform: `translateX(${(-panelSlide).toFixed(1)}%)`,
          mixBlendMode: 'normal',
          opacity: 0.72,
        }}
      />
      <AbsoluteFill
        style={{
          background: `linear-gradient(135deg, transparent 54%, ${secondaryColor}D6 54.4%, ${secondaryColor}B0 100%)`,
          transform: `translateX(${panelSlide.toFixed(1)}%)`,
          opacity: 0.62,
        }}
      />
      {/* Subtle halftone dot pattern */}
      <AbsoluteFill
        style={{
          backgroundImage: 'radial-gradient(rgba(10,12,20,0.34) 2.2px, transparent 2.4px)',
          backgroundSize: '18px 18px',
          opacity: 0.55,
          pointerEvents: 'none',
        }}
      />

      {/* Slanted kinetic ribbon headline: placed above head behind subject, or lower torso IN FRONT if head blocks top */}
      {!headBlocksTop ? (
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? '10%' : '14%',
            left: '-6%',
            width: '112%',
            transform: `translateX(${ribbonX.toFixed(1)}px) rotate(-5.5deg)`,
            background: '#090B12',
            borderTop: `5px solid ${accentColor}`,
            borderBottom: `5px solid ${secondaryColor}`,
            boxShadow: '0 14px 36px rgba(0,0,0,0.65)',
            padding: isLandscape ? '14px 4%' : '16px 5%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: ribbonFont,
              letterSpacing: '0.03em',
              color: '#FFFFFF',
              textTransform: 'uppercase',
              textShadow: `4px 4px 0 ${accentColor}, -3px -2px 0 ${secondaryColor}`,
              textAlign: 'center',
              maxWidth: '90%',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {cleanHeadline}
          </span>
        </div>
      ) : null}

      {/* Subtle chromatic echo behind cutout */}
      {fgSrc ? (
        <AbsoluteFill
          style={{
            transform: `translate(${glitchOff.toFixed(1)}px, ${fgY.toFixed(1)}px) scale(${fgScale.toFixed(4)})`,
            transformOrigin: fgOrigin,
            filter: `brightness(0) invert(0.8) sepia(1) saturate(4) hue-rotate(155deg) opacity(0.45)`,
            pointerEvents: 'none',
          }}
        >
          <Img src={staticFile(fgSrc)} style={fgImgStyle} />
        </AbsoluteFill>
      ) : null}

      {/* Main AI-cutout foreground subject with bold white die-cut outline */}
      <AbsoluteFill
        style={{
          transform: `translateY(${fgY.toFixed(1)}px) scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: `drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 0 4px #FFFFFF) drop-shadow(0 18px 34px rgba(0,0,0,0.72))`,
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe ribbon IN FRONT of lower torso when subject's head occupies upper frame */}
      {headBlocksTop ? (
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? '64%' : '62%',
            left: '-6%',
            width: '112%',
            zIndex: 5,
            transform: `translateX(${ribbonX.toFixed(1)}px) rotate(-4deg)`,
            background: 'rgba(9,11,18,0.92)',
            borderTop: `5px solid ${accentColor}`,
            borderBottom: `5px solid ${secondaryColor}`,
            boxShadow: '0 14px 36px rgba(0,0,0,0.78)',
            padding: isLandscape ? '12px 6%' : '14px 7%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            pointerEvents: 'none',
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: Math.round(ribbonFont * 0.84),
              letterSpacing: '0.03em',
              color: '#FFFFFF',
              textTransform: 'uppercase',
              textShadow: `4px 4px 0 ${accentColor}, -3px -2px 0 ${secondaryColor}`,
              textAlign: 'center',
              maxWidth: '88%',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {cleanHeadline}
          </span>
        </div>
      ) : null}

      {/* Editorial corner badge */}
      {sublabel ? (
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? 42 : 120,
            right: isLandscape ? 48 : 34,
            padding: '8px 18px',
            borderRadius: 8,
            backgroundColor: '#090B12',
            border: `2.5px solid ${accentColor}`,
            boxShadow: `6px 6px 0 ${secondaryColor}`,
            transform: `rotate(3deg) scale(${(0.85 + 0.15 * enterRibbon).toFixed(3)})`,
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 16 : 18,
              letterSpacing: '0.14em',
              color: accentColor,
              textTransform: 'uppercase',
            }}
          >
            {sublabel}
          </span>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
