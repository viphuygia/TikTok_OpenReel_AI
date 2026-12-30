import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Loop,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { TransitionSeries, springTiming } from '@remotion/transitions';
import { fade } from '@remotion/transitions/fade';
import { slide } from '@remotion/transitions/slide';
import { wipe } from '@remotion/transitions/wipe';
import { Trail } from '@remotion/motion-blur';
import { evolvePath } from '@remotion/paths';
import { Star } from '@remotion/shapes';
import { loadProjectFonts } from '../../fonts';
import { resolveVisualTheme } from '../../themes';
import { TikTokVideoProps, VideoClipItem } from '../../types';
import { AsymmetricBox } from '../../primitives/AsymmetricBox';
import { KineticKaraoke } from '../../primitives/KineticKaraoke';
import { LivingVideoClip } from '../../primitives/LivingVideoClip';
import { StaggeredLayer } from '../../primitives/StaggeredLayer';
import { cleanShortProps, ShortStickerTrack } from '../../components/ShortVideoStickers';
import { ProductProofCard } from '../../components/ProductProofCard';
import { SharedLottieSticker } from '../../components/SharedLottieSticker';
import { VlogAeMagazineCover } from '../vlog/VlogAeMagazineCover';
import { VlogAeSplitCutout } from '../vlog/VlogAeSplitCutout';
import { VlogAeTypoKineticSub } from '../vlog/VlogAeTypoKineticSub';

loadProjectFonts();

const COLOR_FILTERS: Record<NonNullable<TikTokVideoProps['colorPreset']>, string> = {
  natural: 'contrast(1.04) saturate(1.08)',
  warm_film: 'contrast(1.07) saturate(1.14) sepia(0.08)',
  cool_vivid: 'contrast(1.09) saturate(1.16) hue-rotate(-4deg)',
};

const SWOOSH_PATH = 'M 18 28 Q 260 4 540 22 T 760 14';

const PRESET_ACCENTS: Record<NonNullable<TikTokVideoProps['innovationPreset']>, string> = {
  kinetic_pop: '#FDE047',
  magazine_split: '#F5E5CC',
  neon_pulse: '#C084FC',
  koc_authentic: '#FDBA91',
  before_after_card: '#6EE7B7',
  flash_deal_banner: '#FACC15',
};

const ComparisonPane: React.FC<{clip: VideoClipItem; label: string; accent: string}> = ({clip, label, accent}) => (
  <div style={{position: 'relative', flex: 1, minWidth: 0, overflow: 'hidden', background: '#101916',
    border: '2px solid #6EE7B755', borderRadius: 12}}>
    <OffthreadVideo src={staticFile(clip.src)} muted style={{width: '100%', height: '100%', objectFit: 'contain'}} />
    <span style={{position: 'absolute', left: '6%', top: '5%', padding: '5px 14px',
      background: '#071812', color: accent, border: `2px solid ${accent}`, borderRadius: 8, fontWeight: 800, fontSize: 36}}>
      {label}
    </span>
  </div>
);

