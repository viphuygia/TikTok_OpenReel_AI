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
import { buildModel3DScene, Model3DId } from '../../three/ModelLibrary3D';
import { VlogAe3DPropBadgeProps } from './types';

function resolveAsset(src?: string): string {
  if (!src) return '';
  if (/^(https?:|data:|blob:)/.test(src)) return src;
  return staticFile(src);
}

/**
 * Transparent alpha 3D animated prop / mascot badge powered by Three.js.
 * Renders cleanly into `.webm` (yuva420p) for longform AND inline inside TikTokComposition.
 * Supports optional `externalModelImgSrc` to showcase PNG cutouts from external 3D projects.
 */
export const VlogAe3DPropBadge: React.FC<VlogAe3DPropBadgeProps> = ({
  modelId = 'plot_twist_bolt',
  label = 'PLOT TWIST!',
  sublabel = '3D FX',
  position = 'top-right',
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
  externalModelImgSrc = '',
  aspectRatio = '16:9',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isPortrait = aspectRatio === '9:16' || height > width;

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 190, mass: 0.72 } });
  const exitT = interpolate(frame, [Math.max(8, durationInFrames - 9), durationInFrames - 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const opacity = interpolate(exitT, [0, 1], [1, 0]);
  const scale = interpolate(exitT, [0, 1], [enter, 0.72]);

  const buildScene = useCallback(
    ({ root, accentColor: ac, secondaryColor: sc }: { root: any; accentColor: string; secondaryColor: string }) =>
      buildModel3DScene(modelId as Model3DId, { root, accentColor: ac, secondaryColor: sc }),
    [modelId]
  );

  const stageSize = Math.round(isPortrait ? width * 0.34 : height * 0.34);

  const posStyle: React.CSSProperties =
    position === 'top-left'
      ? { top: isPortrait ? 132 : 52, left: isPortrait ? 34 : 52 }
      : position === 'center-right'
      ? { top: isPortrait ? '36%' : '30%', right: isPortrait ? 24 : 52 }
      : position === 'center-left'
      ? { top: isPortrait ? '36%' : '30%', left: isPortrait ? 24 : 52 }
      : position === 'bottom-right'
      ? { bottom: isPortrait ? 340 : 120, right: isPortrait ? 28 : 56 }
      : { top: isPortrait ? 132 : 52, right: isPortrait ? 34 : 52 };

  return (
    <AbsoluteFill
      style={{
        background: 'transparent',
        pointerEvents: 'none',
        fontFamily: 'Inter, system-ui, -apple-system, sans-serif',
      }}
    >
      <div
        style={{
          position: 'absolute',
          ...posStyle,
          opacity,
          transform: `scale(${scale})`,
          transformOrigin: 'center center',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: isPortrait ? 8 : 6,
          width: stageSize,
        }}
      >
        {/* 3D Canvas or External Model Sprite */}
        <div
          style={{
            width: stageSize,
            height: stageSize,
            borderRadius: '9999px',
            background: `radial-gradient(circle, ${secondaryColor}28 0%, ${accentColor}16 48%, transparent 74%)`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            filter: 'drop-shadow(0 18px 28px rgba(0,0,0,0.58))',
          }}
        >
          {externalModelImgSrc ? (
            <Img
              src={resolveAsset(externalModelImgSrc)}
              style={{
                width: '92%',
                height: '92%',
                objectFit: 'contain',
                transform: `translateY(${Math.sin(frame / 4.5) * 8}px) rotate(${Math.sin(frame / 7) * 4}deg)`,
              }}
            />
          ) : (
            <ThreeCanvasStage
              width={stageSize}
              height={stageSize}
              accentColor={accentColor}
              secondaryColor={secondaryColor}
              cameraZ={5.2}
              buildScene={buildScene}
              fallback={
                <div
                  style={{
                    width: stageSize * 0.62,
                    height: stageSize * 0.62,
                    borderRadius: '9999px',
                    background: `linear-gradient(135deg, ${accentColor}, ${secondaryColor})`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: Math.round(stageSize * 0.25),
                    color: '#09090b',
                    fontWeight: 900,
                  }}
                >
                  ★
                </div>
              }
            />
          )}
        </div>

        {/* Floating label pill */}
        {label ? (
          <div
            style={{
              padding: isPortrait ? '8px 18px' : '6px 16px',
              borderRadius: 9999,
              background: 'rgba(9,9,11,0.88)',
              border: `2px solid ${accentColor}`,
              boxShadow: `0 10px 26px rgba(0,0,0,0.55), 0 0 20px ${accentColor}40`,
              textAlign: 'center',
              maxWidth: stageSize * 1.15,
            }}
          >
            {sublabel ? (
              <div
                style={{
                  fontSize: isPortrait ? 13 : 11,
                  fontWeight: 800,
                  letterSpacing: '0.16em',
                  color: secondaryColor,
                  textTransform: 'uppercase',
                  lineHeight: 1.1,
                }}
              >
                {sublabel}
              </div>
            ) : null}
            <div
              style={{
                fontSize: isPortrait ? 24 : 20,
                fontWeight: 900,
                color: '#FAFAFA',
                lineHeight: 1.15,
                whiteSpace: 'nowrap',
              }}
            >
              {label}
            </div>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
