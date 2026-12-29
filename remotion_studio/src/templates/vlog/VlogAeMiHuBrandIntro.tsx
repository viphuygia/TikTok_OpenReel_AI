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
import { VlogAeMiHuBrandIntroProps } from './types';

loadProjectFonts();

function resolveAsset(src?: string): string {
  if (!src) return '';
  if (/^(https?:|data:|blob:)/.test(src)) return src;
  return staticFile(src);
}

/**
 * Luxury Minimal Cinema / Editorial Opening Card & Hero Cover Photo.
 * Zero tacky spinning cubes — clean A24 / Apple Editorial typography & glass framing.
 * `showBrandMark` toggles the subtle MiHu wordmark ON/OFF cleanly.
 */
export const VlogAeMiHuBrandIntro: React.FC<VlogAeMiHuBrandIntroProps> = ({
  brandName = 'MiHu',
  headline = 'PLOT TWIST!',
  teaserText = '',
  tagline = 'ORIGINAL FILM',
  coverPhotoSrc = '',
  showBrandMark = false,
  flashFrames = [],
  accentColor = '#F5F5F4',
  secondaryColor = '#A1A1AA',
  aspectRatio = '9:16',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isPortrait = aspectRatio === '9:16' || height > width;

  const progress = durationInFrames > 1 ? frame / (durationInFrames - 1) : 0;
  const enter = spring({ frame: Math.max(0, frame - 2), fps, config: { damping: 18, stiffness: 140 } });
  const exitT = interpolate(frame, [Math.max(10, durationInFrames - 11), durationInFrames - 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const containerOpacity = interpolate(exitT, [0, 1], [1, 0]);
  const exitScale = interpolate(exitT, [0, 1], [1, 1.03]);

  const sheenX = interpolate(progress, [0, 1], [-120, 220]);

  // MODE 1: HERO COVER PHOTO (Visible crisp & uncropped from Frame 0!)
  if (coverPhotoSrc) {
    const resolvedCover = resolveAsset(coverPhotoSrc);
    const kenBurns = interpolate(progress, [0, 1], [1.0, 1.035]);
    return (
      <AbsoluteFill
        style={{
          opacity: containerOpacity,
          transform: `scale(${exitScale})`,
          background: '#09090b',
          overflow: 'hidden',
          fontFamily: '"Be Vietnam Pro", "Inter", system-ui, sans-serif',
        }}
      >
        {/* Soft cinematic ambient background */}
        <AbsoluteFill style={{ opacity: 0.42, filter: 'blur(34px) saturate(1.15) brightness(0.75)', transform: 'scale(1.16)' }}>
          <Img src={resolvedCover} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
        <AbsoluteFill
          style={{
            background:
              'linear-gradient(180deg, rgba(9,9,11,0.52) 0%, rgba(9,9,11,0.08) 32%, rgba(9,9,11,0.14) 64%, rgba(9,9,11,0.88) 100%)',
          }}
        />

        {/* Crisp, uncropped Hero Team Photo — zero black bars, ultra-clean subtle hairline frame */}
        {isPortrait ? (
          <div
            style={{
              position: 'absolute',
              top: '20%',
              left: '3.5%',
              right: '3.5%',
              borderRadius: 24,
              overflow: 'hidden',
              border: '1.5px solid rgba(255,255,255,0.22)',
              boxShadow: '0 30px 80px rgba(0,0,0,0.68)',
              background: '#09090b',
            }}
          >
            <Img
              src={resolvedCover}
              style={{
                width: '100%',
                height: 'auto',
                display: 'block',
                maxHeight: Math.round(height * 0.48),
                objectFit: 'cover',
                transform: `scale(${kenBurns})`,
              }}
            />
            {/* Subtle diagonal cinema light sheen */}
            <div
              style={{
                position: 'absolute',
                inset: 0,
                background: 'linear-gradient(115deg, transparent 35%, rgba(255,255,255,0.11) 50%, transparent 65%)',
                transform: `translateX(${sheenX}%)`,
                pointerEvents: 'none',
              }}
            />
          </div>
        ) : (
          <AbsoluteFill style={{ overflow: 'hidden' }}>
            <Img
              src={resolvedCover}
              style={{
                width: '100%',
                height: '100%',
                objectFit: 'cover',
                objectPosition: 'center 30%',
                transform: `scale(${kenBurns})`,
              }}
            />
            <AbsoluteFill
              style={{
                background:
                  'linear-gradient(180deg, rgba(9,9,11,0.26) 0%, rgba(9,9,11,0.0) 32%, rgba(9,9,11,0.0) 58%, rgba(9,9,11,0.88) 100%)',
              }}
            />
          </AbsoluteFill>
        )}

        {/* Optional subtle top brand mark (ONLY when showBrandMark === true) */}
        {showBrandMark ? (
          <div
            style={{
              position: 'absolute',
              top: isPortrait ? 86 : 36,
              left: 0,
              right: 0,
              display: 'flex',
              justifyContent: 'center',
            }}
          >
            <div
              style={{
                padding: isPortrait ? '8px 22px' : '6px 18px',
                borderRadius: 9999,
                background: 'rgba(9,9,11,0.62)',
                border: '1px solid rgba(255,255,255,0.24)',
                backdropFilter: 'blur(12px)',
                color: '#F4F4F5',
                fontSize: isPortrait ? 18 : 14,
                fontWeight: 600,
                letterSpacing: '0.26em',
                textTransform: 'uppercase',
              }}
            >
              {brandName} · {tagline}
            </div>
          </div>
        ) : null}

        {/* Sleek Editorial Title Block (placed high enough above subtitle & speaker safe zones) */}
        <div
          style={{
            position: 'absolute',
            bottom: isPortrait ? '13%' : '8%',
            left: isPortrait ? '6%' : '6%',
            right: isPortrait ? '6%' : '6%',
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: isPortrait ? 12 : 8,
            transform: `translateY(${(1 - enter) * 14}px)`,
          }}
        >
          <div
            style={{
              width: `${Math.round(48 + enter * 56)}px`,
              height: 2,
              borderRadius: 9999,
              background: accentColor || '#F4F4F5',
              opacity: 0.85,
            }}
          />
          <div
            style={{
              fontFamily: '"Oswald", "Be Vietnam Pro", sans-serif',
              color: '#FFFFFF',
              fontSize: isPortrait ? 58 : 54,
              fontWeight: 700,
              letterSpacing: '0.03em',
              lineHeight: 1.08,
              textTransform: 'uppercase',
              textShadow: '0 8px 30px rgba(0,0,0,0.85)',
              maxWidth: '96%',
            }}
          >
            {headline}
          </div>
          {teaserText ? (
            <div
              style={{
                fontFamily: '"Be Vietnam Pro", "Inter", sans-serif',
                color: '#E4E4E7',
                fontSize: isPortrait ? 25 : 22,
                fontWeight: 500,
                lineHeight: 1.3,
                maxWidth: '90%',
                textShadow: '0 4px 18px rgba(0,0,0,0.9)',
              }}
            >
              {teaserText}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // MODE 2: LUXURY EDITORIAL WORDMARK (NO cube, NO neon rings!)
  const validFlashes = (flashFrames || []).filter(Boolean);
  const flashIdx = validFlashes.length > 0 ? Math.floor(frame / 5) % validFlashes.length : 0;

  return (
    <AbsoluteFill
      style={{
        opacity: containerOpacity,
        transform: `scale(${exitScale})`,
        background: '#09090b',
        overflow: 'hidden',
        fontFamily: '"Be Vietnam Pro", "Inter", system-ui, sans-serif',
      }}
    >
      {validFlashes.length > 0 && (
        <AbsoluteFill style={{ opacity: 0.20, filter: 'blur(14px) saturate(0.85) brightness(0.7)' }}>
          <Img src={resolveAsset(validFlashes[flashIdx])} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
      )}
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(ellipse at 50% 44%, rgba(255,255,255,0.08) 0%, rgba(9,9,11,0.82) 55%, rgba(9,9,11,0.96) 100%)',
        }}
      />

      <AbsoluteFill
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          padding: isPortrait ? '0 64px' : '0 120px',
          gap: isPortrait ? 20 : 14,
          textAlign: 'center',
        }}
      >
        {showBrandMark ? (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
            <div
              style={{
                fontFamily: '"Oswald", "Be Vietnam Pro", sans-serif',
                fontSize: isPortrait ? 78 : 70,
                fontWeight: 700,
                letterSpacing: '0.28em',
                color: '#FFFFFF',
                paddingLeft: '0.28em',
                opacity: enter,
                transform: `translateY(${(1 - enter) * 18}px)`,
                textShadow: '0 10px 36px rgba(0,0,0,0.65)',
              }}
            >
              {brandName.toUpperCase()}
            </div>
            <div
              style={{
                fontSize: isPortrait ? 18 : 14,
                fontWeight: 600,
                letterSpacing: '0.32em',
                color: secondaryColor || '#A1A1AA',
                textTransform: 'uppercase',
              }}
            >
              {tagline}
            </div>
          </div>
        ) : null}

        <div
          style={{
            width: `${Math.round(enter * (isPortrait ? 180 : 220))}px`,
            height: 2,
            borderRadius: 9999,
            background: `linear-gradient(90deg, transparent, ${accentColor || '#FFFFFF'}, transparent)`,
          }}
        />

        <div
          style={{
            fontFamily: '"Oswald", "Be Vietnam Pro", sans-serif',
            fontSize: isPortrait ? 64 : 58,
            fontWeight: 700,
            letterSpacing: '0.025em',
            lineHeight: 1.1,
            color: '#FAFAFA',
            textTransform: 'uppercase',
            opacity: Math.min(1, enter * 1.15),
            transform: `translateY(${(1 - enter) * 20}px)`,
            maxWidth: '94%',
          }}
        >
          {headline}
        </div>

        {teaserText ? (
          <div
            style={{
              fontFamily: '"Be Vietnam Pro", "Inter", sans-serif',
              fontSize: isPortrait ? 26 : 22,
              fontWeight: 400,
              color: '#D4D4D8',
              lineHeight: 1.35,
              maxWidth: '84%',
              opacity: Math.min(1, enter),
            }}
          >
            {teaserText}
          </div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
