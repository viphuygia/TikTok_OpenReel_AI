import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogHookTitleProps } from './types';

loadProjectFonts();

const VALID_VIBE_STYLES = new Set([
  'meme_pop',
  'case_file',
  'cinema_trailer',
  'debate_vs',
  'foodie_guide',
  'travel_stamp',
  'a24_minimal',
  'podcast_warm',
]);

export const VlogHookTitle: React.FC<VlogHookTitleProps> = ({
  title = 'VLOG HÀNH TRÌNH',
  subtitle = '',
  mode = 'flash_cut',
  accentColor = '#4ADE80',
  vibeStyle = 'meme_pop',
  channelBadge = '',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;
  const isFlash = mode === 'flash_cut';
  const styleKey = VALID_VIBE_STYLES.has(String(vibeStyle || '').trim())
    ? String(vibeStyle).trim()
    : 'meme_pop';
  const badgeText = String(channelBadge || '').trim().toUpperCase().slice(0, 28);

  const enter = spring({
    frame,
    fps,
    config: {
      damping: styleKey === 'a24_minimal' || styleKey === 'cinema_trailer' ? 22 : isFlash ? 14 : 16,
      stiffness: styleKey === 'a24_minimal' ? 95 : isFlash ? 210 : 145,
    },
  });

  const subEnter = spring({
    frame: Math.max(0, frame - 5),
    fps,
    config: { damping: 16, stiffness: 160 },
  });

  const fadeOutStart = Math.max(10, durationInFrames - 8);
  const exitOpacity = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const titleScale =
    styleKey === 'a24_minimal'
      ? interpolate(enter, [0, 1], [0.97, 1])
      : styleKey === 'meme_pop'
        ? interpolate(enter, [0, 1], [0.78, 1])
        : interpolate(enter, [0, 1], [0.88, 1]);
  const titleY = styleKey === 'a24_minimal' ? interpolate(enter, [0, 1], [10, 0]) : interpolate(enter, [0, 1], [22, 0]);
  const subY = interpolate(subEnter, [0, 1], [14, 0]);

  const titleFs = isLandscape ? Math.round(height * 0.056) : Math.round(width * 0.068);
  const subFs = isLandscape ? Math.round(height * 0.031) : Math.round(width * 0.041);
  const badgeFs = isLandscape ? Math.max(14, Math.round(height * 0.021)) : Math.max(14, Math.round(width * 0.028));

  const subChars = subtitle ? Array.from(subtitle) : [];
  const typeStart = 4;
  const typeEnd = Math.max(typeStart + 8, Math.round(durationInFrames * 0.56));
  const typedCount = subChars.length
    ? Math.max(
        0,
        Math.min(
          subChars.length,
          Math.round(
            interpolate(frame, [typeStart, typeEnd], [0, subChars.length], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            })
          )
        )
      )
    : 0;
  const typedSubtitle = subChars.slice(0, typedCount).join('');
  const isTyping = subChars.length > 0 && frame >= typeStart && typedCount < subChars.length;
  const showCaret = isTyping && Math.floor(frame / 4) % 2 === 0;
  const blinkOn = Math.floor(frame / 9) % 2 === 0;
  const barProgress = interpolate(enter, [0, 1], [0, 100]);

  const renderBadge = () => {
    if (!badgeText) return null;
    if (styleKey === 'case_file') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
            padding: isLandscape ? '5px 14px' : '5px 12px',
            backgroundColor: 'rgba(10, 12, 16, 0.84)',
            border: '1.5px solid rgba(239, 68, 68, 0.85)',
            borderRadius: 6,
            color: '#F8FAFC',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.1em',
            opacity: enter,
            transform: `translateY(${titleY * 0.6}px)`,
          }}
        >
          <span
            style={{
              width: badgeFs * 0.56,
              height: badgeFs * 0.56,
              borderRadius: '50%',
              backgroundColor: '#EF4444',
              opacity: blinkOn ? 1 : 0.28,
            }}
          />
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'travel_stamp') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            padding: isLandscape ? '5px 16px' : '5px 14px',
            backgroundColor: 'rgba(12, 24, 38, 0.56)',
            border: `2px dashed ${accentColor}`,
            borderRadius: 8,
            color: '#F8FAFC',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.14em',
            transform: `rotate(-1.5deg) scale(${titleScale})`,
            opacity: enter,
          }}
        >
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'debate_vs') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            padding: isLandscape ? '5px 16px' : '5px 14px',
            background: 'linear-gradient(90deg, rgba(239,68,68,0.92) 0%, rgba(15,23,42,0.92) 50%, rgba(59,130,246,0.92) 100%)',
            borderRadius: 999,
            color: '#FFFFFF',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: badgeFs,
            letterSpacing: '0.09em',
            border: '1.5px solid rgba(255,255,255,0.42)',
            transform: `scale(${titleScale})`,
            opacity: enter,
          }}
        >
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'foodie_guide') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            padding: isLandscape ? '5px 16px' : '5px 14px',
            background: 'linear-gradient(90deg, #F97316, #F43F5E)',
            borderRadius: 999,
            color: '#FFFBEB',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.08em',
            boxShadow: '0 4px 12px rgba(244,63,94,0.35)',
            transform: `translateY(${titleY * 0.5}px)`,
            opacity: enter,
          }}
        >
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'podcast_warm') {
      const bars = [0.45, 0.9, 0.6, 1.0, 0.5];
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            padding: isLandscape ? '5px 16px' : '5px 14px',
            backgroundColor: 'rgba(24, 18, 12, 0.78)',
            border: `1.5px solid ${accentColor}`,
            borderRadius: 999,
            color: '#FEF3C7',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 700,
            fontSize: badgeFs,
            letterSpacing: '0.08em',
            opacity: enter,
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, height: badgeFs }}>
            {bars.map((base, idx) => {
              const amp = 0.35 + 0.65 * Math.abs(Math.sin(frame * 0.25 + idx * 1.1));
              return (
                <span
                  key={idx}
                  style={{
                    width: 3,
                    height: Math.max(4, Math.round(badgeFs * base * amp)),
                    borderRadius: 2,
                    backgroundColor: accentColor,
                  }}
                />
              );
            })}
          </span>
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'meme_pop') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            padding: isLandscape ? '5px 15px' : '5px 13px',
            backgroundColor: accentColor,
            color: '#0B1020',
            borderRadius: 8,
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: badgeFs,
            letterSpacing: '0.06em',
            boxShadow: '4px 4px 0 rgba(10, 14, 24, 0.88)',
            transform: `rotate(-3deg) scale(${titleScale})`,
            opacity: enter,
          }}
        >
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'cinema_trailer' || styleKey === 'a24_minimal') {
      return (
        <div
          style={{
            color: styleKey === 'cinema_trailer' ? accentColor : 'rgba(248,250,252,0.88)',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 600,
            fontSize: Math.max(12, Math.round(badgeFs * 0.86)),
            letterSpacing: '0.24em',
            opacity: enter,
            textShadow: '0 2px 10px rgba(0,0,0,0.75)',
          }}
        >
          {badgeText}
        </div>
      );
    }
    return null;
  };

  const titleStyleCss: React.CSSProperties = (() => {
    const base: React.CSSProperties = {
      transform: `translateY(${titleY}px) scale(${titleScale})`,
      opacity: enter,
      fontFamily: "'Be Vietnam Pro', 'Baloo 2', 'Montserrat Black', sans-serif",
      fontWeight: 900,
      fontSize: titleFs,
      lineHeight: 1.15,
      color: '#FFFFFF',
      maxWidth: '100%',
      wordBreak: 'break-word',
    };
    if (styleKey === 'meme_pop') {
      return {
        ...base,
        transform: `translateY(${titleY}px) scale(${titleScale}) rotate(-1.5deg)`,
        letterSpacing: '0.01em',
        WebkitTextStroke: `${isLandscape ? 3.2 : 2.6}px rgba(10, 14, 24, 0.92)`,
        paintOrder: 'stroke fill',
        textShadow: `5px 5px 0 ${accentColor}, 0 8px 20px rgba(0,0,0,0.72)`,
      };
    }
    if (styleKey === 'case_file') {
      return {
        ...base,
        textTransform: 'uppercase',
        letterSpacing: '0.06em',
        WebkitTextStroke: `${isLandscape ? 2.4 : 2.0}px rgba(8, 10, 14, 0.88)`,
        paintOrder: 'stroke fill',
        textShadow: '0 4px 18px rgba(0,0,0,0.82)',
      };
    }
    if (styleKey === 'cinema_trailer') {
      return {
        ...base,
        textTransform: 'uppercase',
        fontSize: Math.round(titleFs * 0.94),
        letterSpacing: '0.12em',
        fontWeight: 800,
        textShadow: '0 4px 22px rgba(0,0,0,0.92), 0 1px 4px rgba(0,0,0,0.95)',
      };
    }
    if (styleKey === 'debate_vs') {
      return {
        ...base,
        letterSpacing: '0.02em',
        WebkitTextStroke: `${isLandscape ? 2.8 : 2.4}px rgba(8, 12, 22, 0.9)`,
        paintOrder: 'stroke fill',
        textShadow: '-3px 3px 0 rgba(239,68,68,0.82), 3px 3px 0 rgba(59,130,246,0.82), 0 6px 18px rgba(0,0,0,0.7)',
      };
    }
    if (styleKey === 'foodie_guide') {
      return {
        ...base,
        color: '#FFFBEB',
        letterSpacing: '0.015em',
        fontWeight: 800,
        textShadow: '0 4px 16px rgba(32, 14, 6, 0.85), 0 1px 4px rgba(0,0,0,0.9)',
      };
    }
    if (styleKey === 'travel_stamp') {
      return {
        ...base,
        textTransform: 'uppercase',
        letterSpacing: '0.08em',
        WebkitTextStroke: `${isLandscape ? 2.2 : 1.8}px rgba(10, 18, 30, 0.82)`,
        paintOrder: 'stroke fill',
        textShadow: '0 4px 16px rgba(0,0,0,0.76)',
      };
    }
    if (styleKey === 'a24_minimal') {
      return {
        ...base,
        fontWeight: 700,
        fontSize: Math.round(titleFs * 0.86),
        letterSpacing: '0.09em',
        color: '#F8FAFC',
        textShadow: '0 3px 20px rgba(0,0,0,0.78)',
      };
    }
    if (styleKey === 'podcast_warm') {
      return {
        ...base,
        fontWeight: 800,
        color: '#FEF3C7',
        letterSpacing: '0.02em',
        textShadow: '0 4px 18px rgba(18, 10, 4, 0.85), 0 1px 3px rgba(0,0,0,0.88)',
      };
    }
    return {
      ...base,
      WebkitTextStroke: `${isLandscape ? 3 : 2.5}px rgba(10, 14, 24, 0.85)`,
      paintOrder: 'stroke fill',
      textShadow: '0 4px 16px rgba(0, 0, 0, 0.65), 0 1px 3px rgba(0, 0, 0, 0.85)',
    };
  })();

  const renderAccentRule = () => {
    if (styleKey === 'debate_vs') {
      return (
        <div
          style={{
            width: `${Math.round(barProgress * 0.36)}%`,
            maxWidth: isLandscape ? 320 : 240,
            height: 5,
            borderRadius: 99,
            background: 'linear-gradient(90deg, #EF4444 0%, #EF4444 48%, #3B82F6 52%, #3B82F6 100%)',
            opacity: enter,
          }}
        />
      );
    }
    if (styleKey === 'cinema_trailer' || styleKey === 'case_file') {
      return (
        <div
          style={{
            width: `${Math.round(barProgress * 0.34)}%`,
            maxWidth: isLandscape ? 280 : 210,
            height: 3,
            backgroundColor: styleKey === 'case_file' ? '#EF4444' : accentColor,
            opacity: enter,
          }}
        />
      );
    }
    if (styleKey === 'meme_pop') {
      return (
        <div
          style={{
            width: `${Math.round(barProgress * 0.28)}%`,
            maxWidth: isLandscape ? 220 : 170,
            height: 6,
            borderRadius: 99,
            backgroundColor: accentColor,
            transform: 'rotate(-1.5deg)',
            boxShadow: '2px 2px 0 rgba(10,14,24,0.85)',
            opacity: enter,
          }}
        />
      );
    }
    return null;
  };

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        pointerEvents: 'none',
        opacity: exitOpacity,
      }}
    >
      {/* Top readability scrim matched to channel mood */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: isLandscape ? '40%' : '34%',
          background:
            styleKey === 'cinema_trailer' || styleKey === 'case_file'
              ? 'linear-gradient(180deg, rgba(4,6,10,0.82) 0%, rgba(4,6,10,0.44) 58%, rgba(4,6,10,0) 100%)'
              : 'linear-gradient(180deg, rgba(6,10,18,0.68) 0%, rgba(6,10,18,0.34) 55%, rgba(6,10,18,0) 100%)',
        }}
      />

      {/* Centered Boxless Channel-Identity Hook Title */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '9.5%' : '12%',
          left: '6%',
          right: '6%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          gap: isLandscape ? 9 : 7,
        }}
      >
        {renderBadge()}
        <div style={{ position: 'relative', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', maxWidth: '100%' }}>
          {styleKey === 'meme_pop' && (
            <span
              style={{
                position: 'absolute',
                left: isLandscape ? -44 : -28,
                top: -6,
                color: '#EF4444',
                fontFamily: "'Montserrat Black', sans-serif",
                fontWeight: 900,
                fontSize: Math.round(titleFs * 0.72),
                WebkitTextStroke: '2px #FFFFFF',
                paintOrder: 'stroke fill',
                transform: `rotate(-14deg) scale(${(0.9 + Math.sin(frame * 0.35) * 0.14).toFixed(2)})`,
                opacity: enter,
                textShadow: '0 4px 10px rgba(0,0,0,0.65)',
              }}
            >
              !
            </span>
          )}
          <div style={titleStyleCss}>{title}</div>
          {styleKey === 'meme_pop' && (
            <span
              style={{
                position: 'absolute',
                right: isLandscape ? -42 : -26,
                bottom: -2,
                color: '#FACC15',
                fontFamily: "'Montserrat Black', sans-serif",
                fontWeight: 900,
                fontSize: Math.round(titleFs * 0.62),
                WebkitTextStroke: '2px #0B1020',
                paintOrder: 'stroke fill',
                transform: `rotate(14deg) scale(${(0.9 + Math.cos(frame * 0.35) * 0.14).toFixed(2)})`,
                opacity: enter,
                textShadow: `0 0 14px ${accentColor}99`,
              }}
            >
              ✦
            </span>
          )}
        </div>
        {renderAccentRule()}

        {subtitle ? (
          <div
            style={{
              transform: `translateY(${subY}px)`,
              opacity: subEnter,
              fontFamily: "'Baloo 2', 'Quicksand', 'Be Vietnam Pro', sans-serif",
              fontWeight: styleKey === 'a24_minimal' ? 600 : 800,
              fontSize: subFs,
              lineHeight: 1.2,
              color: styleKey === 'a24_minimal' ? 'rgba(241,245,249,0.92)' : accentColor,
              WebkitTextStroke:
                styleKey === 'a24_minimal' || styleKey === 'cinema_trailer'
                  ? undefined
                  : `${isLandscape ? 2.6 : 2.2}px rgba(8, 12, 22, 0.92)`,
              paintOrder: 'stroke fill',
              textShadow: '0 3px 14px rgba(0, 0, 0, 0.85), 0 1px 4px rgba(0, 0, 0, 0.95)',
              maxWidth: '92%',
            }}
          >
            {typedSubtitle}
            {showCaret ? <span style={{ opacity: 0.9 }}>|</span> : null}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
