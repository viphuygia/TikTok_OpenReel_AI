import React, { useEffect, useMemo, useRef } from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import * as THREE from 'three';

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
  accentColor?: string;
  aspectRatio?: '16:9' | '9:16';
  durationSec?: number;
}

function hexToThreeColor(hex?: string, fallback = '#f59e0b'): THREE.Color {
  try {
    return new THREE.Color(hex && hex.startsWith('#') ? hex : fallback);
  } catch {
    return new THREE.Color(fallback);
  }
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
    ring: THREE.Mesh;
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
    const ambient = new THREE.AmbientLight('#ffffff', 0.85);
    const point1 = new THREE.PointLight(accent, 45, 35);
    point1.position.set(4, 4, 6);
    const point2 = new THREE.PointLight('#a855f7', 30, 35);
    point2.position.set(-5, -3, 5);
    scene.add(ambient, point1, point2);

    const group = new THREE.Group();
    const ringGeo = new THREE.TorusGeometry(3.1, 0.06, 20, 96);
    const ringMat = new THREE.MeshStandardMaterial({
      color: accent,
      emissive: accent,
      emissiveIntensity: 0.55,
      metalness: 0.7,
      roughness: 0.25,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    group.add(ring);

    const ring2 = new THREE.Mesh(
      new THREE.TorusGeometry(3.8, 0.025, 12, 96),
      new THREE.MeshStandardMaterial({ color: '#94a3b8', metalness: 0.8, roughness: 0.3, transparent: true, opacity: 0.45 })
    );
    ring2.rotation.x = 0.8;
    group.add(ring2);
    scene.add(group);

    // Deterministic star/bokeh particle field
    const count = 420;
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const s2 = Math.sin(i * 78.233) * 43758.5453;
      const s3 = Math.sin(i * 45.164) * 43758.5453;
      const r1 = s1 - Math.floor(s1);
      const r2 = s2 - Math.floor(s2);
      const r3 = s3 - Math.floor(s3);
      pos[i * 3] = (r1 - 0.5) * 24;
      pos[i * 3 + 1] = (r2 - 0.5) * 16;
      pos[i * 3 + 2] = (r3 - 0.5) * 18 - 2;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const pMat = new THREE.PointsMaterial({ color: accent, size: 0.11, transparent: true, opacity: 0.85 });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    stateRef.current = { renderer, scene, camera, group, particles, ring };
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
    st.camera.position.x = Math.sin(progress * Math.PI) * 0.45;
    st.group.rotation.y = progress * 0.9 - 0.35;
    st.group.rotation.x = Math.sin(progress * Math.PI * 1.5) * 0.25;
    st.particles.rotation.y = progress * 0.35;
    st.particles.position.z = progress * 2.4;
    st.renderer.render(st.scene, st.camera);
  }, [progress]);

  const isPortrait = height > width;
  const titleSize = isPortrait ? Math.round(width * 0.068) : Math.round(width * 0.044);
  const subSize = isPortrait ? Math.round(width * 0.034) : Math.round(width * 0.021);

  return (
    <AbsoluteFill style={{ backgroundColor: '#060913', opacity: fadeOut }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: '100%', height: '100%', display: 'block' }} />
      <AbsoluteFill
        style={{
          alignItems: 'center',
          justifyContent: 'center',
          padding: isPortrait ? '0 56px' : '0 120px',
          perspective: '1000px',
        }}
      >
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
            backdropFilter: 'blur(12px)',
          }}
        >
          <div
            style={{
              fontFamily: 'Be Vietnam Pro, Montserrat, sans-serif',
              fontWeight: 900,
              fontSize: titleSize,
              lineHeight: 1.18,
              color: '#FFFFFF',
              textTransform: 'uppercase',
              letterSpacing: '0.02em',
              textShadow: `0 4px 24px ${accentColor}66`,
            }}
          >
            {title || 'HÀNH TRÌNH TRẢI NGHIỆM'}
          </div>
          {subtitle ? (
            <div
              style={{
                marginTop: 14,
                fontFamily: 'Be Vietnam Pro, sans-serif',
                fontWeight: 600,
                fontSize: subSize,
                lineHeight: 1.35,
                color: '#E2E8F0',
              }}
            >
              {subtitle}
            </div>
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
  accentColor = '#34D399',
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    curve: THREE.CatmullRomCurve3;
    marker: THREE.Mesh;
    pins: THREE.Mesh[];
  } | null>(null);

  const pts = useMemo(() => {
    const clean = (routePoints || []).map((x) => String(x || '').trim()).filter(Boolean);
    return clean.length >= 2 ? clean.slice(0, 6) : ['Điểm xuất phát', 'Điểm đến'];
  }, [routePoints]);

  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const enter = spring({ frame, fps, config: { damping: 15, stiffness: 85 } });
  const fadeOut = interpolate(frame, [Math.max(0, durationInFrames - 14), durationInFrames], [1, 0], {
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
    scene.background = new THREE.Color('#07101f');
    scene.fog = new THREE.FogExp2('#07101f', 0.032);

    const camera = new THREE.PerspectiveCamera(48, width / Math.max(1, height), 0.1, 100);
    camera.position.set(0, 5.5, 11.5);
    camera.lookAt(0, 0, 0);

    const accent = hexToThreeColor(accentColor, '#34D399');
    scene.add(new THREE.AmbientLight('#ffffff', 0.9));
    const dir = new THREE.DirectionalLight(accent, 2.2);
    dir.position.set(6, 10, 6);
    scene.add(dir);

    const grid = new THREE.GridHelper(32, 32, accent, '#1e293b');
    grid.position.y = -0.3;
    scene.add(grid);

    const vecs: THREE.Vector3[] = pts.map((_, idx) => {
      const t = pts.length <= 1 ? 0.5 : idx / (pts.length - 1);
      const x = (t - 0.5) * 11;
      const z = Math.sin(t * Math.PI * 1.4) * 2.4;
      const y = 0.2 + Math.sin(t * Math.PI) * 1.1;
      return new THREE.Vector3(x, y, z);
    });
    const curve = new THREE.CatmullRomCurve3(vecs);
    const tubeGeo = new THREE.TubeGeometry(curve, 96, 0.09, 12, false);
    const tubeMat = new THREE.MeshStandardMaterial({
      color: accent,
      emissive: accent,
      emissiveIntensity: 0.65,
      roughness: 0.2,
    });
    scene.add(new THREE.Mesh(tubeGeo, tubeMat));

    const pins: THREE.Mesh[] = [];
    const pinGeo = new THREE.SphereGeometry(0.26, 20, 20);
    const pinMat = new THREE.MeshStandardMaterial({ color: '#ffffff', emissive: accent, emissiveIntensity: 0.8 });
    vecs.forEach((v) => {
      const m = new THREE.Mesh(pinGeo, pinMat);
      m.position.copy(v);
      scene.add(m);
      pins.push(m);
    });

    const markerGeo = new THREE.OctahedronGeometry(0.38, 0);
    const markerMat = new THREE.MeshStandardMaterial({ color: '#facc15', emissive: '#f59e0b', emissiveIntensity: 0.9 });
    const marker = new THREE.Mesh(markerGeo, markerMat);
    scene.add(marker);

    stateRef.current = { renderer, scene, camera, curve, marker, pins };
    return () => {
      tubeGeo.dispose();
      tubeMat.dispose();
      pinGeo.dispose();
      pinMat.dispose();
      markerGeo.dispose();
      markerMat.dispose();
      renderer.dispose();
      stateRef.current = null;
    };
  }, [width, height, accentColor, pts]);

  useEffect(() => {
    const st = stateRef.current;
    if (!st) return;
    const pt = st.curve.getPointAt(progress);
    st.marker.position.copy(pt);
    st.marker.position.y += 0.35;
    st.marker.rotation.y = progress * Math.PI * 4;
    st.camera.position.x = interpolate(progress, [0, 1], [-2.5, 2.5]);
    st.camera.position.y = interpolate(progress, [0, 0.5, 1], [6.2, 4.6, 5.8]);
    st.camera.position.z = interpolate(progress, [0, 1], [11.8, 9.6]);
    st.camera.lookAt(pt.x * 0.45, 0.3, pt.z * 0.45);
    st.renderer.render(st.scene, st.camera);
  }, [progress]);

  const isPortrait = height > width;
  const activeIdx = Math.min(pts.length - 1, Math.floor(progress * pts.length));

  return (
    <AbsoluteFill style={{ backgroundColor: '#07101f', opacity: fadeOut }}>
      <canvas ref={canvasRef} width={width} height={height} style={{ width: '100%', height: '100%', display: 'block' }} />
      <AbsoluteFill style={{ justifyContent: 'space-between', padding: isPortrait ? '70px 44px' : '44px 72px' }}>
        <div
          style={{
            transform: `translateY(${(1 - enter) * -20}px)`,
            opacity: enter,
            alignSelf: 'flex-start',
            background: 'rgba(7, 16, 31, 0.72)',
            border: `1.5px solid ${accentColor}`,
            borderRadius: 18,
            padding: '16px 26px',
          }}
        >
          <div style={{ fontFamily: 'Be Vietnam Pro, sans-serif', fontWeight: 800, fontSize: isPortrait ? 34 : 30, color: '#ffffff' }}>
            🗺️ {title || 'LỘ TRÌNH HÀNH TRÌNH'}
          </div>
          {subtitle ? (
            <div style={{ marginTop: 4, fontFamily: 'Be Vietnam Pro, sans-serif', fontSize: isPortrait ? 22 : 18, color: '#cbd5e1' }}>
              {subtitle}
            </div>
          ) : null}
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, justifyContent: 'center' }}>
          {pts.map((stop, idx) => {
            const reached = idx <= activeIdx;
            return (
              <div
                key={`${stop}-${idx}`}
                style={{
                  padding: '10px 18px',
                  borderRadius: 999,
                  background: reached ? accentColor : 'rgba(15, 23, 42, 0.78)',
                  color: reached ? '#051019' : '#cbd5e1',
                  border: `1.5px solid ${reached ? accentColor : 'rgba(148,163,184,0.35)'}`,
                  fontFamily: 'Be Vietnam Pro, sans-serif',
                  fontWeight: 800,
                  fontSize: isPortrait ? 24 : 20,
                  transform: idx === activeIdx ? 'scale(1.08)' : 'scale(1)',
                }}
              >
                {idx + 1}. {stop}
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
