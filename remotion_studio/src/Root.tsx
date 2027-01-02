import React from 'react';
import { Composition } from 'remotion';
import { TikTokComposition } from './TikTokComposition';
import { InnovationComposition } from './templates/innovation/InnovationComposition';
import { VlogIntro } from './templates/vlog/VlogIntro';
import { VlogChapterCard } from './templates/vlog/VlogChapterCard';
import { VlogOutro } from './templates/vlog/VlogOutro';
import { VlogStickerOverlay } from './templates/vlog/VlogStickerOverlay';
import { VlogHookTitle } from './templates/vlog/VlogHookTitle';
import { VlogSpeakerBadge } from './templates/vlog/VlogSpeakerBadge';
import { VlogStakesTracker } from './templates/vlog/VlogStakesTracker';
import { VlogSubjectPopout } from './templates/vlog/VlogSubjectPopout';
import { VlogAeSplitCutout } from './templates/vlog/VlogAeSplitCutout';
import { VlogAeSpotlight } from './templates/vlog/VlogAeSpotlight';
import { VlogAeKineticQuote } from './templates/vlog/VlogAeKineticQuote';
import { VlogAeMagazineCover } from './templates/vlog/VlogAeMagazineCover';
import { VlogAeFilmFreeze } from './templates/vlog/VlogAeFilmFreeze';
import { VlogAeCinematicLowerThird } from './templates/vlog/VlogAeCinematicLowerThird';
import { VlogAeFlashCompare } from './templates/vlog/VlogAeFlashCompare';
import { VlogAeStatCounter } from './templates/vlog/VlogAeStatCounter';
import { VlogAePolaroidScatter } from './templates/vlog/VlogAePolaroidScatter';
import { VlogAeGlitchWhipTitle } from './templates/vlog/VlogAeGlitchWhipTitle';
import { VlogAeHookIntro } from './templates/vlog/VlogAeHookIntro';
import { VlogAeRippedPaperCutout } from './templates/vlog/VlogAeRippedPaperCutout';
import { VlogAeNeonCyberHud } from './templates/vlog/VlogAeNeonCyberHud';
import { VlogAeVHSRewindFreeze } from './templates/vlog/VlogAeVHSRewindFreeze';
import { VlogAeTriptychSlam } from './templates/vlog/VlogAeTriptychSlam';
import { VlogAeMiHuBrandIntro } from './templates/vlog/VlogAeMiHuBrandIntro';
import { VlogAe3DPropBadge } from './templates/vlog/VlogAe3DPropBadge';
import { VlogAeTypoKineticSub } from './templates/vlog/VlogAeTypoKineticSub';
import { VlogAeComicHalftone } from './templates/vlog/VlogAeComicHalftone';
import { VlogAeGlassReceipt } from './templates/vlog/VlogAeGlassReceipt';
import { VlogAeSpotlightDossier } from './templates/vlog/VlogAeSpotlightDossier';
import { VlogAeCameraViewfinder } from './templates/vlog/VlogAeCameraViewfinder';
import { VlogAeBreakingNews } from './templates/vlog/VlogAeBreakingNews';
import { VlogAeScrapbookTape } from './templates/vlog/VlogAeScrapbookTape';
import { VlogAeCinemaLetterbox } from './templates/vlog/VlogAeCinemaLetterbox';
import { VideoThumbnail, VideoThumbnailProps } from './templates/vlog/VideoThumbnail';
import {
  VlogIntroProps,
  VlogChapterProps,
  VlogOutroProps,
  VlogStickerProps,
  VlogHookTitleProps,
  VlogSpeakerBadgeProps,
  VlogStakesTrackerProps,
  VlogSubjectPopoutProps,
  VlogAeSplitCutoutProps,
  VlogAeSpotlightProps,
  VlogAeKineticQuoteProps,
  VlogAeMagazineCoverProps,
  VlogAeFilmFreezeProps,
  VlogAeCinematicLowerThirdProps,
  VlogAeFlashCompareProps,
  VlogAeStatCounterProps,
  VlogAePolaroidScatterProps,
  VlogAeGlitchWhipTitleProps,
  VlogAeHookIntroProps,
  VlogAeRippedPaperCutoutProps,
  VlogAeNeonCyberHudProps,
  VlogAeVHSRewindFreezeProps,
  VlogAeTriptychSlamProps,
  VlogAeMiHuBrandIntroProps,
  VlogAe3DPropBadgeProps,
  VlogAeTypoKineticSubProps,
  VlogAeComicHalftoneProps,
  VlogAeGlassReceiptProps,
  VlogAeSpotlightDossierProps,
  VlogAeCameraViewfinderProps,
  VlogAeBreakingNewsProps,
  VlogAeScrapbookTapeProps,
  VlogAeCinemaLetterboxProps,
} from './templates/vlog/types';
import { TikTokVideoProps } from './types';

