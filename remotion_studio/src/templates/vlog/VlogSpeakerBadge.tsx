import React from 'react';
import { AbsoluteFill, Easing, Img, OffthreadVideo, interpolate, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { SharedLottieSticker, resolveLottieStem } from '../../components/SharedLottieSticker';
import { VlogSpeakerBadgeProps } from './types';
import { VlogReactionSticker } from './VlogReactionSticker';

loadProjectFonts();

export const VlogSpeakerBadge: React.FC<VlogSpeakerBadgeProps> = ({
  name = 'Người A',
  emoji = '🎙️',
  lottieStem: lottieStemProp = '',
  customStickerSrc = '',
  customStickerVideoSrc = '',
  customStickerEffect = 'wiggle',
  badgeStyle = 'arrow_handdrawn',
  side = 'left',
  accentColor = '#F59E0B',
  leadSec = 0.16,
  motion = 'reaction',
  reactionSticker,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames, width, height, fps } = useVideoConfig();
  const isLandscape = width > height;
  const isRight = side === 'right';

  // Seamless periodic cycle so looping at any window duration never jumps
  const phase = (frame / Math.max(1, durationInFrames)) * Math.PI * 2;
  const bobY = Math.sin(phase) * 5.5;
  const pulse = 1 + 0.05 * Math.sin(phase * 2);
  const tiltDeg = (isRight ? 4 : -4) + Math.sin(phase) * 2.5;
  const lottieStem = lottieStemProp.trim() || resolveLottieStem(emoji, `${emoji} ${name}`);
  const customSrc = String(customStickerSrc || '').trim().replace(/^\/+/, '');
  const customVideoSrc = String(customStickerVideoSrc || '').trim().replace(/^\/+/, '');
  const effKind = String(customStickerEffect || 'wiggle').trim().toLowerCase();
  const wiggleDeg = Math.sin(phase * 3) * 7.5;
  const wiggleScale = 1 + 0.045 * Math.sin(phase * 2);

  const customEffectMotion = (size: number): { transform: string; origin: string; showTape: boolean } => {
    if (effKind === 'bounce_squash') {
      const b = Math.abs(Math.sin(phase * 2));
      const ty = -b * size * 0.14;
      const sx = b < 0.18 ? 1.09 : 0.96 + b * 0.05;
      const sy = b < 0.18 ? 0.9 : 1.04 - b * 0.04;
      return { transform: `translateY(${ty.toFixed(1)}px) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`, origin: 'center bottom', showTape: false };
    }
    if (effKind === 'talk_bob') {
      const ty = -Math.abs(Math.sin(phase * 4)) * size * 0.07;
      const rot = Math.sin(phase * 3) * 4.5;
      const sc = 1 + 0.03 * Math.sin(phase * 4);
      return { transform: `translateY(${ty.toFixed(1)}px) rotate(${rot.toFixed(2)}deg) scale(${sc.toFixed(3)})`, origin: 'center bottom', showTape: false };
    }
    if (effKind === 'float_sway') {
      const ty = Math.sin(phase) * size * 0.08;
      const rot = Math.cos(phase) * 3.5;
      const sc = 1 + 0.025 * Math.sin(phase);
      return { transform: `translateY(${ty.toFixed(1)}px) rotate(${rot.toFixed(2)}deg) scale(${sc.toFixed(3)})`, origin: 'center center', showTape: false };
    }
    if (effKind === 'pop_shake') {
      const burst = Math.max(0, Math.sin(phase * 2));
      const rot = Math.sin(phase * 8) * (4 + burst * 9);
      const sc = 1 + burst * 0.12;
      return { transform: `rotate(${rot.toFixed(2)}deg) scale(${sc.toFixed(3)})`, origin: 'center center', showTape: false };
    }
    if (effKind === 'tape_scrapbook') {
      const rot = (isRight ? 3 : -3) + Math.sin(phase) * 2.5;
      return { transform: `rotate(${rot.toFixed(2)}deg) scale(1.01)`, origin: 'center top', showTape: true };
    }
    return {
      transform: `rotate(${wiggleDeg.toFixed(2)}deg) scale(${wiggleScale.toFixed(3)})`,
      origin: 'center bottom',
      showTape: false,
    };
  };

  const renderSpeakerVisual = (size: number) => {
    if (customSrc && customSrc.toLowerCase().endsWith('.json')) {
      return <SharedLottieSticker stem={customSrc} size={size} startFrame={0} />;
    }
    if (customVideoSrc) {
      return (
        <div
          style={{
            width: size,
            height: size,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            filter: 'drop-shadow(0 4px 10px rgba(0,0,0,0.58))',
          }}
        >
          <OffthreadVideo
            transparent
            src={staticFile(customVideoSrc)}
            muted
            style={{ width: '100%', height: '100%', objectFit: 'contain' }}
          />
        </div>
      );
    }
    if (customSrc) {
      const fx = customEffectMotion(size);
      return (
        <div
          style={{
            position: 'relative',
            width: size,
            height: size,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            transform: fx.transform,
            transformOrigin: fx.origin,
          }}
        >
          {fx.showTape && (
            <div
              style={{
                position: 'absolute',
                top: Math.max(-4, -Math.round(size * 0.05)),
                left: '50%',
                width: Math.round(size * 0.44),
                height: Math.max(10, Math.round(size * 0.16)),
                transform: 'translateX(-50%) rotate(-4deg)',
                background: 'rgba(253, 230, 138, 0.78)',
                border: '1px solid rgba(245, 158, 11, 0.55)',
                boxShadow: '0 2px 5px rgba(0,0,0,0.3)',
                borderRadius: 3,
                zIndex: 2,
                pointerEvents: 'none',
              }}
            />
          )}
          <Img
            src={staticFile(customSrc)}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'contain',
              filter: 'drop-shadow(0 4px 10px rgba(0,0,0,0.58))',
            }}
          />
        </div>
      );
    }
    return <SharedLottieSticker stem={lottieStem} size={size} startFrame={0} />;
  };

  const safeStyle =
    badgeStyle === 'comic_dots' || badgeStyle === 'peek_edge' ? badgeStyle : 'arrow_handdrawn';

  const bars = [0, 1, 2].map((bi) => 0.4 + 0.6 * (0.5 + 0.5 * Math.sin(phase * 3 + bi * 1.45)));

  const stickerSize = isLandscape ? 128 : 112;

  // Keep cleanly above 2-line bilingual subtitles and clear TikTok right action bar on 9:16
  const anchorStyle: React.CSSProperties = isRight
    ? {
        bottom: isLandscape ? 132 : 620,
        right: isLandscape ? 48 : 118,
      }
    : {
        bottom: isLandscape ? 132 : 620,
        left: isLandscape ? 48 : 32,
      };

  const labelStyle: React.CSSProperties = {
    fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
    fontWeight: 900,
    fontSize: isLandscape ? 25 : 22,
    lineHeight: 1.05,
    color: '#FFFFFF',
    letterSpacing: 0.3,
    whiteSpace: 'nowrap',
    WebkitTextStroke: `${isLandscape ? 4.5 : 4}px rgba(10, 14, 24, 0.92)`,
    paintOrder: 'stroke fill',
    textShadow: `0 3px 10px rgba(0,0,0,0.85), 0 0 12px ${accentColor}88`,
  };

  const safeName = String(name || '').trim();
  const nameLen = safeName.length;

  if (badgeStyle === 'speaker_turn') {
    const size = Math.round(Math.min(width, height) * (isLandscape ? 0.19 : 0.18));
    const turnFontSize = Math.round(
      size * (nameLen > 12 ? 0.19 : nameLen > 9 ? 0.22 : 0.25)
    );
    const fadeF = Math.min(6, Math.max(3, Math.round(fps * 0.18)));
    const fadeOutStart = Math.max(fadeF + 1, durationInFrames - fadeF);
    const turnIn = interpolate(frame, [0, fadeF], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const turnOut = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const turnAlpha = turnIn * turnOut;
    const turnScale = interpolate(turnIn, [0, 1], [0.86, 1]);
    return (
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div style={{
          position: 'absolute', bottom: isLandscape ? '18%' : '30%',
          [isRight ? 'right' : 'left']: isRight && !isLandscape ? '12%' : '3.5%',
          display: 'flex', alignItems: 'center', flexDirection: isRight ? 'row-reverse' : 'row',
          gap: 4,
          opacity: turnAlpha,
          transform: `scale(${turnScale.toFixed(3)})`,
          transformOrigin: isRight ? 'right center' : 'left center',
        }}>
          <div style={{ filter: 'drop-shadow(0 4px 8px #14121acc)' }}>
            {renderSpeakerVisual(size)}
          </div>
          <svg width={size * 0.24} height={size * 0.20} viewBox="0 0 32 24" fill="none" aria-hidden="true"
            style={{ transform: isRight ? 'scaleX(-1)' : undefined, filter: 'drop-shadow(0 1px 2px #16131c)', flexShrink: 0 }}>
            <path d="M29 5 Q21 3 5 15 M10 6 L4 16 L16 17" stroke={accentColor} strokeWidth="2.8"
              strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: isRight ? 'flex-end' : 'flex-start',
            gap: 3,
            maxWidth: width * (isLandscape ? 0.24 : 0.30),
          }}>
            <span style={{
              ...labelStyle,
              fontSize: turnFontSize,
              color: accentColor,
              maxWidth: '100%',
              whiteSpace: 'normal',
              textAlign: isRight ? 'right' : 'left',
              wordBreak: 'break-word',
              lineHeight: 1.06,
            }}>
              {safeName || name}
            </span>
            <div style={{
              display: 'inline-flex',
              alignItems: 'flex-end',
              gap: 2.5,
              height: isLandscape ? 12 : 10,
              width: 18,
              justifyContent: isRight ? 'flex-end' : 'flex-start',
              filter: 'drop-shadow(0 1px 3px rgba(0,0,0,0.85))',
            }}>
              {bars.map((val, bi) => (
                <div
                  key={bi}
                  style={{
                    width: 4,
                    height: `${Math.round(35 + val * 65)}%`,
                    borderRadius: 99,
                    background: `linear-gradient(180deg, #FFFFFF, ${accentColor})`,
                  }}
                />
              ))}
            </div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (badgeStyle === 'speaker_pop_moments') {
    const size = Math.round(Math.min(width, height) * (isLandscape ? 0.34 : 0.32));
    const popFontSize = Math.round(
      size * (nameLen > 12 ? 0.125 : nameLen > 9 ? 0.135 : 0.145)
    );
    const direction = isRight ? 1 : -1;
    const introFrames = Math.max(3, Math.round(leadSec * fps));
    const outroFrames = Math.max(4, Math.round(0.23 * fps));
    const clamp = { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' } as const;
    const into = interpolate(frame, [0, introFrames], [0, 1], {
      ...clamp, easing: Easing.out(Easing.cubic),
    });
    const exit = interpolate(frame, [durationInFrames - outroFrames - 1, durationInFrames - 1], [0, 1], {
      ...clamp, easing: Easing.in(Easing.quad),
    });
    const overshoot = motion === 'reaction' ? 1.10 : 1.18;
    const hit = interpolate(frame, [0, introFrames, introFrames + 3, introFrames + 10], [0.8, 0.95, overshoot, 1], clamp);
    const bounce = interpolate(frame, [0, introFrames, introFrames + 5, introFrames + 11], [0, 1, -0.18, 0], clamp);
    const slide = direction * size * ((1 - into + exit) * 1.24 - bounce * 0.17);
    const lift = size * (0.25 * (1 - into) - 0.13 * bounce + 0.11 * exit);
    const angle = direction * (isRight ? 17 : 11) * (1 - into + exit - bounce * 0.35);
    const accentOpacity = interpolate(frame, [0, introFrames, introFrames + 8], [0, 0.8, 0], clamp);
    return (
      <AbsoluteFill style={{ pointerEvents: 'none', overflow: 'hidden' }}>
        <div style={{
          position: 'absolute', [isRight ? 'right' : 'left']: -size * 0.23,
          top: isRight && !isLandscape ? '30%' : '43%', width: size,
          transform: `translate(${slide}px, calc(-50% + ${lift}px)) rotate(${angle}deg) scale(${hit})`,
          opacity: 1 - exit,
        }}>
          <div style={{ position: 'absolute', inset: 0, opacity: accentOpacity, pointerEvents: 'none',
            transform: isRight ? 'scaleX(-1)' : undefined }}>
            <svg width={size + 25} height={size} viewBox="0 0 145 120" fill="none" aria-hidden="true">
              <path d="M115 26l17-13m-9 31 18-5m-18 22 16 3" stroke={accentColor} strokeWidth="5" strokeLinecap="round" />
            </svg>
          </div>
          <div style={{ filter: 'drop-shadow(0 5px 9px rgba(0,0,0,0.65))' }}>
            {renderSpeakerVisual(size)}
          </div>
          <span style={{
            ...labelStyle,
            position: 'absolute',
            top: '86%',
            [isRight ? 'right' : 'left']: '35%',
            fontSize: popFontSize,
            color: accentColor,
            maxWidth: width * (isLandscape ? 0.30 : 0.36),
            whiteSpace: 'normal',
            textAlign: isRight ? 'right' : 'left',
            wordBreak: 'break-word',
            lineHeight: 1.08,
          }}>
            {safeName || name}
          </span>
          {reactionSticker && (
            <div style={{
              position: 'absolute', top: '16%', [isRight ? 'left' : 'right']: '-7%',
              transform: `translateY(${-bounce * size * 0.10}px) rotate(${direction * (8 + bounce * 18)}deg)`,
              opacity: into, filter: 'drop-shadow(0 3px 4px #18121b99)',
            }}>
              <VlogReactionSticker kind={reactionSticker} size={Math.round(size * 0.36)} />
            </div>
          )}
        </div>
      </AbsoluteFill>
    );
  }

  if (safeStyle === 'peek_edge') {
    const peekSize = isLandscape ? 90 : 78;
    const edgeOffset = isLandscape ? 20 : 12;
    const peekAnchor: React.CSSProperties = isRight
      ? { bottom: isLandscape ? 150 : 620, right: edgeOffset }
      : { bottom: isLandscape ? 150 : 620, left: edgeOffset };
    const peekSlideX = (isRight ? -1 : 1) * (4 + Math.sin(phase) * 5);

    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...peekAnchor,
            transform: `translateX(${peekSlideX}px) translateY(${bobY * 0.6}px)`,
            display: 'flex',
            flexDirection: 'column',
            alignItems: isRight ? 'flex-end' : 'flex-start',
            gap: 2,
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              flexDirection: isRight ? 'row-reverse' : 'row',
              gap: 6,
              transform: `rotate(${isRight ? 4 : -4}deg)`,
            }}
          >
            <span style={labelStyle}>{name}</span>
            <svg width="24" height="22" viewBox="0 0 24 22" fill="none" style={{ filter: 'drop-shadow(0 2px 4px rgba(0,0,0,0.8))' }}>
              <path
                d={isRight ? 'M20 4 C14 4, 10 10, 9 18 M5 13 L9 19 L14 14' : 'M4 4 C10 4, 14 10, 15 18 M10 14 L15 19 L19 13'}
                stroke={accentColor}
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div
            style={{
              width: peekSize,
              height: peekSize,
              transform: `scale(${pulse})`,
              filter: `drop-shadow(0 6px 14px rgba(0,0,0,0.65)) drop-shadow(0 0 12px ${accentColor}77)`,
            }}
          >
            {renderSpeakerVisual(peekSize)}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (safeStyle === 'comic_dots') {
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...anchorStyle,
            transform: `translateY(${bobY}px) scale(${pulse})`,
            display: 'flex',
            flexDirection: isRight ? 'row-reverse' : 'row',
            alignItems: 'center',
            gap: isLandscape ? 10 : 8,
          }}
        >
          <div
            style={{
              width: stickerSize,
              height: stickerSize,
              flexShrink: 0,
              filter: `drop-shadow(0 6px 14px rgba(0,0,0,0.65)) drop-shadow(0 0 12px ${accentColor}66)`,
            }}
          >
            {renderSpeakerVisual(stickerSize)}
          </div>
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: isRight ? 'flex-end' : 'flex-start',
              gap: 4,
            }}
          >
            <span style={labelStyle}>{name}</span>
            <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              {bars.map((val, bi) => (
                <div
                  key={bi}
                  style={{
                    width: isLandscape ? 8 : 7,
                    height: isLandscape ? 8 : 7,
                    borderRadius: 999,
                    backgroundColor: accentColor,
                    transform: `scale(${0.65 + val * 0.55})`,
                    boxShadow: '0 2px 6px rgba(0,0,0,0.75)',
                  }}
                />
              ))}
            </div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  // Default: 'arrow_handdrawn' (Frameless Lottie Sticker + tilted hand-written name + curved SVG hand-drawn arrow)
  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          ...anchorStyle,
          transform: `translateY(${bobY}px)`,
          display: 'flex',
          flexDirection: 'column',
          alignItems: isRight ? 'flex-end' : 'flex-start',
          gap: 2,
        }}
      >
        <div
          style={{
            display: 'flex',
            flexDirection: isRight ? 'row-reverse' : 'row',
            alignItems: 'flex-end',
            gap: 4,
            marginBottom: -4,
            transform: `rotate(${isRight ? 4 : -4}deg)`,
          }}
        >
          <span style={labelStyle}>{name}</span>
          <svg
            width={isLandscape ? 30 : 26}
            height={isLandscape ? 26 : 22}
            viewBox="0 0 32 28"
            fill="none"
            style={{ filter: 'drop-shadow(0 2px 5px rgba(0,0,0,0.85))' }}
          >
            <path
              d={
                isRight
                  ? 'M28 5 C19 4, 13 11, 11 23 M6 17 L11 24 L17 18'
                  : 'M4 5 C13 4, 19 11, 21 23 M15 18 L21 24 L26 17'
              }
              stroke={accentColor}
              strokeWidth="3.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>

        <div
          style={{
            width: stickerSize,
            height: stickerSize,
            transform: `scale(${pulse}) rotate(${tiltDeg * 0.4}deg)`,
            filter: `drop-shadow(0 8px 16px rgba(0,0,0,0.68)) drop-shadow(0 0 14px ${accentColor}77)`,
          }}
        >
          {renderSpeakerVisual(stickerSize)}
        </div>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            paddingLeft: isRight ? 0 : 12,
            paddingRight: isRight ? 12 : 0,
            marginTop: -2,
          }}
        >
          {bars.map((val, bi) => (
            <div
              key={bi}
              style={{
                width: 6,
                height: 6,
                borderRadius: 999,
                backgroundColor: accentColor,
                opacity: 0.55 + val * 0.45,
                boxShadow: '0 2px 5px rgba(0,0,0,0.8)',
              }}
            />
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};
