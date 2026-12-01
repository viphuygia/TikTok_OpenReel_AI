import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AbsoluteFill, continueRender, delayRender, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import {
  VN_HOANG_SA_ISLANDS,
  VN_MAINLAND_HD,
  VN_PHU_QUOC_HD,
  VN_TRUONG_SA_ISLANDS,
} from './vietnamGeoData';

export interface RouteStop {
  name: string;
  lat: number;
  lon: number;
  vehicle?: 'car' | 'plane';
}

export interface ThreeTitleGlassProps {
  title: string;
  subtitle?: string;
  accentColor?: string;
  aspectRatio?: '16:9' | '9:16';
  durationSec?: number;
}

export interface RoadSegment {
  vehicle: 'car' | 'plane';
  points: [number, number][];
}

export interface ThreeTravelMapProps {
  title: string;
  subtitle?: string;
  routePoints?: string[];
  stops?: RouteStop[];
  roadSegments?: RoadSegment[];
  mapTextureUrl?: string;
  mapBounds?: { minLon: number; maxLon: number; minLat: number; maxLat: number };
  carColor?: string;
  showCharacters?: boolean;
  showTrees?: boolean;
  cameraMode?: 'chase' | 'overview';
  mapTheme?: 'emerald_relief' | 'satellite_dark' | 'warm_editorial';
  vehicleModelUrl?: string;
  characterModelUrl?: string;
  landmarkModelUrl?: string;
  accentColor?: string;
  aspectRatio?: '16:9' | '9:16';
  durationSec?: number;
}

export interface ThreePolaroidWallProps {
  title: string;
  subtitle?: string;
  photos?: string[];
  accentColor?: string;
  aspectRatio?: '16:9' | '9:16';
  durationSec?: number;
}

function lonLatToWorld(lon: number, lat: number): { x: number; y2d: number; z: number } {
  const x = (lon - 108.5) * 1.12;
  const y2d = (lat - 15.2) * 1.12;
  return { x, y2d, z: -y2d };
}

function hexToThreeColor(hex?: string, fallback = '#f59e0b'): THREE.Color {
  try {
    return new THREE.Color(hex && hex.startsWith('#') ? hex : fallback);
  } catch {
    return new THREE.Color(fallback);
  }
}

function createReliefTexture(theme: string): THREE.CanvasTexture {
  const cvs = document.createElement('canvas');
  cvs.width = 512;
  cvs.height = 512;
  const ctx = cvs.getContext('2d')!;
  const grad = ctx.createLinearGradient(0, 0, 512, 512);
  if (theme === 'satellite_dark') {
    grad.addColorStop(0, '#0f3d2e');
    grad.addColorStop(0.5, '#134e4a');
    grad.addColorStop(1, '#0c4a6e');
  } else if (theme === 'warm_editorial') {
    grad.addColorStop(0, '#854d0e');
    grad.addColorStop(0.5, '#65a30d');
    grad.addColorStop(1, '#15803d');
  } else {
    grad.addColorStop(0, '#166534');
    grad.addColorStop(0.45, '#15803d');
    grad.addColorStop(1, '#047857');
  }
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 512);

  // Subtle topographic contour & terrain variation
  for (let i = 0; i < 48; i++) {
    const cx = ((i * 97) % 512);
    const cy = ((i * 151) % 512);
    const r = 28 + (i % 5) * 18;
    const rg = ctx.createRadialGradient(cx, cy, 2, cx, cy, r);
    rg.addColorStop(0, theme === 'satellite_dark' ? 'rgba(52,211,153,0.18)' : 'rgba(163,230,53,0.16)');
    rg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rg;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fill();
  }
  const tex = new THREE.CanvasTexture(cvs);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(0.18, 0.18);
  return tex;
}

function buildPineTree(scale = 1): THREE.Group {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(
    new THREE.CylinderGeometry(0.03 * scale, 0.045 * scale, 0.16 * scale, 8),
    new THREE.MeshStandardMaterial({ color: '#78350f', roughness: 0.9 })
  );
  trunk.position.y = 0.08 * scale;
  trunk.castShadow = true;
  g.add(trunk);
  const foliageMat = new THREE.MeshStandardMaterial({ color: '#22c55e', roughness: 0.75 });
  [0, 1, 2].forEach((lvl) => {
    const cone = new THREE.Mesh(
      new THREE.ConeGeometry((0.18 - lvl * 0.04) * scale, 0.22 * scale, 9),
      foliageMat
    );
    cone.position.y = (0.20 + lvl * 0.12) * scale;
    cone.castShadow = true;
    g.add(cone);
  });
  return g;
}

function buildMountainPeak(scale = 1, theme = 'emerald_relief'): THREE.Group {
  const g = new THREE.Group();
  const rockColor = theme === 'satellite_dark' ? '#1e3a3a' : '#2f6f4e';
  const peak = new THREE.Mesh(
    new THREE.ConeGeometry(0.32 * scale, 0.45 * scale, 7),
    new THREE.MeshStandardMaterial({ color: rockColor, roughness: 0.85, flatShading: true })
  );
  peak.position.y = 0.22 * scale;
  peak.castShadow = true;
  peak.receiveShadow = true;
  g.add(peak);
  const snow = new THREE.Mesh(
    new THREE.ConeGeometry(0.11 * scale, 0.15 * scale, 7),
    new THREE.MeshStandardMaterial({ color: '#e2e8f0', roughness: 0.6, flatShading: true })
  );
  snow.position.y = 0.38 * scale;
  g.add(snow);
  return g;
}

function buildCloudCluster(scale = 1): THREE.Group {
  const g = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.95, transparent: true, opacity: 0.72 });
  [[-0.3, 0, 0, 0.28], [0, 0.1, 0.05, 0.36], [0.32, 0.02, -0.05, 0.26]].forEach(([x, y, z, r]) => {
    const m = new THREE.Mesh(new THREE.SphereGeometry(r * scale, 12, 12), mat);
    m.position.set(x * scale, y * scale, z * scale);
    g.add(m);
  });
  return g;
}

