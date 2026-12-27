import React, { useMemo } from 'react';
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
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

  const badgeEnter = spring({
    frame,
    fps,
    config:
      styleKey === 'travel_stamp'
        ? { damping: 11, stiffness: 260, mass: 0.7 }
        : styleKey === 'a24_minimal' || styleKey === 'cinema_trailer'
          ? { damping: 22, stiffness: 100 }
          : { damping: 13, stiffness: 210, mass: 0.75 },
  });

  const subEnter = spring({
    frame: Math.max(0, frame - 7),
    fps,
    config: { damping: 16, stiffness: 165 },
  });

  const fadeOutStart = Math.max(12, durationInFrames - 8);
  const exitOpacity = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.in(Easing.cubic),
  });

  const titleWords = useMemo(() => {
    const clean = String(title || '').trim().replace(/\s+/g, ' ');
    return clean ? clean.split(' ') : ['VLOG'];
  }, [title]);

  const peakWordIndices = useMemo(() => {
    const picks = new Set<number>();
    const colonIdx = titleWords.findIndex((w) => w.includes(':'));
    if (colonIdx >= 0 && colonIdx + 1 < titleWords.length) {
      for (let i = colonIdx + 1; i < Math.min(titleWords.length, colonIdx + 3); i += 1) {
        picks.add(i);
      }
    }
    titleWords.forEach((w, idx) => {
      if (/[?!]|\d/.test(w)) picks.add(idx);
    });
    if (picks.size === 0 && titleWords.length >= 2) {
      picks.add(titleWords.length - 1);
      if (titleWords.length >= 4) picks.add(titleWords.length - 2);
    }
    return picks;
  }, [titleWords]);

  const titleFs = isLandscape ? Math.round(height * 0.058) : Math.round(width * 0.072);
  const subFs = isLandscape ? Math.round(height * 0.028) : Math.round(width * 0.036);
  const badgeFs = isLandscape ? Math.max(14, Math.round(height * 0.021)) : Math.max(14, Math.round(width * 0.027));

  const subChars = subtitle ? Array.from(subtitle) : [];
  const typeStart = 4;
  const typeEnd = Math.min(typeStart + 16, Math.max(typeStart + 8, Math.round(durationInFrames * 0.22)));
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

  // Glossy diagonal light sheen (frames 8..28)
  const sheenPct = interpolate(frame, [8, 28], [-35, 135], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.inOut(Easing.cubic),
  });
  const showSheen = frame >= 8 && frame <= 30 && styleKey !== 'a24_minimal';

  // Curved hand-drawn SVG brush underline progress
  const brushLen = 280;
  const brushProgress = interpolate(frame, [6, 22], [brushLen, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  // Cinema slow push-in
  const cinemaScale = interpolate(frame, [0, durationInFrames], [1.0, 1.05], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // A24 blur-to-sharp reveal & letter-spacing expansion
  const a24Blur = interpolate(frame, [0, 16], [5, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  const a24Tracking = interpolate(frame, [0, 26], [0.06, 0.13], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });

  const renderBadge = () => {
    if (!badgeText) return null;
    if (styleKey === 'case_file') {
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
            padding: '5px 14px',
            backgroundColor: 'rgba(10, 12, 16, 0.86)',
            border: '1.5px solid rgba(239, 68, 68, 0.9)',
            borderRadius: 6,
            color: '#F8FAFC',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.1em',
            opacity: badgeEnter,
            transform: `translateY(${interpolate(badgeEnter, [0, 1], [-14, 0]).toFixed(1)}px)`,
          }}
        >
          <span
            style={{
              width: badgeFs * 0.56,
              height: badgeFs * 0.56,
              borderRadius: '50%',
              backgroundColor: '#EF4444',
              boxShadow: blinkOn ? '0 0 8px #EF4444' : 'none',
              opacity: blinkOn ? 1 : 0.25,
            }}
          />
          {badgeText}
        </div>
      );
    }
    if (styleKey === 'travel_stamp') {
      const stampSc = interpolate(badgeEnter, [0, 1], [1.45, 1]);
      return (
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            padding: '5px 16px',
            backgroundColor: 'rgba(12, 24, 38, 0.62)',
            border: `2px dashed ${accentColor}`,
            borderRadius: 8,
            color: '#F8FAFC',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.14em',
            transform: `rotate(-2deg) scale(${stampSc.toFixed(3)})`,
            opacity: badgeEnter,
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
            padding: '5px 16px',
            background:
              'linear-gradient(90deg, rgba(239,68,68,0.95) 0%, rgba(15,23,42,0.95) 50%, rgba(59,130,246,0.95) 100%)',
            borderRadius: 999,
            color: '#FFFFFF',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: badgeFs,
            letterSpacing: '0.09em',
            border: '1.5px solid rgba(255,255,255,0.48)',
            boxShadow: '0 6px 18px rgba(0,0,0,0.45)',
            transform: `scale(${interpolate(badgeEnter, [0, 1], [0.7, 1]).toFixed(3)})`,
            opacity: badgeEnter,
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
            padding: '5px 16px',
            background: 'linear-gradient(90deg, #F97316, #F43F5E)',
            borderRadius: 999,
            color: '#FFFBEB',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: badgeFs,
            letterSpacing: '0.08em',
            boxShadow: '0 4px 14px rgba(244,63,94,0.4)',
            transform: `translateY(${interpolate(badgeEnter, [0, 1], [-12, 0]).toFixed(1)}px)`,
            opacity: badgeEnter,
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
            padding: '5px 16px',
            backgroundColor: 'rgba(24, 18, 12, 0.8)',
            border: `1.5px solid ${accentColor}`,
            borderRadius: 999,
            color: '#FEF3C7',
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 700,
            fontSize: badgeFs,
            letterSpacing: '0.08em',
            opacity: badgeEnter,
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, height: badgeFs }}>
            {bars.map((base, idx) => {
              const amp = 0.35 + 0.65 * Math.abs(Math.sin(frame * 0.28 + idx * 1.1));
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
            padding: '5px 15px',
            backgroundColor: accentColor,
            color: '#0B1020',
            borderRadius: 8,
            fontFamily: "'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: badgeFs,
            letterSpacing: '0.06em',
            border: '2px solid #FFFFFF',
            boxShadow: '4px 4px 0 rgba(10, 14, 24, 0.92)',
            transform: `rotate(-3deg) scale(${interpolate(badgeEnter, [0, 1], [0.65, 1]).toFixed(3)})`,
            opacity: badgeEnter,
          }}
        >
          {badgeText}
        </div>
      );
    }
    return (
      <div
        style={{
          color: styleKey === 'cinema_trailer' ? accentColor : 'rgba(248,250,252,0.88)',
          fontFamily: "'Be Vietnam Pro', sans-serif",
          fontWeight: 600,
          fontSize: Math.max(12, Math.round(badgeFs * 0.86)),
          letterSpacing: '0.24em',
          opacity: badgeEnter,
          textShadow: '0 2px 10px rgba(0,0,0,0.75)',
        }}
      >
        {badgeText}
      </div>
    );
  };

  const renderStaggeredWords = () => {
    const mid = Math.ceil(titleWords.length / 2);
    return (
      <div
        style={{
          position: 'relative',
          display: 'inline-flex',
          flexWrap: 'wrap',
          justifyContent: 'center',
          alignItems: 'center',
          gap: isLandscape ? '6px 14px' : '6px 10px',
          maxWidth: '98%',
          padding: '4px 12px',
          transform:
            styleKey === 'cinema_trailer'
              ? `scale(${cinemaScale.toFixed(3)})`
              : styleKey === 'meme_pop'
                ? 'rotate(-1.2deg)'
                : undefined,
          filter: styleKey === 'a24_minimal' && a24Blur > 0.1 ? `blur(${a24Blur.toFixed(2)}px)` : undefined,
          overflow: 'hidden',
        }}
      >
        {titleWords.map((word, idx) => {
          const wFrame = Math.max(0, frame - idx * (styleKey === 'a24_minimal' ? 3 : 2));
          const wSpring = spring({
            frame: wFrame,
            fps,
            config:
              styleKey === 'meme_pop' || styleKey === 'debate_vs'
                ? { damping: 10, stiffness: 250, mass: 0.65 }
                : styleKey === 'a24_minimal' || styleKey === 'cinema_trailer'
                  ? { damping: 24, stiffness: 90 }
                  : { damping: 14, stiffness: 195 },
          });
          const isPeak = peakWordIndices.has(idx);
          const wY =
            styleKey === 'a24_minimal'
              ? interpolate(wSpring, [0, 1], [10, 0])
              : interpolate(wSpring, [0, 1], [28, 0]);
          const wScale =
            styleKey === 'meme_pop' || styleKey === 'debate_vs'
              ? interpolate(wSpring, [0, 1], [isPeak ? 0.55 : 0.72, isPeak ? 1.08 : 1])
              : interpolate(wSpring, [0, 1], [0.88, 1]);

          const wStyle: React.CSSProperties = {
            display: 'inline-block',
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', 'Montserrat Black', sans-serif",
            fontWeight: styleKey === 'a24_minimal' ? 700 : 900,
            fontSize: styleKey === 'a24_minimal' ? Math.round(titleFs * 0.86) : styleKey === 'cinema_trailer' ? Math.round(titleFs * 0.94) : titleFs,
            lineHeight: 1.12,
            color: '#FFFFFF',
            opacity: Math.min(1, wSpring * 1.15),
            transform: `translateY(${wY.toFixed(1)}px) scale(${wScale.toFixed(3)})`,
            whiteSpace: 'nowrap',
          };

          if (styleKey === 'meme_pop') {
            if (isPeak) {
              Object.assign(wStyle, {
                backgroundColor: accentColor,
                color: '#0B1020',
                padding: '2px 14px',
                borderRadius: 12,
                border: '2.5px solid #FFFFFF',
                boxShadow: '4px 4px 0 rgba(10,14,24,0.92), 0 0 18px rgba(250,204,21,0.45)',
                transform: `translateY(${wY.toFixed(1)}px) scale(${wScale.toFixed(3)}) rotate(-2deg)`,
              });
            } else {
              Object.assign(wStyle, {
                WebkitTextStroke: `${isLandscape ? 3.2 : 2.6}px rgba(10, 14, 24, 0.94)`,
                paintOrder: 'stroke fill',
                textShadow: '0 6px 18px rgba(0,0,0,0.78)',
              });
            }
          } else if (styleKey === 'case_file') {
            Object.assign(wStyle, {
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              ...(isPeak
                ? {
                    backgroundColor: 'rgba(239,68,68,0.9)',
                    color: '#FFFFFF',
                    padding: '2px 12px',
                    borderRadius: 6,
                    boxShadow: '0 0 14px rgba(239,68,68,0.55)',
                  }
                : {
                    WebkitTextStroke: `${isLandscape ? 2.4 : 2}px rgba(8,10,14,0.9)`,
                    paintOrder: 'stroke fill',
                    textShadow: '0 4px 18px rgba(0,0,0,0.85)',
                  }),
            });
          } else if (styleKey === 'cinema_trailer') {
            Object.assign(wStyle, {
              textTransform: 'uppercase',
              letterSpacing: '0.12em',
              color: isPeak ? accentColor : '#F8FAFC',
              textShadow: '0 4px 22px rgba(0,0,0,0.94), 0 1px 4px rgba(0,0,0,0.96)',
            });
          } else if (styleKey === 'debate_vs') {
            const sideColor = idx < mid ? '#EF4444' : '#3B82F6';
            Object.assign(wStyle, isPeak
              ? {
                  background: `linear-gradient(90deg, ${sideColor}, #0F172A)`,
                  color: '#FFFFFF',
                  padding: '2px 14px',
                  borderRadius: 10,
                  border: '2px solid rgba(255,255,255,0.65)',
                  boxShadow: `0 6px 18px ${sideColor}66`,
                }
              : {
                  WebkitTextStroke: `${isLandscape ? 2.8 : 2.4}px rgba(8,12,22,0.92)`,
                  paintOrder: 'stroke fill',
                  textShadow: `-2px 3px 0 ${sideColor}CC, 0 6px 18px rgba(0,0,0,0.75)`,
                });
          } else if (styleKey === 'foodie_guide') {
            Object.assign(wStyle, {
              color: isPeak ? '#0B1020' : '#FFFBEB',
              fontWeight: 800,
              ...(isPeak
                ? {
                    backgroundColor: '#FDE047',
                    padding: '1px 12px',
                    borderRadius: 10,
                    transform: `translateY(${wY.toFixed(1)}px) scale(${wScale.toFixed(3)}) rotate(-1.5deg)`,
                  }
                : { textShadow: '0 4px 16px rgba(32,14,6,0.88)' }),
            });
          } else if (styleKey === 'travel_stamp') {
            Object.assign(wStyle, {
              textTransform: 'uppercase',
              letterSpacing: '0.07em',
              color: isPeak ? accentColor : '#FFFFFF',
              WebkitTextStroke: `${isLandscape ? 2.2 : 1.8}px rgba(10,18,30,0.84)`,
              paintOrder: 'stroke fill',
              textShadow: '0 4px 16px rgba(0,0,0,0.78)',
            });
          } else if (styleKey === 'a24_minimal') {
            Object.assign(wStyle, {
              letterSpacing: `${a24Tracking.toFixed(3)}em`,
              color: isPeak ? accentColor : '#F8FAFC',
              textShadow: '0 3px 20px rgba(0,0,0,0.8)',
            });
          } else if (styleKey === 'podcast_warm') {
            Object.assign(wStyle, {
              fontWeight: 800,
              color: isPeak ? accentColor : '#FEF3C7',
              textShadow: isPeak
                ? `0 0 18px ${accentColor}88, 0 4px 16px rgba(18,10,4,0.9)`
                : '0 4px 18px rgba(18,10,4,0.85)',
            });
          }

          return (
            <span key={`${idx}-${word}`} style={wStyle}>
              {word}
            </span>
          );
        })}

        {showSheen ? (
          <div
            style={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: `${sheenPct}%`,
              width: '28%',
              background:
                'linear-gradient(105deg, rgba(255,255,255,0) 0%, rgba(255,255,255,0.42) 50%, rgba(255,255,255,0) 100%)',
              transform: 'skewX(-18deg)',
              pointerEvents: 'none',
            }}
          />
        ) : null}
      </div>
    );
  };

  const renderAccentRule = () => {
    if (styleKey === 'meme_pop') {
      return (
        <svg
          width={isLandscape ? 260 : 210}
          height={18}
          viewBox="0 0 260 18"
          fill="none"
          style={{ opacity: exitOpacity, marginTop: -2, filter: `drop-shadow(0 0 8px ${accentColor}88)` }}
        >
          <path
            d="M8 12 Q 130 2, 252 10"
            stroke={accentColor}
            strokeWidth="6"
            strokeLinecap="round"
            strokeDasharray={brushLen}
            strokeDashoffset={brushProgress}
          />
        </svg>
      );
    }
    if (styleKey === 'debate_vs') {
      const ruleW = Math.round(interpolate(badgeEnter, [0, 1], [0, 100]));
      return (
        <div
          style={{
            width: `${ruleW * 0.42}%`,
            maxWidth: isLandscape ? 320 : 240,
            height: 5,
            borderRadius: 99,
            background: 'linear-gradient(90deg, #EF4444 0%, #EF4444 48%, #3B82F6 52%, #3B82F6 100%)',
          }}
        />
      );
    }
    if (styleKey === 'cinema_trailer' || styleKey === 'case_file') {
      const ruleW = Math.round(interpolate(badgeEnter, [0, 1], [0, 100]));
      return (
        <div
          style={{
            width: `${ruleW * 0.36}%`,
            maxWidth: isLandscape ? 280 : 210,
            height: 3,
            backgroundColor: styleKey === 'case_file' ? '#EF4444' : accentColor,
            boxShadow: styleKey === 'case_file' ? '0 0 10px rgba(239,68,68,0.65)' : undefined,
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
          height: isLandscape ? '42%' : '36%',
          background:
            styleKey === 'cinema_trailer' || styleKey === 'case_file'
              ? 'linear-gradient(180deg, rgba(4,6,10,0.85) 0%, rgba(4,6,10,0.48) 58%, rgba(4,6,10,0) 100%)'
              : 'linear-gradient(180deg, rgba(6,10,18,0.74) 0%, rgba(6,10,18,0.36) 56%, rgba(6,10,18,0) 100%)',
        }}
      />

      {/* Centered Boxless Channel-Identity Hook Title */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? '9%' : '11.5%',
          left: '5%',
          right: '5%',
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
                left: isLandscape ? -38 : -22,
                top: -8,
                color: '#EF4444',
                fontFamily: "'Montserrat Black', sans-serif",
                fontWeight: 900,
                fontSize: Math.round(titleFs * 0.68),
                WebkitTextStroke: '2px #FFFFFF',
                paintOrder: 'stroke fill',
                transform: `rotate(-14deg) scale(${(0.9 + Math.sin(frame * 0.35) * 0.14).toFixed(2)})`,
                opacity: badgeEnter,
                textShadow: '0 4px 10px rgba(0,0,0,0.65)',
                zIndex: 3,
              }}
            >
              !
            </span>
          )}
          {renderStaggeredWords()}
          {styleKey === 'meme_pop' && (
            <span
              style={{
                position: 'absolute',
                right: isLandscape ? -36 : -20,
                bottom: -2,
                color: '#FACC15',
                fontFamily: "'Montserrat Black', sans-serif",
                fontWeight: 900,
                fontSize: Math.round(titleFs * 0.58),
                WebkitTextStroke: '2px #0B1020',
                paintOrder: 'stroke fill',
                transform: `rotate(14deg) scale(${(0.9 + Math.cos(frame * 0.35) * 0.14).toFixed(2)})`,
                opacity: badgeEnter,
                textShadow: `0 0 14px ${accentColor}99`,
                zIndex: 3,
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
              marginTop: 2,
              padding: isLandscape ? '6px 18px' : '5px 14px',
              borderRadius: 999,
              backgroundColor: 'rgba(8, 12, 22, 0.62)',
              backdropFilter: 'blur(6px)',
              border: `1px solid ${styleKey === 'a24_minimal' ? 'rgba(255,255,255,0.22)' : `${accentColor}66`}`,
              boxShadow: '0 6px 18px rgba(0,0,0,0.42)',
              transform: `translateY(${interpolate(subEnter, [0, 1], [12, 0]).toFixed(1)}px)`,
              opacity: subEnter,
              fontFamily: "'Be Vietnam Pro', 'Quicksand', sans-serif",
              fontWeight: styleKey === 'a24_minimal' ? 600 : 700,
              fontSize: subFs,
              lineHeight: 1.25,
              color: styleKey === 'a24_minimal' ? 'rgba(241,245,249,0.95)' : '#F8FAFC',
              maxWidth: '90%',
            }}
          >
            {typedSubtitle}
            {showCaret ? <span style={{ color: accentColor, opacity: 0.9 }}>|</span> : null}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
