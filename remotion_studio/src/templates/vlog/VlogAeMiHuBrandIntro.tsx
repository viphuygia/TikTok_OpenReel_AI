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
 * Uses deterministic Three.js WebGL `mihu_emblem` + flash montage + kinetic wordmark.
 */
export const VlogAeMiHuBrandIntro: React.FC<VlogAeMiHuBrandIntroProps> = ({
  brandName = 'MiHu',
  headline = 'PLOT TWIST!',
  teaserText = '',
  tagline = 'ORIGINAL · 3D STUDIO',
  flashFrames = [],
  accentColor = '#10B981',
  secondaryColor = '#6366F1',
  aspectRatio = '16:9',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isPortrait = aspectRatio === '9:16' || height > width;

  const progress = durationInFrames > 1 ? frame / (durationInFrames - 1) : 0;
  const slam = spring({ frame: Math.max(0, frame - 3), fps, config: { damping: 12, stiffness: 170 } });
  const textIn = spring({ frame: Math.max(0, frame - 14), fps, config: { damping: 14, stiffness: 165 } });
  const exitT = interpolate(frame, [Math.max(10, durationInFrames - 12), durationInFrames - 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const containerOpacity = interpolate(exitT, [0, 1], [1, 0]);
  const exitScale = interpolate(exitT, [0, 1], [1, 1.12]);

  // Rapid flash montage frame cycling in first 36% of intro
  const validFlashes = (flashFrames || []).filter(Boolean);
  const showFlash = validFlashes.length > 0 && progress < 0.36;
  const flashIdx = showFlash ? Math.floor(frame / 4) % validFlashes.length : 0;
  const flashOpacity = showFlash ? 0.36 : 0.16;

  const buildScene = useCallback(
    ({ root, accentColor: ac, secondaryColor: sc }: { root: any; accentColor: string; secondaryColor: string }) =>
      buildModel3DScene('mihu_emblem', { root, accentColor: ac, secondaryColor: sc }),
    []
  );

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
      {/* Optional Flash Montage Backdrop */}
      {validFlashes.length > 0 && (
        <AbsoluteFill style={{ opacity: flashOpacity, filter: 'blur(4px) saturate(1.25)' }}>
          <Img
            src={resolveAsset(validFlashes[flashIdx])}
            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
          />
        </AbsoluteFill>
      )}

      {/* Subtle cyber grid */}
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(to right, rgba(255,255,255,0.05) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.05) 1px, transparent 1px)`,
          backgroundSize: isPortrait ? '64px 64px' : '72px 72px',
          opacity: 0.45,
        }}
      />

      {/* Glow halos */}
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

      {/* Main Centered Stack */}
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
        {/* Top pill tag */}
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

        {/* Three.js 3D MiHu Emblem */}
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

        {/* Brand Wordmark */}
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

        {/* Video Headline */}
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