function buildVF3Car(bodyHex: string): THREE.Group {
  const g = new THREE.Group();
  const bodyMat = new THREE.MeshPhysicalMaterial({
    color: hexToThreeColor(bodyHex, '#facc15'),
    roughness: 0.22,
    metalness: 0.3,
    clearcoat: 0.9,
    clearcoatRoughness: 0.15,
  });
  const roofMat = new THREE.MeshPhysicalMaterial({ color: '#f8fafc', roughness: 0.25, clearcoat: 0.8 });
  const glassMat = new THREE.MeshPhysicalMaterial({ color: '#0f172a', roughness: 0.08, metalness: 0.9, clearcoat: 1.0 });
  const wheelMat = new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.8 });
  const rimMat = new THREE.MeshStandardMaterial({ color: '#e2e8f0', metalness: 0.85, roughness: 0.18 });
  const vLightMat = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#e0f2fe', emissiveIntensity: 1.6 });
  const tailMat = new THREE.MeshStandardMaterial({ color: '#ef4444', emissive: '#ef4444', emissiveIntensity: 1.2 });

  // Rounded SUV silhouette via ExtrudeGeometry along X
  const profile = new THREE.Shape();
  profile.moveTo(-0.56, 0.12);
  profile.lineTo(0.54, 0.12);
  profile.quadraticCurveTo(0.60, 0.14, 0.58, 0.34);
  profile.lineTo(0.32, 0.39);
  profile.lineTo(0.18, 0.62);
  profile.lineTo(-0.44, 0.62);
  profile.quadraticCurveTo(-0.55, 0.56, -0.56, 0.36);
  profile.closePath();

  const bodyGeo = new THREE.ExtrudeGeometry(profile, {
    depth: 0.62,
    bevelEnabled: true,
    bevelThickness: 0.05,
    bevelSize: 0.04,
    bevelSegments: 3,
  });
  bodyGeo.center();
  bodyGeo.rotateY(-Math.PI / 2); // +Z forward
  const bodyMesh = new THREE.Mesh(bodyGeo, bodyMat);
  bodyMesh.position.y = 0.36;
  bodyMesh.castShadow = true;
  g.add(bodyMesh);

  // Tinted wrap-around windshield & side windows
  const cabin = new THREE.Mesh(new THREE.BoxGeometry(0.64, 0.22, 0.64), glassMat);
  cabin.position.set(0, 0.48, -0.09);
  g.add(cabin);

  const roof = new THREE.Mesh(new THREE.BoxGeometry(0.66, 0.05, 0.66), roofMat);
  roof.position.set(0, 0.60, -0.09);
  roof.castShadow = true;
  g.add(roof);

  // 4 chunky wheels with alloy rims
  const wheelGeo = new THREE.CylinderGeometry(0.14, 0.14, 0.10, 20);
  wheelGeo.rotateZ(Math.PI / 2);
  const rimGeo = new THREE.CylinderGeometry(0.08, 0.08, 0.11, 12);
  rimGeo.rotateZ(Math.PI / 2);
  const wheelCoords: [number, number][] = [[-0.35, 0.34], [0.35, 0.34], [-0.35, -0.34], [0.35, -0.34]];
  wheelCoords.forEach(([wx, wz]) => {
    const w = new THREE.Mesh(wheelGeo, wheelMat);
    w.position.set(wx, 0.14, wz);
    w.castShadow = true;
    const r = new THREE.Mesh(rimGeo, rimMat);
    r.position.set(wx, 0.14, wz);
    g.add(w, r);
  });

  // VinFast signature V-wing LED front & rear strips
  const frontBar = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.045, 0.03), vLightMat);
  frontBar.position.set(0, 0.28, 0.62);
  g.add(frontBar);
  const rearBar = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.05, 0.03), tailMat);
  rearBar.position.set(0, 0.30, -0.62);
  g.add(rearBar);

  return g;
}

function buildAirplane(): THREE.Group {
  const g = new THREE.Group();
  const hullMat = new THREE.MeshPhysicalMaterial({ color: '#f8fafc', roughness: 0.2, metalness: 0.45, clearcoat: 0.9 });
  const accentMat = new THREE.MeshStandardMaterial({ color: '#0ea5e9', emissive: '#0284c7', emissiveIntensity: 0.45 });
  const engMat = new THREE.MeshStandardMaterial({ color: '#334155', metalness: 0.7, roughness: 0.3 });

  const fuse = new THREE.Mesh(new THREE.CapsuleGeometry(0.11, 0.95, 8, 16), hullMat);
  fuse.rotation.x = Math.PI / 2;
  fuse.castShadow = true;
  g.add(fuse);

  const wingShape = new THREE.Shape();
  wingShape.moveTo(0, 0.22);
  wingShape.lineTo(0.75, -0.18);
  wingShape.lineTo(0.75, -0.30);
  wingShape.lineTo(0, -0.05);
  wingShape.lineTo(-0.75, -0.30);
  wingShape.lineTo(-0.75, -0.18);
  wingShape.closePath();
  const wingsGeo = new THREE.ExtrudeGeometry(wingShape, { depth: 0.03, bevelEnabled: true, bevelThickness: 0.01, bevelSize: 0.01 });
  wingsGeo.rotateX(Math.PI / 2);
  const wings = new THREE.Mesh(wingsGeo, hullMat);
  wings.position.set(0, 0.02, 0.08);
  wings.castShadow = true;
  g.add(wings);

  [-0.28, 0.28].forEach((ex) => {
    const eng = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.055, 0.22, 12), engMat);
    eng.rotation.x = Math.PI / 2;
    eng.position.set(ex, -0.04, 0.05);
    g.add(eng);
  });

  const tailH = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.025, 0.16), accentMat);
  tailH.position.set(0, 0.04, -0.46);
  g.add(tailH);

  const tailV = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.28, 0.22), accentMat);
  tailV.position.set(0, 0.16, -0.45);
  tailV.castShadow = true;
  g.add(tailV);

  return g;
}

