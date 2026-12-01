import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import * as THREE from 'three';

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

export interface ThreeTravelMapProps {
  title: string;
  subtitle?: string;
  routePoints?: string[];
  stops?: RouteStop[];
  carColor?: string;
  showCharacters?: boolean;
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

// Vietnam S-shape mainland coastline (lon, lat)
const VN_MAINLAND: [number, number][] = [
  [105.32, 23.36], [106.25, 22.95], [107.12, 22.45], [107.96, 21.52],
  [107.30, 21.12], [106.72, 20.85], [106.45, 20.25], [105.92, 19.80],
  [105.77, 18.67], [106.45, 18.02], [106.62, 17.47], [107.18, 16.95],
  [107.60, 16.65], [108.25, 16.07], [108.55, 15.65], [108.90, 15.12],
  [109.22, 14.20], [109.23, 13.78], [109.32, 12.90], [109.20, 12.24],
  [109.18, 11.58], [108.65, 11.15], [108.10, 10.93], [107.55, 10.60],
  [107.08, 10.35], [106.78, 10.42], [106.42, 9.75], [105.85, 9.18],
  [105.15, 8.62], [104.73, 8.60], [104.88, 9.18], [105.08, 10.01],
  [104.48, 10.38], [105.12, 10.82], [105.88, 11.12], [105.90, 11.58],
  [106.62, 11.98], [107.55, 12.65], [107.60, 13.55], [107.58, 14.65],
  [107.32, 15.60], [106.58, 16.62], [105.78, 17.55], [105.15, 18.55],
  [104.10, 19.40], [104.45, 20.42], [103.55, 20.95], [102.65, 21.42],
  [102.18, 22.38], [103.05, 22.65], [103.97, 22.49], [104.95, 22.98],
];

const HOANG_SA_ISLANDS: [number, number][] = [
  [111.62, 16.53], [112.33, 16.84], [112.73, 16.67], [111.20, 16.45], [112.26, 16.05],
];

const TRUONG_SA_ISLANDS: [number, number][] = [
  [111.92, 8.64], [114.36, 10.72], [114.28, 9.72], [113.84, 10.18],
  [115.82, 10.74], [114.68, 8.85], [112.88, 9.52],
];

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

function buildVF3Car(bodyHex: string): THREE.Group {
  const g = new THREE.Group();
  const bodyMat = new THREE.MeshStandardMaterial({ color: hexToThreeColor(bodyHex, '#facc15'), roughness: 0.32, metalness: 0.25 });
  const roofMat = new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.35, metalness: 0.2 });
  const glassMat = new THREE.MeshStandardMaterial({ color: '#0f172a', roughness: 0.12, metalness: 0.85 });
  const wheelMat = new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.8 });
  const rimMat = new THREE.MeshStandardMaterial({ color: '#cbd5e1', metalness: 0.8, roughness: 0.2 });
  const vLightMat = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#bae6fd', emissiveIntensity: 1.2 });
  const tailMat = new THREE.MeshStandardMaterial({ color: '#ef4444', emissive: '#ef4444', emissiveIntensity: 0.9 });

  // Lower boxy body (VF3 signature proportions)
  const lower = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.28, 1.12), bodyMat);
  lower.position.y = 0.22;
  g.add(lower);

  // Upper cabin + contrasting white roof
  const cabin = new THREE.Mesh(new THREE.BoxGeometry(0.60, 0.24, 0.72), glassMat);
  cabin.position.set(0, 0.46, -0.06);
  g.add(cabin);

  const roof = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.05, 0.74), roofMat);
  roof.position.set(0, 0.59, -0.06);
  g.add(roof);

  // 4 chunky wheels
  const wheelGeo = new THREE.CylinderGeometry(0.13, 0.13, 0.09, 16);
  wheelGeo.rotateZ(Math.PI / 2);
  const rimGeo = new THREE.CylinderGeometry(0.07, 0.07, 0.10, 12);
  rimGeo.rotateZ(Math.PI / 2);
  const wheelCoords: [number, number][] = [[-0.34, 0.34], [0.34, 0.34], [-0.34, -0.34], [0.34, -0.34]];
  wheelCoords.forEach(([wx, wz]) => {
    const w = new THREE.Mesh(wheelGeo, wheelMat);
    w.position.set(wx, 0.13, wz);
    const r = new THREE.Mesh(rimGeo, rimMat);
    r.position.set(wx, 0.13, wz);
    g.add(w, r);
  });

  // Front V-light strip & headlights (+Z is forward)
  const frontBar = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.04, 0.03), vLightMat);
  frontBar.position.set(0, 0.27, 0.57);
  g.add(frontBar);

  const rearBar = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.05, 0.03), tailMat);
  rearBar.position.set(0, 0.27, -0.57);
  g.add(rearBar);

  return g;
}

