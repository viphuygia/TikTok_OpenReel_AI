import React from 'react';
import { Img, OffthreadVideo, staticFile, AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { loadProjectFonts } from '../../fonts';
import { SharedLottieSticker, resolveLottieStem } from '../../components/SharedLottieSticker';
import { AVAILABLE_LOTTIE_STEMS } from '../../components/lottieStickerManifest';
import { VlogStickerProps } from './types';

loadProjectFonts();

export const VlogStickerOverlay: React.FC<VlogStickerProps> = ({
  reactionSrc = '', photoSrc = '', photoSrc2 = '', photoFrame = 'polaroid', photoAspect = 0, motion = 'peek', micro = false,
  trackPoints = [],
  emoji = '✨',
  label = 'KHOẢNH KHẮC',
  sublabel = '',
  position = 'top-right',
  variant = 'pill',
  targetX = 56,
  targetY = 58,
  showArrow = true,
  accentColor = '#F59E0B',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 150 } });
  const exitEnd = Math.max(2, durationInFrames);
  const exitStart = Math.max(1, Math.min(exitEnd - 1, exitEnd - 14));
  const exit = interpolate(
    frame,
    [exitStart, exitEnd],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );

  const bobY = Math.sin(frame * 0.14) * 5;
  const ringPulse = 1 + 0.08 * Math.sin(frame * 0.18);
  const lottieStem = resolveLottieStem(emoji, `${label} ${sublabel}`);
  const lottieSize = isLandscape ? 72 : 66;

  if (reactionSrc || micro) {
    const left = position.endsWith('left');
    const sign = left ? -1 : 1;
    const validMotions = new Set(['peek','pop','slide','tilt','shock','run','snapshot','spin','hide','double','stamp_slam','bounce_pop','flip_reveal','float_drift','drop_bounce','orbit_peek','double_combo']);
    const isDoubleCombo = motion === 'double_combo';
    const size = Math.round(Math.min(width,height)*(micro ? .15 : (isDoubleCombo ? .20 : .26)));
    const t = frame / Math.max(1,durationInFrames-1);
    const pulse = Math.sin(t*Math.PI);
    const reveal = enter*exit;
    const wave = Math.sin(t*Math.PI*2.5);
    const slide = sign*(1-reveal)*110;
    // Use crisp 30fps Lottie JSON whenever a matching stem exists (animated WebP inside <img> stutters under parallel Remotion rendering)
    const cleanSrc = String(reactionSrc || '').trim();
    const stemMatch = cleanSrc.match(/animated_stickers\/([^/.]+)\.webp$/i) || cleanSrc.match(/lottie_stickers\/([^/.]+)\.json$/i);
    const directLottieStem = stemMatch && AVAILABLE_LOTTIE_STEMS.has(stemMatch[1].toLowerCase()) ? stemMatch[1].toLowerCase() : '';
    const dropBounceY = t < 0.28
      ? (-130 + 130 * Math.pow(t / 0.28, 2))
      : (-Math.abs(Math.sin((t - 0.28) * Math.PI * 3.0)) * Math.max(0, 0.85 - t) * 42);
    const orbitAngle = Math.sin(t * Math.PI * 3.0) * 12;
    const transforms: Record<string,string> = {
      peek: 'translateX('+(slide+sign*16)+'%) rotate('+sign*10+'deg)',
      pop: 'scale('+reveal+')',
      slide: 'translateY('+(t*t*90-30)+'%) rotate('+t*12+'deg)',
      tilt: 'rotate('+(-sign*pulse*14)+'deg)',
      shock: 'translateX('+Math.sin(t*Math.PI*6)*2.2+'%) scale('+(reveal*1.08)+')',
      run: 'translateX('+sign*(85-185*t)+'%) rotate('+wave*5+'deg)',
      snapshot: 'rotate('+sign*7+'deg) scale('+(1.06-t*.12)+')',
      spin: 'rotate('+((1-enter)*70*sign)+'deg) scale('+reveal+')',
      hide: 'translateX('+sign*(15+Math.pow(t,3)*110)+'%)',
      double: 'scale('+(reveal*(.94+.10*Math.abs(wave)))+') rotate('+wave*5+'deg)',
      stamp_slam: 'scale('+(t<0.18?(1.65-0.65*(t/0.18)):(1+Math.sin((t-0.18)*Math.PI*4)*Math.max(0,0.42-t)*0.12))+') rotate('+(-6*sign)+'deg)',
      bounce_pop: 'scale('+(reveal*(t<0.25?1.16:(t<0.45?0.97:1.0)))+') translateY('+(-Math.sin(t*Math.PI)*9)+'px)',
      flip_reveal: 'perspective(520px) rotateY('+((1-enter)*-75*sign)+'deg) scale('+Math.min(1,reveal)+')',
      float_drift: 'translate('+sign*(22-44*t)+'px, '+(12-30*t)+'px) rotate('+(-4*sign+8*t*sign)+'deg) scale('+(0.95+0.09*pulse)+')',
      drop_bounce: 'translateY('+dropBounceY.toFixed(1)+'px) rotate('+(-5*sign+wave*4)+'deg) scale('+Math.min(1.06,0.88+reveal*0.18)+')',
      orbit_peek: 'translateX('+((1-reveal)*sign*95)+'px) translateY('+(Math.sin(t*Math.PI*2)*14).toFixed(1)+'px) rotate('+(sign*8+orbitAngle).toFixed(1)+'deg) scale('+Math.min(1,reveal*1.04)+')',
      double_combo: 'scale('+(reveal*(t<0.22?1.18:1.0))+') rotate('+(wave*6).toFixed(1)+'deg)',
    };
    const style: React.CSSProperties = {width:'100%',height:'100%',objectFit:'contain'};
    const posStyles: Record<string, React.CSSProperties> = {
      'top-left': { top: isLandscape ? '14%' : '18%', left: motion === 'peek' ? 0 : '5%' },
      'top-right': { top: isLandscape ? '14%' : '18%', right: motion === 'peek' ? 0 : '5%' },
      'top-center': { top: isLandscape ? '10%' : '13%', left: '50%', marginLeft: -Math.round(size / 2) },
      'mid-left': { top: isLandscape ? '36%' : '34%', left: motion === 'peek' ? 0 : '4%' },
      'mid-right': { top: isLandscape ? '36%' : '34%', right: motion === 'peek' ? 0 : '4%' },
      'lower-mid-right': { top: isLandscape ? '52%' : '48%', right: isLandscape ? '6%' : '12%' },
    };
    const posCss = posStyles[position] || posStyles[left ? 'top-left' : 'top-right'];
    const useMotion = validMotions.has(motion) ? motion : 'peek';
    const renderVisualEl = (sz: number) => (
      micro ? <SharedLottieSticker stem={lottieStem} size={sz} startFrame={0}/> :
      directLottieStem ? <SharedLottieSticker stem={directLottieStem} size={sz} startFrame={0}/> :
      cleanSrc.endsWith('.webm') ? <OffthreadVideo muted transparent src={staticFile(cleanSrc)} style={style}/> :
      cleanSrc.endsWith('.json') ? <SharedLottieSticker stem={cleanSrc} size={sz} startFrame={0}/> :
      <Img src={staticFile(cleanSrc)} style={style}/>
    );
    if (isDoubleCombo) {
      const oppPos: React.CSSProperties = left
        ? { top: isLandscape ? '22%' : '25%', right: '5%' }
        : { top: isLandscape ? '22%' : '25%', left: '5%' };
      return <AbsoluteFill style={{overflow:'hidden'}}>
        <div style={{position:'absolute',...posCss,width:size,height:size,opacity:Math.min(1,reveal),transform:transforms.double_combo,filter:'drop-shadow(0 5px 7px rgba(0,0,0,.34))'}}>
          {renderVisualEl(size)}
        </div>
        <div style={{position:'absolute',...oppPos,width:Math.round(size*0.86),height:Math.round(size*0.86),opacity:Math.min(1,reveal),transform:'scale('+Math.max(0.2,reveal*(t<0.28?1.12:0.98))+') rotate('+(-wave*8).toFixed(1)+'deg)',filter:'drop-shadow(0 5px 7px rgba(0,0,0,.34))'}}>
          {renderVisualEl(Math.round(size*0.86))}
        </div>
      </AbsoluteFill>;
    }
    return <AbsoluteFill style={{overflow:'hidden'}}>
      <div style={{position:'absolute',...posCss,
        width:size,height:size,opacity:Math.min(1,reveal),transform:micro?transforms.pop:transforms[useMotion]||transforms.peek,
        filter:'drop-shadow(0 5px 7px rgba(0,0,0,.34))'}}>
        {renderVisualEl(size)}
      </div>
    </AbsoluteFill>;
  }

  const posStyle: React.CSSProperties =
    position === 'top-left'
      ? { top: isLandscape ? 54 : '13%', left: isLandscape ? 60 : '7%' }
      : position === 'bottom-right'
        ? { bottom: isLandscape ? 145 : '24%', right: isLandscape ? 60 : '14%' }
        : position === 'bottom-left'
          ? { bottom: isLandscape ? 145 : '24%', left: isLandscape ? 60 : '7%' }
          : position === 'center-left'
            ? { top: isLandscape ? '38%' : '36%', left: isLandscape ? 64 : '7%' }
            : position === 'center-right'
              ? { top: isLandscape ? '38%' : '36%', right: isLandscape ? 64 : '14%' }
              : { top: isLandscape ? 54 : '13%', right: isLandscape ? 60 : '14%' };

  const isLeft = position.includes('left');

  if (variant === 'face_callout') {
    const tNorm = frame / Math.max(1, durationInFrames - 1);
    const pts = Array.isArray(trackPoints) && trackPoints.length >= 2
      ? trackPoints
      : [{ t: 0, x: Number(targetX ?? 52), y: Number(targetY ?? 36) }, { t: 1, x: Number(targetX ?? 52), y: Number(targetY ?? 36) }];
    let ax = pts[0].x;
    let ay = pts[0].y;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i];
      const p1 = pts[i + 1];
      if (tNorm >= p0.t && tNorm <= p1.t) {
        const span = Math.max(0.0001, p1.t - p0.t);
        const f = Math.max(0, Math.min(1, (tNorm - p0.t) / span));
        ax = p0.x + (p1.x - p0.x) * f;
        ay = p0.y + (p1.y - p0.y) * f;
        break;
      }
      if (tNorm > p1.t) {
        ax = p1.x;
        ay = p1.y;
      }
    }
    const anchorX = (Math.max(14, Math.min(86, ax)) / 100) * width;
    const anchorY = (Math.max(14, Math.min(78, ay)) / 100) * height;
    const bubbleOffsetX = ax > 52 ? (isLandscape ? -190 : -150) : (isLandscape ? 190 : 150);
    const bubbleOffsetY = ay < 28 ? (isLandscape ? 105 : 115) : (isLandscape ? -112 : -118);
    const bx = Math.max(isLandscape ? 170 : 165, Math.min(width - (isLandscape ? 170 : 165), anchorX + bubbleOffsetX));
    const by = Math.max(isLandscape ? 92 : 138, Math.min(height - (isLandscape ? 185 : 320), anchorY + bubbleOffsetY));
    const fcEnter = spring({ frame, fps, config: { damping: 11, stiffness: 210, mass: 0.7 } });
    const fcExit = interpolate(frame, [exitStart, exitEnd], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const ctrlX = (anchorX + bx) / 2;
    const ctrlY = Math.min(anchorY, by) - 24;
    const arrowLen = interpolate(fcEnter, [0, 1], [0, 1]);
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: fcExit, overflow: 'hidden' }}>
        <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
          <path
            d={`M ${bx.toFixed(1)} ${by.toFixed(1)} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${anchorX.toFixed(1)} ${anchorY.toFixed(1)}`}
            fill="none"
            stroke={accentColor}
            strokeWidth={isLandscape ? 5 : 4.5}
            strokeLinecap="round"
            pathLength={100}
            strokeDasharray="100"
            strokeDashoffset={Math.round((1 - arrowLen) * 100)}
            style={{ filter: `drop-shadow(0 3px 8px rgba(0,0,0,0.62))` }}
          />
          <circle
            cx={anchorX}
            cy={anchorY}
            r={isLandscape ? 13 : 12}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={3.5}
            opacity={Math.min(1, fcEnter)}
          />
          <circle
            cx={anchorX}
            cy={anchorY}
            r={isLandscape ? 7 : 6.5}
            fill={accentColor}
            opacity={Math.min(1, fcEnter)}
          />
        </svg>
        <div
          style={{
            position: 'absolute',
            left: bx,
            top: by,
            transform: `translate(-50%, -50%) scale(${(0.72 + 0.28 * fcEnter).toFixed(3)}) rotate(${(ax > 52 ? -3 : 3).toFixed(1)}deg)`,
            opacity: Math.min(1, fcEnter),
            display: 'flex',
            alignItems: 'center',
            gap: isLandscape ? 11 : 10,
            padding: isLandscape ? '12px 22px' : '11px 18px',
            borderRadius: 22,
            background: 'rgba(12, 16, 26, 0.92)',
            border: `2.5px solid ${accentColor}`,
            boxShadow: `0 14px 34px rgba(0,0,0,0.58), 0 0 24px ${accentColor}40`,
            maxWidth: isLandscape ? 360 : 330,
          }}
        >
          <span style={{ fontSize: isLandscape ? 28 : 26, flexShrink: 0 }}>{emoji || '💭'}</span>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 23 : 22,
                color: '#FFFFFF',
                lineHeight: 1.15,
                textTransform: 'uppercase',
              }}
            >
              {String(label || 'Ủa gì vậy?').trim()}
            </span>
            {sublabel ? (
              <span
                style={{
                  fontFamily: "'Be Vietnam Pro', sans-serif",
                  fontWeight: 700,
                  fontSize: isLandscape ? 13 : 12.5,
                  color: accentColor,
                  lineHeight: 1.1,
                }}
              >
                {sublabel}
              </span>
            ) : null}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'social_toast') {
    const toastEnter = spring({ frame, fps, config: { damping: 14, stiffness: 200, mass: 0.72 } });
    const toastExitEnd = Math.max(2, durationInFrames);
    const toastExitStart = Math.max(1, Math.min(toastExitEnd - 1, toastExitEnd - 12));
    const toastExit = interpolate(
      frame,
      [toastExitStart, toastExitEnd],
      [1, 0],
      { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
    );
    const ty = interpolate(toastEnter, [0, 1], [-80, 0]) - (1 - toastExit) * 32;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? 32 : 118,
            left: '50%',
            transform: `translateX(-50%) translateY(${ty.toFixed(1)}px) scale(${(0.92 + 0.08 * toastEnter).toFixed(3)})`,
            opacity: toastEnter * toastExit,
            display: 'flex',
            alignItems: 'center',
            gap: isLandscape ? 12 : 10,
            padding: isLandscape ? '10px 20px 10px 12px' : '9px 16px 9px 11px',
            borderRadius: 999,
            backgroundColor: 'rgba(12, 16, 26, 0.84)',
            backdropFilter: 'blur(16px)',
            border: `1.5px solid ${accentColor}77`,
            boxShadow: `0 16px 38px rgba(0,0,0,0.52), 0 0 22px ${accentColor}2E, inset 0 1px 0 rgba(255,255,255,0.22)`,
            maxWidth: isLandscape ? '56%' : '88%',
          }}
        >
          <div
            style={{
              width: isLandscape ? 42 : 38,
              height: isLandscape ? 42 : 38,
              borderRadius: '50%',
              background: `linear-gradient(135deg, ${accentColor}, #0F172A)`,
              border: '2px solid rgba(255,255,255,0.85)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: isLandscape ? 21 : 19,
              flexShrink: 0,
            }}
          >
            {emoji || '💬'}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 12 : 11,
                letterSpacing: '0.06em',
                color: accentColor,
                textTransform: 'uppercase',
                whiteSpace: 'nowrap',
              }}
            >
              {label || 'TIN NÓNG · VỪA XONG'}
            </span>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 18 : 16,
                color: '#FFFFFF',
                lineHeight: 1.2,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {sublabel || ''}
            </span>
          </div>
        </div>
      </AbsoluteFill>
    );
  }
  const slideFromX = isLeft ? -48 : 48;

  const computeAnchorFromTarget = (cardPadX: number, cardPadY: number) => {
    const tx = Math.max(14, Math.min(86, Number(targetX ?? 56)));
    const ty = Math.max(16, Math.min(74, Number(targetY ?? 52)));
    const px = (tx / 100) * width;
    const py = (ty / 100) * height;
    const dx = tx > 54 ? (isLandscape ? -195 : -135) : (isLandscape ? 195 : 135);
    const dy = ty > 52 ? (isLandscape ? -145 : -130) : (isLandscape ? 125 : 115);
    const cx = Math.max(cardPadX, Math.min(width - cardPadX, px + dx));
    const cy = Math.max(cardPadY, Math.min(height - (isLandscape ? 185 : 320), py + dy));
    return { tx, ty, px, py, cx, cy };
  };

  if (variant === 'chat_bubble_duo') {
    const isLeftZone = position === 'top-left' || position === 'mid-left';
    const rawMsg1 = String(label || '').trim();
    const rawMsg2 = String(sublabel || '').trim();
    const [sender1, body1] = rawMsg1.includes('::') ? rawMsg1.split('::', 2) : ['Bạn A', rawMsg1];
    const [sender2, body2] = rawMsg2.includes('::') ? rawMsg2.split('::', 2) : ['Bạn B', rawMsg2];
    const enter2 = spring({ frame: Math.max(0, frame - Math.round(fps * 0.55)), fps, config: { damping: 13, stiffness: 165 } });
    const boxStyle: React.CSSProperties = isLeftZone
      ? { top: isLandscape ? '10%' : '13%', left: isLandscape ? '4%' : '5%', alignItems: 'flex-start' }
      : { top: isLandscape ? '10%' : '13%', right: isLandscape ? '4%' : '5%', alignItems: 'flex-end' };
    const bubbleW = isLandscape ? 420 : 460;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: exit, overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            ...boxStyle,
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
            maxWidth: isLandscape ? '38%' : '72%',
            width: bubbleW,
          }}
        >
          <div
            style={{
              alignSelf: 'flex-start',
              maxWidth: '88%',
              padding: '10px 14px',
              borderRadius: '18px 18px 18px 4px',
              background: 'linear-gradient(135deg, #0EA5E9, #0284C7)',
              border: '1.5px solid rgba(255,255,255,0.34)',
              boxShadow: '0 10px 24px rgba(2,132,199,0.42)',
              transform: `translateY(${(1 - enter) * 18}px) scale(${0.86 + 0.14 * enter})`,
              opacity: Math.min(1, enter),
              fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
            }}
          >
            <div style={{ fontSize: isLandscape ? 12 : 14, fontWeight: 800, color: '#E0F2FE', marginBottom: 2 }}>
              {String(sender1 || '').trim()}
            </div>
            <div style={{ fontSize: isLandscape ? 18 : 21, fontWeight: 800, color: '#FFFFFF', lineHeight: 1.22, wordBreak: 'break-word' }}>
              {String(body1 || '').trim()}
            </div>
          </div>
          {String(body2 || '').trim() ? (
            <div
              style={{
                alignSelf: 'flex-end',
                maxWidth: '88%',
                padding: '10px 14px',
                borderRadius: '18px 18px 4px 18px',
                background: position === 'mid-left'
                  ? 'linear-gradient(135deg, #F97316, #EA580C)'
                  : 'linear-gradient(135deg, #10B981, #059669)',
                border: '1.5px solid rgba(255,255,255,0.34)',
                boxShadow: '0 10px 24px rgba(0,0,0,0.45)',
                transform: `translateY(${(1 - enter2) * 18}px) scale(${0.86 + 0.14 * enter2})`,
                opacity: Math.min(1, enter2),
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
              }}
            >
              <div style={{ fontSize: isLandscape ? 12 : 14, fontWeight: 800, color: '#ECFDF5', marginBottom: 2 }}>
                {String(sender2 || '').trim()}
              </div>
              <div style={{ fontSize: isLandscape ? 18 : 21, fontWeight: 800, color: '#FFFFFF', lineHeight: 1.22, wordBreak: 'break-word' }}>
                {String(body2 || '').trim()}
              </div>
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'mood_meter') {
    const pctNum = Math.max(5, Math.min(100, Number(targetX ?? 92) || 92));
    const fillProg = interpolate(frame, [4, Math.max(12, Math.round(fps * 1.15))], [0, pctNum], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    const isLeftZone = position === 'top-left' || position === 'mid-left';
    const meterColor = pctNum >= 80 ? '#F43F5E' : pctNum >= 50 ? '#F59E0B' : '#10B981';
    const meterBox: React.CSSProperties = isLeftZone
      ? { top: isLandscape ? '9%' : '12%', left: isLandscape ? '4%' : '5%' }
      : { top: isLandscape ? '9%' : '12%', right: isLandscape ? '4%' : '5%' };
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: exit, overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            ...meterBox,
            width: isLandscape ? 390 : 450,
            maxWidth: isLandscape ? '36%' : '72%',
            padding: '12px 16px',
            borderRadius: 18,
            background: 'rgba(15, 23, 42, 0.86)',
            border: `1.5px solid ${meterColor}cc`,
            boxShadow: `0 12px 28px rgba(0,0,0,0.48), 0 0 18px ${meterColor}33`,
            transform: `translateY(${(1 - enter) * -16}px) scale(${0.88 + 0.12 * enter})`,
            opacity: Math.min(1, enter),
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
              <SharedLottieSticker stem={lottieStem} size={isLandscape ? 40 : 44} startFrame={0} />
              <span style={{ fontSize: isLandscape ? 16 : 18, fontWeight: 900, color: '#F8FAFC', letterSpacing: 0.4, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {String(label || 'ĐỘ BẤT ỔN').trim()}
              </span>
            </div>
            <span style={{ fontSize: isLandscape ? 22 : 24, fontWeight: 900, color: meterColor, flexShrink: 0 }}>
              {`${Math.round(fillProg)}%`}
            </span>
          </div>
          <div style={{ width: '100%', height: isLandscape ? 12 : 14, borderRadius: 999, background: 'rgba(255,255,255,0.14)', overflow: 'hidden' }}>
            <div
              style={{
                width: `${Math.max(4, fillProg)}%`,
                height: '100%',
                borderRadius: 999,
                background: 'linear-gradient(90deg, #22D3EE 0%, #FACC15 52%, #F43F5E 100%)',
                boxShadow: '0 0 12px rgba(244,63,94,0.65)',
              }}
            />
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'time_stamp') {
    const timePart = String(sublabel || '').trim();
    const textPart = String(label || '').trim();
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: exit, overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? '8%' : '11%',
            left: isLandscape ? '4%' : '5%',
            display: 'inline-flex',
            alignItems: 'center',
            gap: 10,
            padding: '8px 16px',
            borderRadius: 999,
            background: 'linear-gradient(135deg, rgba(124, 58, 237, 0.90), rgba(6, 182, 212, 0.88))',
            border: '1.5px solid rgba(255,255,255,0.36)',
            boxShadow: '0 8px 22px rgba(124, 58, 237, 0.42)',
            transform: `translateX(${(1 - enter) * -28}px) scale(${0.92 + 0.08 * enter})`,
            opacity: Math.min(1, enter),
            maxWidth: isLandscape ? '48%' : '82%',
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
          }}
        >
          <span style={{ fontSize: isLandscape ? 18 : 20 }}>{emoji || '🕒'}</span>
          {timePart ? (
            <span style={{ fontSize: isLandscape ? 17 : 19, fontWeight: 900, color: '#FEF08A', letterSpacing: 0.6, flexShrink: 0 }}>
              {timePart}
            </span>
          ) : null}
          {timePart && textPart ? <span style={{ color: 'rgba(255,255,255,0.45)', fontWeight: 700 }}>·</span> : null}
          {textPart ? (
            <span style={{ fontSize: isLandscape ? 16 : 18, fontWeight: 800, color: '#F8FAFC', letterSpacing: 0.2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {textPart}
            </span>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'photo_polaroid') {
    const cleanPhoto = String(photoSrc || '').trim().replace(/^\/+/, '');
    if (!cleanPhoto) {
      return <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }} />;
    }
    const isLeftZone = position.includes('left');
    const cleanPhoto2 = String(photoSrc2 || '').trim().replace(/^\/+/, '');
    const frameKind = (
      photoFrame === 'pip'
      || photoFrame === 'film'
      || photoFrame === 'tabloid_cover'
      || photoFrame === 'character_card'
      || photoFrame === 'wanted_card'
      || photoFrame === 'ig_story'
      || photoFrame === 'ticket_pass'
      || photoFrame === 'magazine_quote'
      || photoFrame === 'dual_collage'
    ) ? photoFrame : 'polaroid';
    const captionText = String(label || '').trim().slice(0, 48);
    const toss = spring({ frame, fps, config: { damping: 12, stiffness: 155, mass: 0.85 } });
    const slideDir = isLeftZone ? -1 : 1;
    const baseTilt = frameKind === 'pip' ? (isLeftZone ? -2 : 2) : (isLeftZone ? -3.5 : 3.5);
    const floatY = Math.sin(frame * 0.11) * 4;
    const enterX = interpolate(toss, [0, 1], [slideDir * 95, 0]);
    const enterRot = interpolate(toss, [0, 1], [slideDir * 11, baseTilt]);

    const hasAspect = Number.isFinite(photoAspect) && photoAspect >= 0.3 && photoAspect <= 3.5;
    const rawAspect = hasAspect ? photoAspect : 1.43;
    const isPortraitPhoto = rawAspect < 0.9;
    const clampedAspect = isPortraitPhoto
      ? Math.max(0.62, Math.min(0.92, rawAspect))
      : Math.max(0.95, Math.min(1.85, rawAspect));
    const calcPhotoBox = (baseLandW: number, basePortW: number, maxLandH: number, maxPortH: number) => {
      const targetW = isLandscape
        ? (isPortraitPhoto ? Math.round(baseLandW * 0.72) : baseLandW)
        : (isPortraitPhoto ? Math.round(basePortW * 0.78) : basePortW);
      const maxH = isLandscape ? maxLandH : maxPortH;
      const rawH = Math.round(targetW / clampedAspect);
      const imgH = Math.min(maxH, Math.max(155, rawH));
      return { cardW: targetW, imgH };
    };
    const photoImgStyle: React.CSSProperties = {
      width: '100%',
      height: '100%',
      objectFit: 'cover',
      objectPosition: 'center 25%',
    };

    if (frameKind === 'ig_story') {
      const { cardW, imgH } = calcPhotoBox(330, 360, 365, 420);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '12%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '12%' : '15%', right: isLandscape ? '6%' : '5%' };
      const barPct = Math.round(interpolate(frame, [0, Math.max(10, durationInFrames)], [18, 100], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }));
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, borderRadius: 20, overflow: 'hidden',
            background: '#0F172A', border: '2px solid rgba(255,255,255,0.22)',
            boxShadow: '0 22px 46px rgba(0,0,0,0.6)',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot * 0.5}deg) scale(${0.84 + 0.16 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', sans-serif",
          }}>
            <div style={{ padding: '10px 12px 8px', background: 'linear-gradient(180deg, rgba(0,0,0,0.75), transparent)', position: 'relative' }}>
              <div style={{ display: 'flex', gap: 4, marginBottom: 8 }}>
                <div style={{ flex: 1, height: 3, borderRadius: 99, background: '#FFFFFF' }} />
                <div style={{ flex: 1, height: 3, borderRadius: 99, background: 'rgba(255,255,255,0.32)', overflow: 'hidden' }}>
                  <div style={{ width: `${barPct}%`, height: '100%', background: '#FFFFFF' }} />
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div style={{ width: 22, height: 22, borderRadius: '50%', background: `linear-gradient(135deg, #FACC15, ${accentColor}, #EC4899)`, border: '2px solid #FFFFFF' }} />
                <span style={{ fontWeight: 800, fontSize: 12, color: '#FFFFFF', letterSpacing: 0.3 }}>hội.bạn.thân</span>
                <span style={{ fontWeight: 600, fontSize: 11, color: '#CBD5E1' }}>· Vừa xong</span>
              </div>
            </div>
            <div style={{ width: '100%', height: imgH, overflow: 'hidden', background: '#020617' }}>
              <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
            </div>
            <div style={{ padding: '10px 12px 12px', background: 'rgba(15,23,42,0.96)', display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{ fontWeight: 800, fontSize: isLandscape ? 16 : 17, color: '#FFFFFF', textAlign: 'center', lineHeight: 1.15 }}>
                {captionText || 'AI TỈNH NHẤT HÔM NAY?'}
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <div style={{ flex: 1, textAlign: 'center', padding: '5px 0', borderRadius: 99, background: '#FFFFFF', color: '#0F172A', fontWeight: 900, fontSize: 11 }}>CÒN TỈNH</div>
                <div style={{ flex: 1, textAlign: 'center', padding: '5px 0', borderRadius: 99, background: accentColor, color: '#0F172A', fontWeight: 900, fontSize: 11 }}>XỈU RỒI</div>
              </div>
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'ticket_pass') {
      const { cardW, imgH } = calcPhotoBox(410, 420, 290, 320);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '13%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '13%' : '15%', right: isLandscape ? '6%' : '5%' };
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, borderRadius: 14, overflow: 'hidden',
            background: '#FFFBEB', border: '3px solid #0F172A',
            boxShadow: `0 22px 46px rgba(0,0,0,0.58), 6px 6px 0 ${accentColor}`,
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot}deg) scale(${0.84 + 0.16 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', sans-serif",
          }}>
            <div style={{ background: '#0F172A', color: '#FACC15', padding: '8px 14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontWeight: 900, fontSize: 13, letterSpacing: 2 }}>VIP PASS · 2026</span>
              <span style={{ fontWeight: 800, fontSize: 11, color: '#FFFFFF' }}>ADMIT ONE</span>
            </div>
            <div style={{ padding: 10 }}>
              <div style={{ width: '100%', height: imgH, borderRadius: 8, overflow: 'hidden', border: '2px solid #0F172A', background: '#0F172A' }}>
                <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
              </div>
            </div>
            <div style={{ borderTop: '2.5px dashed #94A3B8', margin: '0 10px' }} />
            <div style={{ padding: '10px 14px 12px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
              <div style={{ fontWeight: 900, fontSize: isLandscape ? 17 : 18, color: '#0F172A', lineHeight: 1.15, flex: 1, textTransform: 'uppercase' }}>
                {captionText || 'VÉ THAM DỰ ĐÊM NAY'}
              </div>
              <div style={{ width: 68, height: 26, flexShrink: 0, background: 'repeating-linear-gradient(90deg, #0F172A 0 3px, transparent 3px 6px, #0F172A 6px 8px, transparent 8px 12px)' }} />
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'magazine_quote') {
      const { cardW, imgH } = calcPhotoBox(380, 410, 345, 385);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '12%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '12%' : '15%', right: isLandscape ? '6%' : '5%' };
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, borderRadius: 10, overflow: 'hidden',
            background: '#090D16', border: '2px solid rgba(255,255,255,0.2)',
            boxShadow: '0 24px 48px rgba(0,0,0,0.65)',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot * 0.45}deg) scale(${0.86 + 0.14 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Montserrat Black', 'Be Vietnam Pro', sans-serif",
          }}>
            <div style={{ width: '100%', height: imgH, overflow: 'hidden', position: 'relative' }}>
              <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
              <div style={{ position: 'absolute', inset: 0, background: 'linear-gradient(180deg, transparent 48%, rgba(9,13,22,0.92) 100%)' }} />
              <div style={{ position: 'absolute', left: 14, right: 14, bottom: 12, display: 'flex', alignItems: 'stretch', gap: 10 }}>
                <div style={{ width: 4, borderRadius: 99, background: accentColor, flexShrink: 0 }} />
                <div style={{ fontWeight: 900, fontSize: isLandscape ? 19 : 20, lineHeight: 1.15, color: '#FFFFFF', textTransform: 'uppercase', textShadow: '0 2px 10px rgba(0,0,0,0.9)' }}>
                  {captionText || 'KHOẢNH KHẮC ĐỂ ĐỜI'}
                </div>
              </div>
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'dual_collage') {
      const cardW = isLandscape ? 245 : 215;
      const imgH = isLandscape ? 255 : 225;
      const gapPx = isLandscape ? 14 : 10;
      const posCss: React.CSSProperties = !isLandscape
        ? { top: '14%', left: '50%' }
        : isLeftZone
          ? { top: '13%', left: '4%' }
          : { top: '13%', right: '4%' };
      const baseTransform = !isLandscape
        ? `translateX(calc(-50% + ${enterX}px)) translateY(${floatY}px) scale(${0.86 + 0.14 * toss})`
        : `translateX(${enterX}px) translateY(${floatY}px) scale(${0.84 + 0.16 * toss})`;
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss,
            display: 'flex', alignItems: 'flex-start', gap: gapPx,
            transform: baseTransform,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', sans-serif",
          }}>
            <div style={{ width: cardW, padding: '8px 8px 18px 8px', background: '#FFFFFF', borderRadius: 6, boxShadow: '0 18px 38px rgba(0,0,0,0.48)', transform: 'rotate(-3deg)', flexShrink: 0 }}>
              <div style={{ width: '100%', height: imgH, overflow: 'hidden', borderRadius: 3, background: '#0F172A' }}>
                <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
              </div>
              <div style={{ marginTop: 6, fontWeight: 900, fontSize: 12, color: '#0F172A', textAlign: 'center', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{captionText ? captionText.slice(0, 24) : 'LÚC ĐẦU'}</div>
            </div>
            {cleanPhoto2 ? (
              <div style={{ width: cardW, marginTop: isLandscape ? 14 : 10, padding: '8px 8px 18px 8px', background: '#FFFFFF', borderRadius: 6, boxShadow: '0 20px 42px rgba(0,0,0,0.52)', transform: 'rotate(3deg)', flexShrink: 0 }}>
                <div style={{ width: '100%', height: imgH, overflow: 'hidden', borderRadius: 3, background: '#0F172A' }}>
                  <Img src={staticFile(cleanPhoto2)} style={photoImgStyle} />
                </div>
                <div style={{ marginTop: 6, fontWeight: 900, fontSize: 12, color: '#DC2626', textAlign: 'center', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>VỀ SAU</div>
              </div>
            ) : null}
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'tabloid_cover') {
      const { cardW, imgH } = calcPhotoBox(430, 450, 340, 380);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '12%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '12%' : '15%', right: isLandscape ? '6%' : '5%' };
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, background: '#FFFDF7', border: '4px solid #0F172A',
            borderRadius: 6, overflow: 'hidden', boxShadow: '0 22px 46px rgba(0,0,0,0.58), 6px 6px 0 #DC2626',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot}deg) scale(${0.82 + 0.18 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
          }}>
            <div style={{ background: '#DC2626', color: '#FFFFFF', padding: '7px 12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontWeight: 900, fontSize: isLandscape ? 16 : 18, letterSpacing: 1.5 }}>TIN NÓNG</span>
              <span style={{ fontWeight: 800, fontSize: 12, background: '#FACC15', color: '#0F172A', padding: '2px 8px', borderRadius: 4 }}>ĐỘC QUYỀN</span>
            </div>
            <div style={{ width: '100%', height: imgH, overflow: 'hidden', background: '#0F172A' }}>
              <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
            </div>
            <div style={{ padding: '10px 14px 12px', background: '#FFFDF7', color: '#0F172A', fontWeight: 900, fontSize: isLandscape ? 22 : 24, lineHeight: 1.15, textAlign: 'center', textTransform: 'uppercase' }}>
              {captionText || 'CHẤN ĐỘNG ĐÊM TIỆC!'}
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'character_card') {
      const { cardW, imgH } = calcPhotoBox(360, 390, 355, 390);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '12%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '12%' : '15%', right: isLandscape ? '6%' : '5%' };
      const bar1 = Math.round(interpolate(toss, [0, 1], [0, 18]));
      const bar2 = Math.round(interpolate(toss, [0, 1], [0, 99]));
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, padding: 10, borderRadius: 16,
            background: 'linear-gradient(145deg, #FACC15 0%, #F97316 48%, #EC4899 100%)',
            boxShadow: '0 22px 46px rgba(0,0,0,0.58), 0 0 22px rgba(250,204,21,0.45)',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot}deg) scale(${0.82 + 0.18 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
          }}>
            <div style={{ background: '#0F172A', borderRadius: 11, overflow: 'hidden', padding: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontWeight: 900, fontSize: 15, color: '#FACC15', letterSpacing: 1 }}>★ SSR</span>
                <span style={{ fontWeight: 800, fontSize: 12, color: '#38BDF8' }}>HỆ BẤT ỔN</span>
              </div>
              <div style={{ width: '100%', height: imgH, borderRadius: 8, overflow: 'hidden', border: '2px solid rgba(250,204,21,0.6)' }}>
                <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
              </div>
              <div style={{ fontWeight: 900, fontSize: isLandscape ? 20 : 22, color: '#FFFFFF', textAlign: 'center', lineHeight: 1.15 }}>
                {captionText || 'NHÂN VẬT CHÍNH'}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12, fontWeight: 800, color: '#E2E8F0' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ width: 62 }}>Tỉnh táo</span>
                  <div style={{ flex: 1, height: 8, borderRadius: 99, background: 'rgba(255,255,255,0.16)', overflow: 'hidden' }}>
                    <div style={{ width: `${bar1}%`, height: '100%', background: '#38BDF8' }} />
                  </div>
                  <span style={{ width: 32, textAlign: 'right', color: '#38BDF8' }}>{bar1}%</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ width: 62 }}>Độ lầy</span>
                  <div style={{ flex: 1, height: 8, borderRadius: 99, background: 'rgba(255,255,255,0.16)', overflow: 'hidden' }}>
                    <div style={{ width: `${bar2}%`, height: '100%', background: 'linear-gradient(90deg, #FACC15, #F43F5E)' }} />
                  </div>
                  <span style={{ width: 32, textAlign: 'right', color: '#FACC15' }}>{bar2}%</span>
                </div>
              </div>
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    if (frameKind === 'wanted_card') {
      const { cardW, imgH } = calcPhotoBox(390, 415, 345, 385);
      const posCss: React.CSSProperties = isLeftZone
        ? { top: isLandscape ? '12%' : '15%', left: isLandscape ? '6%' : '5%' }
        : { top: isLandscape ? '12%' : '15%', right: isLandscape ? '6%' : '5%' };
      return (
        <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
          <div style={{
            position: 'absolute', ...posCss, width: cardW, padding: '14px 16px 16px',
            background: '#F5E6C8', border: '4px solid #3B2F2F', borderRadius: 6,
            boxShadow: '0 22px 46px rgba(0,0,0,0.58), inset 0 0 28px rgba(120,83,42,0.28)',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot}deg) scale(${0.82 + 0.18 * toss})`,
            opacity: Math.min(1, enter) * exit, fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
            display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'center',
          }}>
            <div style={{ fontWeight: 900, fontSize: isLandscape ? 30 : 32, color: '#7F1D1D', letterSpacing: 2.2, lineHeight: 1 }}>TRUY NÃ</div>
            <div style={{ width: '100%', height: imgH, border: '3px solid #3B2F2F', overflow: 'hidden', background: '#1C1917' }}>
              <Img src={staticFile(cleanPhoto)} style={photoImgStyle} />
            </div>
            <div style={{ fontWeight: 900, fontSize: isLandscape ? 20 : 21, color: '#292524', textAlign: 'center', lineHeight: 1.15 }}>
              {captionText || 'CHỦ MƯU THẬT HAY THÁCH'}
            </div>
            <div style={{ fontWeight: 800, fontSize: 13, color: '#7F1D1D', borderTop: '1.5px dashed #78716C', paddingTop: 6, width: '100%', textAlign: 'center' }}>
              THƯỞNG NÓNG: 1 LY TRÀ SỮA
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    const { cardW, imgH } = frameKind === 'pip'
      ? calcPhotoBox(300, 285, 290, 310)
      : calcPhotoBox(430, 450, 360, 405);

    const anchorCss: React.CSSProperties = frameKind === 'pip'
      ? (isLeftZone
          ? { top: isLandscape ? '10%' : '13%', left: isLandscape ? '4%' : '5%' }
          : { top: isLandscape ? '10%' : '13%', right: isLandscape ? '4%' : '5%' })
      : (isLeftZone
          ? { top: isLandscape ? '18%' : '20%', left: isLandscape ? '7%' : '6%' }
          : { top: isLandscape ? '18%' : '20%', right: isLandscape ? '7%' : '6%' });

    const isFilm = frameKind === 'film';
    const bgColor = isFilm ? '#111827' : '#FFFFFF';
    const textCol = isFilm ? '#F8FAFC' : '#1E293B';
    const padCss = frameKind === 'pip'
      ? '8px 8px 10px 8px'
      : isFilm
        ? '18px 14px 18px 14px'
        : '14px 14px 20px 14px';

    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            ...anchorCss,
            width: cardW,
            padding: padCss,
            borderRadius: frameKind === 'pip' ? 14 : (isFilm ? 8 : 6),
            background: bgColor,
            boxShadow: '0 20px 44px rgba(0,0,0,0.52), 0 4px 12px rgba(0,0,0,0.32)',
            transform: `translateX(${enterX}px) translateY(${floatY}px) rotate(${enterRot}deg) scale(${0.84 + 0.16 * toss})`,
            opacity: Math.min(1, enter) * exit,
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          {frameKind === 'polaroid' ? (
            <div
              style={{
                position: 'absolute',
                top: -12,
                left: '50%',
                transform: `translateX(-50%) rotate(${isLeftZone ? -4 : 4}deg)`,
                width: 96,
                height: 24,
                borderRadius: 4,
                background: 'rgba(253, 230, 138, 0.86)',
                border: '1px solid rgba(245, 158, 11, 0.45)',
                boxShadow: '0 3px 8px rgba(0,0,0,0.22)',
              }}
            />
          ) : null}
          {isFilm ? (
            <div style={{ display: 'flex', justifyContent: 'space-between', padding: '0 4px', marginTop: -8, marginBottom: -4 }}>
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <div key={i} style={{ width: 16, height: 9, borderRadius: 2, background: 'rgba(255,255,255,0.22)' }} />
              ))}
            </div>
          ) : null}
          <div style={{ width: '100%', height: imgH, borderRadius: frameKind === 'pip' ? 8 : 3, overflow: 'hidden', background: '#0F172A' }}>
            <Img
              src={staticFile(cleanPhoto)}
              style={photoImgStyle}
            />
          </div>
          {captionText ? (
            <div
              style={{
                fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
                fontWeight: 800,
                fontSize: frameKind === 'pip' ? (isLandscape ? 17 : 18) : (isLandscape ? 23 : 24),
                lineHeight: 1.15,
                color: textCol,
                textAlign: 'center',
                wordBreak: 'break-word',
              }}
            >
              {captionText}
            </div>
          ) : null}
          {isFilm ? (
            <div style={{ display: 'flex', justifyContent: 'space-between', padding: '0 4px', marginBottom: -8, marginTop: -4 }}>
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <div key={i} style={{ width: 16, height: 9, borderRadius: 2, background: 'rgba(255,255,255,0.22)' }} />
              ))}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'comic_burst') {
    const burstWord = String(label || 'BÙM!').trim().slice(0, 14).toUpperCase();
    const isLeftZone = position.includes('left');
    const burstPos: React.CSSProperties = isLeftZone
      ? { top: isLandscape ? '18%' : '20%', left: isLandscape ? '8%' : '6%' }
      : { top: isLandscape ? '18%' : '20%', right: isLandscape ? '8%' : '6%' };
    const popScale = spring({ frame, fps, config: { damping: 8, stiffness: 260, mass: 0.7 } });
    const rot = (isLeftZone ? -10 : 10) + Math.sin(frame * 0.45) * 3.5;
    const burstColor = burstWord.includes('TOANG') || burstWord.includes('GẮT') ? '#F43F5E'
      : burstWord.includes('Ủa') || burstWord.includes('ỦA') ? '#38BDF8'
        : '#FACC15';
    const textFill = burstColor === '#FACC15' ? '#0F172A' : '#FFFFFF';
    const svgW = isLandscape ? 230 : 210;
    const svgH = isLandscape ? 150 : 138;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            ...burstPos,
            width: svgW,
            height: svgH,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            transform: `scale(${Math.max(0.2, popScale)}) rotate(${rot}deg)`,
            opacity: Math.min(1, enter) * exit,
            filter: 'drop-shadow(0 8px 18px rgba(0,0,0,0.55))',
          }}
        >
          <svg width={svgW} height={svgH} viewBox="0 0 220 140" style={{ position: 'absolute', inset: 0 }}>
            <polygon
              points="110,6 134,36 174,16 168,54 214,58 180,82 206,118 162,108 148,136 112,110 74,134 64,104 16,114 42,80 8,54 54,50 48,14 88,36"
              fill={burstColor}
              stroke="#0F172A"
              strokeWidth="6"
              strokeLinejoin="round"
            />
          </svg>
          <span
            style={{
              position: 'relative',
              fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: burstWord.length > 6 ? (isLandscape ? 32 : 29) : (isLandscape ? 42 : 38),
              color: textFill,
              letterSpacing: 0.8,
              textAlign: 'center',
              lineHeight: 1.0,
              textShadow: textFill === '#FFFFFF' ? '0 3px 0 #0F172A' : '0 2px 0 rgba(255,255,255,0.45)',
            }}
          >
            {burstWord}
          </span>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'vs_scoreboard') {
    const rawPair = String(label || 'TEAM A::TEAM B').trim();
    const [leftName, rightName] = rawPair.includes('::') ? rawPair.split('::', 2) : ['TEAM A', rawPair];
    const scoreText = String(sublabel || '1 - 0').trim();
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            top: isLandscape ? '8%' : '11%',
            left: '50%',
            transform: `translateX(-50%) translateY(${(1 - enter) * -22}px) scale(${0.86 + 0.14 * enter})`,
            opacity: Math.min(1, enter) * exit,
            display: 'inline-flex',
            alignItems: 'stretch',
            borderRadius: 16,
            overflow: 'hidden',
            border: '2.5px solid #0F172A',
            boxShadow: '0 10px 26px rgba(0,0,0,0.52)',
            fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
            maxWidth: isLandscape ? '66%' : '90%',
          }}
        >
          <div style={{ padding: isLandscape ? '8px 16px' : '7px 12px', background: 'linear-gradient(135deg, #EF4444, #DC2626)', color: '#FFFFFF', fontWeight: 900, fontSize: isLandscape ? 18 : 16, whiteSpace: 'nowrap' }}>
            {String(leftName || 'TEAM A').trim().slice(0, 14).toUpperCase()}
          </div>
          <div style={{ padding: isLandscape ? '8px 18px' : '7px 14px', background: '#0F172A', color: '#FACC15', fontWeight: 900, fontSize: isLandscape ? 20 : 18, letterSpacing: 1.2, whiteSpace: 'nowrap' }}>
            {scoreText}
          </div>
          <div style={{ padding: isLandscape ? '8px 16px' : '7px 12px', background: 'linear-gradient(135deg, #0EA5E9, #2563EB)', color: '#FFFFFF', fontWeight: 900, fontSize: isLandscape ? 18 : 16, whiteSpace: 'nowrap' }}>
            {String(rightName || 'TEAM B').trim().slice(0, 14).toUpperCase()}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'sticker_badge_pop') {
    const badgeText = String(label || '10/10').trim().slice(0, 18).toUpperCase();
    const isLeftZone = position.includes('left');
    const badgePos: React.CSSProperties = isLeftZone
      ? { top: isLandscape ? '22%' : '23%', left: isLandscape ? '6%' : '5%' }
      : { top: isLandscape ? '22%' : '23%', right: isLandscape ? '6%' : '5%' };
    const slam = spring({ frame, fps, config: { damping: 10, stiffness: 220 } });
    const palette = [
      { bg: 'linear-gradient(135deg, #EC4899, #F43F5E)', border: '#FDF2F8' },
      { bg: 'linear-gradient(135deg, #10B981, #06B6D4)', border: '#ECFDF5' },
      { bg: 'linear-gradient(135deg, #8B5CF6, #6366F1)', border: '#F5F3FF' },
      { bg: 'linear-gradient(135deg, #F59E0B, #EA580C)', border: '#FFFBEB' },
    ];
    const pIdx = badgeText.length % palette.length;
    const tilt = isLeftZone ? -7 : 7;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            ...badgePos,
            transform: `rotate(${tilt}deg) scale(${interpolate(slam, [0, 1], [1.45, 1])})`,
            opacity: Math.min(1, enter) * exit,
            padding: isLandscape ? '10px 22px' : '9px 18px',
            borderRadius: 12,
            background: palette[pIdx].bg,
            border: `3px solid ${palette[pIdx].border}`,
            boxShadow: '0 10px 24px rgba(0,0,0,0.48), 4px 4px 0 #0F172A',
            fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: isLandscape ? 26 : 24,
            color: '#FFFFFF',
            letterSpacing: 0.9,
            whiteSpace: 'nowrap',
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
          }}
        >
          {emoji ? <span style={{ fontSize: isLandscape ? 22 : 20 }}>{emoji}</span> : null}
          <span>{badgeText}</span>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'raw_quote_pop') {
    const isLeftZone = position === 'top-left' || position === 'mid-left';
    const isCenterZone = position === 'top-center';
    const sign = isCenterZone ? 1 : (isLeftZone ? -1 : 1);
    const t = frame / Math.max(1, durationInFrames - 1);
    const pulse = Math.sin(t * Math.PI);
    const reveal = enter * exit;
    const isKineticSlam = motion === 'kinetic_slam' || motion === 'stamp_slam';
    const isKineticTilt = motion === 'kinetic_tilt';
    const isKineticFloat = motion === 'kinetic_float' || motion === 'float_drift';
    const isMicQuote = emoji === '🎤';
    const baseTilt = isCenterZone ? -2.5 : (isLeftZone ? (isKineticTilt ? -7.5 : -4.5) : (isKineticTilt ? 7.5 : 4.5));
    let motionTransform = `scale(${reveal * (t < 0.25 ? 1.15 : (t < 0.45 ? 0.97 : 1.0))}) translateY(${-pulse * 12}px) rotate(${baseTilt}deg)`;
    if (isKineticSlam) {
      const sScale = t < 0.16 ? (1.65 - 0.65 * (t / 0.16)) : (1 + Math.sin((t - 0.16) * Math.PI * 4) * Math.max(0, 0.40 - t) * 0.10);
      motionTransform = `scale(${sScale}) rotate(${baseTilt * 1.1}deg)`;
    } else if (isKineticFloat) {
      const driftX = sign * (16 - 32 * t);
      const driftY = 12 - 36 * t;
      motionTransform = `translate(${driftX}px, ${driftY}px) rotate(${baseTilt * (0.75 + 0.35 * Math.sin(t * Math.PI))}deg) scale(${0.95 + 0.08 * pulse})`;
    }
    const zoneStyle: React.CSSProperties =
      position === 'top-left'
        ? { top: isLandscape ? '13%' : '16%', left: isLandscape ? '5%' : '6%', alignItems: 'flex-start', textAlign: 'left' }
        : position === 'top-right'
          ? { top: isLandscape ? '13%' : '16%', right: isLandscape ? '5%' : '6%', alignItems: 'flex-end', textAlign: 'right' }
          : position === 'top-center'
            ? { top: isLandscape ? '10%' : '13%', left: '50%', transform: 'translateX(-50%)', alignItems: 'center', textAlign: 'center' }
            : position === 'mid-left'
              ? { top: isLandscape ? '36%' : '33%', left: isLandscape ? '5%' : '5%', alignItems: 'flex-start', textAlign: 'left' }
              : position === 'lower-mid-right'
                ? { top: isLandscape ? '50%' : '47%', right: isLandscape ? '6%' : '7%', alignItems: 'flex-end', textAlign: 'right' }
                : { top: isLandscape ? '36%' : '33%', right: isLandscape ? '5%' : '5%', alignItems: 'flex-end', textAlign: 'right' };

    const safeText = String(label || '').trim().slice(0, 42);
    const fontSize = safeText.length > 26 ? (isLandscape ? 32 : 34) : (isLandscape ? 42 : 44);
    const textColor = isKineticSlam ? '#FACC15' : (isKineticTilt ? '#FB7185' : (isKineticFloat ? '#22D3EE' : (safeText.includes('!') ? '#FACC15' : '#22D3EE')));
    const displayText = isMicQuote ? `“${safeText}”` : safeText;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', overflow: 'hidden' }}>
        <div
          style={{
            position: 'absolute',
            maxWidth: isLandscape ? '44%' : '70%',
            display: 'flex',
            flexDirection: 'column',
            opacity: Math.min(1, reveal),
            ...zoneStyle,
          }}
        >
          <div
            style={{
              display: 'inline-flex',
              flexDirection: 'column',
              alignItems: isCenterZone ? 'center' : (isLeftZone ? 'flex-start' : 'flex-end'),
              gap: 4,
              transform: motionTransform,
              transformOrigin: isCenterZone ? 'center center' : (isLeftZone ? 'left center' : 'right center'),
            }}
          >
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                padding: '3px 10px',
                borderRadius: 999,
                background: 'rgba(15, 23, 42, 0.72)',
                border: `1px solid ${accentColor}88`,
                color: '#F8FAFC',
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 14 : 16,
                letterSpacing: 0.3,
                boxShadow: '0 4px 12px rgba(0,0,0,0.4)',
              }}
            >
              <span>{emoji || '⚡'}</span>
              <span>{isMicQuote ? 'HIỆN TRƯỜNG' : 'PUNCHLINE'}</span>
            </span>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 900,
                fontSize,
                lineHeight: 1.15,
                color: textColor,
                background: isKineticTilt ? 'rgba(15, 23, 42, 0.68)' : undefined,
                padding: isKineticTilt ? '6px 14px' : undefined,
                borderRadius: isKineticTilt ? 14 : undefined,
                border: isKineticTilt ? `2px solid ${accentColor}aa` : undefined,
                WebkitTextStroke: isKineticTilt ? undefined : `${isLandscape ? 5 : 4.5}px rgba(8, 12, 22, 0.96)`,
                paintOrder: 'stroke fill',
                textShadow: '0 6px 18px rgba(0,0,0,0.92), 0 2px 4px rgba(0,0,0,0.95)',
                wordBreak: 'break-word',
                overflowWrap: 'anywhere',
              }}
            >
              {displayText}
            </span>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'free_pop') {
    const popSize = isLandscape ? 142 : 118;
    const wiggle = Math.sin(frame * 0.16) * 5.5;
    const { tx, ty, px, py } = computeAnchorFromTarget(130, 120);
    const hasPtr = Boolean(showArrow);
    const hasCustomXY = targetX !== 56 || targetY !== 58;
    const sx = hasPtr
      ? Math.max(170, Math.min(width - 170, px + (tx > 52 ? (isLandscape ? -175 : -125) : (isLandscape ? 175 : 125))))
      : hasCustomXY
        ? Math.max(165, Math.min(width - 165, px))
        : (isLeft ? (isLandscape ? 185 : 145) : width - (isLandscape ? 185 : 145));
    const sy = hasPtr
      ? Math.max(120, Math.min(height - (isLandscape ? 165 : 300), py + (ty > 52 ? (isLandscape ? -135 : -130) : (isLandscape ? 115 : 110))))
      : hasCustomXY
        ? Math.max(110, Math.min(height - (isLandscape ? 170 : 300), py))
        : (position.includes('bottom') ? height - (isLandscape ? 210 : 320) : (isLandscape ? 145 : 195));

    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: exit }}>
        {hasPtr ? (
          <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
            <defs>
              <marker id="vlogFreeArrow" markerWidth="10" markerHeight="10" refX="7" refY="3.5" orient="auto">
                <polygon points="0 0, 8 3.5, 0 7" fill={accentColor} />
              </marker>
            </defs>
            <path
              d={`M ${sx} ${sy + 18} Q ${(sx + px) / 2} ${sy - 20} ${px} ${py}`}
              fill="none"
              stroke={accentColor}
              strokeWidth={isLandscape ? 4.5 : 3.8}
              strokeLinecap="round"
              markerEnd="url(#vlogFreeArrow)"
              opacity={enter}
              style={{ filter: `drop-shadow(0 0 8px ${accentColor})` }}
            />
            <circle
              cx={px}
              cy={py}
              r={(isLandscape ? 22 : 18) * ringPulse}
              fill={`${accentColor}26`}
              stroke={accentColor}
              strokeWidth={2}
              opacity={enter}
            />
          </svg>
        ) : null}
        <div
          style={{
            position: 'absolute',
            left: sx,
            top: sy,
            transform: `translate(-50%, -50%) translateY(${bobY * 1.3}px) rotate(${wiggle}deg) scale(${interpolate(enter, [0, 1], [0.35, 1])})`,
            opacity: enter,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 4,
          }}
        >
          <div
            style={{
              filter: `drop-shadow(0 14px 26px rgba(0,0,0,0.52)) drop-shadow(0 0 18px ${accentColor}66)`,
            }}
          >
            <SharedLottieSticker stem={lottieStem} size={popSize} startFrame={0} />
          </div>
          {label ? (
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 900,
                fontSize: isLandscape ? 28 : 24,
                color: '#FFFFFF',
                WebkitTextStroke: `${isLandscape ? 4 : 3.5}px rgba(8, 12, 22, 0.94)`,
                paintOrder: 'stroke fill',
                textShadow: `0 4px 14px rgba(0,0,0,0.95), 0 0 16px ${accentColor}99`,
                letterSpacing: 0.3,
                maxWidth: isLandscape ? 280 : 220,
                textAlign: 'center',
                whiteSpace: 'normal',
                wordBreak: 'break-word',
              }}
            >
              {label}
            </span>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'pointer') {
    const tx = Math.max(12, Math.min(88, Number(targetX ?? 56)));
    const ty = Math.max(16, Math.min(82, Number(targetY ?? 58)));
    const px = (tx / 100) * width;
    const py = (ty / 100) * height;
    const cardOnLeft = tx > 54;
    const cardAbove = ty > 54;
    const dx = cardOnLeft ? (isLandscape ? -195 : -135) : (isLandscape ? 195 : 135);
    const dy = cardAbove ? (isLandscape ? -145 : -140) : (isLandscape ? 125 : 120);
    const cx = Math.max(isLandscape ? 230 : 175, Math.min(width - (isLandscape ? 230 : 175), px + dx));
    const cy = Math.max(isLandscape ? 110 : 150, Math.min(height - (isLandscape ? 170 : 280), py + dy));
    const elbowX = px + (cx - px) * 0.42;
    const lineProg = interpolate(enter, [0, 1], [0, 1]);

    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none', opacity: exit }}>
        <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
          <polyline
            points={`${px},${py} ${elbowX},${cy} ${cx},${cy}`}
            fill="none"
            stroke={accentColor}
            strokeWidth={isLandscape ? 4 : 3.5}
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={600}
            strokeDashoffset={600 * (1 - lineProg)}
            style={{ filter: `drop-shadow(0 0 8px ${accentColor})` }}
          />
          <circle
            cx={px}
            cy={py}
            r={(isLandscape ? 26 : 22) * ringPulse}
            fill={`${accentColor}22`}
            stroke={accentColor}
            strokeWidth={2.5}
            opacity={enter}
          />
          <circle cx={px} cy={py} r={isLandscape ? 9 : 8} fill={accentColor} opacity={enter} />
        </svg>
        <div
          style={{
            position: 'absolute',
            left: cx,
            top: cy,
            transform: `translate(-50%, -50%) scale(${interpolate(enter, [0, 1], [0.78, 1])})`,
            opacity: enter,
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: isLandscape ? '11px 20px 11px 14px' : '9px 16px 9px 11px',
            borderRadius: 16,
            background: 'linear-gradient(135deg, rgba(15, 23, 42, 0.90), rgba(30, 41, 59, 0.85))',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 16px 36px rgba(0,0,0,0.55), 0 0 20px ${accentColor}40`,
            maxWidth: isLandscape ? 420 : 340,
          }}
        >
          <SharedLottieSticker stem={lottieStem} size={isLandscape ? 58 : 50} startFrame={0} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span
              style={{
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 20 : 18,
                color: '#FFFFFF',
                lineHeight: 1.18,
              }}
            >
              {label}
            </span>
            {sublabel ? (
              <span
                style={{
                  fontFamily: "'Quicksand', 'Nunito', sans-serif",
                  fontWeight: 700,
                  fontSize: isLandscape ? 14 : 13,
                  color: accentColor,
                  lineHeight: 1.2,
                }}
              >
                {sublabel}
              </span>
            ) : null}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'callout') {
    const lineScale = interpolate(enter, [0, 1], [0.1, 1]);
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...posStyle,
            transform: `translateX(${interpolate(enter, [0, 1], [slideFromX, 0])}px) scale(${interpolate(enter, [0, 1], [0.88, 1])})`,
            opacity: enter * exit,
            display: 'flex',
            flexDirection: isLeft ? 'row' : 'row-reverse',
            alignItems: 'center',
            gap: 12,
          }}
        >
          <div
            style={{
              width: 18,
              height: 18,
              borderRadius: 999,
              backgroundColor: accentColor,
              boxShadow: `0 0 0 6px ${accentColor}38, 0 0 18px ${accentColor}`,
              transform: `scale(${ringPulse})`,
              flexShrink: 0,
            }}
          />
          <div
            style={{
              width: isLandscape ? 38 : 26,
              height: 3,
              backgroundColor: accentColor,
              transform: `scaleX(${lineScale})`,
              transformOrigin: isLeft ? 'left center' : 'right center',
              flexShrink: 0,
            }}
          />
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              padding: isLandscape ? '12px 20px' : '10px 16px',
              borderRadius: 14,
              background: 'linear-gradient(135deg, rgba(15, 23, 42, 0.88), rgba(17, 24, 39, 0.82))',
              border: `1.5px solid ${accentColor}`,
              boxShadow: `0 16px 34px rgba(0,0,0,0.52)`,
              maxWidth: isLandscape ? 520 : 420,
            }}
          >
            <SharedLottieSticker stem={lottieStem} size={isLandscape ? 52 : 46} startFrame={0} />
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <span
                style={{
                  fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                  fontWeight: 800,
                  fontSize: isLandscape ? 21 : 19,
                  color: '#FFFFFF',
                  lineHeight: 1.2,
                }}
              >
                {label}
              </span>
              {sublabel ? (
                <span
                  style={{
                    fontFamily: "'Quicksand', 'Nunito', sans-serif",
                    fontWeight: 600,
                    fontSize: isLandscape ? 15 : 14,
                    color: '#E2E8F0',
                    lineHeight: 1.25,
                  }}
                >
                  {sublabel}
                </span>
              ) : null}
            </div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'lower_third') {
    const ltPos: React.CSSProperties = isLeft
      ? { bottom: isLandscape ? 155 : 285, left: isLandscape ? 64 : 38 }
      : { bottom: isLandscape ? 155 : 285, right: isLandscape ? 64 : 38 };
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...ltPos,
            transform: `translateY(${interpolate(enter, [0, 1], [36, 0])}px)`,
            opacity: enter * exit,
            display: 'flex',
            alignItems: 'stretch',
            gap: 14,
            padding: isLandscape ? '14px 24px 14px 18px' : '12px 18px 12px 14px',
            borderRadius: 16,
            background: 'linear-gradient(90deg, rgba(9, 14, 28, 0.90), rgba(15, 23, 42, 0.78))',
            border: '1px solid rgba(255,255,255,0.14)',
            boxShadow: '0 18px 42px rgba(0,0,0,0.55)',
            maxWidth: isLandscape ? 660 : 500,
          }}
        >
          <div
            style={{
              width: 5,
              borderRadius: 99,
              backgroundColor: accentColor,
              boxShadow: `0 0 14px ${accentColor}`,
              flexShrink: 0,
            }}
          />
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <SharedLottieSticker stem={lottieStem} size={isLandscape ? 54 : 48} startFrame={0} />
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <span
                style={{
                  fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                  fontWeight: 800,
                  fontSize: isLandscape ? 23 : 20,
                  color: '#FFFFFF',
                  lineHeight: 1.18,
                }}
              >
                {label}
              </span>
              {sublabel ? (
                <span
                  style={{
                    fontFamily: "'Quicksand', 'Nunito', sans-serif",
                    fontWeight: 700,
                    fontSize: isLandscape ? 15 : 14,
                    color: accentColor,
                    lineHeight: 1.22,
                  }}
                >
                  {sublabel}
                </span>
              ) : null}
            </div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'route_tracker') {
    const parts = label.split(/→|->/).map((x) => x.trim()).filter(Boolean);
    const origin = parts.length >= 2 ? parts[0] : (sublabel || 'XUẤT PHÁT');
    const dest = parts.length >= 2 ? parts.slice(1).join(' → ') : label;
    const progressPct = interpolate(frame, [10, Math.max(26, durationInFrames - 18)], [0, 100], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    const iconSize = isLandscape ? 52 : 44;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...posStyle,
            transform: `translateY(${interpolate(enter, [0, 1], [18, 0])}px) scale(${interpolate(enter, [0, 1], [0.92, 1])})`,
            opacity: enter * exit,
            padding: isLandscape ? '14px 22px' : '12px 16px',
            borderRadius: 18,
            background: 'rgba(11, 15, 25, 0.84)',
            border: `1.5px solid ${accentColor}99`,
            boxShadow: `0 16px 36px rgba(0,0,0,0.42)`,
            boxSizing: 'border-box',
            minWidth: isLandscape ? 300 : undefined,
            maxWidth: isLandscape ? 460 : '74%',
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
            <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 700, fontSize: isLandscape ? 14 : 12, color: '#CBD5E1', textTransform: 'uppercase' }}>{origin}</span>
            <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 800, fontSize: isLandscape ? 15 : 13, color: accentColor, textTransform: 'uppercase' }}>{dest}</span>
          </div>
          <div style={{ position: 'relative', height: iconSize, display: 'flex', alignItems: 'center' }}>
            <div style={{ width: '100%', height: 4, borderRadius: 99, background: 'rgba(255,255,255,0.16)', overflow: 'hidden' }}>
              <div style={{ width: `${progressPct}%`, height: '100%', background: accentColor, borderRadius: 99 }} />
            </div>
            <div style={{ position: 'absolute', left: `calc(${progressPct}% - ${Math.round(iconSize / 2)}px)`, top: 0, filter: 'drop-shadow(0 4px 10px rgba(0,0,0,0.45))' }}>
              <SharedLottieSticker stem={lottieStem} size={iconSize} startFrame={0} />
            </div>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'context_note') {
    const barH = interpolate(frame, [4, 22], [0, 100], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const useTarget = Boolean(showArrow);
    const { px, py, cx, cy } = computeAnchorFromTarget(isLandscape ? 235 : 185, isLandscape ? 115 : 145);
    const noteCardStyle: React.CSSProperties = useTarget
      ? {
          position: 'absolute',
          left: cx,
          top: cy,
          transform: `translate(-50%, -50%) scale(${interpolate(enter, [0, 1], [0.85, 1])})`,
        }
      : {
          position: 'absolute',
          ...posStyle,
          transform: `translateX(${interpolate(enter, [0, 1], [slideFromX, 0])}px)`,
        };
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        {useTarget ? (
          <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
            <defs>
              <marker id="vlogNoteArrow" markerWidth="10" markerHeight="10" refX="7" refY="3.5" orient="auto">
                <polygon points="0 0, 8 3.5, 0 7" fill={accentColor} />
              </marker>
            </defs>
            <path
              d={`M ${cx} ${cy} Q ${(cx + px) / 2} ${cy - 22} ${px} ${py}`}
              fill="none"
              stroke={accentColor}
              strokeWidth={isLandscape ? 4 : 3.5}
              strokeLinecap="round"
              markerEnd="url(#vlogNoteArrow)"
              opacity={enter * exit}
              style={{ filter: `drop-shadow(0 0 8px ${accentColor})` }}
            />
            <circle cx={px} cy={py} r={(isLandscape ? 22 : 18) * ringPulse} fill={`${accentColor}26`} stroke={accentColor} strokeWidth={2} opacity={enter * exit} />
            <circle cx={px} cy={py} r={isLandscape ? 7 : 6} fill={accentColor} opacity={enter * exit} />
          </svg>
        ) : null}
        <div
          style={{
            ...noteCardStyle,
            opacity: enter * exit,
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: isLandscape ? '12px 18px' : '10px 14px',
            borderRadius: 16,
            background: 'rgba(15, 23, 42, 0.84)',
            border: `1.5px solid ${useTarget ? accentColor : 'rgba(255,255,255,0.20)'}`,
            boxShadow: '0 14px 30px rgba(0,0,0,0.44)',
            maxWidth: isLandscape ? 440 : '74%',
          }}
        >
          <div style={{ width: 5, height: isLandscape ? 44 : 38, borderRadius: 99, background: 'rgba(255,255,255,0.14)', overflow: 'hidden', flexShrink: 0 }}>
            <div style={{ width: '100%', height: `${barH}%`, background: accentColor, borderRadius: 99 }} />
          </div>
          <div style={{ flexShrink: 0 }}>
            <SharedLottieSticker stem={lottieStem} size={isLandscape ? 48 : 40} startFrame={0} />
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
            <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 800, fontSize: isLandscape ? 14 : 12, color: accentColor, letterSpacing: 1, textTransform: 'uppercase' }}>
              {sublabel || 'GHI CHÚ BỐI CẢNH'}
            </span>
            <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 700, fontSize: isLandscape ? 21 : 18, color: '#F8FAFC', lineHeight: 1.25 }}>
              {label}
            </span>
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'reaction_bubble') {
    const bubblePop = spring({ frame: Math.max(0, frame - 3), fps, config: { damping: 9, stiffness: 210 } });
    const useTarget = Boolean(showArrow);
    const { px, py, cx, cy } = computeAnchorFromTarget(isLandscape ? 225 : 175, isLandscape ? 115 : 145);
    const bubbleStyle: React.CSSProperties = useTarget
      ? {
          position: 'absolute',
          left: cx,
          top: cy,
          transform: `translate(-50%, -50%) translateY(${bobY * 0.8}px) scale(${interpolate(bubblePop, [0, 1], [0.5, 1])}) rotate(${cx > px ? 1.5 : -1.5}deg)`,
        }
      : {
          position: 'absolute',
          ...posStyle,
          transform: `translateY(${bobY * 0.8}px) scale(${interpolate(bubblePop, [0, 1], [0.5, 1])}) rotate(${isLeft ? -1.5 : 1.5}deg)`,
        };
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        {useTarget ? (
          <svg width={width} height={height} style={{ position: 'absolute', inset: 0, overflow: 'visible' }}>
            <defs>
              <marker id="vlogBubbleArrow" markerWidth="10" markerHeight="10" refX="7" refY="3.5" orient="auto">
                <polygon points="0 0, 8 3.5, 0 7" fill={accentColor} />
              </marker>
            </defs>
            <path
              d={`M ${cx} ${cy} Q ${(cx + px) / 2} ${cy - 22} ${px} ${py}`}
              fill="none"
              stroke={accentColor}
              strokeWidth={isLandscape ? 4 : 3.5}
              strokeLinecap="round"
              markerEnd="url(#vlogBubbleArrow)"
              opacity={enter * exit}
              style={{ filter: `drop-shadow(0 0 8px ${accentColor})` }}
            />
            <circle cx={px} cy={py} r={(isLandscape ? 20 : 16) * ringPulse} fill={`${accentColor}26`} stroke={accentColor} strokeWidth={2} opacity={enter * exit} />
            <circle cx={px} cy={py} r={isLandscape ? 7 : 6} fill={accentColor} opacity={enter * exit} />
          </svg>
        ) : null}
        <div
          style={{
            ...bubbleStyle,
            opacity: enter * exit,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: isLandscape ? '11px 18px' : '9px 14px',
            borderRadius: '22px 22px 22px 6px',
            background: '#FFFFFF',
            border: `3px solid #0F172A`,
            boxShadow: `6px 6px 0px ${accentColor}`,
            maxWidth: isLandscape ? 420 : '74%',
          }}
        >
          <div style={{ flexShrink: 0 }}>
            <SharedLottieSticker stem={lottieStem} size={isLandscape ? 54 : 46} startFrame={0} />
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
            <span style={{ fontFamily: "'Baloo 2', 'Be Vietnam Pro', sans-serif", fontWeight: 800, fontSize: isLandscape ? 23 : 19, color: '#0F172A', lineHeight: 1.2 }}>
              {label}
            </span>
            {sublabel ? (
              <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 600, fontSize: isLandscape ? 15 : 13, color: '#475569' }}>
                {sublabel}
              </span>
            ) : null}
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'rating_card') {
    const fillPct = interpolate(frame, [8, 30], [0, 92], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...posStyle,
            transform: `translateY(${interpolate(enter, [0, 1], [20, 0])}px)`,
            opacity: enter * exit,
            padding: isLandscape ? '13px 18px' : '11px 14px',
            borderRadius: 16,
            background: 'rgba(11, 15, 25, 0.86)',
            border: `1.5px solid ${accentColor}`,
            boxShadow: `0 14px 32px rgba(0,0,0,0.45)`,
            minWidth: isLandscape ? 270 : undefined,
            maxWidth: isLandscape ? 420 : '74%',
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <SharedLottieSticker stem={lottieStem} size={isLandscape ? 48 : 42} startFrame={0} />
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 800, fontSize: isLandscape ? 21 : 18, color: '#FFFFFF' }}>{label}</span>
              <span style={{ fontFamily: "'Be Vietnam Pro', sans-serif", fontWeight: 700, fontSize: isLandscape ? 15 : 13, color: accentColor }}>{sublabel || '⭐ 9.5/10 · ĐÁNG THỬ'}</span>
            </div>
          </div>
          <div style={{ width: '100%', height: 6, borderRadius: 99, background: 'rgba(255,255,255,0.14)', overflow: 'hidden' }}>
            <div style={{ width: `${fillPct}%`, height: '100%', background: `linear-gradient(90deg, ${accentColor}, #FFFFFF)`, borderRadius: 99 }} />
          </div>
        </div>
      </AbsoluteFill>
    );
  }

  if (variant === 'floating_lottie') {
    const bigSize = isLandscape ? 116 : 98;
    return (
      <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
        <div
          style={{
            position: 'absolute',
            ...posStyle,
            transform: `translateY(${bobY * 1.4}px) scale(${interpolate(enter, [0, 1], [0.45, 1])})`,
            opacity: enter * exit,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 6,
          }}
        >
          <div
            style={{
              filter: `drop-shadow(0 12px 24px rgba(0,0,0,0.45)) drop-shadow(0 0 16px ${accentColor}55)`,
            }}
          >
            <SharedLottieSticker stem={lottieStem} size={bigSize} startFrame={0} />
          </div>
          {label ? (
            <div
              style={{
                padding: '6px 14px',
                borderRadius: 999,
                background: 'rgba(15, 23, 42, 0.84)',
                border: `1.5px solid ${accentColor}`,
                fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
                fontWeight: 800,
                fontSize: isLandscape ? 16 : 15,
                color: '#FFFFFF',
                whiteSpace: 'nowrap',
              }}
            >
              {label}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          ...posStyle,
          transform: `translateX(${interpolate(enter, [0, 1], [slideFromX, 0])}px) translateY(${bobY}px) scale(${interpolate(
            enter,
            [0, 1],
            [0.82, 1]
          )})`,
          opacity: enter * exit,
          display: 'flex',
          alignItems: 'center',
          gap: isLandscape ? 14 : 12,
          padding: isLandscape ? '12px 22px 12px 14px' : '10px 18px 10px 12px',
          borderRadius: 999,
          background: 'linear-gradient(135deg, rgba(15, 23, 42, 0.84), rgba(30, 41, 59, 0.78))',
          border: `2px solid ${accentColor}`,
          boxShadow: `0 14px 36px rgba(0,0,0,0.48), 0 0 22px ${accentColor}33`,
        }}
      >
        <div
          style={{
            position: 'relative',
            width: lottieSize,
            height: lottieSize,
            borderRadius: 999,
            backgroundColor: `${accentColor}26`,
            border: `2px solid ${accentColor}99`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            transform: `scale(${ringPulse})`,
            flexShrink: 0,
          }}
        >
          <SharedLottieSticker stem={lottieStem} size={lottieSize - 8} startFrame={0} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <span
            style={{
              fontFamily: "'Be Vietnam Pro', 'Baloo 2', sans-serif",
              fontWeight: 800,
              fontSize: isLandscape ? 21 : 20,
              color: '#FFFFFF',
              letterSpacing: 0.4,
              lineHeight: 1.15,
              whiteSpace: 'nowrap',
            }}
          >
            {label}
          </span>
          {sublabel ? (
            <span
              style={{
                fontFamily: "'Quicksand', 'Nunito', sans-serif",
                fontWeight: 700,
                fontSize: isLandscape ? 14 : 13,
                color: accentColor,
                lineHeight: 1.1,
                whiteSpace: 'nowrap',
              }}
            >
              {sublabel}
            </span>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
