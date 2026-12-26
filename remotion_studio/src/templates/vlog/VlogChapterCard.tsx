import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogChapterProps } from './types';

loadProjectFonts();

export const VlogChapterCard: React.FC<VlogChapterProps> = ({
  chapterNumber,
  title,
  subtitle = '',
  accentColor = '#34D399',
  titleStyle = 'cinematic_glass',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const cardThemes = {
    cinematic_glass: {
      bg: 'rgba(10, 15, 28, 0.78)',
      border: '1px solid rgba(255, 255, 255, 0.16)',
      radius: 18,
      titleColor: '#FFFFFF',
      subColor: '#CBD5E1',
    },
    editorial_minimal: {
      bg: 'rgba(255, 255, 255, 0.94)',
      border: `2px solid ${accentColor}`,
      radius: 12,
      titleColor: '#0F172A',
      subColor: '#475569',
    },
    campfire_warm: {
      bg: 'rgba(30, 19, 11, 0.84)',
      border: `1.5px solid ${accentColor}`,
      radius: 22,
      titleColor: '#FFFBEB',
      subColor: '#FDE68A',
    },
    adventure_bold: {
      bg: 'rgba(9, 14, 26, 0.88)',
      border: `2px solid ${accentColor}`,
      radius: 8,
      titleColor: '#FFFFFF',
      subColor: '#94A3B8',
    },
    pastel_soft: {
      bg: 'rgba(248, 250, 252, 0.90)',
      border: `1.5px solid ${accentColor}`,
      radius: 28,
      titleColor: '#1E293B',
      subColor: '#64748B',
    },
    detective_noir: {
      bg: 'rgba(9, 13, 22, 0.90)',
      border: `2px solid ${accentColor}`,
      radius: 4,
      titleColor: '#F8FAFC',
      subColor: '#FCA5A5',
    },
    comic_pop: {
      bg: '#FFFFFF',
      border: '3px solid #090D16',
      radius: 16,
      titleColor: '#090D16',
      subColor: '#334155',
    },
    cinema_letterbox: {
      bg: 'rgba(6, 10, 18, 0.86)',
      border: `1px solid ${accentColor}88`,
      radius: 6,
      titleColor: '#FFFFFF',
      subColor: '#CBD5E1',
    },
    frameless_cinematic: {
      bg: 'rgba(9, 13, 22, 0.68)',
      border: `1px solid ${accentColor}66`,
      radius: 14,
      titleColor: '#FFFFFF',
      subColor: '#E2E8F0',
    },
    editorial_minimal_line: {
      bg: 'transparent',
      border: 'none',
      radius: 0,
      titleColor: '#FFFFFF',
      subColor: '#FDE68A',
    },
  } as const;
  const cTheme = cardThemes[titleStyle] || cardThemes.cinematic_glass;

  if (titleStyle === 'editorial_minimal_line') {
    const lineEnter = spring({ frame, fps, config: { damping: 14, stiffness: 150 } });
    const lineExit = interpolate(
      frame,
      [Math.max(12, durationInFrames - 16), durationInFrames],
      [1, 0],
      { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
    );
    const ruleW = interpolate(lineEnter, [0, 1], [0, 100]);
    const cleanNum = String(chapterNumber || '').trim();
    const kickerText = /^chương/i.test(cleanNum) ? cleanNum : `CHƯƠNG ${cleanNum.replace(/^0+(?=\d)/, '') || cleanNum}`;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', alignItems: 'center', justifyContent: 'center' }}>
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            textAlign: 'center',
            maxWidth: isLandscape ? '72%' : '88%',
            gap: isLandscape ? 12 : 10,
            opacity: lineEnter * lineExit,
            transform: `translateY(${interpolate(lineEnter, [0, 1], [22, 0])}px) scale(${0.95 + 0.05 * lineEnter})`,
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 26 : 24,
              color: accentColor || '#FACC15',
              letterSpacing: 3.2,
              textTransform: 'uppercase',
              textShadow: '0 4px 16px rgba(0,0,0,0.9), 0 2px 4px rgba(0,0,0,0.95)',
            }}
          >
            {kickerText}
          </span>
          <div
            style={{
              width: isLandscape ? 320 : 240,
              height: 3.5,
              borderRadius: 99,
              backgroundColor: 'rgba(255,255,255,0.22)',
              overflow: 'hidden',
              boxShadow: '0 2px 10px rgba(0,0,0,0.65)',
            }}
          >
            <div style={{ width: `${ruleW}%`, height: '100%', backgroundColor: accentColor || '#FACC15' }} />
          </div>
          <span
            style={{
              fontFamily: "'Be Vietnam Pro', 'Montserrat Black', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 58 : 48,
              lineHeight: 1.12,
              color: '#FFFFFF',
              textTransform: 'uppercase',
              letterSpacing: 0.6,
              WebkitTextStroke: `${isLandscape ? 2 : 1.5}px rgba(8, 12, 22, 0.52)`,
              paintOrder: 'stroke fill',
              textShadow: '0 8px 28px rgba(0,0,0,0.92), 0 3px 8px rgba(0,0,0,0.95)',
            }}
          >
            {title}
          </span>
          {subtitle ? (
            <span
              style={{
                fontFamily: "'Quicksand', 'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 22 : 20,
                color: '#F8FAFC',
                textShadow: '0 4px 14px rgba(0,0,0,0.92)',
              }}
            >
              {subtitle}
            </span>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 155 } });
  const numEnter = spring({ frame, fps, config: { damping: 10, stiffness: 220, mass: 0.7 } });
  const titleRevealPct = interpolate(frame, [3, 18], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const subEnter = spring({ frame: Math.max(0, frame - 6), fps, config: { damping: 16, stiffness: 160 } });
  const sheenPct = interpolate(frame, [8, 28], [-35, 135], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const exitAlpha = interpolate(
    frame,
    [Math.max(12, durationInFrames - 16), durationInFrames],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );
  const exitSlideX = interpolate(
    frame,
    [Math.max(12, durationInFrames - 16), durationInFrames],
    [0, -48],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );
  const sweepPct = interpolate(frame, [6, Math.max(24, durationInFrames - 14)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const numFontSize = isLandscape ? 32 : 28;
  const titleFontSize = isLandscape ? 30 : 26;
  const subFontSize = isLandscape ? 18 : 17;

  const isTopLeft = titleStyle === 'editorial_minimal';
  const isTopCenter = titleStyle === 'pastel_soft';
  const isComic = titleStyle === 'comic_pop';
  const isNoir = titleStyle === 'detective_noir';
  const rotY3d = interpolate(enter, [0, 1], [-10, 0]);
  const rotX3d = interpolate(enter, [0, 1], [5, 0]);
  const posBox: React.CSSProperties = isTopCenter
    ? { top: isLandscape ? 82 : 148, left: '50%', transform: `perspective(950px) translateX(-50%) translateY(${interpolate(enter, [0, 1], [-24, 0])}px) rotateX(${rotX3d}deg)` }
    : isTopLeft
      ? { top: isLandscape ? 82 : 148, left: isLandscape ? 64 : 36, transform: `perspective(950px) translateX(${interpolate(enter, [0, 1], [-52, 0]) + exitSlideX}px) rotateY(${rotY3d}deg) rotateX(${rotX3d}deg)` }
      : {
          left: isLandscape ? 64 : 36,
          bottom: isLandscape ? 130 : undefined,
          top: isLandscape ? undefined : 162,
          transform: `perspective(950px) translateX(${interpolate(enter, [0, 1], [-52, 0]) + exitSlideX}px) rotateY(${rotY3d}deg) rotateX(${rotX3d}deg)`,
        };

  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', perspective: '1100px' }}>
      <div
        style={{
          position: 'absolute',
          ...posBox,
          maxWidth: isLandscape ? '62%' : '88%',
          opacity: enter * exitAlpha,
          display: 'flex',
          alignItems: 'stretch',
          borderRadius: cTheme.radius,
          overflow: 'hidden',
          backgroundColor: cTheme.bg,
          backdropFilter: isComic ? undefined : 'blur(12px)',
          border: cTheme.border,
          boxShadow: isComic
            ? '6px 6px 0 #090D16'
            : `0 18px 44px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255,255,255,0.22)`,
        }}
      >
        {/* Spring accent bar */}
        <div
          style={{
            width: 8,
            backgroundColor: accentColor,
            boxShadow: `0 0 18px ${accentColor}`,
          }}
        />
        <div
          style={{
            position: 'relative',
            padding: isLandscape ? '14px 26px 15px 20px' : '12px 20px 14px 16px',
            display: 'flex',
            flexDirection: 'column',
            gap: 5,
            overflow: 'hidden',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '3px 10px',
                borderRadius: 8,
                backgroundColor: isComic ? '#090D16' : `${accentColor}22`,
                border: isComic ? 'none' : `1.5px solid ${accentColor}77`,
                fontFamily: "'Montserrat Black', sans-serif",
                fontSize: numFontSize,
                fontWeight: 900,
                color: isComic ? accentColor : accentColor,
                lineHeight: 1.05,
                transform: `scale(${interpolate(numEnter, [0, 1], [0.55, 1]).toFixed(3)})`,
              }}
            >
              {isNoir ? (
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    backgroundColor: '#EF4444',
                    opacity: Math.floor(frame / 8) % 2 === 0 ? 1 : 0.25,
                  }}
                />
              ) : null}
              {chapterNumber}
            </span>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontSize: titleFontSize,
                fontWeight: 800,
                color: cTheme.titleColor,
                textTransform: 'uppercase',
                letterSpacing: 0.8,
                lineHeight: 1.18,
                clipPath: `inset(0 ${Math.max(0, 100 - titleRevealPct).toFixed(1)}% 0 0)`,
              }}
            >
              {title}
            </span>
          </div>
          {subtitle ? (
            <div
              style={{
                fontFamily: "'Quicksand', 'Be Vietnam Pro', sans-serif",
                fontSize: subFontSize,
                fontWeight: 700,
                color: cTheme.subColor,
                paddingLeft: 2,
                opacity: subEnter,
                transform: `translateY(${interpolate(subEnter, [0, 1], [6, 0]).toFixed(1)}px)`,
              }}
            >
              {subtitle}
            </div>
          ) : null}
          {frame >= 8 && frame <= 30 && !isComic ? (
            <div
              style={{
                position: 'absolute',
                top: 0,
                bottom: 0,
                left: `${sheenPct}%`,
                width: '32%',
                background: 'linear-gradient(105deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.22) 50%, rgba(255,255,255,0) 100%)',
                transform: 'skewX(-18deg)',
                pointerEvents: 'none',
              }}
            />
          ) : null}
          <div
            style={{
              marginTop: 6,
              height: 3,
              width: '100%',
              backgroundColor: 'rgba(255,255,255,0.14)',
              borderRadius: 999,
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                width: `${sweepPct}%`,
                height: '100%',
                backgroundColor: accentColor,
              }}
            />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
