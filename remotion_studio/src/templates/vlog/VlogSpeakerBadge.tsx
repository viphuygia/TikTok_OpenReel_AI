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
              filter:
                'drop-shadow(2.5px 0 0 #FFFFFF) drop-shadow(-2.5px 0 0 #FFFFFF) drop-shadow(0 2.5px 0 #FFFFFF) drop-shadow(0 -2.5px 0 #FFFFFF) drop-shadow(0 6px 12px rgba(0,0,0,0.58))',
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

  if (badgeStyle === 'voice_island') {
    const islandH = isLandscape ? 80 : 68;
    const visualSz = isLandscape ? 160 : 122;
    const fadeF = Math.min(6, Math.max(3, Math.round(fps * 0.16)));
    const fadeOutStart = Math.max(fadeF + 1, durationInFrames - fadeF);
    const enterP = interpolate(frame, [0, fadeF], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
    const exitP = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const alpha = enterP * exitP;
    const slideX = interpolate(enterP, [0, 1], [isRight ? 44 : -44, 0]);
    const eqBars = [0, 1, 2, 3, 4].map((bi) => 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(phase * 3.5 + bi * 1.15)));
    const islandFont = Math.round(isLandscape ? (nameLen > 12 ? 23 : 27) : (nameLen > 12 ? 19 : 22));
    return (
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? '17%' : '29%',
            [isRight ? 'right' : 'left']: isRight && !isLandscape ? '11%' : '3.5%',
            display: 'flex',
            alignItems: 'center',
            flexDirection: isRight ? 'row-reverse' : 'row',
            opacity: alpha,
            transform: `translateX(${slideX.toFixed(1)}px) scale(${interpolate(enterP, [0, 1], [0.9, 1]).toFixed(3)})`,
            transformOrigin: isRight ? 'right center' : 'left center',
            overflow: 'visible',
          }}
        >
          <div
            style={{
              height: islandH,
              display: 'flex',
              alignItems: 'center',
              flexDirection: isRight ? 'row-reverse' : 'row',
              gap: 12,
              paddingLeft: isRight ? 22 : Math.round(visualSz * 0.76),
              paddingRight: isRight ? Math.round(visualSz * 0.76) : 22,
              borderRadius: 999,
              background: 'rgba(10, 14, 24, 0.78)',
              border: `1.5px solid ${accentColor}`,
              boxShadow: `0 12px 28px rgba(0,0,0,0.48), 0 0 14px ${accentColor}3A`,
              backdropFilter: 'blur(12px)',
              position: 'relative',
              overflow: 'visible',
            }}
          >
            <div
              style={{
                position: 'absolute',
                [isRight ? 'right' : 'left']: -Math.round(visualSz * 0.20),
                bottom: -6,
                width: visualSz,
                height: visualSz,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                overflow: 'visible',
                filter: 'drop-shadow(0 6px 12px rgba(0,0,0,0.68))',
              }}
            >
              {renderSpeakerVisual(visualSz)}
            </div>
            <span
              style={{
                fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
                fontWeight: 800,
                fontSize: islandFont,
                color: '#FFFFFF',
                whiteSpace: 'nowrap',
                maxWidth: isLandscape ? 280 : 210,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                letterSpacing: 0.2,
              }}
            >
              {safeName || name}
            </span>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 3, height: isLandscape ? 28 : 24, flexShrink: 0 }}>
              {eqBars.map((val, bi) => (
                <div
                  key={bi}
                  style={{
                    width: isLandscape ? 4.5 : 3.5,
                    height: `${Math.round(28 + val * 72)}%`,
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

  if (badgeStyle === 'avatar_dock') {
    const faceSz = isLandscape ? 88 : 74;
    const fadeF = Math.min(6, Math.max(3, Math.round(fps * 0.14)));
    const fadeOutStart = Math.max(fadeF + 1, durationInFrames - fadeF);
    const enterP = interpolate(frame, [0, fadeF], [0, 1], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
      easing: Easing.out(Easing.back(1.2)),
    });
    const exitP = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    const alpha = Math.min(1, enterP * 1.1) * exitP;
    const speakScale = 1.04 + 0.04 * (0.5 + 0.5 * Math.sin(phase * 4));
    const miniBars = [0, 1, 2].map((bi) => 0.3 + 0.7 * (0.5 + 0.5 * Math.sin(phase * 4.5 + bi * 1.4)));
    return (
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? '15%' : '26%',
            [isRight ? 'right' : 'left']: isRight && !isLandscape ? '10%' : '3.5%',
            display: 'flex',
            alignItems: 'center',
            flexDirection: isRight ? 'row-reverse' : 'row',
            gap: 10,
            padding: '7px 14px 7px 9px',
            borderRadius: 999,
            background: 'rgba(10, 14, 24, 0.72)',
            border: `1.5px solid ${accentColor}CC`,
            backdropFilter: 'blur(14px)',
            boxShadow: `0 10px 26px rgba(0,0,0,0.46), 0 0 18px ${accentColor}38`,
            opacity: alpha,
            transform: `translateY(${interpolate(enterP, [0, 1], [16, 0]).toFixed(1)}px) scale(${interpolate(enterP, [0, 1], [0.9, 1]).toFixed(3)})`,
            transformOrigin: isRight ? 'right bottom' : 'left bottom',
          }}
        >
          <div
            style={{
              width: faceSz,
              height: faceSz,
              borderRadius: '50%',
              border: `2.5px solid ${accentColor}`,
              background: 'rgba(15, 23, 42, 0.9)',
              boxShadow: `0 0 14px ${accentColor}80`,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              overflow: 'hidden',
              flexShrink: 0,
              transform: `scale(${speakScale.toFixed(3)})`,
            }}
          >
            {renderSpeakerVisual(Math.round(faceSz * 1.06))}
          </div>
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: isRight ? 'flex-end' : 'flex-start',
              gap: 4,
            }}
          >
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 20 : 17,
                lineHeight: 1.05,
                color: '#FFFFFF',
                whiteSpace: 'nowrap',
                maxWidth: isLandscape ? 200 : 155,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {safeName || name}
            </span>
            <div style={{ display: 'inline-flex', alignItems: 'flex-end', gap: 2.5, height: isLandscape ? 14 : 12 }}>
              {miniBars.map((val, bi) => (
                <div
                  key={bi}
                  style={{
                    width: 3.5,
                    height: `${Math.round(30 + val * 70)}%`,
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

  if (badgeStyle === 'discord_ring') {
    const ringSz = isLandscape ? 152 : 126;
    const visualSz = isLandscape ? 176 : 145;
    const fadeF = Math.min(6, Math.max(3, Math.round(fps * 0.16)));
    const fadeOutStart = Math.max(fadeF + 1, durationInFrames - fadeF);
    const enterP = interpolate(frame, [0, fadeF], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.back(1.3)) });
    const exitP = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const alpha = enterP * exitP;
    const speakPulse = 0.5 + 0.5 * Math.sin(phase * 4);
    const ringScale = 1 + speakPulse * 0.12;
    const ringGlow = 10 + speakPulse * 14;
    return (
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? '17%' : '29%',
            [isRight ? 'right' : 'left']: isRight && !isLandscape ? '11%' : '4%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 6,
            opacity: alpha,
            transform: `scale(${interpolate(enterP, [0, 1], [0.78, 1]).toFixed(3)})`,
            overflow: 'visible',
          }}
        >
          <div style={{ position: 'relative', width: ringSz, height: ringSz, display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'visible' }}>
            <div
              style={{
                position: 'absolute',
                inset: 0,
                borderRadius: '50%',
                border: `4px solid ${accentColor}`,
                background: `radial-gradient(circle, ${accentColor}33 0%, rgba(10,14,24,0.82) 72%)`,
                transform: `scale(${ringScale.toFixed(3)})`,
                boxShadow: `0 0 ${Math.round(ringGlow)}px ${accentColor}CC, inset 0 0 12px ${accentColor}55`,
              }}
            />
            <div
              style={{
                position: 'relative',
                zIndex: 2,
                transform: `translateY(${(-2 + bobY * 0.4).toFixed(1)}px)`,
                overflow: 'visible',
                filter: 'drop-shadow(0 6px 10px rgba(0,0,0,0.62))',
              }}
            >
              {renderSpeakerVisual(visualSz)}
            </div>
          </div>
          <div
            style={{
              padding: '3px 12px',
              borderRadius: 999,
              background: 'rgba(10, 14, 24, 0.9)',
              border: `1.5px solid ${accentColor}`,
              fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
              fontWeight: 800,
              fontSize: isLandscape ? 16 : 14,
              color: '#FFFFFF',
              whiteSpace: 'nowrap',
              boxShadow: '0 4px 12px rgba(0,0,0,0.48)',
            }}
          >
            {safeName || name}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (badgeStyle === 'cutout_pop_card') {
    const size = Math.round(Math.min(width, height) * (isLandscape ? 0.22 : 0.21));
    const fadeF = Math.min(7, Math.max(3, Math.round(fps * 0.16)));
    const fadeOutStart = Math.max(fadeF + 1, durationInFrames - fadeF);
    const popP = interpolate(frame, [0, fadeF], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.back(1.5)) });
    const exitP = interpolate(frame, [fadeOutStart, durationInFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const alpha = Math.min(1, popP * 1.15) * exitP;
    const tagTxt = motion === 'punchline' ? 'GẮT!' : motion === 'comeback' ? 'CÀ KHỊA!' : 'ỐP LA!';
    const rot = isRight ? 4 : -4;
    return (
      <AbsoluteFill style={{ pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            bottom: isLandscape ? '18%' : '29%',
            [isRight ? 'right' : 'left']: isRight && !isLandscape ? '11%' : '3.5%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: isRight ? 'flex-end' : 'flex-start',
            opacity: alpha,
            transform: `translateY(${interpolate(popP, [0, 1], [44, 0]).toFixed(1)}px) scale(${interpolate(popP, [0, 1], [0.65, 1]).toFixed(3)}) rotate(${rot}deg)`,
            transformOrigin: isRight ? 'right bottom' : 'left bottom',
            overflow: 'visible',
          }}
        >
          <div style={{ position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'visible' }}>
            <div
              style={{
                position: 'absolute',
                width: Math.round(size * 0.92),
                height: Math.round(size * 0.92),
                borderRadius: 22,
                background: `linear-gradient(135deg, ${accentColor} 0%, #FACC15 100%)`,
                border: '3px solid #0F172A',
                transform: `rotate(${isRight ? -8 : 8}deg)`,
                boxShadow: '6px 6px 0 #0F172A, 0 18px 34px rgba(0,0,0,0.48)',
              }}
            />
            <div
              style={{
                position: 'relative',
                zIndex: 2,
                filter: 'drop-shadow(0 0 0 #FFFFFF) drop-shadow(3px 0 0 #FFFFFF) drop-shadow(-3px 0 0 #FFFFFF) drop-shadow(0 3px 0 #FFFFFF) drop-shadow(0 -3px 0 #FFFFFF) drop-shadow(0 6px 12px rgba(0,0,0,0.5))',
                overflow: 'visible',
              }}
            >
              {renderSpeakerVisual(size)}
            </div>
            <div
              style={{
                position: 'absolute',
                top: -10,
                [isRight ? 'left' : 'right']: -14,
                zIndex: 3,
                padding: '3px 10px',
                borderRadius: 8,
                background: '#DC2626',
                color: '#FFFFFF',
                border: '2.5px solid #0F172A',
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 14 : 12,
                letterSpacing: 0.6,
                transform: `rotate(${isRight ? -9 : 9}deg)`,
                boxShadow: '3px 3px 0 #0F172A',
                whiteSpace: 'nowrap',
              }}
            >
              {tagTxt}
            </div>
          </div>
          <div
            style={{
              marginTop: -6,
              position: 'relative',
              zIndex: 4,
              padding: '4px 12px',
              borderRadius: 8,
              background: '#0F172A',
              border: `2.5px solid ${accentColor}`,
              color: '#FFFFFF',
              fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 20 : 18,
              lineHeight: 1.05,
              whiteSpace: 'nowrap',
              boxShadow: '4px 4px 0 rgba(0,0,0,0.45)',
            }}
          >
            {safeName || name}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (badgeStyle === 'speaker_pop_moments') {
    const size = Math.round(Math.min(width, height) * (isLandscape ? 0.22 : 0.21));
    const popFontSize = Math.round(
      size * (nameLen > 12 ? 0.14 : nameLen > 9 ? 0.155 : 0.17)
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
    const overshoot = motion === 'reaction' ? 1.07 : 1.12;
    const hit = interpolate(frame, [0, introFrames, introFrames + 3, introFrames + 10], [0.84, 0.96, overshoot, 1], clamp);
    const bounce = interpolate(frame, [0, introFrames, introFrames + 5, introFrames + 11], [0, 1, -0.14, 0], clamp);
    const slide = direction * size * ((1 - into + exit) * 1.18 - bounce * 0.12);
    const lift = size * (0.2 * (1 - into) - 0.1 * bounce + 0.08 * exit);
    const angle = direction * (isRight ? 10 : 7) * (1 - into + exit - bounce * 0.25);
    return (
      <AbsoluteFill style={{ pointerEvents: 'none', overflow: 'hidden' }}>
        <div style={{
          position: 'absolute', [isRight ? 'right' : 'left']: isRight && !isLandscape ? 16 : -size * 0.08,
          bottom: isLandscape ? '18%' : '26%', width: size,
          transform: `translate(${slide}px, ${lift}px) rotate(${angle}deg) scale(${hit})`,
          opacity: 1 - exit,
        }}>
          <div style={{ filter: 'drop-shadow(0 5px 10px rgba(0,0,0,0.62))' }}>
            {renderSpeakerVisual(size)}
          </div>
          <span style={{
            ...labelStyle,
            position: 'absolute',
            top: '86%',
            [isRight ? 'right' : 'left']: '22%',
            fontSize: popFontSize,
            color: accentColor,
            maxWidth: width * (isLandscape ? 0.24 : 0.30),
            whiteSpace: 'normal',
            textAlign: isRight ? 'right' : 'left',
            wordBreak: 'break-word',
            lineHeight: 1.08,
          }}>
            {safeName || name}
          </span>
          {reactionSticker && (
            <div style={{
              position: 'absolute', top: '12%', [isRight ? 'left' : 'right']: '-8%',
              transform: `translateY(${-bounce * size * 0.09}px) rotate(${direction * (6 + bounce * 14)}deg)`,
              opacity: into, filter: 'drop-shadow(0 3px 4px #18121b99)',
            }}>
              <VlogReactionSticker kind={reactionSticker} size={Math.round(size * 0.34)} />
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