export const InnovationComposition: React.FC<TikTokVideoProps> = (inputProps) => {
  const props = React.useMemo(() => cleanShortProps(inputProps), [inputProps]);
  const frame = useCurrentFrame();
  const { fps, durationInFrames, width, height } = useVideoConfig();

  const theme = resolveVisualTheme(props.visualTheme);
  const requestedPreset = props.innovationPreset || 'kinetic_pop';
  const preset = Object.prototype.hasOwnProperty.call(PRESET_ACCENTS, requestedPreset) ? requestedPreset : 'kinetic_pop';
  const colorFilter = COLOR_FILTERS[props.colorPreset || 'natural'] || 'none';
  const fontHeading = props.fontHeading || 'Baloo 2';
  const fontBrand = props.fontBrand || 'Montserrat Black';

  const clips = props.clips || [];
  const accentCol = PRESET_ACCENTS[preset];
  const rich = props.stickerDensity === 'rich' || props.stickerDensity === 'meme';
  const memeMode = props.stickerDensity === 'meme';
  const decorated = props.stickerDensity !== 'off';
  const transLevel = props.transitionLevel || 'balanced';
  const disableFlashShake = props.disableFlashShake !== false;
  const transFrames = transLevel === 'gentle' ? 6 : transLevel === 'balanced' ? 7 : 8;

  // Spotlight Hook (0 -> 3.6s): starts near center, settles upward after 1.1s
  const badgeStart = props.floralBadge?.start ?? 0;
  const badgeEnd = props.floralBadge?.end ?? 3.8;
  const badgeStartFrame = Math.max(0, Math.round(badgeStart * fps));
  const badgeDurationFrames = Math.max(30, Math.round((badgeEnd - badgeStart) * fps));
  const hookEndFrame = props.floralBadge?.enabled
    ? badgeStartFrame + badgeDurationFrames
    : Math.ceil((props.callouts.find((callout) => callout.id === 'callout_hook')?.end ?? 0) * fps);
  const hookVisible = frame < hookEndFrame;
  const hookSettle = spring({
    frame: Math.max(0, frame - Math.round(fps * 1.1)),
    fps,
    config: { damping: 14, stiffness: 150, mass: 0.85 },
  });
  const dynamicHookTop = interpolate(hookSettle, [0, 1], [height * 0.34, height * (props.hookY || 0.16)]);
  const ctaStartFrame = Math.round(durationInFrames * 0.82);
  const ctaDurationFrames = Math.max(1, durationInFrames - ctaStartFrame);
  const subtitleY = props.subtitleY || (width > height ? 0.82 : 0.73);
  const calloutCta = props.callouts.find((callout) => callout.id === 'callout_cta');
  const ctaLabel = calloutCta?.lines.flatMap((line) => line.tokens.map((token) => token.text)).join(' ');

  const isMagazine = preset === 'magazine_split';
  const isNeon = preset === 'neon_pulse';
  const isFlashDeal = preset === 'flash_deal_banner';
  const isKoc = preset === 'koc_authentic';
  const isBeforeAfter = preset === 'before_after_card';
  const isKinetic = preset === 'kinetic_pop';
  const kocFrame = isKoc && rich;
  const magazineFrame = isMagazine && decorated;

  const cardBackground = isNeon
    ? 'linear-gradient(135deg, rgba(10,12,28,0.9), rgba(67,16,112,0.88))'
    : isMagazine
      ? 'rgba(255, 255, 255, 0.96)'
      : isFlashDeal
        ? 'linear-gradient(135deg, rgba(185,28,28,0.94), rgba(234,88,12,0.92))'
        : isKoc
          ? 'rgba(255, 251, 245, 0.95)'
          : isBeforeAfter
            ? 'linear-gradient(135deg, rgba(6,78,59,0.93), rgba(15,118,110,0.90))'
            : theme.cardBg || 'linear-gradient(135deg, rgba(15,23,42,0.9), rgba(30,41,59,0.88))';

  const cardBorder = isNeon
    ? '3px solid #C084FC'
    : isMagazine
      ? '4px solid #0F172A'
      : isFlashDeal
        ? '3px solid #FACC15'
        : isKoc
          ? '3px solid #F97316'
          : isBeforeAfter
            ? '3px solid #34D399'
            : theme.cardBorder || '2px solid rgba(255,255,255,0.35)';

  // Evolve SVG underline path during hook
  const drawProg = interpolate(frame, [6, 26], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const evolved = evolvePath(drawProg, SWOOSH_PATH);
  const starSpin = interpolate(frame, [0, 90], [0, 180]);

  const progressRatio = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const activeClipIdx = clips.findIndex(
    (c) => frame / fps >= c.startInTimeline && frame / fps <= c.startInTimeline + c.duration
  );
  const safeClipIdx = activeClipIdx >= 0 ? activeClipIdx : 0;
  const activeClip = clips[activeClipIdx];
  const before = clips.find((clip) => clip.id === props.comparisonPair?.beforeId);
  const after = clips.find((clip) => clip.id === props.comparisonPair?.afterId);
  const compareStart = Math.max(hookEndFrame + Math.round(fps * 0.25), Math.round((before?.startInTimeline ?? 0) * fps));
  const compareDuration = before && after && before.src !== after.src
    ? Math.min(Math.floor(Math.min(before.duration, after.duration, 2.4) * fps), ctaStartFrame - compareStart - 1)
    : 0;
  const compareVisible = isBeforeAfter && compareDuration >= Math.ceil(0.8 * fps)
    && frame >= compareStart && frame < compareStart + compareDuration;
  const aeCutouts = React.useMemo(
    () => (Array.isArray(props.aeCutoutEvents) ? props.aeCutoutEvents : []).filter((e) => e && e.bgSrc && e.fgSrc),
    [props.aeCutoutEvents],
  );
  const aeCutoutActive = aeCutouts.some((e) => {
    const startF = Math.max(0, Math.round((Number(e.atSec) || 0) * fps));
    const durF = Math.max(18, Math.round((Number(e.durationSec) || 2.0) * fps));
    return frame >= startF && frame < startF + durF;
  });
  const hasMidCallouts = React.useMemo(
    () => (props.callouts || []).some((c) => c.id.startsWith('callout_mid_')),
    [props.callouts],
  );
  const proofCardActive = Boolean(props.productCard?.enabled)
    && frame >= Math.max(0, Math.round((props.productCard?.startSec ?? 0) * fps))
    && frame <= Math.round((props.productCard?.endSec ?? 0) * fps);
  const pulseVisible = decorated && !hookVisible && !aeCutoutActive && !hasMidCallouts && !proofCardActive
    && Boolean(activeClip?.featurePill)
    && frame < ctaStartFrame && frame - Math.round((activeClip?.startInTimeline ?? 0) * fps) < fps * (rich ? 1.8 : 1.2);
  const hudVisible = isNeon && pulseVisible;
  const brandLabel = (props.floralBadge?.brand || 'TIKTOK SHOP').toUpperCase();

  return (
    <AbsoluteFill
      style={{backgroundColor: props.transparentBg ? 'transparent' : magazineFrame ? '#272117' : '#0D0908'}}
    >
      {!props.transparentBg && !props.badgeOnly && clips.length > 0 && (
        <AbsoluteFill
          style={{
            transform: magazineFrame ? 'scale(0.92)' : kocFrame ? 'scale(0.94)' : undefined,
            border: magazineFrame ? '2px solid #F5E5CC' : kocFrame ? '4px solid #FFE5D2' : undefined,
            borderRadius: kocFrame ? 22 : 0,
            overflow: 'hidden',
          }}
        >
          <AbsoluteFill style={{overflow: 'hidden'}}>
            <TransitionSeries>
              {clips.map((clip, idx) => {
                const hasNext = idx < clips.length - 1;
                const useTrans =
                  hasNext &&
                  (transLevel === 'energetic'
                    ? true
                    : transLevel === 'balanced'
                      ? idx % 2 === 0
                      : idx % 3 === 1);
                const isLast = idx === clips.length - 1;
                const baseDur = Math.max(18, Math.round(clip.duration * fps));
                const seqDur = (useTrans ? baseDur + transFrames : baseDur) + (isLast ? 15 : 0);
                const transPres =
                  transLevel === 'gentle'
                    ? idx % 2 === 0
                      ? fade()
                      : slide({ direction: 'from-right' })
                    : transLevel === 'balanced'
                      ? idx % 4 === 0
                        ? slide({ direction: 'from-right' })
                        : wipe({ direction: 'from-left' })
                      : idx % 3 === 0
                        ? slide({ direction: 'from-right' })
                        : idx % 3 === 1
                          ? wipe({ direction: 'from-left' })
                          : slide({ direction: 'from-bottom' });

                return (
                  <React.Fragment key={clip.id || idx}>
                    <TransitionSeries.Sequence durationInFrames={seqDur}>
                      <LivingVideoClip
                        clip={clip}
                        clipIdx={idx}
                        cameraIntensity={props.cameraIntensity || 'dynamic_ai'}
                        colorFilter={colorFilter}
                        disableFlashShake={disableFlashShake}
                      />
                    </TransitionSeries.Sequence>
                    {useTrans && (
                      <TransitionSeries.Transition
                        presentation={transPres as never}
                        timing={springTiming({ config: { damping: 16, stiffness: 200 }, durationInFrames: transFrames })}
                      />
                    )}
                  </React.Fragment>
                );
              })}
            </TransitionSeries>
          </AbsoluteFill>

        </AbsoluteFill>
      )}

      {isBeforeAfter && before && after && compareDuration >= Math.ceil(0.8 * fps) && !props.badgeOnly && !props.transparentBg && (
        <Sequence from={compareStart} durationInFrames={compareDuration}>
          <AbsoluteFill style={{display: 'flex', flexDirection: 'row', gap: '2%', background: '#071812DB',
            padding: width > height ? '7% 4% 21%' : '19% 4% 54%', boxSizing: 'border-box'}}>
            <ComparisonPane clip={before} label="Trước" accent={accentCol} />
            <ComparisonPane clip={after} label="Sau" accent={accentCol} />
          </AbsoluteFill>
        </Sequence>
      )}

      {!props.transparentBg && !props.badgeOnly && decorated && !compareVisible && (
        <AbsoluteFill style={{pointerEvents: 'none'}}>
          {magazineFrame && (
            <div style={{position: 'absolute', top: '5%', left: '7%', right: '7%', display: 'flex',
              justifyContent: 'space-between', borderBottom: '2px solid #F5E5CC', paddingBottom: 10,
              fontFamily: 'Georgia, serif', fontSize: 26, color: '#FFF8EC', textShadow: '0 2px 6px #201508'}}>
              <span>{brandLabel}</span>
              <span>{String(safeClipIdx + 1).padStart(2, '0')}</span>
            </div>
          )}
          {kocFrame && rich && <Img src={staticFile('assets/overlays/paper_texture_warm.png')}
            style={{width: '100%', height: '100%', objectFit: 'cover', opacity: 0.12, mixBlendMode: 'soft-light'}} />}
          {hudVisible && (
            <AbsoluteFill style={{inset: '4%', width: '92%', height: '92%', border: '3px solid #C084FC',
              boxShadow: 'inset 0 0 30px #7E22CEAA, 0 0 20px #7E22CEAA'}}>
              {rich && <Img src={staticFile('assets/overlays/grid_hud_overlay.png')}
                style={{width: '100%', height: '100%', objectFit: 'cover', opacity: 0.14}} />}
            </AbsoluteFill>
          )}
          {rich && props.overlayEffect && !['auto', 'none', 'paper_texture_warm.png', 'grid_hud_overlay.png'].includes(props.overlayEffect) && (
            /\.(mp4|webm)$/i.test(props.overlayEffect)
              ? <Loop durationInFrames={120}>
                  <OffthreadVideo src={staticFile('assets/overlays/' + props.overlayEffect)} muted
                    style={{width: '100%', height: '100%', objectFit: 'cover', opacity: 0.16, mixBlendMode: 'screen'}} />
                </Loop>
              : <Img src={staticFile('assets/overlays/' + props.overlayEffect)}
                  style={{width: '100%', height: '100%', objectFit: 'cover', opacity: 0.12, mixBlendMode: 'screen'}} />
          )}
          {rich && (
            <Sequence from={0} durationInFrames={Math.min(durationInFrames, Math.max(12, Math.round(fps * 1.1)))}>
              <OffthreadVideo
                src={staticFile('assets/overlays/light_leak_warm.mp4')}
                muted
                volume={0}
                style={{width: '100%', height: '100%', objectFit: 'cover', opacity: 0.28, mixBlendMode: 'screen', pointerEvents: 'none'}}
              />
            </Sequence>
          )}
        </AbsoluteFill>
      )}

      {/* 2B. Segmented Story Progress Bar (one segment per clip) */}
      {!props.badgeOnly && !props.transparentBg && decorated && (isKinetic || isFlashDeal) && (
        <div
          style={{
            position: 'absolute',
            top: 24,
            left: 36,
            right: 36,
            display: 'flex',
            gap: 8,
            pointerEvents: 'none',
          }}
        >
          {(clips.length > 0 ? clips : [{ duration: props.durationSec || 25, startInTimeline: 0 }]).map((c, idx) => {
            const cStart = c.startInTimeline || 0;
            const cDur = Math.max(0.5, c.duration || 2);
            const curT = progressRatio * (props.durationSec || 25);
            const fillPct =
              curT >= cStart + cDur
                ? 100
                : curT <= cStart
                  ? 0
                  : ((curT - cStart) / cDur) * 100;
            return (
              <div
                key={idx}
                style={{
                  flex: cDur,
                  height: activeClipIdx === idx ? 9 : 6,
                  borderRadius: 999,
                  backgroundColor: 'rgba(255,255,255,0.22)',
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    width: `${fillPct.toFixed(1)}%`,
                    height: '100%',
                    background: isFlashDeal ? 'linear-gradient(90deg, #DC2626, #FACC15)' : accentCol,
                  }}
                />
              </div>
            );
          })}
        </div>
      )}

      {/* After-Effects Real AI Cutout Pop-Outs (Magazine Cover & Split Cutout) */}
      {!props.badgeOnly && !props.transparentBg && !compareVisible && aeCutouts.map((item, idx) => {
        const startF = Math.max(0, Math.round((Number(item.atSec) || 0) * fps));
        const durF = Math.max(24, Math.round((Number(item.durationSec) || 2.0) * fps));
        return (
          <Sequence key={item.id || `ae-cutout-${idx}`} from={startF} durationInFrames={durF}>
            <AbsoluteFill style={{ zIndex: 18, pointerEvents: 'none' }}>
            {item.kind === 'split_cutout' ? (
              <VlogAeSplitCutout
                bgSrc={item.bgSrc}
                fgSrc={item.fgSrc}
                headline={item.headline}
                sublabel={item.sublabel || 'SPLIT CUT'}
                accentColor={item.accentColor || accentCol}
                secondaryColor={item.secondaryColor || '#38BDF8'}
                sourceAspect={item.sourceAspect}
                faceCy={item.faceCy}
                durationSec={Number(item.durationSec) || 2.0}
                aspectRatio={props.aspectRatio || '9:16'}
              />
            ) : (
              <VlogAeMagazineCover
                bgSrc={item.bgSrc}
                fgSrc={item.fgSrc}
                headline={item.headline}
                issueText={item.issueText || 'ISSUE 2026 · HOT'}
                accentColor={item.accentColor || accentCol}
                sourceAspect={item.sourceAspect}
                faceCy={item.faceCy}
                durationSec={Number(item.durationSec) || 2.0}
                aspectRatio={props.aspectRatio || '9:16'}
              />
            )}
            </AbsoluteFill>
          </Sequence>
        );
      })}

      {/* AutoSub Typo v2 Mixed-Font Kinetic Typography */}
      {!props.badgeOnly && !props.transparentBg && !compareVisible && Array.isArray(props.aeTypoEvents) && props.aeTypoEvents.map((item, idx) => {
        const startF = Math.max(0, Math.round((Number(item.atSec) || 0) * fps));
        const durF = Math.max(20, Math.round((Number(item.durationSec) || 1.9) * fps));
        return (
          <Sequence key={item.id || `ae-typo-${idx}`} from={startF} durationInFrames={durF}>
            <AbsoluteFill style={{ zIndex: 32, pointerEvents: 'none' }}>
              <VlogAeTypoKineticSub
                topText={item.topText}
                scriptWord={item.scriptWord || ''}
                bottomLine={item.bottomLine || ''}
                variant={item.variant || 'stacked_script'}
                positionPreset={item.positionPreset || (idx % 2 === 0 ? 'upper_right' : 'mid_left')}
                accentColor={item.accentColor || accentCol}
                aspectRatio={props.aspectRatio || '9:16'}
              />
            </AbsoluteFill>
          </Sequence>
        );
      })}

      {decorated && !aeCutoutActive && (
        <ShortStickerTrack props={props} hookEndFrame={hookEndFrame} subtitleY={subtitleY} endFrame={ctaStartFrame}
          maxCount={isKoc ? (memeMode ? 5 : rich ? 4 : 2) : isFlashDeal ? (memeMode ? 5 : rich ? 3 : 1) : (memeMode ? 7 : rich ? 5 : 3)} />
      )}

      {/* Product Proof Card (USP facts) */}
      {!props.badgeOnly && !compareVisible && !aeCutoutActive && props.productCard?.enabled ? (
        <ProductProofCard card={props.productCard} fontHeading={fontHeading} />
      ) : null}

      {/* 3. Spotlight Kinetic Hook Card with Motion-Blur Trail & Evolving SVG Swoosh */}
      {props.floralBadge?.enabled && (
        <Sequence from={badgeStartFrame} durationInFrames={badgeDurationFrames}>
          <div
            style={{
              position: 'absolute',
              top: isFlashDeal ? '13%' : isMagazine ? '22%' : isKoc ? '19%' : isKinetic && decorated ? dynamicHookTop : height * (props.hookY || 0.16),
              left: 48,
              right: 48,
              transform: 'translateY(-50%)',
              display: 'flex',
              justifyContent: isMagazine || isKoc ? 'flex-start' : 'center',
              pointerEvents: 'none',
            }}
          >
            {(() => {
              const framelessHook = isKinetic || isKoc || isBeforeAfter;
              const hookBox = framelessHook ? (
                <AsymmetricBox totalFrames={badgeDurationFrames}>
                  <div
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: isKoc ? 'flex-start' : 'center',
                      gap: 10,
                      maxWidth: Math.min(width * 0.88, 1080),
                    }}
                  >
                    <StaggeredLayer delayFrames={0} offsetY={14}>
                      <div
                        style={{
                          background: 'rgba(9, 11, 18, 0.68)',
                          backdropFilter: 'blur(8px)',
                          border: '1px solid rgba(255,255,255,0.22)',
                          color: accentCol,
                          fontFamily: `'${fontBrand}', sans-serif`,
                          fontWeight: 900,
                          fontSize: 26,
                          letterSpacing: 2.4,
                          padding: '6px 20px',
                          borderRadius: 999,
                          textTransform: 'uppercase',
                          boxShadow: '0 8px 20px rgba(0,0,0,0.38)',
                        }}
                      >
                        {props.floralBadge.brand || 'REVIEW CHÂN THẬT'}
                      </div>
                    </StaggeredLayer>

                    <StaggeredLayer delayFrames={4} offsetY={20}>
                      <div
                        style={{
                          fontFamily: `'${fontHeading}', sans-serif`,
                          fontWeight: 900,
                          fontSize: isKoc ? 62 : 78,
                          overflowWrap: 'anywhere',
                          lineHeight: 1.04,
                          textAlign: isKoc ? 'left' : 'center',
                          color: '#FFFFFF',
                          WebkitTextStroke: '2px rgba(9,11,18,0.65)',
                          paintOrder: 'stroke fill',
                          textShadow: '0 6px 24px rgba(0,0,0,0.82), 0 2px 6px rgba(0,0,0,0.92)',
                        }}
                      >
                        {props.floralBadge.productLine || props.title}
                      </div>
                    </StaggeredLayer>

                    <div
                      style={{
                        height: 3,
                        width: Math.round(96 * Math.min(1, drawProg + 0.15)),
                        borderRadius: 999,
                        backgroundColor: accentCol,
                        boxShadow: `0 0 14px ${accentCol}88`,
                      }}
                    />

                    {props.floralBadge.category && (
                      <StaggeredLayer delayFrames={8} offsetY={12}>
                        <div
                          style={{
                            fontFamily: `'${fontHeading}', sans-serif`,
                            fontWeight: 800,
                            fontSize: 32,
                            color: '#FEF08A',
                            textShadow: '0 3px 14px rgba(0,0,0,0.9)',
                          }}
                        >
                          {props.floralBadge.category}
                        </div>
                      </StaggeredLayer>
                    )}
                  </div>
                </AsymmetricBox>
              ) : (
              <AsymmetricBox totalFrames={badgeDurationFrames}>
                <div
                  style={{
                    position: 'relative',
                    background: cardBackground,
                    border: cardBorder,
                    borderRadius: isMagazine || isFlashDeal ? 4 : 24,
                    padding: '22px 30px',
                    boxShadow: isNeon
                      ? `0 0 42px ${theme.productColor}66, 0 22px 48px rgba(0,0,0,0.6)`
                      : isFlashDeal
                        ? '0 0 38px rgba(250,204,21,0.45), 0 22px 48px rgba(0,0,0,0.58)'
                        : '0 24px 52px rgba(0,0,0,0.52)',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: isMagazine ? 'flex-start' : 'center',
                    gap: 8,
                    width: isFlashDeal ? Math.round(width * 0.78) : undefined,
                    maxWidth: Math.min(width * (isMagazine ? 0.64 : 0.84), 1080),
                  }}
                >
                  {/* Animated Star sparkles from @remotion/shapes (Flash Deal only) */}
                  {rich && isFlashDeal && (
                    <div style={{ position: 'absolute', top: -18, right: 24, transform: `rotate(${starSpin}deg)` }}>
                      <Star points={4} innerRadius={8} outerRadius={20} fill={accentCol} />
                    </div>
                  )}

                  <StaggeredLayer delayFrames={0} offsetY={16}>
                    <div
                      style={{
                        background: theme.topTagBg || theme.ctaBg,
                        color: theme.topTagColor || '#FFFFFF',
                        fontFamily: `'${fontBrand}', sans-serif`,
                        fontWeight: 900,
                        fontSize: 28,
                        letterSpacing: 1.6,
                        padding: '6px 22px',
                        borderRadius: 999,
                        textTransform: 'uppercase',
                      }}
                    >
                      {props.floralBadge.brand || 'REVIEW CHÂN THẬT'}
                    </div>
                  </StaggeredLayer>

                  <StaggeredLayer delayFrames={4} offsetY={22}>
                    <div
                      style={{
                        fontFamily: `'${fontHeading}', sans-serif`,
                        fontWeight: 900,
                        fontSize: isMagazine ? 56 : 58,
                        ...(isMagazine ? {fontFamily: 'Georgia, serif'} : {}),
                        overflowWrap: 'anywhere',
                        lineHeight: 1.06,
                        textAlign: 'center',
                        color: isMagazine ? '#0F172A' : isFlashDeal ? '#FEF08A' : theme.productColor,
                        textShadow: isMagazine ? 'none' : '0 4px 16px rgba(0,0,0,0.7)',
                      }}
                    >
                      {props.floralBadge.productLine || props.title}
                    </div>
                  </StaggeredLayer>

                  {/* Live-drawn SVG swoosh underline (Flash Deal only) */}
                  {decorated && isFlashDeal && (
                  <svg width="100%" height={19} viewBox="0 0 780 34" preserveAspectRatio="none">
                    <path
                      d={SWOOSH_PATH}
                      fill="none"
                      stroke={accentCol}
                      strokeWidth={6}
                      strokeLinecap="round"
                      strokeDasharray={evolved.strokeDasharray}
                      strokeDashoffset={evolved.strokeDashoffset}
                    />
                  </svg>
                  )}

                  {props.floralBadge.category && (
                    <StaggeredLayer delayFrames={8} offsetY={14}>
                      <div
                        style={{
                          fontFamily: `'${fontHeading}', sans-serif`,
                          fontWeight: 800,
                          fontSize: 30,
                          color: isMagazine ? '#334155' : '#FFFFFF',
                        }}
                      >
                        {props.floralBadge.category}
                      </div>
                    </StaggeredLayer>
                  )}
                </div>
              </AsymmetricBox>
              );
              return rich && isKinetic && !disableFlashShake
                ? <Trail layers={3} lagInFrames={0.45} trailOpacity={0.35}>{hookBox}</Trail>
                : hookBox;
            })()}
          </div>
        </Sequence>
      )}

      {!props.badgeOnly && pulseVisible && !compareVisible && (isKinetic || isNeon) && activeClip && (
        <div style={{position: 'absolute', top: isNeon ? '32%' : '18%', [safeClipIdx % 2 === 0 ? 'left' : 'right']: '5%',
          maxWidth: '64%', background: 'rgba(9, 11, 18, 0.68)', backdropFilter: 'blur(8px)',
          border: '1px solid rgba(255,255,255,0.18)', borderLeft: '4px solid ' + accentCol,
          color: '#FFFFFF', borderRadius: 10, boxShadow: '0 8px 22px rgba(0,0,0,0.42)', padding: '8px 16px',
          fontFamily: fontHeading, fontSize: 28, fontWeight: 800, lineHeight: 1.16, zIndex: 28, pointerEvents: 'none',
          transform: isKinetic ? 'scale(' + spring({frame: Math.max(0, frame - Math.round(activeClip.startInTimeline * fps)),
            fps, config: {damping: 14, stiffness: 190}}) + ')' : undefined}}>
          {activeClip.featurePill}
        </div>
      )}

      {/* 5. Asymmetric Callout Banners (prioritized over featurePill, avoiding AE cutouts/typo/proof card) */}
      {!props.badgeOnly && !compareVisible &&
        (props.callouts || [])
          .filter((c) => {
            if (c.id === 'callout_cta') return false;
            if (c.id !== 'callout_hook' && (!decorated || isFlashDeal || isNeon)) return false;
            if (hookVisible && (c.y ?? props.hookY) < 0.4 && c.id !== 'callout_hook') return false;
            if (props.floralBadge?.enabled && (c.id === 'callout_hook' || c.start < (props.floralBadge?.end ?? 3.8) - 0.2)) {
              return false;
            }
            const cSt = Number(c.start) || 0;
            const cEn = Number(c.end) || cSt + 1.5;
            if (aeCutouts.some((e) => {
              const eSt = Number(e.atSec) || 0;
              const eEn = eSt + (Number(e.durationSec) || 1.7);
              return !(cEn <= eSt - 0.1 || cSt >= eEn + 0.1);
            })) return false;
            if ((props.aeTypoEvents || []).some((e) => {
              const eSt = Number(e.atSec) || 0;
              const eEn = eSt + (Number(e.durationSec) || 1.6);
              return !(cEn <= eSt - 0.1 || cSt >= eEn + 0.1);
            })) return false;
            if (props.productCard?.enabled) {
              const pSt = Number(props.productCard.startSec) || 0;
              const pEn = Number(props.productCard.endSec) || 0;
              if (!(cEn <= pSt - 0.1 || cSt >= pEn + 0.1)) return false;
            }
            return true;
          })
          .map((c, idx) => {
          const from = Math.max(0, Math.round(c.start * fps));
          const dur = Math.max(20, Math.round((c.end - c.start) * fps));
          const topPx = Math.round(height * (c.y ?? 0.42));
          return (
            <Sequence key={c.id || idx} from={from} durationInFrames={dur}>
              <div
                style={{
                  position: 'absolute',
                  top: topPx,
                  left: 44,
                  right: 44,
                  transform: 'translateY(-50%)',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  pointerEvents: 'none',
                  zIndex: 34,
                }}
              >
                <AsymmetricBox totalFrames={dur}>
                  {c.lines.map((line, lIdx) => (
                    <div
                      key={lIdx}
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'center',
                        gap: 10,
                        fontFamily: `'${fontHeading}', sans-serif`,
                        fontWeight: 900,
                        fontSize: (c.fontSize || 46),
                        lineHeight: 1.15,
                        WebkitTextStroke: '3px rgba(9,13,22,0.85)',
                        paintOrder: 'stroke fill',
                      }}
                    >
                      {line.tokens.map((tk, tIdx) => (
                        <span
                          key={tIdx}
                          style={{
                            color: tk.color || '#FFFFFF',
                            textShadow: '0 6px 20px rgba(0,0,0,0.88)',
                          }}
                        >
                          {tk.text}
                        </span>
                      ))}
                    </div>
                  ))}
                </AsymmetricBox>
              </div>
            </Sequence>
          );
        })}

      {/* 6. Semantic Karaoke Subtitles (Stable Line Geometry) */}
      {!props.badgeOnly && (
        <AbsoluteFill style={{ zIndex: 40, pointerEvents: 'none' }}>
        <KineticKaraoke
          words={props.words || []}
          subtitleY={(!isFlashDeal && frame >= ctaStartFrame && width <= height) ? Math.min(subtitleY, 0.65) : subtitleY}
          activeColor={accentCol}
          pillColor={isNeon ? '#581C87' : isFlashDeal ? '#991B1B' : '#18181B'}
          variant={isFlashDeal ? 'accent_band' : 'clean_stroke'}
          fontHeading={fontHeading}
          subtitleLang={props.subtitleLang}
          enSubtitles={props.enSubtitles}
        />
        </AbsoluteFill>
      )}

      {/* 7. Bottom TikTok Shop CTA Pill */}
      {!props.badgeOnly && props.disclaimerText && frame < Math.round(fps * 4.2) ? (() => {
        const discFrames = Math.round(fps * 4.2);
        const discAlpha = interpolate(frame, [0, 8, Math.max(12, discFrames - 10), discFrames], [0, 1, 1, 0], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        return (
          <div
            style={{
              position: 'absolute',
              top: (props.aspectRatio === '16:9') ? 22 : '4.2%',
              left: 28,
              right: 28,
              display: 'flex',
              justifyContent: 'center',
              opacity: discAlpha,
              zIndex: 48,
              pointerEvents: 'none',
            }}
          >
            <div
              style={{
                backgroundColor: 'rgba(15, 23, 42, 0.88)',
                border: '2px solid ' + accentCol,
                borderRadius: 999,
                padding: '9px 22px',
                boxShadow: '0 10px 26px rgba(0,0,0,0.5)',
                color: '#FEF3C7',
                fontFamily: `'${fontHeading}', sans-serif`,
                fontWeight: 700,
                fontSize: (props.aspectRatio === '16:9') ? 22 : 24,
                lineHeight: 1.3,
                textAlign: 'center',
                maxWidth: '94%',
              }}
            >
              {props.disclaimerText}
            </div>
          </div>
        );
      })() : null}

      {!props.badgeOnly && isFlashDeal && (
        <Sequence from={ctaStartFrame} durationInFrames={ctaDurationFrames}>
          <div style={{position: 'absolute', bottom: width > height ? '24%' : '13%',
            left: '6%', right: '13%', textAlign: 'left',
            pointerEvents: 'none'}}>
            <AsymmetricBox totalFrames={ctaDurationFrames} enterOffsetY={30}>
              <div
                style={{
                  display: 'block', maxWidth: '100%', boxSizing: 'border-box',
                  padding: '18px 28px',
                  background: '#9F1818',
                  borderLeft: '5px solid ' + accentCol, borderRadius: 4,
                  fontFamily: fontHeading, fontWeight: 800,
                  fontSize: 37, lineHeight: 1.14,
                  color: '#FFF2BE',
                }}
              >
                {props.flashOffer || 'Xem sản phẩm'}
              </div>
            </AsymmetricBox>
          </div>
        </Sequence>
      )}

      {/* Unified Animated Pointing Cart CTA (single cohesive lockup: pill + notch + circular hand badge) */}
      {!props.badgeOnly && !isFlashDeal && (
        <Sequence from={ctaStartFrame} durationInFrames={ctaDurationFrames}>
          {(() => {
            const localF = Math.max(0, frame - ctaStartFrame);
            const popIn = spring({ frame: localF, fps, config: { damping: 12, stiffness: 190, mass: 0.72 } });
            const bounceY = -Math.abs(Math.sin((localF / fps) * Math.PI * 2.6)) * 10;
            const labelText = ctaLabel || 'Chốt Đơn Giỏ Hàng Góc Trái';
            const isLightCard = isMagazine || isKoc;
            const notchColor = isLightCard ? '#FFEDD5' : 'rgba(185, 28, 28, 0.94)';
            return (
              <div
                style={{
                  position: 'absolute',
                  bottom: width > height ? '16%' : '16.5%',
                  left: 40,
                  zIndex: 46,
                  pointerEvents: 'none',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'flex-start',
                  transform: `translateY(${bounceY.toFixed(1)}px) scale(${Math.min(1.06, popIn).toFixed(4)})`,
                  transformOrigin: 'left bottom',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 12,
                    background: isLightCard
                      ? 'linear-gradient(135deg, rgba(255,247,237,0.95) 0%, rgba(255,237,213,0.94) 100%)'
                      : 'linear-gradient(135deg, rgba(15,15,20,0.90) 0%, rgba(220,38,38,0.94) 100%)',
                    backdropFilter: 'blur(10px)',
                    border: '2px solid rgba(255,255,255,0.40)',
                    borderRadius: 999,
                    padding: '12px 26px 12px 16px',
                    boxShadow: '0 14px 34px rgba(0,0,0,0.58), 0 0 24px rgba(239,68,68,0.35)',
                  }}
                >
                  <SharedLottieSticker stem="1f6d2" size={64} startFrame={0} />
                  <span
                    style={{
                      fontFamily: isMagazine ? 'Georgia, serif' : `'${fontHeading}', 'Montserrat Black', sans-serif`,
                      fontWeight: 900,
                      fontSize: width > height ? 30 : 36,
                      color: isLightCard ? '#272117' : '#FFFFFF',
                      textShadow: isLightCard ? 'none' : '0 2px 8px rgba(0,0,0,0.72)',
                      whiteSpace: 'nowrap',
                      letterSpacing: 0.2,
                    }}
                  >
                    {labelText}
                  </span>
                </div>
                <div
                  style={{
                    marginLeft: 42,
                    width: 0,
                    height: 0,
                    borderLeft: '11px solid transparent',
                    borderRight: '11px solid transparent',
                    borderTop: `12px solid ${notchColor}`,
                    filter: 'drop-shadow(0 3px 4px rgba(0,0,0,0.35))',
                  }}
                />
                <div
                  style={{
                    marginLeft: 19,
                    marginTop: -4,
                    width: 68,
                    height: 68,
                    borderRadius: 999,
                    background: 'rgba(15,15,20,0.78)',
                    border: '2px solid rgba(250,204,21,0.65)',
                    boxShadow: '0 8px 20px rgba(0,0,0,0.5)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    backdropFilter: 'blur(8px)',
                  }}
                >
                  <SharedLottieSticker stem="1f447" size={54} startFrame={0} />
                </div>
              </div>
            );
          })()}
        </Sequence>
      )}

      {/* 8. Audio Tracks (TTS + BGM + SFX) */}
      {!props.badgeOnly && props.voiceSrc && <Audio src={staticFile(props.voiceSrc)} volume={1.0} />}
      {!props.badgeOnly && props.bgmSrc && (
        <Audio
          src={staticFile(props.bgmSrc)}
          loop
          volume={(f) => {
            const base = (props.bgmVolume ?? 0.14) * 0.85;
            const fadeIn = interpolate(f, [0, 15], [0, 1], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            });
            const fadeOutStart = Math.max(0, durationInFrames - Math.round(fps * 1.2));
            const fadeOut = interpolate(f, [fadeOutStart, durationInFrames], [1, 0.08], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            });
            return base * fadeIn * fadeOut;
          }}
        />
      )}
      {!props.badgeOnly &&
        (props.sfxEvents || []).map((sfx, idx) => (
          <Sequence
            key={sfx.id || idx}
            from={Math.max(0, Math.round(sfx.start * fps))}
            durationInFrames={Math.max(8, Math.round(sfx.duration * fps))}
          >
            <Audio src={staticFile(sfx.src)} volume={sfx.volume ?? props.sfxVolume ?? 0.5} />
          </Sequence>
        ))}
    </AbsoluteFill>
  );
};