const defaultProps: TikTokVideoProps = {
  title: 'TikTok Shop Review',
  durationSec: 25,
  badgeStyle: 'floral_plus_callouts',
  visualTheme: 'auto',
  layoutStyle: 'full',
  colorPreset: 'natural',
  creativeMode: 'breakthrough_ai',
  cameraIntensity: 'dynamic_ai',
  transparentBg: false,
  badgeOnly: false,
  hookY: 0.16,
  subtitleY: 0.72,
  fontHeading: 'Baloo 2',
  fontBrand: 'Montserrat Black',
  fontScript: 'Dancing Script',
  subtitleActiveColor: '#FFE500',
  floralBadge: {
    enabled: true,
    brand: 'Colgate',
    productLine: 'MaxFresh',
    category: 'nước súc miệng',
    brandColor: '#FFFFFF',
    productColor: '#38BDF8',
    categoryColor: '#FFF380',
    accentStrokeColor: '#BE185D',
    outerStrokeColor: '#FFFFFF',
    start: 0,
    end: 4.0,
    y: 0.16,
  },
  callouts: [],
  words: [],
  clips: [],
  bgmVolume: 0.14,
  sfxVolume: 0.55,
  sfxEvents: [],
};

const defaultVideoThumbnail: VideoThumbnailProps = {
  title: 'KHÁM PHÁ HÀNH TRÌNH',
  subtitle: 'Những khoảnh khắc chân thực nhất',
  badgeText: 'HIGHLIGHT',
  bgImageDataUrl: '',
  accentColor: '#F59E0B',
  aspectRatio: '16:9',
};

