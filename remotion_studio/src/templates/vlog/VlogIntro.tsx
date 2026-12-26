import React from 'react';
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogIntroProps } from './types';

loadProjectFonts();

export const VlogIntro: React.FC<VlogIntroProps> = ({
  title,
  subtitle,
  badgeText = 'OUTDOOR VLOG · 4K',
  disclaimerText = '',
  accentColor = '#F59E0B',
  titleStyle = 'cinematic_glass',
  introLayout = 'classic',
  introPhotos = [],
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const cleanIntroPhotos = (Array.isArray(introPhotos) ? introPhotos : [])
    .map((p) => String(p || '').trim().replace(/^\/+/, ''))
    .filter(Boolean)
    .slice(0, 2);
  const effLayout = introLayout === 'magazine_photo' && cleanIntroPhotos.length === 0 ? 'kinetic_slam' : introLayout;

  const renderSubtleDisclaimer = () => {
    const cleanDisc = String(disclaimerText || '').trim();
    if (!cleanDisc) return null;
    return (
      <div
        style={{
          position: 'absolute',
          bottom: isLandscape ? 22 : 120,
          left: '6%',
          right: '6%',
          textAlign: 'center',
          fontFamily: "'Be Vietnam Pro', sans-serif",
          fontWeight: 500,
          fontSize: isLandscape ? 14 : 15,
          color: 'rgba(248, 250, 252, 0.72)',
          textShadow: '0 2px 6px rgba(0,0,0,0.85)',
          whiteSpace: 'nowrap',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
        }}
      >
        {cleanDisc}
      </div>
    );
  };

  if (effLayout === 'kinetic_grid_meme') {
    const words = String(title || '').trim().split(/\s+/).filter(Boolean);
    const mid = Math.ceil(words.length / 2);
    const line1 = words.slice(0, mid).join(' ') || title;
    const line2 = words.slice(mid).join(' ');
    const p1 = spring({ frame, fps, config: { damping: 12, stiffness: 220, mass: 0.7 } });
    const p2 = spring({ frame: Math.max(0, frame - 6), fps, config: { damping: 12, stiffness: 220, mass: 0.7 } });
    const exitStart = Math.max(20, durationInFrames - 10);
    const exitP = interpolate(frame, [exitStart, durationInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const fadeOut = 1 - exitP;
    const photoSrc = cleanIntroPhotos[0] || '';
    const photoSz = isLandscape ? 210 : 230;
    return (
      <AbsoluteFill
        style={{
          pointerEvents: 'none',
          justifyContent: 'center',
          alignItems: 'center',
          backgroundColor: 'rgba(10, 12, 16, 0.86)',
          backgroundImage:
            'linear-gradient(rgba(255,255,255,0.09) 1.5px, transparent 1.5px), linear-gradient(90deg, rgba(255,255,255,0.09) 1.5px, transparent 1.5px)',
          backgroundSize: '48px 48px',
          opacity: fadeOut,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: isLandscape ? 12 : 14, padding: '0 6%', maxWidth: '92%' }}>
          {photoSrc ? (
            <div style={{ position: 'relative', transform: `rotate(-3deg) scale(${interpolate(p1, [0, 1], [0.65, 1]).toFixed(3)})` }}>
              <Img
                src={staticFile(photoSrc)}
                style={{
                  width: photoSz,
                  height: photoSz,
                  objectFit: 'cover',
                  borderRadius: 20,
                  border: '6px solid #FFFFFF',
                  boxShadow: '0 12px 28px rgba(0,0,0,0.72)',
                }}
              />
              <span
                style={{
                  position: 'absolute',
                  top: -12,
                  right: -16,
                  width: 44,
                  height: 44,
                  borderRadius: 999,
                  backgroundColor: '#EF4444',
                  color: '#FFFFFF',
                  border: '3px solid #FFFFFF',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: "'Montserrat Black', sans-serif",
                  fontWeight: 900,
                  fontSize: 28,
                  transform: 'rotate(12deg)',
                  boxShadow: '0 6px 14px rgba(0,0,0,0.55)',
                }}
              >
                !
              </span>
            </div>
          ) : (
            <div
              style={{
                backgroundColor: accentColor,
                color: '#0B1020',
                padding: '6px 16px',
                borderRadius: 10,
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 17 : 18,
                letterSpacing: 2,
                textTransform: 'uppercase',
                border: '3px solid #FFFFFF',
                boxShadow: '5px 5px 0 rgba(0,0,0,0.78)',
                transform: 'rotate(-2deg)',
              }}
            >
              {badgeText}
            </div>
          )}
          <div
            style={{
              fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 68 : 58,
              lineHeight: 1.05,
              color: '#FFFFFF',
              textAlign: 'center',
              textTransform: 'uppercase',
              textShadow: `0 0 22px ${accentColor}AA, 0 8px 20px rgba(0,0,0,0.85)`,
              transform: `scale(${interpolate(p1, [0, 1], [1.3, 1]).toFixed(3)})`,
            }}
          >
            {line1}
          </div>
          {line2 ? (
            <div
              style={{
                backgroundColor: accentColor,
                color: '#0B1020',
                padding: isLandscape ? '6px 24px' : '6px 18px',
                borderRadius: 14,
                fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 60 : 50,
                lineHeight: 1.06,
                textAlign: 'center',
                textTransform: 'uppercase',
                border: '3px solid #FFFFFF',
                boxShadow: '6px 6px 0 rgba(239,68,68,0.88)',
                transform: `rotate(-2deg) scale(${interpolate(p2, [0, 1], [1.25, 1]).toFixed(3)})`,
                opacity: frame >= 5 ? Math.min(1, p2 * 1.4) : 0,
              }}
            >
              {line2}
            </div>
          ) : null}
          {subtitle ? (
            <div
              style={{
                marginTop: 4,
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 23 : 24,
                color: '#FEF08A',
                textAlign: 'center',
                textShadow: '0 3px 10px rgba(0,0,0,0.9)',
                maxWidth: '88%',
                opacity: Math.min(1, p2),
              }}
            >
              {subtitle}
            </div>
          ) : null}
        </div>
        {renderSubtleDisclaimer()}
      </AbsoluteFill>
    );
  }

  if (effLayout === 'kinetic_slam') {
    const words = String(title || '').trim().split(/\s+/).filter(Boolean);
    const mid = Math.ceil(words.length / 2);
    const line1 = words.slice(0, mid).join(' ') || title;
    const line2 = words.slice(mid).join(' ');
    const p1 = spring({ frame, fps, config: { damping: 12, stiffness: 220, mass: 0.7 } });
    const p2 = spring({ frame: Math.max(0, frame - 7), fps, config: { damping: 12, stiffness: 220, mass: 0.7 } });
    const exitStart = Math.max(18, durationInFrames - 12);
    const exitP = interpolate(frame, [exitStart, durationInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.in(Easing.cubic) });
    const fadeOut = 1 - exitP;
    return (
      <AbsoluteFill style={{ pointerEvents: 'none', justifyContent: 'center', alignItems: 'center', background: 'linear-gradient(180deg, rgba(6,10,18,0.18) 0%, rgba(6,10,18,0.52) 50%, rgba(6,10,18,0.22) 100%)' }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: isLandscape ? 8 : 10, padding: '0 6%', maxWidth: '92%', opacity: fadeOut }}>
          <div style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 800, fontSize: isLandscape ? 16 : 18, letterSpacing: 3, textTransform: 'uppercase', color: accentColor, textShadow: '0 3px 10px rgba(0,0,0,0.85)', opacity: Math.min(1, p1 * 1.4) }}>
            {badgeText}
          </div>
          <div style={{
            fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900,
            fontSize: isLandscape ? 74 : 66, lineHeight: 1.04, color: '#FFFFFF', textAlign: 'center', textTransform: 'uppercase',
            WebkitTextStroke: `${isLandscape ? 5 : 4}px rgba(9,13,22,0.88)`, paintOrder: 'stroke fill',
            textShadow: `0 12px 30px rgba(0,0,0,0.72), 0 0 28px ${accentColor}55`,
            transform: `translateX(${(-exitP * 140).toFixed(1)}px) scale(${interpolate(p1, [0, 1], [1.45, 1]).toFixed(3)})`,
            opacity: Math.min(1, p1 * 1.5),
          }}>
            {line1}
          </div>
          {line2 ? (
            <div style={{
              fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900,
              fontSize: isLandscape ? 74 : 66, lineHeight: 1.04, color: accentColor, textAlign: 'center', textTransform: 'uppercase',
              WebkitTextStroke: `${isLandscape ? 5 : 4}px rgba(9,13,22,0.92)`, paintOrder: 'stroke fill',
              textShadow: '0 12px 30px rgba(0,0,0,0.78)',
              transform: `translateX(${(exitP * 140).toFixed(1)}px) scale(${interpolate(p2, [0, 1], [1.45, 1]).toFixed(3)})`,
              opacity: frame >= 6 ? Math.min(1, p2 * 1.5) : 0,
            }}>
              {line2}
            </div>
          ) : null}
          {subtitle ? (
            <div style={{ marginTop: 8, fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 700, fontSize: isLandscape ? 24 : 26, color: '#F8FAFC', textAlign: 'center', textShadow: '0 4px 12px rgba(0,0,0,0.9)', maxWidth: '88%', opacity: Math.min(1, p2) }}>
              {subtitle}
            </div>
          ) : null}
        </div>
        {renderSubtleDisclaimer()}
      </AbsoluteFill>
    );
  }

  if (effLayout === 'magazine_photo') {
    const enterP = spring({ frame, fps, config: { damping: 14, stiffness: 150 } });
    const exitStart = Math.max(22, durationInFrames - 12);
    const exitP = interpolate(frame, [exitStart, durationInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const fadeOut = 1 - exitP;
    const pSz = isLandscape ? 250 : 270;
    return (
      <AbsoluteFill style={{ pointerEvents: 'none', background: 'linear-gradient(115deg, rgba(8,12,22,0.74) 0%, rgba(8,12,22,0.42) 55%, rgba(8,12,22,0.22) 100%)', opacity: fadeOut }}>
        <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: isLandscape ? 'row' : 'column', alignItems: 'center', justifyContent: 'center', gap: isLandscape ? 48 : 34, padding: isLandscape ? '0 7%' : '0 7%' }}>
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: isLandscape ? 'flex-start' : 'center', gap: 12, transform: `translateX(${interpolate(enterP, [0, 1], [-50, 0]).toFixed(1)}px)`, opacity: enterP }}>
            <div style={{ background: accentColor, color: '#0F172A', padding: '5px 14px', borderRadius: 6, fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 900, fontSize: isLandscape ? 15 : 17, letterSpacing: 2, textTransform: 'uppercase' }}>
              {badgeText}
            </div>
            <div style={{ fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900, fontSize: isLandscape ? 64 : 58, lineHeight: 1.05, color: '#FFFFFF', textAlign: isLandscape ? 'left' : 'center', textTransform: 'uppercase', textShadow: '0 10px 26px rgba(0,0,0,0.82)' }}>
              {title}
            </div>
            <div style={{ width: 92, height: 5, borderRadius: 99, background: accentColor }} />
            {subtitle ? (
              <div style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 600, fontSize: isLandscape ? 23 : 24, color: '#E2E8F0', textAlign: isLandscape ? 'left' : 'center', lineHeight: 1.28, textShadow: '0 3px 12px rgba(0,0,0,0.85)', maxWidth: 620 }}>
                {subtitle}
              </div>
            ) : null}
          </div>
          <div style={{ position: 'relative', width: isLandscape ? pSz + 90 : pSz + 110, height: isLandscape ? pSz + 70 : pSz + 40, flexShrink: 0 }}>
            {cleanIntroPhotos.map((src, idx) => {
              const sp = spring({ frame: Math.max(0, frame - idx * 6), fps, config: { damping: 12, stiffness: 165 } });
              const rot = idx === 0 ? -7 : 8;
              return (
                <div
                  key={src}
                  style={{
                    position: 'absolute',
                    top: idx === 0 ? 0 : (isLandscape ? 36 : 18),
                    left: idx === 0 ? 0 : (isLandscape ? 72 : 95),
                    width: pSz,
                    padding: '10px 10px 24px 10px',
                    borderRadius: 6,
                    background: '#FFFFFF',
                    boxShadow: '0 24px 48px rgba(0,0,0,0.62)',
                    transform: `translateY(${interpolate(sp, [0, 1], [65, 0]).toFixed(1)}px) rotate(${rot}deg) scale(${interpolate(sp, [0, 1], [0.8, 1]).toFixed(3)})`,
                    opacity: sp,
                    zIndex: idx + 1,
                  }}
                >
                  <div style={{ width: '100%', height: Math.round(pSz * 0.88), overflow: 'hidden', borderRadius: 3, background: '#0F172A' }}>
                    <Img src={staticFile(src)} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center 25%' }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
        {renderSubtleDisclaimer()}
      </AbsoluteFill>
    );
  }

  if (effLayout === 'tabloid_stamp') {
    const ribbonP = spring({ frame, fps, config: { damping: 14, stiffness: 190 } });
    const stampP = spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 9, stiffness: 260, mass: 0.7 } });
    const exitStart = Math.max(20, durationInFrames - 12);
    const fadeOut = 1 - interpolate(frame, [exitStart, durationInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    return (
      <AbsoluteFill style={{ pointerEvents: 'none', justifyContent: 'center', alignItems: 'center', background: 'rgba(9,13,22,0.34)', opacity: fadeOut }}>
        <div style={{ position: 'relative', width: isLandscape ? '76%' : '88%', maxWidth: 1080, background: '#FFFDF7', border: '5px solid #0F172A', borderRadius: 8, boxShadow: '12px 12px 0 #DC2626, 0 28px 56px rgba(0,0,0,0.68)', overflow: 'visible', transform: `rotate(-1.5deg) scale(${interpolate(ribbonP, [0, 1], [0.86, 1]).toFixed(3)})`, opacity: ribbonP }}>
          <div style={{ background: '#DC2626', color: '#FFFFFF', padding: isLandscape ? '10px 22px' : '10px 18px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '4px solid #0F172A' }}>
            <span style={{ fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900, fontSize: isLandscape ? 22 : 20, letterSpacing: 2.5 }}>TIN NÓNG</span>
            <span style={{ background: '#FACC15', color: '#0F172A', padding: '3px 12px', borderRadius: 4, fontWeight: 900, fontSize: isLandscape ? 14 : 13, letterSpacing: 1 }}>ĐỘC QUYỀN</span>
          </div>
          <div style={{ display: 'flex', flexDirection: isLandscape ? 'row' : 'column', alignItems: 'center', gap: 22, padding: isLandscape ? '26px 32px' : '22px 20px' }}>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10, alignItems: isLandscape ? 'flex-start' : 'center' }}>
              <div style={{ fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900, fontSize: isLandscape ? 54 : 46, lineHeight: 1.05, color: '#0F172A', textAlign: isLandscape ? 'left' : 'center', textTransform: 'uppercase' }}>
                {title}
              </div>
              {subtitle ? (
                <div style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 700, fontSize: isLandscape ? 20 : 21, color: '#334155', textAlign: isLandscape ? 'left' : 'center', lineHeight: 1.25 }}>
                  {subtitle}
                </div>
              ) : null}
            </div>
            {cleanIntroPhotos[0] ? (
              <div style={{ width: isLandscape ? 210 : 220, height: isLandscape ? 210 : 185, border: '4px solid #0F172A', borderRadius: 4, overflow: 'hidden', flexShrink: 0, background: '#0F172A' }}>
                <Img src={staticFile(cleanIntroPhotos[0])} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center 25%' }} />
              </div>
            ) : null}
          </div>
          <div style={{
            position: 'absolute', right: isLandscape ? 24 : 16, bottom: -20,
            padding: '6px 18px', border: '4px solid #DC2626', borderRadius: 6,
            color: '#DC2626', background: 'rgba(255,253,247,0.92)',
            fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif", fontWeight: 900, fontSize: isLandscape ? 24 : 21, letterSpacing: 2,
            transform: `rotate(-10deg) scale(${interpolate(stampP, [0, 1], [1.8, 1]).toFixed(3)})`,
            opacity: frame >= 10 ? Math.min(1, stampP * 1.4) : 0,
            boxShadow: '0 6px 14px rgba(0,0,0,0.28)',
          }}>
            BẤT ỔN!
          </div>
        </div>
        {renderSubtleDisclaimer()}
      </AbsoluteFill>
    );
  }

  const styleMap = {
    cinematic_glass: {
      scrim: 'radial-gradient(ellipse at center, rgba(6,10,18,0.58) 0%, rgba(6,10,18,0.28) 55%, rgba(6,10,18,0.08) 100%)',
      cardBg: 'transparent',
      cardBorder: 'none',
      cardRadius: 0,
      badgeBg: 'rgba(15, 23, 42, 0.72)',
      badgeColor: '#F8FAFC',
      titleColor: '#FFFFFF',
      titleFont: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
      badgeRadius: 999,
    },
    editorial_minimal: {
      scrim: 'linear-gradient(180deg, rgba(10,14,22,0.45) 0%, rgba(10,14,22,0.18) 60%, rgba(10,14,22,0.45) 100%)',
      cardBg: 'rgba(255, 255, 255, 0.92)',
      cardBorder: `2px solid ${accentColor}`,
      cardRadius: 24,
      badgeBg: accentColor,
      badgeColor: '#0F172A',
      titleColor: '#0F172A',
      titleFont: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 8,
    },
    campfire_warm: {
      scrim: 'radial-gradient(ellipse at center, rgba(28,16,8,0.62) 0%, rgba(18,10,5,0.28) 65%, rgba(0,0,0,0.08) 100%)',
      cardBg: 'rgba(28, 18, 11, 0.74)',
      cardBorder: `2px solid ${accentColor}`,
      cardRadius: 28,
      badgeBg: 'rgba(245, 158, 11, 0.22)',
      badgeColor: '#FDE68A',
      titleColor: '#FFFBEB',
      titleFont: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 999,
    },
    adventure_bold: {
      scrim: 'linear-gradient(135deg, rgba(6,18,30,0.64) 0%, rgba(15,23,42,0.30) 100%)',
      cardBg: 'rgba(12, 20, 36, 0.72)',
      cardBorder: `3px solid ${accentColor}`,
      cardRadius: 14,
      badgeBg: accentColor,
      badgeColor: '#090D16',
      titleColor: '#FFFFFF',
      titleFont: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 6,
    },
    pastel_soft: {
      scrim: 'radial-gradient(ellipse at center, rgba(20,24,36,0.42) 0%, rgba(20,24,36,0.14) 70%, transparent 100%)',
      cardBg: 'rgba(248, 250, 252, 0.86)',
      cardBorder: `2px solid ${accentColor}`,
      cardRadius: 36,
      badgeBg: 'rgba(255,255,255,0.95)',
      badgeColor: '#1E293B',
      titleColor: '#1E293B',
      titleFont: "'Quicksand', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 999,
    },
    detective_noir: {
      scrim: 'radial-gradient(ellipse at center, rgba(5,8,16,0.68) 0%, rgba(5,8,16,0.34) 75%, transparent 100%)',
      cardBg: 'rgba(9, 13, 22, 0.84)',
      cardBorder: `2px solid ${accentColor}`,
      cardRadius: 4,
      badgeBg: accentColor,
      badgeColor: '#090D16',
      titleColor: '#F8FAFC',
      titleFont: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 2,
    },
    comic_pop: {
      scrim: 'radial-gradient(ellipse at center, rgba(15,23,42,0.40) 0%, rgba(15,23,42,0.14) 75%, transparent 100%)',
      cardBg: 'rgba(15, 23, 42, 0.78)',
      cardBorder: `3px solid ${accentColor}`,
      cardRadius: 18,
      badgeBg: accentColor,
      badgeColor: '#090D16',
      titleColor: '#FFFFFF',
      titleFont: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
      badgeRadius: 10,
    },
    cinema_letterbox: {
      scrim: 'linear-gradient(180deg, rgba(0,0,0,0.65) 0%, rgba(0,0,0,0.15) 50%, rgba(0,0,0,0.65) 100%)',
      cardBg: 'transparent',
      cardBorder: 'none',
      cardRadius: 0,
      badgeBg: 'rgba(15, 23, 42, 0.72)',
      badgeColor: '#F8FAFC',
      titleColor: '#FFFFFF',
      titleFont: "'Be Vietnam Pro', 'Montserrat Black', sans-serif",
      badgeRadius: 4,
    },
    frameless_cinematic: {
      scrim: 'linear-gradient(180deg, rgba(0,0,0,0.0) 0%, rgba(0,0,0,0.10) 48%, rgba(0,0,0,0.74) 100%)',
      cardBg: 'transparent',
      cardBorder: 'none',
      cardRadius: 0,
      badgeBg: accentColor,
      badgeColor: '#090D16',
      titleColor: '#FFFFFF',
      titleFont: "'Be Vietnam Pro', 'Montserrat Black', sans-serif",
      badgeRadius: 999,
    },
    editorial_minimal_line: {
      scrim: 'radial-gradient(ellipse at center, rgba(6,10,18,0.42) 0%, rgba(6,10,18,0.12) 62%, transparent 100%)',
      cardBg: 'transparent',
      cardBorder: 'none',
      cardRadius: 0,
      badgeBg: accentColor,
      badgeColor: '#090D16',
      titleColor: '#FFFFFF',
      titleFont: "'Be Vietnam Pro', 'Montserrat Black', sans-serif",
      badgeRadius: 999,
    },
  } as const;
  const theme = styleMap[titleStyle] || styleMap.cinematic_glass;
  const isDetective = titleStyle === 'detective_noir';
  const isComic = titleStyle === 'comic_pop';
  const isLetterbox = titleStyle === 'cinema_letterbox';
  const isFrameless = titleStyle === 'frameless_cinematic' || titleStyle === 'editorial_minimal_line';

  const masterAlpha = interpolate(
    frame,
    [0, 14, Math.max(20, durationInFrames - 18), durationInFrames],
    [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );

  const badgeSpring = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: isComic ? 8 : 14, stiffness: isComic ? 210 : 120 } });
  const titleSpring = spring({ frame: Math.max(0, frame - 10), fps, config: { damping: isComic ? 7 : 16, stiffness: isComic ? 220 : 110 } });
  const subSpring = spring({ frame: Math.max(0, frame - 20), fps, config: { damping: 16, stiffness: 100 } });
  const lineWidthPct = interpolate(frame, [12, 42], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const shimmerX = interpolate(frame, [20, 68], [-40, 140], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const typedCount = isDetective
    ? Math.max(1, Math.round(interpolate(frame, [10, 48], [1, title.length], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })))
    : title.length;
  const displayTitle = isDetective ? `${title.slice(0, typedCount)}${frame < 52 && Math.floor(frame / 6) % 2 === 0 ? '_' : ''}` : title;
  const letterboxBarPct = isLetterbox ? interpolate(frame, [0, 18], [0, 8.5], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0;
  const wipeRightPct = isLetterbox ? interpolate(frame, [10, 36], [100, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0;

  const titleFontSize = isLandscape ? Math.round(width * 0.044) : Math.round(width * 0.068);
  const subFontSize = isLandscape ? Math.round(width * 0.017) : Math.round(width * 0.032);
  const badgeFontSize = isLandscape ? 20 : 24;

  const isLeftLayout = titleStyle === 'editorial_minimal';
  const isBannerLayout = titleStyle === 'adventure_bold';

  const cardTiltX = interpolate(titleSpring, [0, 1], [9, 0]);
  const cardTiltY = interpolate(frame, [0, durationInFrames], [-2.2, 1.8], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const cardZ = interpolate(titleSpring, [0, 1], [-36, 0]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        opacity: masterAlpha,
        perspective: '1200px',
        justifyContent: (isLeftLayout || isFrameless) ? 'flex-end' : 'center',
        alignItems: isLeftLayout ? 'flex-start' : 'center',
        padding: isLeftLayout
          ? (isLandscape ? '0 10% 10% 8%' : '0 8% 18% 8%')
          : isFrameless
            ? (isLandscape ? '0 8% 7% 8%' : '0 7% 16% 7%')
            : (isLandscape ? '0 10%' : '0 8%'),
      }}
    >
      {/* Subtle cinematic vignette scrim behind title so opening 4K clip stays vivid */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: theme.scrim,
        }}
      />
      {isLetterbox ? (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: `${letterboxBarPct}%`, backgroundColor: '#000000' }} />
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: `${letterboxBarPct}%`, backgroundColor: '#000000' }} />
        </>
      ) : null}
      {isDetective ? (
        <>
          <div style={{ position: 'absolute', top: 28, left: 32, width: 38, height: 38, borderTop: `3px solid ${accentColor}`, borderLeft: `3px solid ${accentColor}` }} />
          <div style={{ position: 'absolute', top: 28, right: 32, width: 38, height: 38, borderTop: `3px solid ${accentColor}`, borderRight: `3px solid ${accentColor}` }} />
          <div style={{ position: 'absolute', bottom: 28, left: 32, width: 38, height: 38, borderBottom: `3px solid ${accentColor}`, borderLeft: `3px solid ${accentColor}` }} />
          <div style={{ position: 'absolute', bottom: 28, right: 32, width: 38, height: 38, borderBottom: `3px solid ${accentColor}`, borderRight: `3px solid ${accentColor}` }} />
          <div style={{ position: 'absolute', top: 38, right: 86, display: 'flex', alignItems: 'center', gap: 8, opacity: Math.floor(frame / 10) % 2 === 0 ? 1 : 0.35 }}>
            <div style={{ width: 12, height: 12, borderRadius: 99, backgroundColor: '#EF4444' }} />
            <span style={{ color: '#F8FAFC', fontWeight: 800, fontSize: 16, letterSpacing: 2 }}>REC</span>
          </div>
        </>
      ) : null}

      <div
        style={{
          position: 'relative',
          display: 'flex',
          flexDirection: 'column',
          alignItems: isLeftLayout ? 'flex-start' : 'center',
          textAlign: isLeftLayout ? 'left' : 'center',
          width: isBannerLayout ? '100%' : undefined,
          maxWidth: isBannerLayout ? '96%' : isLandscape ? '82%' : '92%',
          backgroundColor: theme.cardBg,
          border: theme.cardBorder,
          borderRadius: theme.cardRadius,
          transformStyle: 'preserve-3d',
          transform: isComic
            ? `rotate(-1.8deg) scale(${interpolate(titleSpring, [0, 1], [0.75, 1])}) rotateX(${cardTiltX}deg)`
            : `translateZ(${cardZ}px) rotateX(${cardTiltX}deg) rotateY(${cardTiltY}deg)`,
          padding: theme.cardBg === 'transparent' ? 0 : isLandscape ? '26px 40px' : '20px 24px',
          boxShadow: isComic
            ? `6px 6px 0px ${accentColor}`
            : (theme.cardBg === 'transparent' ? 'none' : '0 24px 60px rgba(0,0,0,0.45)'),
        }}
      >
        {/* Top Badge */}
        <div
          style={{
            transform: `translateY(${interpolate(badgeSpring, [0, 1], [-24, 0])}px) translateZ(20px) scale(${interpolate(
              badgeSpring,
              [0, 1],
              [0.9, 1]
            )})`,
            opacity: badgeSpring,
            marginBottom: isLandscape ? 22 : 28,
            padding: '10px 24px',
            borderRadius: theme.badgeRadius,
            backgroundColor: theme.badgeBg,
            border: `2px solid ${accentColor}`,
            boxShadow: `0 10px 30px rgba(0,0,0,0.35)`,
            color: theme.badgeColor,
            fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
            fontSize: badgeFontSize,
            letterSpacing: 3,
            textTransform: 'uppercase',
          }}
        >
          {badgeText}
        </div>

        {/* Main Cinematic Title */}
        <div
          style={{
            position: 'relative',
            overflow: 'hidden',
            transform: isComic
              ? `scale(${interpolate(titleSpring, [0, 1], [0.65, 1])})`
              : `translateY(${interpolate(titleSpring, [0, 1], [34, 0])}px)`,
            clipPath: isLetterbox ? `inset(0 ${wipeRightPct}% 0 0)` : undefined,
            letterSpacing: isLetterbox ? interpolate(frame, [10, 50], [1, 5], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : undefined,
            opacity: titleSpring,
            fontFamily: theme.titleFont,
            fontWeight: 900,
            fontSize: titleFontSize,
            lineHeight: 1.18,
            color: theme.titleColor,
            textShadow: theme.cardBg === 'transparent' ? '0 8px 34px rgba(0,0,0,0.85), 0 2px 8px rgba(0,0,0,0.9)' : 'none',
            padding: '4px 12px',
          }}
        >
          {displayTitle}
          <div
            style={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: `${shimmerX}%`,
              width: '28%',
              background: 'linear-gradient(90deg, transparent, rgba(255,255,255,0.28), transparent)',
              transform: 'skewX(-18deg)',
              pointerEvents: 'none',
            }}
          />
        </div>

        {/* Animated Accent Underline Wipe */}
        <div
          style={{
            marginTop: 18,
            marginBottom: 18,
            width: isLandscape ? 320 : 240,
            height: 5,
            borderRadius: 999,
            backgroundColor: 'rgba(255,255,255,0.18)',
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              width: `${lineWidthPct}%`,
              height: '100%',
              backgroundColor: accentColor,
              boxShadow: `0 0 18px ${accentColor}`,
            }}
          />
        </div>

        {/* Subtitle */}
        {subtitle ? (
          <div
            style={{
              transform: `translateY(${interpolate(subSpring, [0, 1], [18, 0])}px)`,
              opacity: subSpring,
              fontFamily: "'Quicksand', 'Nunito', sans-serif",
              fontWeight: 700,
              fontSize: subFontSize,
              color: theme.titleColor === '#FFFFFF' || theme.titleColor === '#FFFBEB' ? '#E2E8F0' : '#334155',
              textShadow: theme.cardBg === 'transparent' ? '0 4px 18px rgba(0,0,0,0.9)' : 'none',
              letterSpacing: 0.6,
            }}
          >
            {subtitle}
          </div>
        ) : null}

        {/* Optional Opening Disclaimer Banner */}
        {disclaimerText ? (
          <div
            style={{
              marginTop: isLandscape ? 22 : 24,
              transform: `translateY(${interpolate(subSpring, [0, 1], [16, 0])}px)`,
              opacity: subSpring,
              padding: isLandscape ? '12px 26px' : '11px 20px',
              borderRadius: 999,
              backgroundColor: 'rgba(15, 23, 42, 0.88)',
              border: `2px solid ${accentColor}`,
              boxShadow: '0 10px 28px rgba(0,0,0,0.45)',
              color: '#FEF3C7',
              fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
              fontWeight: 700,
              fontSize: isLandscape ? Math.round(width * 0.0135) : Math.round(width * 0.025),
              lineHeight: 1.35,
              maxWidth: isLandscape ? '88%' : '96%',
              textAlign: 'center',
            }}
          >
            {disclaimerText}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