function buildAirplane(): THREE.Group {
  const g = new THREE.Group();
  const hullMat = new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.25, metalness: 0.35 });
  const accentMat = new THREE.MeshStandardMaterial({ color: '#38bdf8', emissive: '#0284c7', emissiveIntensity: 0.35 });

  const fuse = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.08, 1.15, 16), hullMat);
  fuse.rotation.x = Math.PI / 2;
  g.add(fuse);

  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.11, 0.25, 16), hullMat);
  nose.rotation.x = Math.PI / 2;
  nose.position.z = 0.70;
  g.add(nose);

  const wings = new THREE.Mesh(new THREE.BoxGeometry(1.35, 0.03, 0.28), accentMat);
  wings.position.set(0, 0.0, 0.08);
  g.add(wings);

  const tailH = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.025, 0.16), hullMat);
  tailH.position.set(0, 0.03, -0.48);
  g.add(tailH);

  const tailV = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.26, 0.22), accentMat);
  tailV.position.set(0, 0.15, -0.46);
  g.add(tailV);

  return g;
}

function buildTravelerCharacter(shirtHex: string, wavePhase = 0): THREE.Group {
  const g = new THREE.Group();
  const skinMat = new THREE.MeshStandardMaterial({ color: '#fbd3b6', roughness: 0.6 });
  const shirtMat = new THREE.MeshStandardMaterial({ color: hexToThreeColor(shirtHex, '#38bdf8'), roughness: 0.5 });
  const pantsMat = new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.7 });
  const hairMat = new THREE.MeshStandardMaterial({ color: '#1f1612', roughness: 0.8 });

  const legL = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.26, 0.10), pantsMat);
  legL.position.set(-0.07, 0.13, 0);
  const legR = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.26, 0.10), pantsMat);
  legR.position.set(0.07, 0.13, 0);
  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.30, 0.16), shirtMat);
  torso.position.set(0, 0.41, 0);
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.14, 16, 16), skinMat);
  head.position.set(0, 0.70, 0);
  const hair = new THREE.Mesh(new THREE.SphereGeometry(0.148, 14, 14, 0, Math.PI * 2, 0, Math.PI * 0.58), hairMat);
  hair.position.set(0, 0.72, -0.01);

  const armL = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.24, 0.08), shirtMat);
  armL.position.set(-0.20, 0.40, 0);
  const armR = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.24, 0.08), shirtMat);
  armR.position.set(0.20, 0.48, 0);
  armR.rotation.z = -0.7 - Math.sin(wavePhase) * 0.35;

  g.add(legL, legR, torso, head, hair, armL, armR);
  return g;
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
  carColor = '#facc15',
  showCharacters = true,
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

  const stateRef = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    car: THREE.Group;
    plane: THREE.Group;
    traveler: THREE.Group;
    curve: THREE.CatmullRomCurve3;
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
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
    renderer.setSize(width, height, false);
    renderer.setPixelRatio(1);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#082138');
    scene.fog = new THREE.FogExp2('#082138', 0.016);

    const isPortrait = height > width;
    const camera = new THREE.PerspectiveCamera(isPortrait ? 52 : 44, width / Math.max(1, height), 0.1, 160);

    scene.add(new THREE.AmbientLight('#ffffff', 0.85));
    const sun = new THREE.DirectionalLight('#fff7ed', 1.6);
    sun.position.set(14, 22, 10);
    scene.add(sun);

    // East Sea ocean plane
    const seaGeo = new THREE.PlaneGeometry(90, 90);
    seaGeo.rotateX(-Math.PI / 2);
    const seaMat = new THREE.MeshStandardMaterial({ color: '#0b3458', roughness: 0.45, metalness: 0.25 });
    const sea = new THREE.Mesh(seaGeo, seaMat);
    sea.position.y = -0.05;
    scene.add(sea);

    // Extruded Vietnam Mainland
    const vnShape = new THREE.Shape();
    VN_MAINLAND.forEach(([lon, lat], i) => {
      const p = lonLatToWorld(lon, lat);
      if (i === 0) vnShape.moveTo(p.x, p.y2d);
      else vnShape.lineTo(p.x, p.y2d);
    });
    vnShape.closePath();

    const landGeo = new THREE.ExtrudeGeometry(vnShape, {
      depth: 0.38,
      bevelEnabled: true,
      bevelThickness: 0.08,
      bevelSize: 0.06,
      bevelSegments: 2,
    });
    landGeo.rotateX(-Math.PI / 2);
    const landMat = new THREE.MeshStandardMaterial({ color: '#15803d', roughness: 0.55, metalness: 0.1 });
    scene.add(new THREE.Mesh(landGeo, landMat));

    // Glowing coastline outline
    const borderPts = VN_MAINLAND.map(([lon, lat]) => {
      const p = lonLatToWorld(lon, lat);
      return new THREE.Vector3(p.x, 0.48, p.z);
    });
    borderPts.push(borderPts[0].clone());
    scene.add(
      new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(borderPts),
        new THREE.LineBasicMaterial({ color: '#bef264' })
      )
    );

    // Helper to extrude round islands (Phu Quoc, Con Dao, Hoang Sa, Truong Sa)
    const addIsland = (lon: number, lat: number, rad: number, colorHex: string) => {
      const p = lonLatToWorld(lon, lat);
      const mesh = new THREE.Mesh(
        new THREE.CylinderGeometry(rad, rad * 1.15, 0.34, 14),
        new THREE.MeshStandardMaterial({ color: colorHex, roughness: 0.5 })
      );
      mesh.position.set(p.x, 0.17, p.z);
      scene.add(mesh);
      return new THREE.Vector3(p.x, 0.45, p.z);
    };

    addIsland(103.96, 10.22, 0.24, '#16a34a'); // Phú Quốc
    addIsland(106.60, 8.68, 0.12, '#16a34a');  // Côn Đảo

    // Quần đảo Hoàng Sa & Quần đảo Trường Sa (always rendered clearly)
    HOANG_SA_ISLANDS.forEach(([lon, lat]) => addIsland(lon, lat, 0.13, '#22c55e'));
    TRUONG_SA_ISLANDS.forEach(([lon, lat]) => addIsland(lon, lat, 0.12, '#22c55e'));
    const hsCenter = lonLatToWorld(112.0, 16.55);
    const tsCenter = lonLatToWorld(114.2, 10.05);
    const hsPos = new THREE.Vector3(hsCenter.x, 0.5, hsCenter.z);
    const tsPos = new THREE.Vector3(tsCenter.x, 0.5, tsCenter.z);

    // Route curve across stops
    const stopVecs = resolvedStops.map((s) => {
      const p = lonLatToWorld(s.lon, s.lat);
      return new THREE.Vector3(p.x, 0.55, p.z);
    });
    const curve = new THREE.CatmullRomCurve3(stopVecs);
    const routeGeo = new THREE.TubeGeometry(curve, 96, 0.085, 10, false);
    const routeMat = new THREE.MeshStandardMaterial({
      color: hexToThreeColor(accentColor, '#34D399'),
      emissive: hexToThreeColor(accentColor, '#34D399'),
      emissiveIntensity: 0.75,
    });
    scene.add(new THREE.Mesh(routeGeo, routeMat));

    // Stop pins
    const pinGeo = new THREE.SphereGeometry(0.20, 16, 16);
    const pinMat = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: '#f59e0b', emissiveIntensity: 0.85 });
    stopVecs.forEach((v) => {
      const pm = new THREE.Mesh(pinGeo, pinMat);
      pm.position.copy(v);
      scene.add(pm);
    });

    const car = buildVF3Car(carColor);
    const plane = buildAirplane();
    const traveler = buildTravelerCharacter(accentColor, 0);
    const lastStop = stopVecs[stopVecs.length - 1];
    traveler.position.set(lastStop.x + 0.55, 0.45, lastStop.z + 0.35);
    traveler.visible = !!showCharacters;
    scene.add(car, plane, traveler);

    stateRef.current = { renderer, scene, camera, car, plane, traveler, curve, hsPos, tsPos };
    return () => {
      seaGeo.dispose();
      seaMat.dispose();
      landGeo.dispose();
      landMat.dispose();
      routeGeo.dispose();
      routeMat.dispose();
      pinGeo.dispose();
      pinMat.dispose();
      renderer.dispose();
      stateRef.current = null;
    };
  }, [width, height, resolvedStops, carColor, showCharacters, accentColor]);

  useEffect(() => {
    const st = stateRef.current;
    if (!st) return;

    const pt = st.curve.getPointAt(progress);
    const tangent = st.curve.getTangentAt(progress).normalize();
    const segFloat = progress * Math.max(1, resolvedStops.length - 1);
    const legIdx = Math.min(resolvedStops.length - 2, Math.floor(segFloat));
    const curVehicle = resolvedStops[legIdx]?.vehicle || (legIdx === 0 ? 'plane' : 'car');

    if (curVehicle === 'plane') {
      st.plane.visible = true;
      st.car.visible = false;
      const arcY = Math.sin((segFloat - legIdx) * Math.PI) * 2.2;
      st.plane.position.set(pt.x, pt.y + 0.65 + arcY, pt.z);
      st.plane.lookAt(pt.x + tangent.x, pt.y + 0.65 + arcY, pt.z + tangent.z);
    } else {
      st.plane.visible = false;
      st.car.visible = true;
      st.car.position.set(pt.x, pt.y + 0.02, pt.z);
      st.car.lookAt(pt.x + tangent.x, pt.y + 0.02, pt.z + tangent.z);
    }

    if (st.traveler.visible) {
      st.traveler.rotation.y = Math.sin(progress * Math.PI * 3) * 0.4;
    }

    // Camera overview -> gentle glide keeping Vietnam + Hoang Sa & Truong Sa visible
    const isPortrait = height > width;
    const baseDist = isPortrait ? 25.0 : 19.5;
    st.camera.position.set(
      interpolate(progress, [0, 1], [-1.5, 2.2]),
      interpolate(progress, [0, 0.5, 1], [baseDist * 0.92, baseDist * 0.78, baseDist * 0.85]),
      interpolate(progress, [0, 1], [baseDist * 0.72, baseDist * 0.62])
    );
    st.camera.lookAt(1.0, 0.2, 0.4);
    st.camera.updateMatrixWorld();

    const pHS = st.hsPos.clone().project(st.camera);
    const pTS = st.tsPos.clone().project(st.camera);
    setIslandLabels({
      hs: { x: (pHS.x + 1) / 2, y: (1 - pHS.y) / 2 },
      ts: { x: (pTS.x + 1) / 2, y: (1 - pTS.y) / 2 },
    });

    st.renderer.render(st.scene, st.camera);
  }, [progress, resolvedStops, width, height]);

  const isPortrait = height > width;
  const activeIdx = Math.min(resolvedStops.length - 1, Math.floor(progress * resolvedStops.length));

  return (
    <AbsoluteFill style={{ backgroundColor: '#082138', opacity: fadeOut }}>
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
        <div
          style={{
            transform: `translateY(${(1 - enter) * -20}px)`,
            opacity: enter,
            alignSelf: 'flex-start',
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