export const RemotionRoot: React.FC = () => {
  const calcMeta = ({ props }: { props: Record<string, unknown> }) => {
    const fps = 30;
    const typed = props as unknown as TikTokVideoProps;
    const durationSec = Math.max(1.5, Number(typed.durationSec) || 25);
    const isLandscape = typed.aspectRatio === '16:9' || (Number(typed.width) > 0 && Number(typed.width) > Number(typed.height || 0));
    const width = Number(typed.width) || (isLandscape ? 1920 : 1080);
    const height = Number(typed.height) || (isLandscape ? 1080 : 1920);
    return {
      durationInFrames: Math.round(durationSec * fps),
      fps,
      width,
      height,
    };
  };

  const calcVlogMeta = ({ props }: { props: Record<string, unknown> }) => {
    const fps = 30;
    const typed = props as { durationSec?: number; width?: number; height?: number; aspectRatio?: string };
    const durationSec = Math.max(1.5, Number(typed.durationSec) || 4.5);
    const isPortrait = typed.aspectRatio === '9:16' || (Number(typed.height) > 0 && Number(typed.height) > Number(typed.width || 0));
    const width = Number(typed.width) || (isPortrait ? 1080 : 1920);
    const height = Number(typed.height) || (isPortrait ? 1920 : 1080);
    return {
      durationInFrames: Math.round(durationSec * fps),
      fps,
      width,
      height,
    };
  };

  const defaultVlogIntro: VlogIntroProps = {
    title: 'CHUYẾN ĐI ĐÁNG NHỚ',
    subtitle: 'Nhật ký hành trình & khoảnh khắc',
    badgeText: 'VLOG JOURNAL · 4K',
    accentColor: '#F59E0B',
    durationSec: 4.5,
    aspectRatio: '16:9',
  };
  const defaultVlogChapter: VlogChapterProps = {
    chapterNumber: '01',
    title: 'KHỞI HÀNH',
    subtitle: 'Những bước chuẩn bị đầu tiên',
    accentColor: '#34D399',
    durationSec: 3.5,
    aspectRatio: '16:9',
  };
  const defaultVlogOutro: VlogOutroProps = {
    title: 'CẢM ƠN BẠN ĐÃ ĐỒNG HÀNH!',
    subtitle: 'Hẹn gặp lại trong những hành trình tiếp theo',
    ctaText: 'Lưu lại cuối tuần đi thử nha!',
    channelName: 'VLOG JOURNAL',
    accentColor: '#F59E0B',
    durationSec: 6.0,
    aspectRatio: '16:9',
  };
  const defaultVlogSticker: VlogStickerProps = {
    emoji: '🔥',
    label: 'NHÓM LỬA TRẠI',
    sublabel: 'Khoảnh khắc ấm áp',
    position: 'top-right',
    accentColor: '#F59E0B',
    durationSec: 3.5,
    aspectRatio: '16:9',
  };
  const defaultVlogHookTitle: VlogHookTitleProps = {
    title: 'VLOG 4N3Đ: ĐÀ NẴNG · HUẾ',
    subtitle: 'Trải nghiệm thật từng chặng đường',
    mode: 'flash_cut',
    accentColor: '#4ADE80',
    durationSec: 2.2,
    aspectRatio: '16:9',
  };
  const defaultVlogSpeakerBadge: VlogSpeakerBadgeProps = {
    name: 'Huy',
    emoji: '🎙️',
    side: 'left',
    accentColor: '#F59E0B',
    durationSec: 2.4,
    aspectRatio: '16:9',
  };

  return (
    <>
      <Composition
        id="TikTokVideo"
        component={TikTokComposition}
        durationInFrames={750}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps}
        calculateMetadata={calcMeta}
      />
      <Composition
        id="TikTokInnovation"
        component={InnovationComposition}
        durationInFrames={750}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps}
        calculateMetadata={calcMeta}
      />
      <Composition
        id="VlogIntro"
        component={VlogIntro}
        durationInFrames={135}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogIntro}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogChapterCard"
        component={VlogChapterCard}
        durationInFrames={105}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogChapter}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogOutro"
        component={VlogOutro}
        durationInFrames={180}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogOutro}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogStickerOverlay"
        component={VlogStickerOverlay}
        durationInFrames={105}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogSticker}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogHookTitle"
        component={VlogHookTitle}
        durationInFrames={66}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogHookTitle}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogSpeakerBadge"
        component={VlogSpeakerBadge}
        durationInFrames={72}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultVlogSpeakerBadge}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogStakesTracker"
        component={VlogStakesTracker}
        durationInFrames={84}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          label: 'ĐỘ BẤT ỔN',
          emoji: '🔥',
          valueText: '68%',
          prevPct: 20,
          targetPct: 68,
          accentColor: '#FACC15',
          durationSec: 2.8,
          aspectRatio: '16:9',
        } as VlogStakesTrackerProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogSubjectPopout"
        component={VlogSubjectPopout}
        durationInFrames={50}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'PLOT TWIST!',
          sublabel: 'FRAME FREEZE',
          accentColor: '#FACC15',
          durationSec: 1.65,
          aspectRatio: '16:9',
        } as VlogSubjectPopoutProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeSplitCutout"
        component={VlogAeSplitCutout}
        durationInFrames={47}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'LÊN ĐỒ CHÁY!',
          sublabel: 'SPLIT CUT',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 1.55,
          aspectRatio: '16:9',
        } as VlogAeSplitCutoutProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeSpotlight"
        component={VlogAeSpotlight}
        durationInFrames={56}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          trackPoints: [{ t: 0, x: 50, y: 38 }, { t: 1, x: 50, y: 38 }],
          label: 'TÂM ĐIỂM',
          scoreText: '10/10',
          accentColor: '#FACC15',
          durationSec: 1.85,
          aspectRatio: '16:9',
        } as VlogAeSpotlightProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeKineticQuote"
        component={VlogAeKineticQuote}
        durationInFrames={72}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          quoteText: 'Sập kèo giữ nết nhưng hội này khó bỏ.',
          tagText: 'CHỐT HẠ',
          accentColor: '#FACC15',
          durationSec: 2.4,
          aspectRatio: '16:9',
        } as VlogAeKineticQuoteProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeMagazineCover"
        component={VlogAeMagazineCover}
        durationInFrames={50}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'ICONIC',
          issueText: 'ISSUE 2026 · VIP',
          accentColor: '#FACC15',
          durationSec: 1.65,
          aspectRatio: '16:9',
        } as VlogAeMagazineCoverProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeFilmFreeze"
        component={VlogAeFilmFreeze}
        durationInFrames={50}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'HIGHLIGHT!',
          sceneTag: 'SCENE 03',
          dateStamp: 'DEC 2026',
          accentColor: '#F59E0B',
          durationSec: 1.65,
          aspectRatio: '16:9',
        } as VlogAeFilmFreezeProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeCinematicLowerThird"
        component={VlogAeCinematicLowerThird}
        durationInFrames={72}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          kicker: 'BEHIND THE SCENES',
          title: 'CẢNH ĐẮT GIÁ',
          subtitle: 'Khoảnh khắc thật không diễn lại được',
          accentColor: '#FACC15',
          durationSec: 2.4,
          aspectRatio: '16:9',
        } as VlogAeCinematicLowerThirdProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeFlashCompare"
        component={VlogAeFlashCompare}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          beforeSrc: '',
          afterSrc: '',
          beforeLabel: '14H CHUẨN BỊ',
          afterLabel: '23H XẢ VAI',
          accentColor: '#FACC15',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeFlashCompareProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeStatCounter"
        component={VlogAeStatCounter}
        durationInFrames={63}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          label: 'ĐỘ LẦY HỘI NÀY',
          valueNum: 99,
          suffix: '%',
          subtext: 'Kèo giữ nết: 0%',
          accentColor: '#FACC15',
          durationSec: 2.1,
          aspectRatio: '16:9',
        } as VlogAeStatCounterProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAePolaroidScatter"
        component={VlogAePolaroidScatter}
        durationInFrames={60}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          headline: 'KỶ NIỆM ĐẮT!',
          dateStamp: 'DEC 2026',
          locationTag: 'SNAPSHOT',
          accentColor: '#FACC15',
          durationSec: 2.0,
          aspectRatio: '16:9',
        } as VlogAePolaroidScatterProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeGlitchWhipTitle"
        component={VlogAeGlitchWhipTitle}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          headline: 'PLOT TWIST!',
          subheadline: '',
          tagText: 'HIGHLIGHT',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeGlitchWhipTitleProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeHookIntro"
        component={VlogAeHookIntro}
        durationInFrames={105}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          heroBgSrc: '',
          heroFgSrc: '',
          flashFrames: [],
          headline: 'XEM NGAY!',
          teaserText: '',
          vibeTag: '✨ AI DIRECTOR INTRO',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 3.5,
          aspectRatio: '16:9',
        } as VlogAeHookIntroProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeRippedPaperCutout"
        component={VlogAeRippedPaperCutout}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'QUÁ ĐỈNH!',
          stickerTag: 'ZINE CUT',
          accentColor: '#FACC15',
          secondaryColor: '#F43F5E',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeRippedPaperCutoutProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeNeonCyberHud"
        component={VlogAeNeonCyberHud}
        durationInFrames={60}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'MAIN CHARACTER',
          stat1Label: 'VIBE',
          stat1Pct: 98,
          stat2Label: 'CHARM',
          stat2Pct: 95,
          stat3Label: 'CHAOS',
          stat3Pct: 92,
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 2.0,
          aspectRatio: '16:9',
        } as VlogAeNeonCyberHudProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeVHSRewindFreeze"
        component={VlogAeVHSRewindFreeze}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'PAUSE LẠI!',
          timecode: '00:42:18',
          accentColor: '#FACC15',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeVHSRewindFreezeProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeTriptychSlam"
        component={VlogAeTriptychSlam}
        durationInFrames={63}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          frames: [],
          headline: 'TOP 3 KHOẢNH KHẮC',
          tagText: 'HIGHLIGHT REEL',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 2.1,
          aspectRatio: '16:9',
        } as VlogAeTriptychSlamProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeMiHuBrandIntro"
        component={VlogAeMiHuBrandIntro}
        durationInFrames={105}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          brandName: 'MiHu',
          headline: 'PLOT TWIST!',
          teaserText: 'Coi tới cuối mới biết!',
          tagline: 'ORIGINAL · 3D STUDIO',
          flashFrames: [],
          accentColor: '#10B981',
          secondaryColor: '#6366F1',
          durationSec: 3.5,
          aspectRatio: '16:9',
        } as VlogAeMiHuBrandIntroProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAe3DPropBadge"
        component={VlogAe3DPropBadge}
        durationInFrames={72}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          modelId: 'plot_twist_bolt',
          label: 'PLOT TWIST!',
          sublabel: '3D FX',
          position: 'top-right',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 2.4,
          aspectRatio: '16:9',
        } as VlogAe3DPropBadgeProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeTypoKineticSub"
        component={VlogAeTypoKineticSub}
        durationInFrames={60}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          topText: 'KHÔNG CẦN PHẢI',
          scriptWord: 'diễn đâu',
          bottomLine: 'hội này lầy sẵn từ đầu rồi',
          variant: 'stacked_script',
          accentColor: '#FACC15',
          durationSec: 2.0,
          aspectRatio: '9:16',
        } as VlogAeTypoKineticSubProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeComicHalftone"
        component={VlogAeComicHalftone}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'ỦA ALO?!',
          comicTag: 'PLOT TWIST!',
          accentColor: '#FACC15',
          secondaryColor: '#F43F5E',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeComicHalftoneProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeGlassReceipt"
        component={VlogAeGlassReceipt}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'HÓA ĐƠN KỶ NIỆM',
          item1Label: 'ĐỘ VUI HỘI NÀY',
          item1Val: '99%',
          item2Label: 'ĐỘ BẤT ỔN',
          item2Val: '100%',
          totalLabel: 'TỔNG KẾT',
          totalVal: 'VÔ GIÁ',
          stampText: 'ĐÃ CHỐT!',
          accentColor: '#F59E0B',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeGlassReceiptProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeSpotlightDossier"
        component={VlogAeSpotlightDossier}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'NHÂN VẬT CHÍNH',
          roleTag: 'HỒ SƠ NHÂN VẬT',
          trait1: 'Năng lượng 100%',
          trait2: 'Tâm điểm buổi tiệc',
          ratingText: '10/10',
          accentColor: '#FACC15',
          secondaryColor: '#38BDF8',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeSpotlightDossierProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeCameraViewfinder"
        component={VlogAeCameraViewfinder}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'BẮT TRỌN KHOẢNH KHẮC',
          recLabel: 'REC · 4K 60P',
          lensInfo: 'F1.8 · ISO 200 · AF-C',
          accentColor: '#22C55E',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeCameraViewfinderProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeBreakingNews"
        component={VlogAeBreakingNews}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'DIỄN BIẾN BẤT NGỜ',
          badgeText: 'TIN KHẨN · LIVE',
          tickerText: 'CẬP NHẬT TRỰC TIẾP · KHOẢNH KHẮC KHÔNG THỂ BỎ LỠ · ',
          accentColor: '#DC2626',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeBreakingNewsProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeScrapbookTape"
        component={VlogAeScrapbookTape}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'KỶ NIỆM KHÓ QUÊN',
          memoryTag: 'SCRAPBOOK',
          dateStamp: '2026',
          accentColor: '#F59E0B',
          secondaryColor: '#38BDF8',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeScrapbookTapeProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VlogAeCinemaLetterbox"
        component={VlogAeCinemaLetterbox}
        durationInFrames={54}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          bgSrc: '',
          fgSrc: '',
          headline: 'CAO TRÀO ĐIỆN ẢNH',
          sceneTag: 'ACT II · 2.39:1',
          accentColor: '#FACC15',
          durationSec: 1.8,
          aspectRatio: '16:9',
        } as VlogAeCinemaLetterboxProps}
        calculateMetadata={calcVlogMeta}
      />
      <Composition
        id="VideoThumbnail"
        component={VideoThumbnail}
        durationInFrames={1}
        fps={30}
        width={1280}
        height={720}
        defaultProps={defaultVideoThumbnail}
        calculateMetadata={calcVlogMeta}
      />
    </>
  );
};
