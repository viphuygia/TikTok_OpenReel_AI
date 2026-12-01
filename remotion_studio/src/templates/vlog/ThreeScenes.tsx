import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AbsoluteFill, Img, continueRender, delayRender, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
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
  propModelUrl?: string;
  prop_recipe?: { name?: string; parts?: any[] };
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
  photos?: string[];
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

function buildSailboat(): THREE.Group {
  const g = new THREE.Group();
  const hull = new THREE.Mesh(
    new THREE.ConeGeometry(0.14, 0.42, 6),
    new THREE.MeshStandardMaterial({ color: '#b45309', roughness: 0.7 })
  );
  hull.rotation.x = Math.PI / 2;
  hull.scale.set(1, 1, 0.45);
  hull.position.y = 0.04;
  const mast = new THREE.Mesh(
    new THREE.CylinderGeometry(0.012, 0.012, 0.36, 8),
    new THREE.MeshStandardMaterial({ color: '#fef3c7' })
  );
  mast.position.y = 0.22;
  const sail = new THREE.Mesh(
    new THREE.ConeGeometry(0.14, 0.28, 3),
    new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.6 })
  );
  sail.position.set(0, 0.24, 0.03);
  sail.scale.set(0.15, 1, 1);
  g.add(hull, mast, sail);
  return g;
}

function buildDolphin(): THREE.Group {
  const g = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({ color: '#38bdf8', roughness: 0.35, metalness: 0.2 });
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.045, 0.16, 4, 10), mat);
  body.rotation.x = Math.PI / 2;
  const fin = new THREE.Mesh(new THREE.ConeGeometry(0.03, 0.07, 4), mat);
  fin.position.set(0, 0.05, -0.02);
  g.add(body, fin);
  return g;
}

function buildRecipeMeshGroup(recipe: any): THREE.Group {
  const g = new THREE.Group();
  const parts = Array.isArray(recipe?.parts) ? recipe.parts : [];
  parts.slice(0, 24).forEach((p: any) => {
    const args = Array.isArray(p.args) ? p.args : [];
    let geo: THREE.BufferGeometry | null = null;
    try {
      if (p.type === 'box') geo = new THREE.BoxGeometry(args[0] || 0.4, args[1] || 0.4, args[2] || 0.4);
      else if (p.type === 'cylinder') geo = new THREE.CylinderGeometry(args[0] ?? 0.25, args[1] ?? 0.25, args[2] || 0.4, args[3] || 14);
      else if (p.type === 'cone') geo = new THREE.ConeGeometry(args[0] || 0.35, args[1] || 0.5, args[2] || 14);
      else if (p.type === 'sphere') geo = new THREE.SphereGeometry(args[0] || 0.3, args[1] || 14, args[2] || 14);
      else if (p.type === 'torus') geo = new THREE.TorusGeometry(args[0] || 0.3, args[1] || 0.07, args[2] || 10, args[3] || 20);
    } catch {}
    if (!geo) return;
    const mat = new THREE.MeshStandardMaterial({
      color: p.color || '#f59e0b',
      roughness: typeof p.roughness === 'number' ? p.roughness : 0.45,
      metalness: typeof p.metalness === 'number' ? p.metalness : 0.15,
    });
    const m = new THREE.Mesh(geo, mat);
    if (Array.isArray(p.pos)) m.position.set(p.pos[0] || 0, p.pos[1] || 0, p.pos[2] || 0);
    if (Array.isArray(p.rot)) m.rotation.set(p.rot[0] || 0, p.rot[1] || 0, p.rot[2] || 0);
    m.castShadow = true;
    g.add(m);
  });
  return g;
}

