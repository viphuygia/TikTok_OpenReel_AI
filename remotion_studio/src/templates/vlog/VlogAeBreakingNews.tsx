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
import { VlogAeBreakingNewsProps } from './types';

loadProjectFonts();

/**
 * After-Effects Breaking News Broadcast Banner Cutout.
 * Bright backdrop + crimson LIVE badge + crisp white broadcast headline bar + scrolling ticker.
 */
export const VlogAeBreakingNews: React.FC<VlogAeBreakingNewsProps> = ({
  bgSrc,
  fgSrc,
  headline = 'DIỄN BIẾN BẤT NGỜ',
  badgeText = 'TIN KHẨN · LIVE',
  tickerText = 'CẬP NHẬT TRỰC TIẾP · KHOẢNH KHẮC KHÔNG THỂ BỎ LỠ · DIỄN BIẾN ĐANG NÓNG HƠN BAO GIỜ HẾT · ',
  accentColor = '#DC2626',
  sourceAspect,
  faceCy,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const srcAsp = typeof sourceAspect === 'number' && sourceAspect > 0.1 ? sourceAspect : isLandscape ? 1.7778 : 0.5625;
  const orientationMismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
  const cy = typeof faceCy === 'number' && faceCy > 0 ? faceCy : 40;
  const headBlocksTop = cy < (isLandscape ? 40 : 44);

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 220, mass: 0.72 } });
  const exitStart = Math.max(4, durationInFrames - 9);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const bgImgStyle: React.CSSProperties = { width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'center center' };
  const fgImgStyle: React.CSSProperties = orientationMismatch
    ? { width: '100%', height: '100%', objectFit: 'contain', objectPosition: isLandscape ? 'center bottom' : 'center center' }
    : bgImgStyle;
  const fgOrigin = orientationMismatch && isLandscape ? '50% 82%' : '50% 62%';

  const fgScale = interpolate(enter, [0, 1], [0.94, 1.14]) + interpolate(frame, [0, durationInFrames], [0, 0.02]);
  const livePulse = Math.floor(frame / 10) % 2 === 0 ? 1 : 0.45;
  const tickerX = -((frame * 5.2) % 900);
  const newsRed = accentColor === '#FACC15' ? '#DC2626' : accentColor;
  const cleanHeadline = String(headline || 'DIỄN BIẾN BẤT NGỜ').trim().toUpperCase();
  const titleSize = isLandscape
    ? cleanHeadline.length > 22 ? 38 : cleanHeadline.length > 14 ? 48 : 58
    : cleanHeadline.length > 22 ? 32 : cleanHeadline.length > 14 ? 40 : 48;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#0F172A' }}>
      <AbsoluteFill style={{ filter: 'blur(6px) brightness(0.68) saturate(1.08)', transform: 'scale(1.05)' }}>
        {bgSrc ? <Img src={staticFile(bgSrc)} style={bgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Foreground cutout */}
      <AbsoluteFill
        style={{
          transform: `scale(${fgScale.toFixed(4)})`,
          transformOrigin: fgOrigin,
          filter: 'drop-shadow(0 0 6px #FFFFFF) drop-shadow(0 18px 34px rgba(0,0,0,0.52))',
          pointerEvents: 'none',
        }}
      >
        {fgSrc ? <Img src={staticFile(fgSrc)} style={fgImgStyle} /> : null}
      </AbsoluteFill>

      {/* Top-left LIVE crimson badge */}
      <div
        style={{
          position: 'absolute',
          top: isLandscape ? 36 : 92,
          left: isLandscape ? 44 : 28,
          zIndex: 8,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '7px 18px',
          borderRadius: 8,
          backgroundColor: newsRed,
          color: '#FFFFFF',
          boxShadow: '0 10px 24px rgba(0,0,0,0.42)',
          fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
          fontWeight: 900,
          fontSize: isLandscape ? 16 : 15,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
        }}
      >
        <span style={{ width: 10, height: 10, borderRadius: 999, backgroundColor: '#FFFFFF', opacity: livePulse }} />
        <span>{badgeText}</span>
      </div>

      {/* Crisp white broadcast headline bar */}
      <div
        style={{
          position: 'absolute',
          left: isLandscape ? 44 : 28,
          right: isLandscape ? 44 : 28,
          ...(headBlocksTop ? { bottom: isLandscape ? 92 : 178 } : { top: isLandscape ? 96 : 150 }),
          zIndex: 8,
          transform: `translateX(${((1 - enter) * -60).toFixed(1)}px)`,
          backgroundColor: 'rgba(255,255,255,0.94)',
          borderLeft: `10px solid ${newsRed}`,
          borderRadius: 10,
          padding: isLandscape ? '14px 28px' : '12px 22px',
          boxShadow: '0 18px 40px rgba(0,0,0,0.42)',
        }}
      >
        <div
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 900,
            fontSize: titleSize,
            lineHeight: 1.04,
            color: '#0F172A',
            textTransform: 'uppercase',
            wordBreak: 'break-word',
          }}
        >
          {cleanHeadline}
        </div>
      </div>

      {/* Smooth scrolling bottom news ticker */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: isLandscape ? 38 : 110,
          height: isLandscape ? 40 : 42,
          zIndex: 9,
          backgroundColor: '#0F172A',
          borderTop: `2.5px solid ${newsRed}`,
          display: 'flex',
          alignItems: 'center',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            padding: '0 16px',
            height: '100%',
            backgroundColor: newsRed,
            color: '#FFFFFF',
            fontFamily: "'Montserrat', sans-serif",
            fontWeight: 900,
            fontSize: 13,
            letterSpacing: '0.14em',
            display: 'flex',
            alignItems: 'center',
            flexShrink: 0,
            zIndex: 2,
          }}
        >
          NÓNG
        </div>
        <div style={{ flex: 1, overflow: 'hidden', whiteSpace: 'nowrap' }}>
          <span
            style={{
              display: 'inline-block',
              transform: `translateX(${tickerX.toFixed(1)}px)`,
              fontFamily: "'Be Vietnam Pro', sans-serif",
              fontWeight: 700,
              fontSize: 15,
              color: '#F8FAFC',
              letterSpacing: '0.04em',
            }}
          >
            {tickerText.repeat(3)}
          </span>
        </div>
      </div>
    </AbsoluteFill>
  );
};
