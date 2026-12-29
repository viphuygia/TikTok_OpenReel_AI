import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { useCurrentFrame, useVideoConfig } from 'remotion';

export type ThreeSceneRenderContext = {
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  root: THREE.Group;
  frame: number;
  fps: number;
  durationInFrames: number;
  progress: number;
  timeSec: number;
  accentColor: string;
  secondaryColor: string;
};

export type ThreeSceneController = {
  update: (ctx: ThreeSceneRenderContext) => void;
  dispose?: () => void;
};

export type ThreeCanvasStageProps = {
  width: number;
  height: number;
  accentColor?: string;
  secondaryColor?: string;
  cameraZ?: number;
  cameraY?: number;
  fov?: number;
  style?: React.CSSProperties;
  className?: string;
  buildScene: (ctx: {
    scene: THREE.Scene;
    root: THREE.Group;
    accentColor: string;
    secondaryColor: string;
  }) => ThreeSceneController;
  fallback?: React.ReactNode;
};

/**
 * Deterministic Remotion-synchronized Three.js WebGL stage.
 * Renders synchronously per Remotion frame (no rAF race conditions).
 */
export const ThreeCanvasStage: React.FC<ThreeCanvasStageProps> = ({
  width,
  height,
  accentColor = '#FACC15',
  secondaryColor = '#38BDF8',
  cameraZ = 5.4,
  cameraY = 0.15,
  fov = 38,
  style,
  className,
  buildScene,
  fallback,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const engineRef = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    root: THREE.Group;
    controller: ThreeSceneController;
    disposed: boolean;
  } | null>(null);

  const safeW = Math.max(64, Math.round(width));
  const safeH = Math.max(64, Math.round(height));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: true,
        preserveDrawingBuffer: true,
        powerPreference: 'high-performance',
      });
      renderer.setPixelRatio(1);
      renderer.setSize(safeW, safeH, false);
      renderer.setClearColor(0x000000, 0);
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.22;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
    } catch {
      setWebglFailed(true);
      return;
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(fov, safeW / safeH, 0.1, 100);
    camera.position.set(0, cameraY, cameraZ);
    camera.lookAt(0, 0, 0);

    // 3-point studio PBR lighting rig
    const ambient = new THREE.AmbientLight(0xffffff, 0.85);
    scene.add(ambient);

    const hemi = new THREE.HemisphereLight(0xf8fafc, 0x1e1b4b, 0.75);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xffffff, 2.4);
    keyLight.position.set(4.5, 6.0, 5.5);
    scene.add(keyLight);

    const rimLeft = new THREE.DirectionalLight(new THREE.Color(accentColor), 1.9);
    rimLeft.position.set(-5.0, 2.5, -2.5);
    scene.add(rimLeft);

    const rimRight = new THREE.DirectionalLight(new THREE.Color(secondaryColor), 1.7);
    rimRight.position.set(5.2, -1.5, -1.8);
    scene.add(rimRight);

    const root = new THREE.Group();
    scene.add(root);

    const controller = buildScene({ scene, root, accentColor, secondaryColor });

    engineRef.current = {
      renderer,
      scene,
      camera,
      root,
      controller,
      disposed: false,
    };

    return () => {
      const eng = engineRef.current;
      if (!eng) return;
      eng.disposed = true;
      try {
        eng.controller.dispose?.();
      } catch {
        // ignore dispose errors
      }
      try {
        eng.scene.traverse((obj) => {
          const mesh = obj as THREE.Mesh;
          if (mesh.geometry) {
            mesh.geometry.dispose();
          }
          const mat = mesh.material;
          if (Array.isArray(mat)) {
            mat.forEach((m) => m.dispose());
          } else if (mat) {
            mat.dispose();
          }
        });
        eng.renderer.dispose();
      } catch {
        // ignore cleanup errors
      }
      engineRef.current = null;
    };
    // Rebuild only when structural dimensions/colors/factory change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [safeW, safeH, accentColor, secondaryColor, cameraZ, cameraY, fov, buildScene]);

  // Synchronous per-frame draw during render & preview
  useEffect(() => {
    const eng = engineRef.current;
    if (!eng || eng.disposed) return;
    const progress = durationInFrames > 1 ? frame / (durationInFrames - 1) : 0;
    const timeSec = fps > 0 ? frame / fps : 0;
    eng.controller.update({
      scene: eng.scene,
      camera: eng.camera,
      root: eng.root,
      frame,
      fps,
      durationInFrames,
      progress,
      timeSec,
      accentColor,
      secondaryColor,
    });
    eng.renderer.render(eng.scene, eng.camera);
  }, [frame, fps, durationInFrames, accentColor, secondaryColor]);

  if (webglFailed) {
    return (
      <div
        className={className}
        style={{
          width: safeW,
          height: safeH,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          ...style,
        }}
      >
        {fallback ?? null}
      </div>
    );
  }

  return (
    <canvas
      ref={canvasRef}
      width={safeW}
      height={safeH}
      className={className}
      style={{
        width: '100%',
        height: '100%',
        display: 'block',
        background: 'transparent',
        ...style,
      }}
    />
  );
};
