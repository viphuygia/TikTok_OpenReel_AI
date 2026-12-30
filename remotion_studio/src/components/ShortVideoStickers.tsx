import { VlogStickerOverlay } from '../templates/vlog/VlogStickerOverlay';
import React from 'react';
import { Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { SharedLottieSticker, resolveLottieStem } from './SharedLottieSticker';
import { AVAILABLE_LOTTIE_STEMS } from './lottieStickerManifest';
import { TikTokVideoProps } from '../types';

const emojiPattern = /(?:[0-9#*]\uFE0F?\u20E3|\p{Regional_Indicator}+|\p{Extended_Pictographic}(?:[\uFE0E\uFE0F]|\p{Emoji_Modifier}|[\u{E0020}-\u{E007F}])*(?:\u200D\p{Extended_Pictographic}(?:[\uFE0E\uFE0F]|\p{Emoji_Modifier})*)*|[\uFE0E\uFE0F\u200D]|\p{Emoji_Modifier})/gu;

export function cleanShortText(text: string): string {
  return text.replace(emojiPattern, '').replace(/[ \t]{2,}/g, ' ').trim();
}

export function cleanShortProps(props: TikTokVideoProps): TikTokVideoProps {
  const badge = props.floralBadge;
  const wildcard = props.wildcardSpec;
  return {
    ...props,
    title: cleanShortText(props.title || ''),
    flashOffer: cleanShortText(props.flashOffer || ''),
    disclaimerText: cleanShortText(props.disclaimerText || ''),
    floralBadge: badge && {
      ...badge,
      brand: cleanShortText(badge.brand || ''),
      productLine: cleanShortText(badge.productLine || ''),
      category: cleanShortText(badge.category || ''),
    },
    clips: (props.clips || []).map((clip) => ({ ...clip, featurePill: cleanShortText(clip.featurePill || '') })),
    words: (props.words || []).map((word) => ({ ...word, word: cleanShortText(word.word || '') })).filter((word) => word.word),
    enSubtitles: props.enSubtitles?.map((cue) => ({ ...cue, text: cleanShortText(cue.text || '') })),
    callouts: (props.callouts || []).map((callout) => ({
      ...callout,
      lines: callout.lines.map((line) => ({
        tokens: line.tokens.map((token) => ({ ...token, text: cleanShortText(token.text || '') })).filter((token) => token.text),
      })).filter((line) => line.tokens.length),
    })).filter((callout) => callout.lines.length),
    wildcardSpec: wildcard && {
      ...wildcard,
      tickerText: cleanShortText(wildcard.tickerText || ''),
      ctaLabel: cleanShortText(wildcard.ctaLabel || ''),
    },
  };
}

const StickerMotion: React.FC<{ stem: string; size: number; startFrame?: number; duration?: number }> = ({ stem, size, startFrame = 0, duration }) => {
  const frame = Math.max(0, useCurrentFrame() - startFrame);
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 11, stiffness: 190, mass: 0.65 } });
  const bob = -Math.sin(frame / fps * Math.PI * 3) * 5 * pop;
  const opacity = duration === undefined ? 1 : interpolate(frame, [duration - 8, duration], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <div style={{ opacity, transform: `translateY(${bob}px) scale(${pop})`, filter: 'drop-shadow(0 6px 12px rgba(0,0,0,0.42))' }}>
      <SharedLottieSticker stem={stem} size={size} startFrame={startFrame} />
    </div>
  );
};

export const PillSticker: React.FC<{ label: string; alignLeft?: boolean; startFrame?: number }> = ({ label, alignLeft, startFrame }) => (
  <span style={{ position: 'absolute', top: -34, left: alignLeft ? -20 : undefined, right: alignLeft ? undefined : -20, pointerEvents: 'none' }}>
    <StickerMotion stem={resolveLottieStem(label.match(emojiPattern)?.[0], label)} size={72} startFrame={startFrame} />
  </span>
);

const fallbackStems = [
  '1f525', '1f4a1', '2728', '1f389', '26a1', '1f44d', '1f6d2', '1f4b8',
  '1f62e', '1f929', '1f4af', '1f3af', '1f4f8', '1f602', '1f48e', '2b50',
];