function buildPineTree(scale = 1, foliageHex = '#16a34a'): THREE.Group {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(
    new THREE.CylinderGeometry(0.03 * scale, 0.045 * scale, 0.16 * scale, 8),
    new THREE.MeshStandardMaterial({ color: '#78350f', roughness: 0.9 })
  );
  trunk.position.y = 0.08 * scale;
  trunk.castShadow = true;
  g.add(trunk);
  const foliageMat = new THREE.MeshStandardMaterial({ color: foliageHex, roughness: 0.78 });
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
  const rockColor = theme === 'satellite_dark' ? '#475569' : '#6b5344';
  const peak = new THREE.Mesh(
    new THREE.ConeGeometry(0.32 * scale, 0.45 * scale, 7),
    new THREE.MeshStandardMaterial({ color: rockColor, roughness: 0.88, flatShading: true })
  );
  peak.position.y = 0.22 * scale;
  peak.castShadow = true;
  peak.receiveShadow = true;
  g.add(peak);
  const cap = new THREE.Mesh(
    new THREE.ConeGeometry(0.11 * scale, 0.15 * scale, 7),
    new THREE.MeshStandardMaterial({ color: '#94a3b8', roughness: 0.85, flatShading: true })
  );
  cap.position.y = 0.38 * scale;
  g.add(cap);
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
  photos = [],
  roadSegments,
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
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    car: THREE.Group;
    plane: THREE.Group;
    traveler: THREE.Group;
    boats: { mesh: THREE.Group; baseX: number; baseZ: number; phase: number }[];
    dolphins: { mesh: THREE.Group; baseX: number; baseZ: number; phase: number }[];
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
    const stopPropUrls = resolvedStops.map((s) => s.propModelUrl).filter(Boolean);
    const hasAsyncAssets = Boolean(vehicleModelUrl || characterModelUrl || landmarkModelUrl || stopPropUrls.length);
    const renderHandle = hasAsyncAssets ? delayRender('Loading 3D GLB models') : null;
    let cancelled = false;

    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, preserveDrawingBuffer: true });
    renderer.setSize(width, height, false);
    renderer.setPixelRatio(1);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;

    const pmrem = new THREE.PMREMGenerator(renderer);
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const themeCfg =
      mapTheme === 'satellite_dark'
        ? { bg: '#030b17', sea: '#030b17', land: '#114232', border: '#38bdf8', grid1: '#1e3a8a', grid2: '#091830' }
        : mapTheme === 'warm_editorial'
        ? { bg: '#0a1828', sea: '#0a1828', land: '#28643c', border: '#fbbf24', grid1: '#1e3a5f', grid2: '#0f2036' }
        : { bg: '#041529', sea: '#041529', land: '#15803d', border: '#bef264', grid1: '#0e4a6b', grid2: '#07223a' };

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(themeCfg.bg);
    scene.environment = envTex;
    scene.fog = new THREE.FogExp2(themeCfg.bg, 0.0075);

    const isPortrait = height > width;
    const camera = new THREE.PerspectiveCamera(isPortrait ? 50 : 42, width / Math.max(1, height), 0.1, 220);

    // Studio 3-point lighting (balanced so white planes/pins never blow out)
    scene.add(new THREE.HemisphereLight('#bae6fd', '#09111f', 0.85));
    const sun = new THREE.DirectionalLight('#fff7ed', 1.45);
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

    const rimLight = new THREE.DirectionalLight('#38bdf8', 0.45);
    rimLight.position.set(-14, 12, -14);
    scene.add(rimLight);

    // Seamless matte-deep ocean (no grey specular smear!)
    const seaGeo = new THREE.PlaneGeometry(360, 360);
    seaGeo.rotateX(-Math.PI / 2);
    const seaMat = new THREE.MeshStandardMaterial({ color: themeCfg.sea, roughness: 0.86, metalness: 0.04 });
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

    // Multi-color trees & natural brown mountain peaks if enabled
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
      const treeSpots: [number, number, number, string][] = [
        [105.4, 21.6, 0.42, '#16a34a'], [105.6, 19.3, 0.38, '#eab308'], [107.2, 16.5, 0.42, '#22c55e'],
        [108.1, 14.3, 0.40, '#fb7185'], [107.5, 11.4, 0.44, '#15803d'], [105.5, 9.8, 0.38, '#f59e0b'],
      ];
      treeSpots.forEach(([lon, lat, sc, col]) => {
        const p = lonLatToWorld(lon, lat);
        const tr = buildPineTree(sc, col);
        tr.position.set(p.x, 0.34, p.z);
        scene.add(tr);
      });
    }

    // Lively East Sea sailboats & jumping dolphins
    const boats: { mesh: THREE.Group; baseX: number; baseZ: number; phase: number }[] = [];
    [[110.2, 18.2, 0.2], [110.8, 13.4, 1.5], [108.2, 9.4, 2.7]].forEach(([lon, lat, ph]) => {
      const p = lonLatToWorld(lon, lat);
      const b = buildSailboat();
      b.position.set(p.x, 0.0, p.z);
      scene.add(b);
      boats.push({ mesh: b, baseX: p.x, baseZ: p.z, phase: ph });
    });
    const dolphins: { mesh: THREE.Group; baseX: number; baseZ: number; phase: number }[] = [];
    [[110.5, 16.2, 0.0], [111.2, 11.8, 1.8], [104.5, 9.7, 3.1]].forEach(([lon, lat, ph]) => {
      const p = lonLatToWorld(lon, lat);
      const d = buildDolphin();
      d.position.set(p.x, 0.0, p.z);
      scene.add(d);
      dolphins.push({ mesh: d, baseX: p.x, baseZ: p.z, phase: ph });
    });

    // Build per-leg CatmullRomCurve3 & split duration EVENLY so every destination gets equal showcase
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
    const equalShare = 1.0 / Math.max(1, legCurves.length);

    const legEntries: {
      curve: THREE.CatmullRomCurve3;
      routeGeo: THREE.TubeGeometry;
      indexCount: number;
      startT: number;
      endT: number;
      vehicle: 'car' | 'plane';
      legIdx: number;
    }[] = [];

    const guideMat = new THREE.MeshBasicMaterial({ color: '#94a3b8', transparent: true, opacity: 0.28 });
    const planeRouteMat = new THREE.MeshStandardMaterial({
      color: '#38bdf8',
      emissive: '#0284c7',
      emissiveIntensity: 0.45,
      roughness: 0.3,
    });
    const carRouteMat = new THREE.MeshStandardMaterial({
      color: '#fb923c',
      emissive: '#ea580c',
      emissiveIntensity: 0.45,
      roughness: 0.3,
    });

    let accT = 0;
    legCurves.forEach((lCurve, i) => {
      const startT = accT;
      const endT = i === legCurves.length - 1 ? 1.0 : accT + equalShare;
      accT = endT;

      const guideGeo = new THREE.TubeGeometry(lCurve, 64, 0.022, 8, false);
      scene.add(new THREE.Mesh(guideGeo, guideMat));

      const rGeo = new THREE.TubeGeometry(lCurve, 96, 0.056, 10, false);
      const indexCount = rGeo.index ? rGeo.index.count : 0;
      rGeo.setDrawRange(0, 0);
      const mat = rawLegs[i].vehicle === 'plane' ? planeRouteMat : carRouteMat;
      scene.add(new THREE.Mesh(rGeo, mat));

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

    // Colorful stop pins (Start=Green, Mid=Amber, End=Coral) + pulse rings + AI per-stop 3D recipes
    const pinGeo = new THREE.SphereGeometry(0.13, 18, 18);
    const ringGeo = new THREE.RingGeometry(0.17, 0.25, 24);
    const pulseRings: THREE.Mesh[] = [];
    stopVecs.forEach((v, idx) => {
      const pinHex = idx === 0 ? '#22c55e' : (idx === stopVecs.length - 1 ? '#f43f5e' : '#f59e0b');
      const pm = new THREE.Mesh(
        pinGeo,
        new THREE.MeshStandardMaterial({ color: pinHex, emissive: pinHex, emissiveIntensity: 0.65, roughness: 0.3 })
      );
      pm.position.copy(v);
      pm.castShadow = true;
      scene.add(pm);

      const rm = new THREE.Mesh(
        ringGeo,
        new THREE.MeshBasicMaterial({ color: pinHex, side: THREE.DoubleSide, transparent: true, opacity: 0.78 })
      );
      rm.rotation.x = -Math.PI / 2;
      rm.position.set(v.x, 0.36, v.z);
      scene.add(rm);
      pulseRings.push(rm);

      const stData = resolvedStops[idx];
      if (stData?.prop_recipe && Array.isArray(stData.prop_recipe.parts)) {
        const propGrp = buildRecipeMeshGroup(stData.prop_recipe);
        propGrp.scale.setScalar(0.32);
        propGrp.position.set(v.x - 0.32, 0.35, v.z - 0.22);
        scene.add(propGrp);
      }
    });

    const car = new THREE.Group();
    const vf3 = buildVF3Car(carColor);
    vf3.scale.setScalar(0.56);
    car.add(vf3);

    const plane = new THREE.Group();
    const ap = buildAirplane();
    ap.scale.setScalar(0.60);
    plane.add(ap);

    const traveler = new THREE.Group();
    const trv = buildTravelerCharacter(accentColor, 0);
    trv.scale.setScalar(0.48);
    traveler.add(trv);

    const lastStop = stopVecs[stopVecs.length - 1];
    traveler.position.set(lastStop.x + 0.36, 0.35, lastStop.z + 0.24);
    traveler.visible = !!showCharacters;
    scene.add(car, plane, traveler);

    stateRef.current = {
      renderer,
      scene,
      camera,
      car,
      plane,
      traveler,
      boats,
      dolphins,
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
            car.add(normalizeLoadedModel(gltf.scene, 0.62));
          }).catch(() => {})
        );
      }
      if (characterModelUrl) {
        tasks.push(
          loader.loadAsync(characterModelUrl).then((gltf) => {
            if (cancelled) return;
            traveler.clear();
            traveler.add(normalizeLoadedModel(gltf.scene, 0.50));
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
      resolvedStops.forEach((stRow, idx) => {
        if (stRow.propModelUrl && stopVecs[idx]) {
          tasks.push(
            loader.loadAsync(stRow.propModelUrl).then((gltf) => {
              if (cancelled) return;
              const pm = normalizeLoadedModel(gltf.scene, 0.55);
              pm.position.set(stopVecs[idx].x - 0.34, 0.35, stopVecs[idx].z - 0.22);
              scene.add(pm);
            }).catch(() => {})
          );
        }
      });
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
      planeRouteMat.dispose();
      carRouteMat.dispose();
      legEntries.forEach((le) => le.routeGeo.dispose());
      pinGeo.dispose();
      ringGeo.dispose();
      envTex.dispose();
      pmrem.dispose();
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
      const arcY = Math.sin(localT * Math.PI) * 1.85;
      st.plane.position.set(pt.x, pt.y + 0.40 + arcY, pt.z);
      st.plane.lookAt(pt.x + tangent.x, pt.y + 0.40 + arcY, pt.z + tangent.z);
    } else {
      st.plane.visible = false;
      st.car.visible = true;
      st.car.position.set(pt.x, pt.y - 0.02, pt.z);
      st.car.lookAt(pt.x + tangent.x, pt.y - 0.02, pt.z + tangent.z);
    }

    if (st.traveler.visible) {
      st.traveler.rotation.y = Math.sin(progress * Math.PI * 3) * 0.45;
    }

    st.boats.forEach((b) => {
      b.mesh.position.x = b.baseX + Math.sin(progress * Math.PI * 2 + b.phase) * 0.25;
      b.mesh.rotation.z = Math.sin(progress * Math.PI * 6 + b.phase) * 0.08;
    });
    st.dolphins.forEach((d) => {
      const jump = Math.max(0, Math.sin(progress * Math.PI * 5 + d.phase));
      d.mesh.position.y = -0.05 + jump * 0.22;
      d.mesh.rotation.x = Math.cos(progress * Math.PI * 5 + d.phase) * 0.45;
    });

    st.pulseRings.forEach((rm, idx) => {
      const phase = (progress * 3.5 + idx * 0.28) % 1;
      const s = 1 + phase * 1.35;
      rm.scale.set(s, s, 1);
      (rm.material as THREE.MeshBasicMaterial).opacity = (1 - phase) * 0.72;
    });

    // Camera choreography: Tight zoom on VF3 car legs & route, wide S-shape reveal only in final 12%
    const isPortrait = height > width;
    const baseDist = isPortrait ? 25.0 : 19.5;
    if (cameraMode === 'chase') {
      const wideWeight = interpolate(progress, [0.88, 1.0], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
      const isCarClose = activeLeg.vehicle === 'car';
      const backZ = isCarClose ? (isPortrait ? 3.4 : 2.6) : (isPortrait ? 4.8 : 3.8);
      const heightOff = isCarClose ? (isPortrait ? 2.4 : 1.9) : (isPortrait ? 3.8 : 2.9);
      const chasePos = new THREE.Vector3(pt.x - (isCarClose ? 0.85 : 1.2), pt.y + heightOff, pt.z + backZ);
      const widePos = new THREE.Vector3(2.2, baseDist * 0.84, baseDist * 0.64);
      st.camera.position.lerpVectors(chasePos, widePos, wideWeight);

      const chaseLook = new THREE.Vector3(pt.x, pt.y + 0.14, pt.z - 0.12);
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
      idx: Math.min(resolvedStops.length - 1, activeLeg.legIdx + (localT > 0.82 ? 1 : 0)),
      km: Math.round(totalApproxKm * progress),
    });

    st.renderer.render(st.scene, st.camera);
  }, [progress, resolvedStops, width, height, cameraMode, totalApproxKm]);

  const isPortrait = height > width;
  const activeIdx = hudLeg.idx;
  const activePhotoUrl = Array.isArray(photos) && photos.length > 0
    ? photos[activeIdx % photos.length]
    : null;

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

        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, alignItems: 'center' }}>
          {activePhotoUrl ? (
            <div
              style={{
                alignSelf: 'flex-start',
                background: '#f8fafc',
                padding: isPortrait ? '10px 10px 26px 10px' : '8px 8px 22px 8px',
                borderRadius: 10,
                boxShadow: '0 18px 40px rgba(0,0,0,0.65)',
                transform: 'rotate(-3deg)',
                width: isPortrait ? 220 : 210,
              }}
            >
              <Img
                src={activePhotoUrl}
                style={{ width: '100%', height: isPortrait ? 150 : 135, objectFit: 'cover', borderRadius: 6, display: 'block' }}
              />
              <div style={{ marginTop: 6, fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 800, fontSize: 13, color: '#0f172a', textAlign: 'center' }}>
                📸 {resolvedStops[activeIdx]?.name || 'Check-in'}
              </div>
            </div>
          ) : null}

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
              <Img
                src={src}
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

