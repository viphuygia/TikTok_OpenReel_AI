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
import { VlogAeFilmFreezeProps } from './types';

loadProjectFonts();

/**
 * After-Effects 35mm Cinema Film-Strip Freeze Cutout.
 * Layer order:
 * 1) Graded/blurred frozen bgSrc + subtle warm film-burn radial edge light leak
 * 2) Authentic 35mm cinema film border with crisp sprocket holes + REC 24FPS viewfinder + scene/date stamps
 * 3) Bold cinematic headline slamming in BEHIND the cutout subject (upper third)
 * 4) Orientation-safe AI-cutout foreground subject popping forward (1.14x) IN FRONT of the film border
 */
export const VlogAeFilmFreeze: React.FC<VlogAeFilmFreezeProps> = ({
  bgSrc,
  fgSrc,
  headline = 'HIGHLIGHT!',
  sceneTag = 'SCENE 03',
  dateStamp = 'DEC 2026',
  accentColor = '#F59E0B',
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

  const enterFrame = spring({ frame, fps, config: { damping: 15, stiffness: 195, mass: 0.78 } });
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
  const bgBright = interpolate(enterFrame, [0, 1], [1.0, 0.72]);
  const fgScale = interpolate(enterFg, [0, 1], [0.96, 1.14]) + interpolate(frame, [0, durationInFrames], [0, 0.025]);
  const titleScale = interpolate(enterTitle, [0, 1], [1.32, 1.0]);
  const titleY = interpolate(enterTitle, [0, 1], [-36, 0]);
  const flashAlpha = interpolate(frame, [0, 2, 5], [0.5, 0.14, 0], { extrapolateRight: 'clamp' });
  const recBlink = Math.floor(frame / 10) % 2 === 0 ? 1 : 0.35;

  const cleanHeadline = String(headline || 'HIGHLIGHT!').trim().toUpperCase();
  const titleFontSize = isLandscape
    ? cleanHeadline.length > 20 ? 76 : cleanHeadline.length > 14 ? 92 : cleanHeadline.length > 9 ? 116 : 144
    : cleanHeadline.length > 20 ? 60 : cleanHeadline.length > 14 ? 72 : cleanHeadline.length > 9 ? 92 : 112;

  const sprocketCount = isLandscape ? 11 : 10;
  const sprocketIndices = Array.from({ length: sprocketCount }, (_, i) => i);
  const stripThick = isLandscape ? 66 : 56;

  const renderSprocketTrack = (side: 'left' | 'right' | 'top' | 'bottom') => {
    const isVert = side === 'left' || side === 'right';
    return (
      <div
        style={{
          position: 'absolute',
          ...(side === 'left' ? { left: 0, top: 0, bottom: 0, width: stripThick } : {}),
          ...(side === 'right' ? { right: 0, top: 0, bottom: 0, width: stripThick } : {}),
          ...(side === 'top' ? { top: 0, left: 0, right: 0, height: stripThick } : {}),
          ...(side === 'bottom' ? { bottom: 0, left: 0, right: 0, height: stripThick } : {}),
          backgroundColor: 'rgba(10, 10, 12, 0.94)',
          borderLeft: side === 'right' ? '2px solid rgba(255,255,255,0.12)' : undefined,
          borderRight: side === 'left' ? '2px solid rgba(255,255,255,0.12)' : undefined,
          borderTop: side === 'bottom' ? '2px solid rgba(255,255,255,0.12)' : undefined,
          borderBottom: side === 'top' ? '2px solid rgba(255,255,255,0.12)' : undefined,
          display: 'flex',
          flexDirection: isVert ? 'column' : 'row',
          alignItems: 'center',
          justifyContent: 'space-evenly',
          padding: isVert ? '18px 0' : '0 18px',
          pointerEvents: 'none',
        }}
      >
        {sprocketIndices.map((idx) => (
          <div
            key={idx}
            style={{
              width: isVert ? 28 : 34,
              height: isVert ? 38 : 24,
              borderRadius: 6,
              backgroundColor: 'rgba(245, 240, 230, 0.14)',
              border: '1.5px solid rgba(255, 255, 255, 0.22)',
              boxShadow: 'inset 0 2px 6px rgba(0,0,0,0.85)',
            }}
          />
        ))}
      </div>
    );
  };

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0A0908' }}>
      {/* Layer 1: Graded & blurred frozen background */}
      <AbsoluteFill
        style={{
          filter: `blur(${bgBlur.toFixed(1)}px) brightness(${bgBright.toFixed(3)}) sepia(0.18) saturate(1.18) contrast(1.12)`,
          transform: 'scale(1.05)',
        }}
      >
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Warm cinema film-burn edge light leak */}
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(ellipse at 6% 48%, rgba(245,158,11,0.34) 0%, transparent 42%), radial-gradient(ellipse at 95% 24%, rgba(239,68,68,0.28) 0%, transparent 38%), radial-gradient(circle at 50% 50%, transparent 35%, rgba(6,5,4,0.68) 100%)',
          mixBlendMode: 'screen',
          pointerEvents: 'none',
        }}
      />

      {/* Layer 2: Authentic 35mm film-strip border & viewfinder */}
      <AbsoluteFill style={{ transform: `scale(${(1.03 - 0.03 * enterFrame).toFixed(4)})`, pointerEvents: 'none' }}>
        {isLandscape ? (
          <>
            {renderSprocketTrack('left')}
            {renderSprocketTrack('right')}
          </>
        ) : (
          <>
            {renderSprocketTrack('top')}
            {renderSprocketTrack('bottom')}
          </>
        )}

        {/* Inner cinema frame rule */}
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? 28 : stripThick + 18,
            bottom: isLandscape ? 28 : stripThick + 18,
            left: isLandscape ? stripThick + 22 : 24,
            right: isLandscape ? stripThick + 22 : 24,
            border: '1.5px solid rgba(255,245,220,0.32)',
            boxShadow: 'inset 0 0 24px rgba(0,0,0,0.4)',
          }}
        >
          {/* REC ● 24FPS viewfinder top-left */}
          <div
            style={{
              position: 'absolute',
              top: 18,
              left: 22,
              display: 'flex',
              alignItems: 'center',
              gap: 9,
              padding: '5px 13px',
              borderRadius: 6,
              backgroundColor: 'rgba(10,10,12,0.72)',
              border: '1px solid rgba(255,255,255,0.2)',
            }}
          >
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: '50%',
                backgroundColor: '#EF4444',
                opacity: recBlink,
                boxShadow: '0 0 10px #EF4444',
              }}
            />
            <span
              style={{
                fontFamily: "'JetBrains Mono', 'Courier New', monospace",
                fontWeight: 700,
                fontSize: isLandscape ? 16 : 15,
                letterSpacing: '0.14em',
                color: '#F8FAFC',
              }}
            >
              REC · 24FPS
            </span>
          </div>

          {/* Scene & Date monospace amber stamp bottom-right */}
          <div
            style={{
              position: 'absolute',
              bottom: 18,
              right: 22,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'flex-end',
              gap: 2,
              textShadow: '0 2px 12px rgba(0,0,0,0.9)',
            }}
          >
            <span
              style={{
                fontFamily: "'JetBrains Mono', 'Courier New', monospace",
                fontWeight: 800,
                fontSize: isLandscape ? 18 : 16,
                letterSpacing: '0.18em',
                color: accentColor,
                textTransform: 'uppercase',
              }}
            >
              {sceneTag}
            </span>
            <span
              style={{
                fontFamily: "'JetBrains Mono', 'Courier New', monospace",
                fontWeight: 700,
                fontSize: isLandscape ? 14 : 13,
                letterSpacing: '0.16em',
                color: 'rgba(254,243,199,0.88)',
                textTransform: 'uppercase',
              }}
            >
              {dateStamp}
            </span>
          </div>
        </div>
      </AbsoluteFill>

      {/* Layer 3: Bold cinematic headline BEHIND the subject cutout (softened when head sits high) */}
      <AbsoluteFill
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'center',
          paddingTop: isLandscape ? '10%' : '15%',
          pointerEvents: 'none',
          opacity: headBlocksTop ? 0.22 : 1,
        }}
      >
        <div
          style={{
            transform: `translateY(${titleY.toFixed(1)}px) scale(${titleScale.toFixed(4)})`,
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleFontSize,
            lineHeight: 0.92,
            letterSpacing: '-0.025em',
            color: '#FEF3C7',
            textAlign: 'center',
            maxWidth: '86%',
            padding: '0 3%',
            textTransform: 'uppercase',
            textShadow: `0 12px 34px rgba(0,0,0,0.82), 0 0 32px ${accentColor}55, 5px 5px 0 rgba(10,10,12,0.92)`,
            WebkitTextStroke: '2.5px rgba(10,10,12,0.78)',
            opacity: Math.min(1, enterTitle),
          }}
        >
          {cleanHeadline}
        </div>
      </AbsoluteFill>

      {/* Layer 4: Orientation-safe AI-cutout foreground subject popping forward */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px rgba(255,255,255,0.94)) drop-shadow(0 0 3px rgba(255,255,255,0.9)) drop-shadow(0 18px 36px rgba(0,0,0,0.78))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Head-safe lower cinema headline IN FRONT when head covers upper third */}
      {headBlocksTop ? (
        <div
          style={{
            position: 'absolute',
            left: '50%',
            bottom: isLandscape ? '14%' : '27%',
            zIndex: 5,
            transform: `translate(-50%, ${((1 - enterTitle) * 26).toFixed(1)}px)`,
            padding: isLandscape ? '12px 32px' : '10px 22px',
            borderRadius: 12,
            backgroundColor: 'rgba(10,9,8,0.86)',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 14px 32px rgba(0,0,0,0.8), 0 0 22px ${accentColor}38`,
            maxWidth: '84%',
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: Math.round(titleFontSize * 0.52),
              lineHeight: 0.96,
              letterSpacing: '-0.015em',
              color: '#FEF3C7',
              textAlign: 'center',
              textTransform: 'uppercase',
              textShadow: `0 4px 16px rgba(0,0,0,0.88), 0 0 18px ${accentColor}44`,
            }}
          >
            {cleanHeadline}
          </div>
        </div>
      ) : null}

      {/* Subtle 3-frame shutter flash */}
      {flashAlpha > 0.01 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFBEB', opacity: flashAlpha, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
