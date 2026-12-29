import React, { useCallback } from 'react';
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { ThreeCanvasStage } from '../../three/ThreeCanvasStage';
import { buildModel3DScene } from '../../three/ModelLibrary3D';
import { VlogAeMiHuBrandIntroProps } from './types';

function resolveAsset(src?: string): string {
  if (!src) return '';
  if (/^(https?:|data:|blob:)/.test(src)) return src;
  return staticFile(src);
}

/**
 * Signature MiHu 3D + After Effects Branded Intro.
 * Supports optional `coverPhotoSrc`: shows the crisp, uncropped Hero Team Photo right from
 * Frame 0 (ideal for Zalo/Messenger/TikTok preview thumbnails) while keeping the 3D MiHu
 * emblem and kinetic title cleanly framed without blocking faces.
 */
export const VlogAeMiHuBrandIntro: React.FC<VlogAeMiHuBrandIntroProps> = ({
  brandName = 'MiHu',
  headline = 'PLOT TWIST!',
  teaserText = '',
  tagline = 'ORIGINAL · 3D STUDIO',
  coverPhotoSrc = '',
  flashFrames = [],
  accentColor = '#10B981',
  secondaryColor = '#6366F1',
  aspectRatio = '16:9',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isPortrait = aspectRatio === '9:16' || height > width;

  const progress = durationInFrames > 1 ? frame / (durationInFrames - 1) : 0;
  const slam = spring({ frame: Math.max(0, frame - 2), fps, config: { damping: 12, stiffness: 170 } });
  const textIn = spring({ frame: Math.max(0, frame - 8), fps, config: { damping: 14, stiffness: 165 } });
  const exitT = interpolate(frame, [Math.max(10, durationInFrames - 12), durationInFrames - 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const containerOpacity = interpolate(exitT, [0, 1], [1, 0]);
  const exitScale = interpolate(exitT, [0, 1], [1, 1.08]);

  const buildScene = useCallback(
    ({ root, accentColor: ac, secondaryColor: sc }: { root: any; accentColor: string; secondaryColor: string }) =>
      buildModel3DScene('mihu_emblem', { root, accentColor: ac, secondaryColor: sc }),
    []
  );

  // HERO COVER PHOTO MODE: Crisp, bright, uncropped team photo from Frame 0!
  if (coverPhotoSrc) {
    const resolvedCover = resolveAsset(coverPhotoSrc);
    const kenBurns = interpolate(progress, [0, 1], [1.0, 1.045]);
    const badgeSize = Math.round(isPortrait ? width * 0.25 : height * 0.27);
    return (
      <AbsoluteFill
        style={{
          opacity: containerOpacity,
          transform: `scale(${exitScale})`,
          background: '#09090b',
          overflow: 'hidden',
          fontFamily: 'Inter, system-ui, -apple-system, sans-serif',
        }}
      >
        {/* Blurred ambient fill behind hero card */}
        <AbsoluteFill style={{ opacity: 0.48, filter: 'blur(22px) saturate(1.25)', transform: 'scale(1.12)' }}>
          <Img src={resolvedCover} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
        <AbsoluteFill
          style={{
            background:
              'linear-gradient(180deg, rgba(9,9,11,0.58) 0%, rgba(9,9,11,0.12) 34%, rgba(9,9,11,0.16) 66%, rgba(9,9,11,0.88) 100%)',
          }}
        />

        {/* Crisp, uncropped Hero Team Photo (visible from Frame 0 with zero black bars!) */}
        {isPortrait ? (
          <div
            style={{
              position: 'absolute',
              top: '21%',
              left: '3%',
              right: '3%',
              borderRadius: 28,
              overflow: 'hidden',
              border: `3px solid ${accentColor}`,
              boxShadow: `0 26px 64px rgba(0,0,0,0.72), 0 0 36px ${accentColor}38`,
              background: '#09090b',
            }}
          >
            <Img
              src={resolvedCover}
              style={{
                width: '100%',
                height: 'auto',
                display: 'block',
                maxHeight: Math.round(height * 0.46),
                objectFit: 'cover',
                transform: `scale(${kenBurns})`,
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
                objectPosition: 'center 32%',
                transform: `scale(${kenBurns})`,
              }}
            />
            <AbsoluteFill
              style={{
                background:
                  'linear-gradient(180deg, rgba(9,9,11,0.32) 0%, rgba(9,9,11,0.0) 32%, rgba(9,9,11,0.0) 64%, rgba(9,9,11,0.86) 100%)',
              }}
            />
          </AbsoluteFill>
        )}

        {/* Top compact brand strip (visible from Frame 0) */}
        <div
          style={{
            position: 'absolute',
            top: isPortrait ? 82 : 34,
            left: isPortrait ? 38 : 54,
            right: isPortrait ? 38 : 54,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div
            style={{
              padding: isPortrait ? '10px 22px' : '7px 18px',
              borderRadius: 9999,
              background: 'rgba(9,9,11,0.82)',
              border: `2px solid ${accentColor}`,
              color: accentColor,
              fontSize: isPortrait ? 22 : 16,
              fontWeight: 800,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              boxShadow: `0 8px 24px rgba(0,0,0,0.55)`,
            }}
          >
            {brandName} · {tagline}
          </div>
        </div>

        {/* Bottom sleek title bar + compact 3D MiHu Emblem (never blocks faces!) */}
        <div
          style={{
            position: 'absolute',
            bottom: isPortrait ? '9%' : '5%',
            left: isPortrait ? '4%' : '4%',
            right: isPortrait ? '4%' : '4%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: isPortrait ? 18 : 24,
            padding: isPortrait ? '18px 24px' : '14px 26px',
            borderRadius: 24,
            background: 'rgba(9,9,11,0.86)',
            border: `2px solid rgba(255,255,255,0.16)`,
            boxShadow: '0 22px 54px rgba(0,0,0,0.72)',
          }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            <div
              style={{
                fontSize: isPortrait ? 44 : 38,
                fontWeight: 900,
                letterSpacing: '-0.02em',
                background: `linear-gradient(90deg, #FFFFFF 0%, ${accentColor} 65%, ${secondaryColor} 100%)`,
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent',
                lineHeight: 1.05,
                marginBottom: 6,
              }}
            >
              {brandName}
            </div>
            <div
              style={{
                color: '#FAFAFA',
                fontSize: isPortrait ? 34 : 30,
                fontWeight: 900,
                lineHeight: 1.15,
              }}
            >
              {headline}
            </div>
            {teaserText ? (
              <div
                style={{
                  marginTop: 6,
                  color: '#D4D4D8',
                  fontSize: isPortrait ? 22 : 19,
                  fontWeight: 500,
                  lineHeight: 1.25,
                }}
              >
                {teaserText}
              </div>
            ) : null}
          </div>

          <div
            style={{
              width: badgeSize,
              height: badgeSize,
              flexShrink: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              filter: 'drop-shadow(0 12px 24px rgba(0,0,0,0.65))',
            }}
          >
            <ThreeCanvasStage
              width={badgeSize}
              height={badgeSize}
              accentColor={accentColor}
              secondaryColor={secondaryColor}
              cameraZ={6.8}
              buildScene={buildScene}
              fallback={
                <div
                  style={{
                    width: badgeSize * 0.72,
                    height: badgeSize * 0.72,
                    borderRadius: 26,
                    background: `linear-gradient(135deg, ${secondaryColor}, ${accentColor})`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: '#fff',
                    fontSize: Math.round(badgeSize * 0.22),
                    fontWeight: 900,
                  }}
                >
                  {brandName}
                </div>
              }
            />
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  // STANDARD 3D INTRO MODE (no dedicated hero cover photo)
  const validFlashes = (flashFrames || []).filter(Boolean);
  const showFlash = validFlashes.length > 0 && progress < 0.36;
  const flashIdx = showFlash ? Math.floor(frame / 4) % validFlashes.length : 0;
  const flashOpacity = showFlash ? 0.36 : 0.16;
  const stageSize = Math.round(isPortrait ? width * 0.64 : height * 0.56);

  return (
    <AbsoluteFill
      style={{
        opacity: containerOpacity,
        transform: `scale(${exitScale})`,
        background:
          'radial-gradient(circle at 50% 42%, rgba(99,102,241,0.38) 0%, rgba(9,9,11,0.92) 62%, rgba(9,9,11,0.98) 100%)',
        overflow: 'hidden',
        fontFamily: 'Inter, system-ui, -apple-system, sans-serif',
      }}
    >
      {validFlashes.length > 0 && (
        <AbsoluteFill style={{ opacity: flashOpacity, filter: 'blur(4px) saturate(1.25)' }}>
          <Img
            src={resolveAsset(validFlashes[flashIdx])}
            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
          />
        </AbsoluteFill>
      )}

      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(to right, rgba(255,255,255,0.05) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.05) 1px, transparent 1px)`,
          backgroundSize: isPortrait ? '64px 64px' : '72px 72px',
          opacity: 0.45,
        }}
      />

      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: isPortrait ? '36%' : '39%',
          width: stageSize * 1.15,
          height: stageSize * 1.15,
          transform: `translate(-50%, -50%) scale(${0.8 + slam * 0.25})`,
          borderRadius: '9999px',
          background: `radial-gradient(circle, ${secondaryColor}66 0%, ${accentColor}30 42%, transparent 72%)`,
          filter: 'blur(26px)',
        }}
      />

      <AbsoluteFill
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: isPortrait ? 18 : 12,
          padding: isPortrait ? '64px 56px' : '36px 96px',
        }}
      >
        <div
          style={{
            transform: `translateY(${(1 - textIn) * -22}px)`,
            opacity: Math.min(1, textIn * 1.1),
            padding: isPortrait ? '10px 24px' : '7px 20px',
            borderRadius: 9999,
            background: 'rgba(18,18,22,0.82)',
            border: `2px solid ${accentColor}`,
            color: accentColor,
            fontSize: isPortrait ? 24 : 18,
            fontWeight: 800,
            letterSpacing: '0.2em',
            textTransform: 'uppercase',
            boxShadow: `0 0 28px ${accentColor}44`,
          }}
        >
          {tagline}
        </div>

        <div
          style={{
            width: stageSize,
            height: stageSize,
            position: 'relative',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            filter: `drop-shadow(0 24px 48px rgba(0,0,0,0.65))`,
          }}
        >
          <ThreeCanvasStage
            width={stageSize}
            height={stageSize}
            accentColor={accentColor}
            secondaryColor={secondaryColor}
            cameraZ={6.8}
            buildScene={buildScene}
            fallback={
              <div
                style={{
                  width: stageSize * 0.56,
                  height: stageSize * 0.56,
                  borderRadius: 42,
                  background: `linear-gradient(135deg, ${secondaryColor}, ${accentColor})`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: '#fff',
                  fontSize: Math.round(stageSize * 0.17),
                  fontWeight: 900,
                  boxShadow: `0 0 60px ${accentColor}88`,
                }}
              >
                {brandName}
              </div>
            }
          />
        </div>

        <div
          style={{
            transform: `translateY(${(1 - slam) * 32}px) scale(${0.86 + slam * 0.14})`,
            textAlign: 'center',
            lineHeight: 1.0,
          }}
        >
          <span
            style={{
              fontSize: isPortrait ? 112 : 84,
              fontWeight: 900,
              letterSpacing: '-0.03em',
              background: `linear-gradient(90deg, #FFFFFF 0%, ${accentColor} 55%, ${secondaryColor} 100%)`,
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              filter: `drop-shadow(0 10px 26px rgba(0,0,0,0.72))`,
            }}
          >
            {brandName}
          </span>
        </div>

        <div
          style={{
            transform: `translateY(${(1 - textIn) * 24}px)`,
            opacity: textIn,
            maxWidth: isPortrait ? '92%' : '76%',
            padding: isPortrait ? '14px 28px' : '10px 26px',
            borderRadius: 18,
            background: 'rgba(18,18,22,0.78)',
            border: '1px solid rgba(255,255,255,0.16)',
            textAlign: 'center',
            boxShadow: '0 16px 40px rgba(0,0,0,0.55)',
          }}
        >
          <div
            style={{
              color: '#FAFAFA',
              fontSize: isPortrait ? 40 : 32,
              fontWeight: 900,
              letterSpacing: '-0.01em',
              lineHeight: 1.15,
            }}
          >
            {headline}
          </div>
          {teaserText ? (
            <div
              style={{
                marginTop: 6,
                color: '#D4D4D8',
                fontSize: isPortrait ? 24 : 20,
                fontWeight: 500,
                lineHeight: 1.25,
              }}
            >
              {teaserText}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