export const ThreePhotoCarousel: React.FC<ThreePolaroidWallProps> = ({
  title,
  subtitle = '',
  photos = [],
  accentColor = '#38BDF8',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 90 } });
  const fadeOut = interpolate(frame, [Math.max(0, durationInFrames - 12), durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const isPortrait = height > width;
  const list = photos.slice(0, 6);
  const activeIdx = list.length ? Math.min(list.length - 1, Math.floor(progress * list.length)) : 0;
  const activeSrc = list[activeIdx] || '';

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 35%, #172554 0%, #090d16 70%, #030712 100%)`,
        opacity: fadeOut,
        overflow: 'hidden',
      }}
    >
      {/* Soft blurred ambient backdrop from active real photo */}
      {activeSrc ? (
        <AbsoluteFill style={{ opacity: 0.28, transform: `scale(${1.1 + progress * 0.08})`, filter: 'blur(26px)' }}>
          <Img src={activeSrc} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
      ) : null}

      <AbsoluteFill
        style={{
          padding: isPortrait ? '70px 40px' : '44px 72px',
          justifyContent: 'space-between',
          alignItems: 'center',
          perspective: 1400,
        }}
      >
        <div style={{ textAlign: 'center', transform: `translateY(${(1 - enter) * -20}px)`, opacity: enter }}>
          <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 900, fontSize: isPortrait ? 38 : 36, color: '#ffffff', textShadow: '0 6px 24px rgba(0,0,0,0.65)' }}>
            🎞️ {title || 'KHOẢNH KHẮC THỰC TẾ'}
          </div>
          {subtitle ? (
            <div style={{ marginTop: 6, fontFamily: 'Be Vietnam Pro, sans-serif', fontSize: isPortrait ? 20 : 18, color: accentColor, fontWeight: 700 }}>
              {subtitle}
            </div>
          ) : null}
        </div>

        {/* 3D Glass Carousel */}
        <div
          style={{
            position: 'relative',
            width: isPortrait ? '92%' : '76%',
            height: isPortrait ? '58%' : '62%',
            transformStyle: 'preserve-3d',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {list.length ? (
            list.map((src, i) => {
              const offset = i - progress * (list.length - 1);
              const absOff = Math.abs(offset);
              const tx = offset * (isPortrait ? 210 : 340);
              const tz = -absOff * 220;
              const ry = Math.max(-38, Math.min(38, -offset * 22));
              const sc = Math.max(0.65, 1 - absOff * 0.16);
              const op = Math.max(0.15, 1 - absOff * 0.42);
              return (
                <div
                  key={i}
                  style={{
                    position: 'absolute',
                    width: isPortrait ? '78%' : '56%',
                    height: '88%',
                    borderRadius: 22,
                    overflow: 'hidden',
                    border: absOff < 0.45 ? `3px solid ${accentColor}` : '1.5px solid rgba(255,255,255,0.28)',
                    boxShadow: '0 28px 60px rgba(0,0,0,0.72)',
                    transform: `translateX(${tx}px) translateZ(${tz}px) rotateY(${ry}deg) scale(${sc})`,
                    opacity: op,
                    zIndex: Math.round(100 - absOff * 10),
                    background: '#0f172a',
                  }}
                >
                  <Img src={src} style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
                </div>
              );
            })
          ) : (
            <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', color: '#94a3b8', fontSize: 22 }}>
              Chọn ảnh từ "📸 Tách Ảnh Đẹp" để trình diễn 3D
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          {list.map((_, i) => (
            <div
              key={i}
              style={{
                width: i === activeIdx ? 28 : 10,
                height: 10,
                borderRadius: 999,
                background: i === activeIdx ? accentColor : 'rgba(255,255,255,0.35)',
              }}
            />
          ))}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