function buildTravelerCharacter(shirtHex: string, wavePhase = 0): THREE.Group {
  const g = new THREE.Group();
  const skinMat = new THREE.MeshStandardMaterial({ color: '#fbd3b6', roughness: 0.55 });
  const shirtMat = new THREE.MeshStandardMaterial({ color: hexToThreeColor(shirtHex, '#38bdf8'), roughness: 0.5 });
  const pantsMat = new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.7 });
  const packMat = new THREE.MeshStandardMaterial({ color: '#f97316', roughness: 0.65 });
  const hatMat = new THREE.MeshStandardMaterial({ color: '#fef08a', roughness: 0.7 });

  const legL = new THREE.Mesh(new THREE.CapsuleGeometry(0.048, 0.18, 4, 8), pantsMat);
  legL.position.set(-0.07, 0.14, 0);
  const legR = new THREE.Mesh(new THREE.CapsuleGeometry(0.048, 0.18, 4, 8), pantsMat);
  legR.position.set(0.07, 0.14, 0);
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.12, 0.18, 6, 12), shirtMat);
  torso.position.set(0, 0.42, 0);
  torso.castShadow = true;
  const backpack = new THREE.Mesh(new THREE.BoxGeometry(0.20, 0.22, 0.12), packMat);
  backpack.position.set(0, 0.43, -0.14);
  backpack.castShadow = true;
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.135, 16, 16), skinMat);
  head.position.set(0, 0.70, 0);
  head.castShadow = true;
  const hatBrim = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.23, 0.02, 18), hatMat);
  hatBrim.position.set(0, 0.78, 0);
  const hatTop = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.11, 18), hatMat);
  hatTop.position.set(0, 0.84, 0);

  const armL = new THREE.Mesh(new THREE.CapsuleGeometry(0.038, 0.16, 4, 8), shirtMat);
  armL.position.set(-0.19, 0.40, 0);
  const armR = new THREE.Mesh(new THREE.CapsuleGeometry(0.038, 0.16, 4, 8), shirtMat);
  armR.position.set(0.19, 0.48, 0);
  armR.rotation.z = -0.75 - Math.sin(wavePhase) * 0.35;

  g.add(legL, legR, torso, backpack, head, hatBrim, hatTop, armL, armR);
  return g;
}

function normalizeLoadedModel(obj: THREE.Object3D, targetSize: number): THREE.Group {
  const wrap = new THREE.Group();
  const box = new THREE.Box3().setFromObject(obj);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);
  const maxDim = Math.max(0.001, size.x, size.y, size.z);
  const sc = targetSize / maxDim;
  obj.scale.setScalar(sc);
  obj.position.set(-center.x * sc, -box.min.y * sc, -center.z * sc);
  obj.traverse((ch: any) => {
    if (ch.isMesh) {
      ch.castShadow = true;
      ch.receiveShadow = true;
    }
  });
  wrap.add(obj);
  return wrap;
}

