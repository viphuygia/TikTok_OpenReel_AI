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
import { VlogAeHookIntroProps } from './types';

loadProjectFonts();

/**
 * AI-Directed 3-Beat After Effects Super-Hook Intro (3.0s–4.0s).
 * Beat 1 (0%–24%): Rapid flash montage of HDR-safe highlight frames + shutter flash.
 * Beat 2 (24%–88%): Hero freeze-frame cutout + head-safe giant hook headline + vibe tag + teaser + progress bar.
 * Beat 3 (88%–100%): Whip-zoom transition seamlessly into Chapter 1.
 */
export const VlogAeHookIntro: React.FC<VlogAeHookIntroProps> = ({
  heroBgSrc,
  heroFgSrc,
  flashFrames = [],
  headline = 'XEM NGAY!',
  teaserText = '',
  vibeTag = '✨ AI DIRECTOR INTRO',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
  sourceAspect,
  faceCy,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const beat1End = Math.max(6, Math.round(durationInFrames * 0.24));
  const beat3Start = Math.max(beat1End + 8, Math.round(durationInFrames * 0.88));
  const inBeat1 = frame < beat1End && flashFrames.length > 0;
  const beat2Frame = Math.max(0, frame - beat1End);

  const srcAsp =
    typeof sourceAspect === 'number' && sourceAspect > 0.1
      ? sourceAspect
      : isLandscape
        ? 1.7778
        : 0.5625;
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const headBlocksTop = cy < (isLandscape ? 38 : 42);

  const enterFg = spring({ frame: beat2Frame, fps, config: { damping: 11, stiffness: 210, mass: 0.72 } });
  const enterTitle = spring({
    frame: Math.max(0, beat2Frame - 2),
    fps,
    config: { damping: 10, stiffness: 240, mass: 0.68 },
  });
  const exitProg = interpolate(frame, [beat3Start, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const whipZoom = 1 + exitProg * 0.35;
  const masterOpacity = 1 - exitProg;

  const cleanHeadline = String(headline || 'XEM NGAY!').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 18 ? 78 : cleanHeadline.length > 12 ? 98 : 122
    : cleanHeadline.length > 18 ? 62 : cleanHeadline.length > 12 ? 78 : 96;

  const bgImgStyle: React.CSSProperties = {
    width: '100%',
    height: '100%',
    objectFit: 'cover',
    objectPosition: 'center center',
  };
  const fgImgStyle: React.CSSProperties = orientationMismatch
    ? { width: '100%', height: '100%', objectFit: 'contain', objectPosition: isLandscape ? 'center bottom' : 'center center' }
    : bgImgStyle;
  const fgOrigin = orientationMismatch && isLandscape ? '50% 84%' : '50% 62%';

  // Beat 1 rapid flash montage
  if (inBeat1) {
    const slotLen = Math.max(2, Math.floor(beat1End / Math.max(1, flashFrames.length)));
    const idx = Math.min(flashFrames.length - 1, Math.floor(frame / slotLen));
    const localF = frame % slotLen;
    const flash = interpolate(localF, [0, 2], [0.65, 0], { extrapolateRight: 'clamp' });
    const punchScale = interpolate(localF, [0, slotLen], [1.14, 1.0]);
    return (
      <AbsoluteFill style={{ backgroundColor: '#000', overflow: 'hidden' }}>
        <AbsoluteFill style={{ transform: `scale(${punchScale.toFixed(4)})` }}>
          <Img src={staticFile(flashFrames[idx])} style={bgImgStyle} />
        </AbsoluteFill>
        <AbsoluteFill
          style={{
            background: `linear-gradient(135deg, ${accentColor}30 0%, transparent 50%, ${secondaryColor}30 100%)`,
            pointerEvents: 'none',
          }}
        />
        {flash > 0.02 ? (
          <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: flash, pointerEvents: 'none' }} />
        ) : null}
      </AbsoluteFill>
    );
  }

  const fgScale = interpolate(enterFg, [0, 1], [0.96, 1.16]) + interpolate(beat2Frame, [0, durationInFrames], [0, 0.03]);
  const progressPct = Math.min(100, Math.round(((frame - beat1End) / Math.max(1, beat3Start - beat1End)) * 100));
  const impactFlash = interpolate(beat2Frame, [0, 3, 7], [0.6, 0.16, 0], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill
      style={{
        opacity: masterOpacity,
        transform: `scale(${whipZoom.toFixed(4)})`,
        overflow: 'hidden',
        backgroundColor: '#080A10',
      }}
    >
      {/* Hero frozen background */}
      <AbsoluteFill
        style={{
          filter: 'blur(12px) brightness(0.46) saturate(1.18) contrast(1.08)',
          transform: 'scale(1.08)',
        }}
      >
        {heroBgSrc ? <Img src={staticFile(heroBgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Dual accent vignette */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse at 18% 20%, ${accentColor}2A 0%, transparent 45%), radial-gradient(ellipse at 85% 80%, ${secondaryColor}2A 0%, transparent 45%), radial-gradient(circle at 50% 50%, transparent 22%, rgba(6,8,14,0.74) 100%)`,
          pointerEvents: 'none',
        }}
      />

      {/* Giant headline BEHIND cutout only when head sits low enough */}
      {!headBlocksTop ? (
        <AbsoluteFill
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'center',
            paddingTop: isLandscape ? '8%' : '12%',
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              transform: `scale(${interpolate(enterTitle, [0, 1], [1.35, 1]).toFixed(4)}) rotate(-1.5deg)`,
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: titleSize,
              lineHeight: 0.92,
              letterSpacing: '-0.03em',
              color: accentColor,
              textAlign: 'center',
              maxWidth: '92%',
              textTransform: 'uppercase',
              textShadow: `0 14px 36px rgba(0,0,0,0.82), 0 0 36px ${accentColor}55, 5px 5px 0 rgba(8,10,18,0.94)`,
              WebkitTextStroke: '2.5px rgba(8,10,18,0.82)',
              opacity: Math.min(1, enterTitle),
            }}
          >
            {cleanHeadline}
          </div>
        </AbsoluteFill>
      ) : null}

      {/* Hero AI cutout subject popping forward */}
      {heroFgSrc ? (
        <AbsoluteFill
          style={{
            transform: `scale(${fgScale.toFixed(4)})`,
            transformOrigin: fgOrigin,
            filter: 'drop-shadow(0 0 6px rgba(255,255,255,0.94)) drop-shadow(0 18px 40px rgba(0,0,0,0.78))',
            pointerEvents: 'none',
          }}
        >
          <Img src={staticFile(heroFgSrc)} style={fgImgStyle} />
        </AbsoluteFill>
      ) : null}

      {/* Top vibe tag pill */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 36 : 92,
          left: '50%',
          zIndex: 6,
          transform: 'translateX(-50%)',
          padding: '7px 20px',
          borderRadius: 999,
          backgroundColor: 'rgba(8,10,18,0.82)',
          border: `2px solid ${accentColor}`,
          boxShadow: `0 10px 26px rgba(0,0,0,0.55), 0 0 20px ${accentColor}38`,
          fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
          fontWeight: 900,
          fontSize: isLandscape ? 16 : 18,
          letterSpacing: '0.14em',
          color: '#FFFFFF',
          textTransform: 'uppercase',
          whiteSpace: 'nowrap',
        }}
      >
        {vibeTag}
      </div>

      {/* Head-safe foreground title + teaser card (always legible, never hidden by head) */}
      {(headBlocksTop || teaserText) ? (
        <div
          style={{
            position: 'absolute',
            left: '50%',
            bottom: isLandscape ? 48 : 132,
            zIndex: 6,
            transform: `translate(-50%, ${((1 - enterTitle) * 28).toFixed(1)}px)`,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 8,
            maxWidth: '88%',
            padding: isLandscape ? '14px 36px' : '12px 26px',
            borderRadius: 16,
            backgroundColor: 'rgba(8,10,18,0.86)',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 16px 40px rgba(0,0,0,0.82), 0 0 26px ${accentColor}38`,
          }}
        >
          {headBlocksTop ? (
            <div
              style={{
                fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: Math.round(titleSize * 0.56),
                lineHeight: 0.96,
                letterSpacing: '-0.02em',
                color: accentColor,
                textAlign: 'center',
                textTransform: 'uppercase',
              }}
            >
              {cleanHeadline}
            </div>
          ) : null}
          {teaserText ? (
            <div
              style={{
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 22 : 24,
                lineHeight: 1.25,
                color: '#F8FAFC',
                textAlign: 'center',
              }}
            >
              {teaserText}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Animated accent progress bar at bottom */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          height: 8,
          backgroundColor: 'rgba(255,255,255,0.16)',
          zIndex: 7,
        }}
      >
        <div
          style={{
            height: '100%',
            width: `${progressPct}%`,
            background: `linear-gradient(90deg, ${accentColor}, ${secondaryColor})`,
            boxShadow: `0 0 18px ${accentColor}`,
          }}
        />
      </div>

      {/* Transition impact flash */}
      {impactFlash > 0.02 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: impactFlash, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
