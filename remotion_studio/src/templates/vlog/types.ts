export type VlogTitleStyle =
  | 'cinematic_glass'
  | 'frameless_cinematic'
  | 'editorial_minimal'
  | 'editorial_minimal_line'
  | 'campfire_warm'
  | 'adventure_bold'
  | 'pastel_soft'
  | 'detective_noir'
  | 'comic_pop'
  | 'cinema_letterbox';

export type VlogIntroProps = {
  title: string;
  subtitle: string;
  badgeText?: string;
  disclaimerText?: string;
  accentColor?: string;
  titleStyle?: VlogTitleStyle;
  introLayout?: 'classic' | 'kinetic_slam' | 'magazine_photo' | 'tabloid_stamp' | 'kinetic_grid_meme';
  introPhotos?: string[];
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogChapterProps = {
  chapterNumber: string;
  title: string;
  subtitle?: string;
  accentColor?: string;
  titleStyle?: VlogTitleStyle;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogOutroProps = {
  title: string;
  subtitle: string;
  ctaText: string;
  channelName?: string;
  endingPhotoSrc?: string;
  creditLine?: string;
  accentColor?: string;
  titleStyle?: VlogTitleStyle;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogStickerVariant =
  | 'pill'
  | 'callout'
  | 'lower_third'
  | 'floating_lottie'
  | 'pointer'
  | 'free_pop'
  | 'raw_quote_pop'
  | 'chat_bubble_duo'
  | 'mood_meter'
  | 'time_stamp'
  | 'comic_burst'
  | 'vs_scoreboard'
  | 'sticker_badge_pop'
  | 'photo_polaroid'
  | 'route_tracker'
  | 'context_note'
  | 'reaction_bubble'
  | 'rating_card'
  | 'social_toast'
  | 'face_callout';

export type VlogStickerTrackPoint = {
  t: number;
  x: number;
  y: number;
};

export type VlogStickerProps = {
  reactionSrc?: string;
  photoSrc?: string;
  photoSrc2?: string;
  photoFrame?: 'polaroid' | 'pip' | 'film' | 'tabloid_cover' | 'character_card' | 'wanted_card' | 'ig_story' | 'ticket_pass' | 'magazine_quote' | 'dual_collage';
  photoAspect?: number;
  motion?: string;
  micro?: boolean;
  trackPoints?: VlogStickerTrackPoint[];
  emoji: string;
  label: string;
  sublabel?: string;
  position?:
    | 'top-right'
    | 'top-left'
    | 'top-center'
    | 'mid-left'
    | 'mid-right'
    | 'lower-mid-right'
    | 'bottom-right'
    | 'bottom-left'
    | 'center-left'
    | 'center-right';
  variant?: VlogStickerVariant;
  targetX?: number;
  targetY?: number;
  showArrow?: boolean;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogHookTitleProps = {
  title: string;
  subtitle?: string;
  mode?: 'flash_cut' | 'trailer_montage' | string;
  accentColor?: string;
  vibeStyle?:
    | 'meme_pop'
    | 'case_file'
    | 'cinema_trailer'
    | 'debate_vs'
    | 'foodie_guide'
    | 'travel_stamp'
    | 'a24_minimal'
    | 'podcast_warm'
    | string;
  channelBadge?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogSpeakerBadgeStyle =
  | 'arrow_handdrawn'
  | 'comic_dots'
  | 'peek_edge'
  | 'speaker_pop_moments'
  | 'speaker_turn'
  | 'voice_island'
  | 'avatar_dock'
  | 'discord_ring'
  | 'cutout_pop_card'
  | 'auto_mix';

export type VlogSpeakerBadgeProps = {
  name: string;
  emoji: string;
  lottieStem?: string;
  customStickerSrc?: string;
  customStickerVideoSrc?: string;
  customStickerEffect?: string;
  badgeStyle?: VlogSpeakerBadgeStyle;
  side: 'left' | 'right';
  accentColor?: string;
  leadSec?: number;
  motion?: 'reaction' | 'comeback' | 'punchline';
  reactionSticker?: 'cat' | 'shiba' | 'capybara' | 'duck';
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogStakesTrackerProps = {
  label: string;
  emoji?: string;
  valueText: string;
  prevPct: number;
  targetPct: number;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogSubjectPopoutProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  sublabel?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeSplitCutoutProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  sublabel?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeSpotlightProps = {
  trackPoints: VlogStickerTrackPoint[];
  label: string;
  scoreText: string;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeKineticQuoteProps = {
  quoteText: string;
  tagText?: string;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeMagazineCoverProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  issueText?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeFilmFreezeProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  sceneTag?: string;
  dateStamp?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeCinematicLowerThirdProps = {
  kicker: string;
  title: string;
  subtitle?: string;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeFlashCompareProps = {
  beforeSrc: string;
  afterSrc: string;
  beforeLabel: string;
  afterLabel: string;
  beforeAspect?: number;
  afterAspect?: number;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeStatCounterProps = {
  label: string;
  valueNum: number;
  suffix?: string;
  subtext?: string;
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAePolaroidScatterProps = {
  bgSrc: string;
  fgSrc?: string;
  headline: string;
  dateStamp?: string;
  locationTag?: string;
  accentColor?: string;
  sourceAspect?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeGlitchWhipTitleProps = {
  headline: string;
  subheadline?: string;
  tagText?: string;
  accentColor?: string;
  secondaryColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeHookIntroProps = {
  heroBgSrc: string;
  heroFgSrc?: string;
  flashFrames?: string[];
  headline: string;
  teaserText?: string;
  vibeTag?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeRippedPaperCutoutProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  stickerTag?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeNeonCyberHudProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  stat1Label?: string;
  stat1Pct?: number;
  stat2Label?: string;
  stat2Pct?: number;
  stat3Label?: string;
  stat3Pct?: number;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeVHSRewindFreezeProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  timecode?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeTriptychSlamProps = {
  frames: string[];
  headline: string;
  tagText?: string;
  accentColor?: string;
  secondaryColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeMiHuBrandIntroProps = {
  brandName?: string;
  headline: string;
  teaserText?: string;
  tagline?: string;
  coverPhotoSrc?: string;
  showBrandMark?: boolean;
  flashFrames?: string[];
  accentColor?: string;
  secondaryColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAe3DPropBadgeProps = {
  modelId: string;
  label?: string;
  sublabel?: string;
  position?: 'top-left' | 'top-right' | 'center-left' | 'center-right' | 'bottom-right';
  accentColor?: string;
  secondaryColor?: string;
  externalModelImgSrc?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeTypoKineticSubProps = {
  topText: string;
  scriptWord?: string;
  bottomLine?: string;
  variant?: 'stacked_script' | 'script_editorial' | 'minimal_pop';
  positionPreset?: 'center' | 'upper_left' | 'upper_right' | 'mid_left' | 'mid_right' | 'top_center';
  accentColor?: string;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeComicHalftoneProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  comicTag?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeGlassReceiptProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  item1Label?: string;
  item1Val?: string;
  item2Label?: string;
  item2Val?: string;
  totalLabel?: string;
  totalVal?: string;
  stampText?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeSpotlightDossierProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  roleTag?: string;
  trait1?: string;
  trait2?: string;
  ratingText?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeCameraViewfinderProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  recLabel?: string;
  lensInfo?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeBreakingNewsProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  badgeText?: string;
  tickerText?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeScrapbookTapeProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  memoryTag?: string;
  dateStamp?: string;
  accentColor?: string;
  secondaryColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};

export type VlogAeCinemaLetterboxProps = {
  bgSrc: string;
  fgSrc: string;
  headline: string;
  sceneTag?: string;
  accentColor?: string;
  sourceAspect?: number;
  faceCy?: number;
  faceCx?: number;
  durationSec?: number;
  width?: number;
  height?: number;
  aspectRatio?: '16:9' | '9:16';
};
