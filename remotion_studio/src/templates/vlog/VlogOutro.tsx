import React from 'react';
import { AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { VlogOutroProps } from './types';

loadProjectFonts();

export const VlogOutro: React.FC<VlogOutroProps> = ({
  title,
  subtitle,
  ctaText,
  channelName = 'VLOG JOURNAL',
  endingPhotoSrc = '',
  creditLine = '',
  accentColor = '#F59E0B',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const bgFade = interpolate(
    frame,
    [0, 18, Math.max(24, durationInFrames - 12), durationInFrames],
    [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );

  const headSpring = spring({ frame: Math.max(0, frame - 6), fps, config: { damping: 15, stiffness: 115 } });
  const subSpring = spring({ frame: Math.max(0, frame - 16), fps, config: { damping: 16, stiffness: 110 } });

  const pills = isLandscape
    ? ['👍 LIKE VIDEO', '💬 COMMENT CẢM NGHĨ', '🔔 SUBSCRIBE KÊNH']
    : ['❤️ THẢ TIM', '📌 LƯU VIDEO', '➕ FOLLOW KÊNH'];

  const titleSize = isLandscape ? Math.round(width * 0.036) : Math.round(width * 0.056);
  const subSize = isLandscape ? Math.round(width * 0.016) : Math.round(width * 0.029);

  const cleanEndingPhoto = String(endingPhotoSrc || '').trim().replace(/^\/+/, '');
  const kenBurns = interpolate(frame, [0, Math.max(1, durationInFrames)], [1.0, 1.09], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        opacity: bgFade,
        justifyContent: cleanEndingPhoto ? 'flex-end' : 'center',
        alignItems: 'center',
        padding: isLandscape ? (cleanEndingPhoto ? '0 8% 6%' : '0 10%') : (cleanEndingPhoto ? '0 7% 12%' : '0 8%'),
      }}
    >
      {cleanEndingPhoto ? (
        <div style={{ position: 'absolute', inset: 0, overflow: 'hidden' }}>
          <Img
            src={staticFile(cleanEndingPhoto)}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              transform: `scale(${kenBurns.toFixed(4)})`,
              transformOrigin: 'center center',
            }}
          />
          <div
            style={{
              position: 'absolute',
              inset: 0,
              background: 'linear-gradient(180deg, rgba(6,10,18,0.10) 0%, rgba(6,10,18,0.22) 42%, rgba(6,10,18,0.86) 80%, rgba(5,8,15,0.95) 100%)',
            }}
          />
        </div>
      ) : (
        <>
          <div
            style={{
              position: 'absolute',
              inset: 0,
              background: 'linear-gradient(180deg, rgba(6,10,18,0.88) 0%, rgba(8,12,22,0.94) 55%, rgba(5,8,15,0.97) 100%)',
            }}
          />
          <div
            style={{
              position: 'absolute',
              inset: 0,
              background: `radial-gradient(circle at 50% 42%, ${accentColor}24 0%, transparent 62%)`,
            }}
          />
        </>
      )}

      <div
        style={{
          position: 'relative',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          maxWidth: isLandscape ? '82%' : '92%',
        }}
      >
        <div
          style={{
            marginBottom: 18,
            padding: '7px 20px',
            borderRadius: 999,
            backgroundColor: 'rgba(255,255,255,0.10)',
            border: '1px solid rgba(255,255,255,0.22)',
            color: accentColor,
            fontFamily: "'Montserrat Black', sans-serif",
            fontSize: isLandscape ? 18 : 22,
            letterSpacing: 2.4,
            textTransform: 'uppercase',
            opacity: headSpring,
          }}
        >
          {channelName}
        </div>

        <div
          style={{
            transform: `translateY(${interpolate(headSpring, [0, 1], [28, 0])}px)`,
            opacity: headSpring,
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.2,
            color: '#FFFFFF',
            textShadow: '0 8px 28px rgba(0,0,0,0.8)',
          }}
        >
          {title}
        </div>

        {subtitle ? (
          <div
            style={{
              marginTop: 14,
              transform: `translateY(${interpolate(subSpring, [0, 1], [18, 0])}px)`,
              opacity: subSpring,
              fontFamily: "'Quicksand', 'Nunito', sans-serif",
              fontWeight: 700,
              fontSize: subSize,
              color: '#CBD5E1',
              maxWidth: 960,
            }}
          >
            {subtitle}
          </div>
        ) : null}

        {creditLine ? (
          <div
            style={{
              marginTop: 12,
              opacity: subSpring,
              fontFamily: "'Be Vietnam Pro', sans-serif",
              fontWeight: 600,
              fontSize: isLandscape ? 17 : 20,
              color: '#FDE68A',
              letterSpacing: 0.4,
              maxWidth: 960,
              textShadow: '0 3px 12px rgba(0,0,0,0.9)',
            }}
          >
            {creditLine}
          </div>
        ) : null}

        {ctaText ? (
          <div
            style={{
              marginTop: 16,
              opacity: subSpring,
              fontFamily: "'Be Vietnam Pro', sans-serif",
              fontWeight: 700,
              fontSize: isLandscape ? 22 : 26,
              color: accentColor,
            }}
          >
            {ctaText}
          </div>
        ) : null}

        <div
          style={{
            marginTop: 28,
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'center',
            gap: isLandscape ? 18 : 14,
          }}
        >
          {pills.map((label, idx) => {
            const pSpring = spring({
              frame: Math.max(0, frame - (24 + idx * 6)),
              fps,
              config: { damping: 12, stiffness: 140 },
            });
            const pulse = 1 + 0.025 * Math.sin((frame - idx * 8) * 0.14);
            return (
              <div
                key={label}
                style={{
                  transform: `scale(${interpolate(pSpring, [0, 1], [0.75, 1]) * pulse})`,
                  opacity: pSpring,
                  padding: isLandscape ? '13px 26px' : '12px 22px',
                  borderRadius: 999,
                  backgroundColor: idx === pills.length - 1 ? accentColor : 'rgba(15, 23, 42, 0.85)',
                  color: idx === pills.length - 1 ? '#090D16' : '#FFFFFF',
                  border: idx === pills.length - 1 ? 'none' : '1.5px solid rgba(255,255,255,0.28)',
                  fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
                  fontWeight: 900,
                  fontSize: isLandscape ? 20 : 22,
                  boxShadow: idx === pills.length - 1 ? `0 10px 28px ${accentColor}66` : '0 10px 24px rgba(0,0,0,0.4)',
                }}
              >
                {label}
              </div>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
