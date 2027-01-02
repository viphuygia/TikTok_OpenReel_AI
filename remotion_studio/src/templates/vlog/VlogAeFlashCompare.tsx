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
import { VlogAeFlashCompareProps } from './types';

loadProjectFonts();

/**
 * After-Effects Before/After Reality-vs-Expectation Split Wipe.
 * Smooth diagonal/vertical wipe revealing `afterSrc` over `beforeSrc` with a glowing divider line,
 * top editorial pills, orientation-safe framing, and crisp shutter flash on reveal completion.
 */
export const VlogAeFlashCompare: React.FC<VlogAeFlashCompareProps> = ({
  beforeSrc,
  afterSrc,
  beforeLabel = '14H CHUẨN BỊ',
  afterLabel = '23H XẢ VAI',
  beforeAspect,
  afterAspect,
  accentColor = '#FACC15',
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();
  const isLandscape = width > height;

  const makeStyles = (asp?: number) => {
    const srcAsp = typeof asp === 'number' && asp > 0.1 ? asp : (isLandscape ? 1.7778 : 0.5625);
    const mismatch = (isLandscape && srcAsp < 0.95) || (!isLandscape && srcAsp > 1.05);
    const bg: React.CSSProperties = {
      width: '100%',
      height: '100%',
      objectFit: 'cover',
      objectPosition: 'center center',
    };
    const fg: React.CSSProperties = mismatch
      ? { width: '100%', height: '100%', objectFit: 'contain', objectPosition: 'center center' }
      : bg;
    return { bg, fg, mismatch };
  };

  const bSt = makeStyles(beforeAspect);
  const aSt = makeStyles(afterAspect);

  const wipeStart = 8;
  const wipeEnd = Math.max(wipeStart + 18, Math.round(durationInFrames * 0.62));
  const wipePct = interpolate(frame, [wipeStart, wipeEnd], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 210, mass: 0.78 } });
  const exitStart = Math.max(wipeEnd + 6, durationInFrames - 9);
  const exit = interpolate(frame, [exitStart, Math.max(exitStart + 1, durationInFrames)], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const masterOpacity = Math.min(1, interpolate(frame, [0, 3], [0, 1], { extrapolateRight: 'clamp' }) * exit);

  const flashAlpha = interpolate(frame, [wipeEnd - 1, wipeEnd + 1, wipeEnd + 6], [0, 0.42, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const renderLayer = (src: string, st: { bg: React.CSSProperties; fg: React.CSSProperties; mismatch: boolean }) => (
    <AbsoluteFill style={{ backgroundColor: '#0A0D16' }}>
      {st.mismatch ? (
        <>
          <AbsoluteFill style={{ filter: 'blur(14px) brightness(0.68) saturate(1.14)', transform: 'scale(1.06)' }}>
            {src ? <Img src={staticFile(src)} style={st.bg} /> : null}
          </AbsoluteFill>
          <AbsoluteFill>{src ? <Img src={staticFile(src)} style={st.fg} /> : null}</AbsoluteFill>
        </>
      ) : (
        <AbsoluteFill>{src ? <Img src={staticFile(src)} style={st.bg} /> : null}</AbsoluteFill>
      )}
    </AbsoluteFill>
  );

  const topPad = isLandscape ? 38 : 112;

  return (
    <AbsoluteFill style={{ opacity: masterOpacity, overflow: 'hidden', backgroundColor: '#090B12' }}>
      {/* Before base frame */}
      <AbsoluteFill style={{ transform: `scale(${(1.03 - 0.03 * enter).toFixed(4)})` }}>
        {renderLayer(beforeSrc, bSt)}
      </AbsoluteFill>

      {/* After revealed frame with smooth clip wipe */}
      <AbsoluteFill
        style={{
          clipPath: `inset(0 ${(100 - wipePct).toFixed(2)}% 0 0)`,
        }}
      >
        {renderLayer(afterSrc, aSt)}
      </AbsoluteFill>

      {/* Soft top/bottom vignette for label legibility */}
      <AbsoluteFill
        style={{
          background: 'linear-gradient(180deg, rgba(6,8,14,0.52) 0%, transparent 24%, transparent 78%, rgba(6,8,14,0.58) 100%)',
          pointerEvents: 'none',
        }}
      />

      {/* Glowing neon divider line tracking the wipe */}
      {wipePct > 1 && wipePct < 99 ? (
        <div
          style={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            left: `${wipePct.toFixed(2)}%`,
            width: 5,
            marginLeft: -2.5,
            backgroundColor: '#FFFFFF',
            boxShadow: `0 0 18px ${accentColor}, 0 0 36px ${accentColor}, 0 0 8px #FFFFFF`,
            pointerEvents: 'none',
          }}
        />
      ) : null}

      {/* Top editorial pill badges */}
      <div
        style={{
          position: 'absolute',
          top: topPad,
          left: isLandscape ? 46 : 32,
          right: isLandscape ? 46 : 32,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          pointerEvents: 'none',
        }}
      >
        <div
          style={{
            padding: '8px 18px',
            borderRadius: 999,
            backgroundColor: 'rgba(10, 14, 24, 0.86)',
            border: '2px solid rgba(255,255,255,0.6)',
            boxShadow: '0 8px 24px rgba(0,0,0,0.5)',
            opacity: wipePct > 8 ? 1 : 0.9,
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 16 : 16,
              letterSpacing: '0.12em',
              color: '#F8FAFC',
              textTransform: 'uppercase',
            }}
          >
            {beforeLabel}
          </span>
        </div>

        <div
          style={{
            padding: '8px 18px',
            borderRadius: 999,
            backgroundColor: accentColor,
            border: '2px solid #0A0D16',
            boxShadow: `0 8px 24px rgba(0,0,0,0.55), 0 0 18px ${accentColor}66`,
            transform: `scale(${interpolate(wipePct, [0, 35, 100], [0.88, 1.06, 1.0]).toFixed(3)})`,
          }}
        >
          <span
            style={{
              fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
              fontWeight: 900,
              fontSize: isLandscape ? 16 : 16,
              letterSpacing: '0.12em',
              color: '#090B12',
              textTransform: 'uppercase',
            }}
          >
            {afterLabel}
          </span>
        </div>
      </div>

      {/* Bottom editorial tag */}
      <div
        style={{
          position: 'absolute',
          bottom: isLandscape ? 42 : 165,
          left: '50%',
          transform: 'translateX(-50%)',
          padding: '6px 18px',
          borderRadius: 8,
          backgroundColor: 'rgba(10,14,24,0.82)',
          border: `1.5px solid ${accentColor}`,
          pointerEvents: 'none',
        }}
      >
        <span
          style={{
            fontFamily: "'Montserrat', 'Be Vietnam Pro', sans-serif",
            fontWeight: 800,
            fontSize: isLandscape ? 14 : 14,
            letterSpacing: '0.18em',
            color: accentColor,
            textTransform: 'uppercase',
          }}
        >
          BEFORE / AFTER
        </span>
      </div>

      {flashAlpha > 0.01 ? (
        <AbsoluteFill style={{ backgroundColor: '#FFFFFF', opacity: flashAlpha, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
