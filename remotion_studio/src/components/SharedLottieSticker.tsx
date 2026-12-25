import React, { useEffect, useRef } from 'react';
import { continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { AVAILABLE_LOTTIE_STEMS } from './lottieStickerManifest';

const sharedLottieCache = new Map<string, any>();
const sharedLottiePending = new Map<string, Promise<any>>();
let sharedLottiePromise: Promise<any> | null = null;

function cloneAnimData(data: any): any {
  if (typeof structuredClone === 'function') {
    try { return structuredClone(data); } catch {}
  }
  return JSON.parse(JSON.stringify(data));
}

async function fetchSharedLottieData(stem: string): Promise<any> {
  const cached = sharedLottieCache.get(stem);
  if (cached) return cached;
  let pending = sharedLottiePending.get(stem);
  if (!pending) {
    pending = (async () => {
      const cleanStem = String(stem || '').trim().replace(/^\/+/, '');
      const assetRelPath = cleanStem.includes('/') ? cleanStem : `assets/lottie_stickers/${cleanStem}.json`;
      let resp = await fetch(staticFile(assetRelPath));
      if (!resp.ok && cleanStem !== '2728') {
        resp = await fetch(staticFile('assets/lottie_stickers/2728.json'));
      }
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      sharedLottieCache.set(stem, data);
      return data;
    })().finally(() => {
      sharedLottiePending.delete(stem);
    });
    sharedLottiePending.set(stem, pending);
  }
  return pending;
}

function loadSharedLottieLib(): Promise<any> {
  if (typeof window === 'undefined') return Promise.resolve(null);
  if ((window as any).lottie) return Promise.resolve((window as any).lottie);
  if (!sharedLottiePromise) {
    sharedLottiePromise = new Promise((resolve) => {
      const sc = document.createElement('script');
      sc.src = staticFile('assets/lottie.min.js');
      sc.async = true;
      sc.onload = () => resolve((window as any).lottie || null);
      sc.onerror = () => resolve(null);
      document.head.appendChild(sc);
    });
  }
  return sharedLottiePromise;
}

export function resolveLottieStem(emoji?: string, label?: string): string {
  // Priority 1: Direct Unicode matching from emoji against all 434 Lottie JSON stems
  const em = (emoji || '').trim();
  if (em) {
    const rawCps = Array.from(em)
      .map((ch) => ch.codePointAt(0)?.toString(16).toLowerCase())
      .filter((x): x is string => Boolean(x));
    const noFe0f = rawCps.filter((x) => x !== 'fe0f');
    const cands = [
      rawCps.join('_'),
      noFe0f.join('_'),
      rawCps.length === 1 ? `${rawCps[0]}_fe0f` : '',
      noFe0f.length >= 1 ? noFe0f[0] : '',
      noFe0f.length >= 1 ? `${noFe0f[0]}_fe0f` : '',
    ];
    for (const cand of cands) {
      if (cand && AVAILABLE_LOTTIE_STEMS.has(cand)) return cand;
    }
  }

  // Priority 2: Vietnamese keyword fallback validated against AVAILABLE_LOTTIE_STEMS
  const txt = `${em} ${label || ''}`.toLowerCase();
  const kwRules: Array<[RegExp, string]> = [
    [/🐱|🐈|mèo|meo/, '1f431'],
    [/🦀|cua|ghẹ|hải sản/, '1f980'],
    [/🐟|🐠|cá |ao cá|bắt cá/, '1f41f'],
    [/🎂|bánh kem|sinh nhật/, '1f382'],
    [/🎁|quà|tặng/, '1f381'],
    [/🥳|tiệc|party/, '1f973'],
    [/☕|cà phê|cafe|coffee/, '2615'],
    [/🧋|trà sữa/, '1f9cb'],
    [/🍻|bia|cụng ly|nhậu/, '1f37b'],
    [/🍜|phở|bún|mì|lẩu/, '1f35c'],
    [/🍔|burger/, '1f354'],
    [/🍕|pizza/, '1f355'],
    [/🍽|bữa ăn|món ngon|cơm/, '1f37d_fe0f'],
    [/📦|thùng|xốp|hành lý|vali|va li|đóng gói|gửi hàng/, '1f381'],
    [/⚖|cân|ký|kg|nặng|quá ký/, '1f4aa'],
    [/⏰|delay|trễ|chờ|đợi|sảnh chờ/, '1f62e_200d_1f4a8'],
    [/⚡|trạm sạc|sạc pin|pin|vf3|điện/, '26a1'],
    [/🚗|xe |lái xe|ô tô|cầu|đường|trả xe|cao tốc/, '1f697'],
    [/✈|máy bay|bay|sân bay|cất cánh|hạ cánh/, '1f680'],
    [/🔔|thông báo|bảng|nội quy|lưu ý/, '1f514'],
    [/💸|bill|tiền|giá|thanh toán|phí/, '1f4b8'],
    [/🛒|mua sắm|siêu thị|chợ/, '1f6d2'],
    [/🏆|chấm điểm|đánh giá|review|top/, '1f3c6'],
    [/📸|sảnh|góc|check-in|khách sạn|phòng|chụp ảnh|máy ảnh/, '1f4f8'],
    [/🌧|☔|mưa|dầm mưa|ướt/, '1f4a7'],
    [/🌊|sóng|biển|bãi biển/, '1f30a'],
    [/🏔|⛰|núi|đèo|hang đá|cắm trại|lều/, '1f3d5_fe0f'],
    [/🗺|bản đồ|lộ trình|chặng|qua cầu/, '1f3af'],
    [/👀|nhìn|xem kìa|soi/, '1f440'],
    [/😂|🤣|cười|hài/, '1f602'],
    [/😍|🥰|mê|yêu quá/, '1f60d'],
    [/🤩|đỉnh|xuất sắc|xịn/, '1f929'],
    [/😮|😲|wow|bất ngờ|trời ơi/, '1f62e'],
    [/🔥|lửa|nướng|bếp|cháy|hot|deal/, '1f525'],
    [/🌈|cầu vồng|đảo|mùa hè/, '1f308'],
    [/☀️|🌞|nắng|sáng|bình minh|hoàng hôn|🌅/, '1f31e'],
    [/🌙|đêm|khuya|ngủ|sao đêm/, '1f31b'],
    [/🌸|hoa|cảnh|vườn|đẹp/, '1f338'],
    [/🍀|🌿|🍃|rừng|cây|cỏ|thiên nhiên/, '1f340'],
    [/🎉|🎊|chúc mừng|vui|lễ/, '1f389'],
    [/🚀|đi|đường|hành trình|du lịch/, '1f680'],
    [/❤️|💖|tim|yêu|thích|chill/, '2764_fe0f'],
    [/⚡|năng lượng|nhanh|sốc/, '26a1'],
    [/✅|chuẩn|ok|xong/, '2705'],
    [/👍|hay|tốt/, '1f44d'],
    [/💡|mẹo|ý tưởng/, '1f4a1'],
    [/🌟|⭐|kỷ niệm/, '1f31f'],
  ];
  for (const [re, stem] of kwRules) {
    if (re.test(txt) && AVAILABLE_LOTTIE_STEMS.has(stem)) return stem;
  }

  return '2728';
}

export const SharedLottieSticker: React.FC<{
  stem: string;
  size: number;
  startFrame?: number;
}> = React.memo(({ stem, size, startFrame = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const boxRef = useRef<HTMLDivElement>(null);
  const animRef = useRef<any>(null);

  useEffect(() => {
    let cancelled = false;
    const handle = delayRender(`SharedLottie:${stem}`);
    (async () => {
      try {
        const lottieLib = await loadSharedLottieLib();
        if (!lottieLib) throw new Error('lottie.min.js unavailable');
        const animData = await fetchSharedLottieData(stem);
        if (cancelled || !boxRef.current) return;
        boxRef.current.innerHTML = '';
        const anim = lottieLib.loadAnimation({
          container: boxRef.current,
          renderer: 'svg',
          loop: true,
          autoplay: false,
          animationData: cloneAnimData(animData),
        });
        animRef.current = anim;
        const totalLottieFrames = Math.max(1, anim.totalFrames || 60);
        const lottieFps = anim.frameRate || 30;
        const elapsedSec = Math.max(0, (frame - startFrame) / Math.max(1, fps));
        anim.goToAndStop((elapsedSec * lottieFps) % totalLottieFrames, true);
      } catch {
        // Graceful no-op if unavailable
      } finally {
        continueRender(handle);
      }
    })();
    return () => {
      cancelled = true;
      if (animRef.current) {
        try {
          animRef.current.destroy();
        } catch {}
        animRef.current = null;
      }
    };
  }, [stem]);

  useEffect(() => {
    const anim = animRef.current;
    if (!anim) return;
    const totalLottieFrames = Math.max(1, anim.totalFrames || 60);
    const lottieFps = anim.frameRate || 30;
    const elapsedSec = Math.max(0, (frame - startFrame) / Math.max(1, fps));
    anim.goToAndStop((elapsedSec * lottieFps) % totalLottieFrames, true);
  }, [frame, fps, startFrame]);

  return (
    <div
      ref={boxRef}
      style={{
        width: size,
        height: size,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    />
  );
});