export const ThreeTitleGlass: React.FC<ThreeTitleGlassProps> = ({
  title,
  subtitle = '',
  accentColor = '#38BDF8',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    group: THREE.Group;
    particles: THREE.Points;
  } | null>(null);

  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 90 } });
  const fadeOut = interpolate(frame, [Math.max(0, durationInFrames - 15), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
    renderer.setSize(width, height, false);
    renderer.setPixelRatio(1);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#060913');
    scene.fog = new THREE.FogExp2('#060913', 0.045);

    const camera = new THREE.PerspectiveCamera(50, width / Math.max(1, height), 0.1, 100);
    camera.position.set(0, 0, 10);

    const accent = hexToThreeColor(accentColor, '#38BDF8');
    scene.add(new THREE.AmbientLight('#ffffff', 0.85));
    const p1 = new THREE.PointLight(accent, 45, 35);
    p1.position.set(4, 4, 6);
    scene.add(p1);

    const group = new THREE.Group();
    const ringGeo = new THREE.TorusGeometry(3.1, 0.06, 20, 96);
    const ringMat = new THREE.MeshStandardMaterial({ color: accent, emissive: accent, emissiveIntensity: 0.55, metalness: 0.7, roughness: 0.25 });
    group.add(new THREE.Mesh(ringGeo, ringMat));
    scene.add(group);

    const count = 420;
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r1 = (Math.sin(i * 12.9898) * 43758.5453) % 1;
      const r2 = (Math.sin(i * 78.233) * 43758.5453) % 1;
      const r3 = (Math.sin(i * 45.164) * 43758.5453) % 1;
      pos[i * 3] = (Math.abs(r1) - 0.5) * 24;
      pos[i * 3 + 1] = (Math.abs(r2) - 0.5) * 16;
      pos[i * 3 + 2] = (Math.abs(r3) - 0.5) * 18 - 2;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const pMat = new THREE.PointsMaterial({ color: accent, size: 0.11, transparent: true, opacity: 0.85 });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    stateRef.current = { renderer, scene, camera, group, particles };
    return () => {
      ringGeo.dispose();
      ringMat.dispose();
      pGeo.dispose();
      pMat.dispose();
      renderer.dispose();
      stateRef.current = null;
    };
  }, [width, height, accentColor]);

  useEffect(() => {
    const st = stateRef.current;
    if (!st) return;
    st.camera.position.z = interpolate(progress, [0, 1], [11.5, 8.8]);
    st.group.rotation.y = progress * 0.9 - 0.35;
    st.particles.rotation.y = progress * 0.35;
    st.renderer.render(st.scene, st.camera);
  }, [progress]);

  const isPortrait = height > width;
  const titleSize = isPortrait ? Math.round(width * 0.068) : Math.round(width * 0.044);
  const subSize = isPortrait ? Math.round(width * 0.034) : Math.round(width * 0.021);

  return (
    <AbsoluteFill style={{ backgroundColor: '#060913', opacity: fadeOut }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: '100%', height: '100%', display: 'block' }} />
      <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', padding: isPortrait ? '0 56px' : '0 120px', perspective: '1000px' }}>
        <div
          style={{
            transform: `translateY(${(1 - enter) * 28}px) scale(${0.92 + enter * 0.08}) rotateX(${(1 - enter) * 10}deg)`,
            opacity: enter,
            background: 'rgba(10, 14, 26, 0.58)',
            border: `2px solid ${accentColor}`,
            boxShadow: `0 24px 70px rgba(0,0,0,0.65), 0 0 36px ${accentColor}44`,
            borderRadius: 28,
            padding: isPortrait ? '36px 40px' : '40px 64px',
            textAlign: 'center',
            maxWidth: isPortrait ? '90%' : '76%',
          }}
        >
          <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 900, fontSize: titleSize, lineHeight: 1.18, color: '#FFFFFF', textTransform: 'uppercase' }}>
            {title || 'HÀNH TRÌNH TRẢI NGHIỆM'}
          </div>
          {subtitle ? (
            <div style={{ marginTop: 14, fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 600, fontSize: subSize, color: '#E2E8F0' }}>{subtitle}</div>
          ) : null}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const ThreeTravelMap: React.FC<ThreeTravelMapProps> = ({
  title,
  subtitle = '',
  routePoints = ['TP.HCM', 'Đà Nẵng', 'Huế', 'Hội An'],
  stops,
  roadSegments,
  mapTextureUrl = '',
  mapBounds,
  carColor = '#facc15',
  showCharacters = true,
  showTrees = true,
  cameraMode = 'chase',
  mapTheme = 'emerald_relief',
  vehicleModelUrl = '',
  characterModelUrl = '',
  landmarkModelUrl = '',
  accentColor = '#34D399',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [islandLabels, setIslandLabels] = useState<{ hs: { x: number; y: number }; ts: { x: number; y: number } }>({
    hs: { x: 0.72, y: 0.42 },
    ts: { x: 0.76, y: 0.68 },
  });

  const resolvedStops: RouteStop[] = useMemo(() => {
    if (Array.isArray(stops) && stops.length >= 2) return stops;
    const fallbackCoords: Record<string, [number, number, 'car' | 'plane']> = {
      'tp.hcm': [10.77, 106.70, 'plane'],
      'sài gòn': [10.77, 106.70, 'plane'],
      'hà nội': [21.02, 105.85, 'plane'],
      'đà nẵng': [16.05, 108.20, 'car'],
      'huế': [16.46, 107.59, 'car'],
      'hội an': [15.88, 108.33, 'car'],
      'nha trang': [12.23, 109.19, 'car'],
      'đà lạt': [11.94, 108.45, 'car'],
      'phú quốc': [10.28, 103.98, 'plane'],
    };
    const pts = (routePoints || ['TP.HCM', 'Đà Nẵng', 'Huế']).filter(Boolean);
    return pts.map((name, idx) => {
      const k = name.trim().toLowerCase();
      const found = fallbackCoords[k] || [12.0 + idx * 2.1, 107.2 + (idx % 2) * 0.9, idx === 0 ? 'plane' : 'car'];
      return { name, lat: found[0], lon: found[1], vehicle: found[2] };
    });
  }, [stops, routePoints]);

  const [hudLeg, setHudLeg] = useState<{ idx: number; km: number }>({ idx: 0, km: 0 });

  const totalApproxKm = useMemo(() => {
    let km = 0;
    for (let i = 1; i < resolvedStops.length; i++) {
      const a = resolvedStops[i - 1];
      const b = resolvedStops[i];
      const dLat = (b.lat - a.lat) * 111;
      const dLon = (b.lon - a.lon) * 105;
      km += Math.sqrt(dLat * dLat + dLon * dLon);
    }
    return Math.round(km);
  }, [resolvedStops]);

  const stateRef = useRef<{
    renderer: THREE.WebGLRenderer;
    composer: EffectComposer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    car: THREE.Group;
    plane: THREE.Group;
    traveler: THREE.Group;
    pulseRings: THREE.Mesh[];
    legEntries: {
      curve: THREE.CatmullRomCurve3;
      routeGeo: THREE.TubeGeometry;
      indexCount: number;
      startT: number;
      endT: number;
      vehicle: 'car' | 'plane';
      legIdx: number;
    }[];
    hsPos: THREE.Vector3;
    tsPos: THREE.Vector3;
  } | null>(null);

  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const enter = spring({ frame, fps, config: { damping: 15, stiffness: 85 } });
  const fadeOut = interpolate(frame, [Math.max(0, durationInFrames - 12), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const hasAsyncAssets = Boolean(vehicleModelUrl || characterModelUrl || landmarkModelUrl);
    const renderHandle = hasAsyncAssets ? delayRender('Loading 3D GLB models') : null;
    let cancelled = false;

    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
    renderer.setSize(width, height, false);
    renderer.setPixelRatio(1);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;

    const pmrem = new THREE.PMREMGenerator(renderer);
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const themeCfg =
      mapTheme === 'satellite_dark'
        ? { bg: '#050d1a', sea: '#050d1a', land: '#13382c', border: '#38bdf8', grid1: '#1e3a8a', grid2: '#0b1c36' }
        : mapTheme === 'warm_editorial'
        ? { bg: '#0e1b2b', sea: '#0e1b2b', land: '#2d5a3c', border: '#fbbf24', grid1: '#1e3a5f', grid2: '#12243b' }
        : { bg: '#06182c', sea: '#06182c', land: '#14533c', border: '#4ade80', grid1: '#164e63', grid2: '#09243d' };

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(themeCfg.bg);
    scene.environment = envTex;
    scene.fog = new THREE.FogExp2(themeCfg.bg, 0.0085);

    const isPortrait = height > width;
    const camera = new THREE.PerspectiveCamera(isPortrait ? 50 : 42, width / Math.max(1, height), 0.1, 220);

    // Studio 3-point lighting with soft shadows
    scene.add(new THREE.HemisphereLight('#e0f2fe', '#09111f', 0.95));
    const sun = new THREE.DirectionalLight('#fffbeb', 1.85);
    sun.position.set(16, 28, 16);
    sun.castShadow = true;
    sun.shadow.mapSize.width = 2048;
    sun.shadow.mapSize.height = 2048;
    sun.shadow.camera.near = 2;
    sun.shadow.camera.far = 75;
    sun.shadow.camera.left = -22;
    sun.shadow.camera.right = 22;
    sun.shadow.camera.top = 22;
    sun.shadow.camera.bottom = -22;
    sun.shadow.bias = -0.0004;
    scene.add(sun);

    const rimLight = new THREE.DirectionalLight('#38bdf8', 0.55);
    rimLight.position.set(-14, 12, -14);
    scene.add(rimLight);

    // Seamless infinite ocean + subtle graticule grid
    const seaGeo = new THREE.PlaneGeometry(360, 360);
    seaGeo.rotateX(-Math.PI / 2);
    const seaMat = new THREE.MeshStandardMaterial({ color: themeCfg.sea, roughness: 0.42, metalness: 0.22 });
    const sea = new THREE.Mesh(seaGeo, seaMat);
    sea.position.y = -0.05;
    sea.receiveShadow = true;
    scene.add(sea);

    const grid = new THREE.GridHelper(180, 90, themeCfg.grid1, themeCfg.grid2);
    grid.position.y = -0.03;
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.24;
    scene.add(grid);

    // Clean, smooth PBR material for Vietnam 3D landmass (no blotchy 2D canvas texture)
    const landMat = new THREE.MeshPhysicalMaterial({
      color: themeCfg.land,
      roughness: 0.48,
      metalness: 0.08,
      clearcoat: 0.25,
      clearcoatRoughness: 0.4,
    });

    // High-res Vietnam Mainland (Natural Earth 10m)
    const vnShape = new THREE.Shape();
    VN_MAINLAND_HD.forEach(([lon, lat], i) => {
      const p = lonLatToWorld(lon, lat);
      if (i === 0) vnShape.moveTo(p.x, p.y2d);
      else vnShape.lineTo(p.x, p.y2d);
    });
    vnShape.closePath();

    const landGeo = new THREE.ExtrudeGeometry(vnShape, {
      depth: 0.30,
      bevelEnabled: true,
      bevelThickness: 0.06,
      bevelSize: 0.04,
      bevelSegments: 3,
    });
    landGeo.rotateX(-Math.PI / 2);
    const mainlandMesh = new THREE.Mesh(landGeo, landMat);
    mainlandMesh.receiveShadow = true;
    mainlandMesh.castShadow = true;
    scene.add(mainlandMesh);

    // High-res Phú Quốc Island
    const pqShape = new THREE.Shape();
    VN_PHU_QUOC_HD.forEach(([lon, lat], i) => {
      const p = lonLatToWorld(lon, lat);
      if (i === 0) pqShape.moveTo(p.x, p.y2d);
      else pqShape.lineTo(p.x, p.y2d);
    });
    pqShape.closePath();
    const pqGeo = new THREE.ExtrudeGeometry(pqShape, { depth: 0.26, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.03, bevelSegments: 2 });
    pqGeo.rotateX(-Math.PI / 2);
    const pqMesh = new THREE.Mesh(pqGeo, landMat);
    pqMesh.receiveShadow = true;
    scene.add(pqMesh);

    // Crisp glowing coastline outline
    const borderPts = VN_MAINLAND_HD.map(([lon, lat]) => {
      const p = lonLatToWorld(lon, lat);
      return new THREE.Vector3(p.x, 0.38, p.z);
    });
    borderPts.push(borderPts[0].clone());
    scene.add(
      new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(borderPts),
        new THREE.LineBasicMaterial({ color: themeCfg.border, transparent: true, opacity: 0.85 })
      )
    );

    // Sovereign Islands using smooth organic island domes (no harsh green cylinders)
    const addIsland = (lon: number, lat: number, rad: number) => {
      const p = lonLatToWorld(lon, lat);
      const reef = new THREE.Mesh(
        new THREE.RingGeometry(rad * 1.1, rad * 1.7, 24),
        new THREE.MeshBasicMaterial({ color: '#38bdf8', side: THREE.DoubleSide, transparent: true, opacity: 0.30 })
      );
      reef.rotation.x = -Math.PI / 2;
      reef.position.set(p.x, 0.01, p.z);
      scene.add(reef);

      const domeGeo = new THREE.SphereGeometry(rad * 1.15, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.5);
      const dome = new THREE.Mesh(domeGeo, landMat);
      dome.scale.set(1, 0.45, 1);
      dome.position.set(p.x, 0.0, p.z);
      dome.castShadow = true;
      dome.receiveShadow = true;
      scene.add(dome);
      return new THREE.Vector3(p.x, 0.25, p.z);
    };

    addIsland(106.60, 8.68, 0.12);  // Côn Đảo
    addIsland(109.12, 15.38, 0.08); // Lý Sơn
    addIsland(107.72, 20.13, 0.07); // Bạch Long Vĩ

    // Quần đảo Hoàng Sa & Quần đảo Trường Sa
    VN_HOANG_SA_ISLANDS.forEach((isl) => addIsland(isl.lon, isl.lat, isl.r * 0.95));
    VN_TRUONG_SA_ISLANDS.forEach((isl) => addIsland(isl.lon, isl.lat, isl.r * 0.95));
    const hsCenter = lonLatToWorld(112.0, 16.45);
    const tsCenter = lonLatToWorld(113.8, 9.85);
    const hsPos = new THREE.Vector3(hsCenter.x, 0.35, hsCenter.z);
    const tsPos = new THREE.Vector3(tsCenter.x, 0.35, tsCenter.z);

    // Subtle proportional trees if enabled
    if (showTrees) {
      const mtnSpots: [number, number, number][] = [
        [103.85, 22.33, 0.65], [104.95, 22.75, 0.58], [107.7, 15.2, 0.58], [108.45, 11.95, 0.62],
      ];
      mtnSpots.forEach(([lon, lat, sc]) => {
        const p = lonLatToWorld(lon, lat);
        const mtn = buildMountainPeak(sc, mapTheme);
        mtn.position.set(p.x, 0.34, p.z);
        scene.add(mtn);
      });
      const treeSpots: [number, number, number][] = [
        [105.4, 21.6, 0.40], [105.6, 19.3, 0.38], [107.2, 16.5, 0.40],
        [108.1, 14.3, 0.40], [107.5, 11.4, 0.42], [105.5, 9.8, 0.38],
      ];
      treeSpots.forEach(([lon, lat, sc]) => {
        const p = lonLatToWorld(lon, lat);
        const tr = buildPineTree(sc);
        tr.position.set(p.x, 0.34, p.z);
        scene.add(tr);
      });
    }

    // Build per-leg CatmullRomCurve3 & measure true arc-length so plane/car transitions are 100% accurate
    const stopVecs = resolvedStops.map((s) => {
      const p = lonLatToWorld(s.lon, s.lat);
      return new THREE.Vector3(p.x, 0.38, p.z);
    });

    const rawLegs: { pts: THREE.Vector3[]; vehicle: 'car' | 'plane'; legIdx: number }[] = [];
    if (Array.isArray(roadSegments) && roadSegments.length > 0) {
      roadSegments.forEach((seg, idx) => {
        const pts3d = (seg.points || []).map(([lat, lon]) => {
          const p = lonLatToWorld(lon, lat);
          return new THREE.Vector3(p.x, 0.38, p.z);
        });
        if (pts3d.length >= 2) {
          rawLegs.push({ pts: pts3d, vehicle: seg.vehicle === 'plane' ? 'plane' : 'car', legIdx: idx });
        }
      });
    }
    if (!rawLegs.length) {
      for (let i = 0; i < stopVecs.length - 1; i++) {
        rawLegs.push({
          pts: [stopVecs[i], stopVecs[i + 1]],
          vehicle: resolvedStops[i]?.vehicle || (i === 0 ? 'plane' : 'car'),
          legIdx: i,
        });
      }
    }

    const legCurves = rawLegs.map((rl) => new THREE.CatmullRomCurve3(rl.pts, false, 'catmullrom', 0.2));
    const rawLengths = legCurves.map((c) => Math.max(0.25, c.getLength()));
    const sumRaw = rawLengths.reduce((a, b) => a + b, 0) || 1;
    // Give short car legs at least ~18% share so short city-to-city hops are clearly visible
    const minShare = 0.18 / Math.max(1, legCurves.length);
    const weights = rawLengths.map((l) => Math.max(minShare, l / sumRaw));
    const sumW = weights.reduce((a, b) => a + b, 0) || 1;

    const legEntries: {
      curve: THREE.CatmullRomCurve3;
      routeGeo: THREE.TubeGeometry;
      indexCount: number;
      startT: number;
      endT: number;
      vehicle: 'car' | 'plane';
      legIdx: number;
    }[] = [];

    const guideMat = new THREE.MeshBasicMaterial({ color: '#94a3b8', transparent: true, opacity: 0.26 });
    const routeMat = new THREE.MeshStandardMaterial({
      color: hexToThreeColor(accentColor, '#38BDF8'),
      emissive: hexToThreeColor(accentColor, '#38BDF8'),
      emissiveIntensity: 1.45,
      roughness: 0.25,
    });

    let accT = 0;
    legCurves.forEach((lCurve, i) => {
      const share = weights[i] / sumW;
      const startT = accT;
      const endT = i === legCurves.length - 1 ? 1.0 : accT + share;
      accT = endT;

      const guideGeo = new THREE.TubeGeometry(lCurve, 64, 0.022, 8, false);
      scene.add(new THREE.Mesh(guideGeo, guideMat));

      const rGeo = new THREE.TubeGeometry(lCurve, 96, 0.052, 10, false);
      const indexCount = rGeo.index ? rGeo.index.count : 0;
      rGeo.setDrawRange(0, 0);
      scene.add(new THREE.Mesh(rGeo, routeMat));

      legEntries.push({
        curve: lCurve,
        routeGeo: rGeo,
        indexCount,
        startT,
        endT,
        vehicle: rawLegs[i].vehicle,
        legIdx: rawLegs[i].legIdx,
      });
    });

    // Stop pins + expanding radar pulse rings
    const pinGeo = new THREE.SphereGeometry(0.12, 18, 18);
    const pinMat = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#f59e0b', emissiveIntensity: 1.35 });
    const ringGeo = new THREE.RingGeometry(0.16, 0.24, 24);
    const pulseRings: THREE.Mesh[] = [];
    stopVecs.forEach((v) => {
      const pm = new THREE.Mesh(pinGeo, pinMat);
      pm.position.copy(v);
      pm.castShadow = true;
      scene.add(pm);

      const rm = new THREE.Mesh(
        ringGeo,
        new THREE.MeshBasicMaterial({ color: '#fbbf24', side: THREE.DoubleSide, transparent: true, opacity: 0.78 })
      );
      rm.rotation.x = -Math.PI / 2;
      rm.position.set(v.x, 0.36, v.z);
      scene.add(rm);
      pulseRings.push(rm);
    });

    const car = new THREE.Group();
    const vf3 = buildVF3Car(carColor);
    vf3.scale.setScalar(0.52);
    car.add(vf3);

    const plane = new THREE.Group();
    const ap = buildAirplane();
    ap.scale.setScalar(0.58);
    plane.add(ap);

    const traveler = new THREE.Group();
    const trv = buildTravelerCharacter(accentColor, 0);
    trv.scale.setScalar(0.45);
    traveler.add(trv);

    const lastStop = stopVecs[stopVecs.length - 1];
    traveler.position.set(lastStop.x + 0.36, 0.35, lastStop.z + 0.24);
    traveler.visible = !!showCharacters;
    scene.add(car, plane, traveler);

    // Subtle Bloom post-processing for professional glowing route & pins
    const composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, camera));
    const bloomPass = new UnrealBloomPass(new THREE.Vector2(width, height), 0.34, 0.42, 0.82);
    composer.addPass(bloomPass);
    composer.addPass(new OutputPass());

    stateRef.current = {
      renderer,
      composer,
      scene,
      camera,
      car,
      plane,
      traveler,
      pulseRings,
      legEntries,
      hsPos,
      tsPos,
    };

    if (hasAsyncAssets) {
      const loader = new GLTFLoader();
      const tasks: Promise<void>[] = [];
      if (vehicleModelUrl) {
        tasks.push(
          loader.loadAsync(vehicleModelUrl).then((gltf) => {
            if (cancelled) return;
            car.clear();
            car.add(normalizeLoadedModel(gltf.scene, 0.58));
          }).catch(() => {})
        );
      }
      if (characterModelUrl) {
        tasks.push(
          loader.loadAsync(characterModelUrl).then((gltf) => {
            if (cancelled) return;
            traveler.clear();
            traveler.add(normalizeLoadedModel(gltf.scene, 0.48));
          }).catch(() => {})
        );
      }
      if (landmarkModelUrl) {
        tasks.push(
          loader.loadAsync(landmarkModelUrl).then((gltf) => {
            if (cancelled) return;
            const lm = normalizeLoadedModel(gltf.scene, 0.68);
            lm.position.set(lastStop.x - 0.40, 0.35, lastStop.z - 0.22);
            scene.add(lm);
          }).catch(() => {})
        );
      }
      Promise.all(tasks).finally(() => {
        if (renderHandle !== null) continueRender(renderHandle);
      });
    }

    return () => {
      cancelled = true;
      if (renderHandle !== null) {
        try { continueRender(renderHandle); } catch {}
      }
      seaGeo.dispose();
      seaMat.dispose();
      landGeo.dispose();
      landMat.dispose();
      pqGeo.dispose();
      guideMat.dispose();
      routeMat.dispose();
      legEntries.forEach((le) => le.routeGeo.dispose());
      pinGeo.dispose();
      pinMat.dispose();
      ringGeo.dispose();
      envTex.dispose();
      pmrem.dispose();
      composer.dispose();
      renderer.dispose();
      stateRef.current = null;
    };
  }, [width, height, resolvedStops, roadSegments, carColor, showCharacters, showTrees, mapTheme, vehicleModelUrl, characterModelUrl, landmarkModelUrl, accentColor]);

  useEffect(() => {
    const st = stateRef.current;
    if (!st || !st.legEntries.length) return;

    const activeLeg =
      st.legEntries.find((le) => progress >= le.startT && progress <= le.endT) ||
      st.legEntries[st.legEntries.length - 1];
    const span = Math.max(0.0001, activeLeg.endT - activeLeg.startT);
    const localT = Math.min(1, Math.max(0, (progress - activeLeg.startT) / span));

    // Draw completed legs 100%, active leg progressively, future legs 0%
    st.legEntries.forEach((le) => {
      if (le.indexCount <= 0) return;
      if (progress >= le.endT) {
        le.routeGeo.setDrawRange(0, le.indexCount);
      } else if (progress <= le.startT) {
        le.routeGeo.setDrawRange(0, 0);
      } else {
        le.routeGeo.setDrawRange(0, Math.max(0, Math.floor(le.indexCount * localT)));
      }
    });

    const pt = activeLeg.curve.getPointAt(localT);
    const tangent = activeLeg.curve.getTangentAt(localT).normalize();

    if (activeLeg.vehicle === 'plane') {
      st.plane.visible = true;
      st.car.visible = false;
      const arcY = Math.sin(localT * Math.PI) * 1.95;
      st.plane.position.set(pt.x, pt.y + 0.42 + arcY, pt.z);
      st.plane.lookAt(pt.x + tangent.x, pt.y + 0.42 + arcY, pt.z + tangent.z);
    } else {
      st.plane.visible = false;
      st.car.visible = true;
      st.car.position.set(pt.x, pt.y - 0.02, pt.z);
      st.car.lookAt(pt.x + tangent.x, pt.y - 0.02, pt.z + tangent.z);
    }

    if (st.traveler.visible) {
      st.traveler.rotation.y = Math.sin(progress * Math.PI * 3) * 0.45;
    }

    st.pulseRings.forEach((rm, idx) => {
      const phase = (progress * 3.5 + idx * 0.28) % 1;
      const s = 1 + phase * 1.35;
      rm.scale.set(s, s, 1);
      (rm.material as THREE.MeshBasicMaterial).opacity = (1 - phase) * 0.72;
    });

    // Camera always faces Northward (natural Vietnam orientation, never flipped upside down)
    const isPortrait = height > width;
    const baseDist = isPortrait ? 25.0 : 19.5;
    if (cameraMode === 'chase') {
      const wideWeight = interpolate(progress, [0.72, 0.96], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
      const backZ = isPortrait ? 7.2 : 5.6;
      const heightOff = isPortrait ? 6.0 : 4.4;
      const chasePos = new THREE.Vector3(pt.x - 1.8, pt.y + heightOff, pt.z + backZ);
      const widePos = new THREE.Vector3(2.2, baseDist * 0.84, baseDist * 0.64);
      st.camera.position.lerpVectors(chasePos, widePos, wideWeight);

      const chaseLook = new THREE.Vector3(pt.x, pt.y + 0.12, pt.z - 0.35);
      const wideLook = new THREE.Vector3(1.1, 0.2, 0.4);
      st.camera.lookAt(new THREE.Vector3().lerpVectors(chaseLook, wideLook, wideWeight));
    } else {
      st.camera.position.set(
        interpolate(progress, [0, 1], [-1.5, 2.2]),
        interpolate(progress, [0, 0.5, 1], [baseDist * 0.92, baseDist * 0.78, baseDist * 0.85]),
        interpolate(progress, [0, 1], [baseDist * 0.72, baseDist * 0.62])
      );
      st.camera.lookAt(1.0, 0.2, 0.4);
    }
    st.camera.updateMatrixWorld();

    const pHS = st.hsPos.clone().project(st.camera);
    const pTS = st.tsPos.clone().project(st.camera);
    setIslandLabels({
      hs: { x: (pHS.x + 1) / 2, y: (1 - pHS.y) / 2 },
      ts: { x: (pTS.x + 1) / 2, y: (1 - pTS.y) / 2 },
    });
    setHudLeg({
      idx: Math.min(resolvedStops.length - 1, activeLeg.legIdx + (localT > 0.85 ? 1 : 0)),
      km: Math.round(totalApproxKm * progress),
    });

    st.composer.render();
  }, [progress, resolvedStops, width, height, cameraMode, totalApproxKm]);

  const isPortrait = height > width;
  const activeIdx = hudLeg.idx;

  return (
    <AbsoluteFill style={{ backgroundColor: '#06182c', opacity: fadeOut }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: '100%', height: '100%', display: 'block' }} />

      {/* Crisp Hoàng Sa & Trường Sa sovereign island labels */}
      <div
        style={{
          position: 'absolute',
          left: `${Math.min(88, Math.max(8, islandLabels.hs.x * 100))}%`,
          top: `${Math.min(85, Math.max(12, islandLabels.hs.y * 100))}%`,
          transform: 'translate(-50%, -135%)',
          padding: '4px 10px',
          borderRadius: 999,
          background: 'rgba(6, 20, 38, 0.82)',
          border: '1px solid rgba(190, 242, 100, 0.6)',
          color: '#fef08a',
          fontFamily: 'Be Vietnam Pro, sans-serif',
          fontWeight: 700,
          fontSize: isPortrait ? 18 : 15,
          whiteSpace: 'nowrap',
        }}
      >
        🇻🇳 Quần đảo Hoàng Sa
      </div>
      <div
        style={{
          position: 'absolute',
          left: `${Math.min(88, Math.max(8, islandLabels.ts.x * 100))}%`,
          top: `${Math.min(85, Math.max(12, islandLabels.ts.y * 100))}%`,
          transform: 'translate(-50%, -135%)',
          padding: '4px 10px',
          borderRadius: 999,
          background: 'rgba(6, 20, 38, 0.82)',
          border: '1px solid rgba(190, 242, 100, 0.6)',
          color: '#fef08a',
          fontFamily: 'Be Vietnam Pro, sans-serif',
          fontWeight: 700,
          fontSize: isPortrait ? 18 : 15,
          whiteSpace: 'nowrap',
        }}
      >
        🇻🇳 Quần đảo Trường Sa
      </div>

      <AbsoluteFill style={{ justifyContent: 'space-between', padding: isPortrait ? '64px 40px' : '40px 64px', pointerEvents: 'none' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16 }}>
          <div
            style={{
              transform: `translateY(${(1 - enter) * -20}px)`,
              opacity: enter,
              background: 'rgba(7, 16, 31, 0.78)',
              border: `1.5px solid ${accentColor}`,
              borderRadius: 18,
              padding: '14px 24px',
            }}
          >
            <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 800, fontSize: isPortrait ? 32 : 28, color: '#ffffff' }}>
              🗺️ {title || 'HÀNH TRÌNH VIỆT NAM'}
            </div>
            {subtitle ? (
              <div style={{ marginTop: 4, fontFamily: 'Be Vietnam Pro, sans-serif', fontSize: isPortrait ? 20 : 17, color: '#cbd5e1' }}>
                {subtitle}
              </div>
            ) : null}
          </div>

          <div
            style={{
              opacity: enter,
              background: 'rgba(7, 16, 31, 0.78)',
              border: '1.5px solid rgba(56, 189, 248, 0.55)',
              borderRadius: 16,
              padding: '10px 18px',
              textAlign: 'right',
            }}
          >
            <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 800, fontSize: isPortrait ? 24 : 20, color: '#38bdf8' }}>
              📍 {resolvedStops[activeIdx]?.name || 'Việt Nam'}
            </div>
            <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 700, fontSize: isPortrait ? 18 : 15, color: '#fde047', marginTop: 2 }}>
              ~{hudLeg.km.toLocaleString('vi-VN')} km
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, justifyContent: 'center' }}>
          {resolvedStops.map((stop, idx) => {
            const reached = idx <= activeIdx;
            const icon = stop.vehicle === 'plane' ? '✈️' : '🚙';
            return (
              <div
                key={`${stop.name}-${idx}`}
                style={{
                  padding: '8px 16px',
                  borderRadius: 999,
                  background: reached ? accentColor : 'rgba(15, 23, 42, 0.82)',
                  color: reached ? '#051019' : '#e2e8f0',
                  border: `1.5px solid ${reached ? accentColor : 'rgba(148,163,184,0.4)'}`,
                  fontFamily: 'Be Vietnam Pro, sans-serif',
                  fontWeight: 800,
                  fontSize: isPortrait ? 22 : 18,
                  transform: idx === activeIdx ? 'scale(1.07)' : 'scale(1)',
                }}
              >
                {icon} {idx + 1}. {stop.name}
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const ThreePolaroidWall: React.FC<ThreePolaroidWallProps> = ({
  title,
  subtitle = '',
  photos = [],
  accentColor = '#F59E0B',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 90 } });
  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const fadeOut = interpolate(frame, [Math.max(0, durationInFrames - 14), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const isPortrait = height > width;
  const list = (photos || []).slice(0, 6);

  return (
    <AbsoluteFill
      style={{
        background: 'radial-gradient(circle at 50% 35%, #1e1b4b 0%, #090d16 70%, #030712 100%)',
        opacity: fadeOut,
        perspective: '1200px',
        padding: isPortrait ? '90px 42px' : '56px 80px',
        justifyContent: 'space-between',
      }}
    >
      <div style={{ textAlign: 'center', transform: `translateY(${(1 - enter) * -24}px)`, opacity: enter }}>
        <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 900, fontSize: isPortrait ? 40 : 38, color: '#ffffff' }}>
          📸 {title || 'KHOẢNH KHẮC ĐÁNG NHỚ'}
        </div>
        {subtitle ? (
          <div style={{ marginTop: 6, fontFamily: 'Be Vietnam Pro, sans-serif', fontSize: isPortrait ? 22 : 19, color: accentColor, fontWeight: 700 }}>
            {subtitle}
          </div>
        ) : null}
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: isPortrait ? 'repeat(2, 1fr)' : 'repeat(3, 1fr)',
          gap: isPortrait ? 22 : 28,
          transformStyle: 'preserve-3d',
          transform: `rotateX(${interpolate(progress, [0, 1], [8, 2])}deg) rotateY(${interpolate(progress, [0, 1], [-7, 7])}deg) scale(${interpolate(enter, [0, 1], [0.88, 1])})`,
        }}
      >
        {list.map((src, i) => {
          const tilt = (i % 2 === 0 ? -1 : 1) * (2.5 + (i % 3));
          return (
            <div
              key={i}
              style={{
                background: '#f8fafc',
                padding: '10px 10px 26px 10px',
                borderRadius: 10,
                boxShadow: '0 22px 45px rgba(0,0,0,0.55)',
                transform: `rotate(${tilt}deg) translateZ(${(i % 3) * 18}px)`,
              }}
            >
              <img
                src={src}
                alt=""
                style={{ width: '100%', height: isPortrait ? 240 : 210, objectFit: 'cover', borderRadius: 6, display: 'block' }}
              />
            </div>
          );
        })}
      </div>
      <div />
    </AbsoluteFill>
  );
};