function shortTitleHash(text: string): number {
  let h = 0;
  for (let i = 0; i < text.length; i++) {
    h = ((h << 5) - h + text.charCodeAt(i)) | 0;
  }
  return Math.abs(h);
}

export const ShortStickerTrack: React.FC<{ props: TikTokVideoProps; hookEndFrame: number; subtitleY: number; endFrame?: number; maxCount?: number }> = ({ props, hookEndFrame, subtitleY, endFrame, maxCount }) => {
  const { fps, durationInFrames, height } = useVideoConfig();
  if (props.badgeOnly || props.stickerDensity === 'off') return null;

  const remaining = Math.min(durationInFrames, endFrame ?? durationInFrames) - hookEndFrame;
  const densityCap = props.stickerDensity === 'meme' ? 7 : props.stickerDensity === 'rich' ? 6 : 4;
  const count = Math.min(maxCount ?? Infinity, densityCap, Math.max(1, Math.floor(remaining / (fps * 0.9))));
  if (count < 1) return null;

  const events = props.wildcardSpec?.stickerEvents || [];
  const slotLength = Math.floor(remaining / count);
  const size = Math.min(156, Math.round(height * 0.135));
  const maxY = Math.min(43, subtitleY * 100 - (size / 2 + 125) / height * 100);
  if (maxY < 17) return null;

  return Array.from({ length: count }, (_, index) => {
    const slotStart = hookEndFrame + index * slotLength;
    const slotEnd = slotStart + slotLength;
    const reaction = props.reactionEvents?.find(r=>Math.round(r.at_sec*fps)>=slotStart && Math.round(r.at_sec*fps)<slotEnd);
    if (reaction) {
      const start=Math.round(reaction.at_sec*fps);
      const frames=Math.min(slotEnd-start, Math.round(reaction.duration_sec*fps));
      if(frames>=fps*.85) return (
        <Sequence key={index} from={start} durationInFrames={frames}>
          <VlogStickerOverlay label="" emoji="" reactionSrc={reaction.reactionSrc} motion={reaction.motion} position={reaction.position}/>
        </Sequence>
      );
    }
    const event = events.find((item) => Math.max(hookEndFrame, Math.round(item.start * fps)) >= slotStart && Math.max(hookEndFrame, Math.round(item.start * fps)) < slotEnd);
    const from = event ? Math.min(slotEnd - Math.round(fps * 0.75), Math.max(slotStart, Math.round(event.start * fps))) : slotStart;
    const duration = Math.min(slotEnd - from, Math.max(12, Math.round((event?.duration || 1.65) * fps)));
    const assetStem = event?.stickerAsset?.split('/').pop()?.replace(/\.[^.]+$/, '') || '';
    const stemOffset = shortTitleHash(props.title || '');
    const stem = AVAILABLE_LOTTIE_STEMS.has(assetStem)
      ? assetStem
      : event
        ? resolveLottieStem(event.emoji, event.label)
        : fallbackStems[(index + stemOffset) % fallbackStems.length];
    const overlapsProofCard = Boolean(props.productCard?.enabled)
      && (from / fps) < (props.productCard?.endSec ?? 0)
      && ((from + duration) / fps) > (props.productCard?.startSec ?? 0);
    const baseX = event ? Math.max(16, Math.min(84, event.xPct <= 1 ? event.xPct * 100 : event.xPct)) : index % 2 === 0 ? 74 : 26;
    const x = overlapsProofCard ? 80 : baseX;
    const y = event ? Math.max(17, Math.min(maxY, event.yPct <= 1 ? event.yPct * 100 : event.yPct)) : maxY;
    return (
      <Sequence key={index} from={from} durationInFrames={duration}>
        <div style={{ position: 'absolute', top: `${y}%`, left: `${x}%`, transform: 'translate(-50%, -50%)', zIndex: 24, pointerEvents: 'none' }}>
          <StickerMotion stem={stem} size={size} duration={duration} />
        </div>
      </Sequence>
    );
  });
};
