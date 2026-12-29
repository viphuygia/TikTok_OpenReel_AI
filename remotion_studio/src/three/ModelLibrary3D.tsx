import * as THREE from 'three';
import { ThreeSceneController } from './ThreeCanvasStage';

export type Model3DId =
  | 'mihu_emblem'
  | 'plot_twist_bolt'
  | 'gold_trophy'
  | 'cinema_clapper'
  | 'cyber_mascot'
  | 'deal_bag_3d'
  | 'heart_fire_burst'
  | 'mystery_loupe';

export const ALL_MODEL_3D_IDS: Model3DId[] = [
  'mihu_emblem',
  'plot_twist_bolt',
  'gold_trophy',
  'cinema_clapper',
  'cyber_mascot',
  'deal_bag_3d',
  'heart_fire_burst',
  'mystery_loupe',
];

function createLabelTexture(
  text: string,
  opts: {
    bg?: string;
    bg2?: string;
    fg?: string;
    sub?: string;
    border?: string;
    size?: number;
  } = {}
): THREE.CanvasTexture {
  const size = opts.size ?? 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    const grad = ctx.createLinearGradient(0, 0, size, size);
    grad.addColorStop(0, opts.bg ?? '#111827');
    grad.addColorStop(1, opts.bg2 ?? '#1e1b4b');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);

    // Subtle sheen band
    ctx.fillStyle = 'rgba(255,255,255,0.08)';
    ctx.beginPath();
    ctx.moveTo(0, size * 0.22);
    ctx.lineTo(size, 0);
    ctx.lineTo(size, size * 0.28);
    ctx.lineTo(0, size * 0.5);
    ctx.closePath();
    ctx.fill();

    // Inner metallic frame
    ctx.strokeStyle = opts.border ?? '#FACC15';
    ctx.lineWidth = Math.round(size * 0.045);
    ctx.strokeRect(size * 0.05, size * 0.05, size * 0.9, size * 0.9);

    ctx.fillStyle = opts.fg ?? '#FFFFFF';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const mainFontSize = text.length <= 4 ? size * 0.31 : text.length <= 8 ? size * 0.2 : size * 0.14;
    ctx.font = `900 ${Math.round(mainFontSize)}px "Montserrat", "Inter", system-ui, sans-serif`;
    ctx.fillText(text, size / 2, opts.sub ? size * 0.45 : size * 0.5);

    if (opts.sub) {
      ctx.fillStyle = opts.border ?? '#FACC15';
      ctx.font = `800 ${Math.round(size * 0.085)}px "Inter", system-ui, sans-serif`;
      ctx.fillText(opts.sub, size / 2, size * 0.72);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createClapperStripesTexture(accent: string): THREE.CanvasTexture {
  const w = 512;
  const h = 128;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    ctx.fillStyle = '#09090b';
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#fafafa';
    for (let x = -h; x < w + h; x += 96) {
      ctx.beginPath();
      ctx.moveTo(x, h);
      ctx.lineTo(x + 48, h);
      ctx.lineTo(x + 48 + h * 0.55, 0);
      ctx.lineTo(x + h * 0.55, 0);
      ctx.closePath();
      ctx.fill();
    }
    ctx.fillStyle = accent;
    ctx.fillRect(0, h - 10, w, 10);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function easeOutBack(t: number): number {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

function buildMiHuEmblem(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const textures: THREE.Texture[] = [];
  const emblemTex = createLabelTexture('MiHu', {
    bg: '#0f172a',
    bg2: '#312e81',
    fg: '#FFFFFF',
    sub: 'STUDIO · 3D',
    border: accent,
  });
  textures.push(emblemTex);

  const coreMat = new THREE.MeshStandardMaterial({
    map: emblemTex,
    metalness: 0.55,
    roughness: 0.2,
    emissive: new THREE.Color('#1e1b4b'),
    emissiveIntensity: 0.35,
  });
  const cube = new THREE.Mesh(new THREE.BoxGeometry(1.55, 1.55, 1.55), coreMat);
  root.add(cube);

  // Corner beveled metal frame accents
  const wireMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(accent),
    metalness: 0.88,
    roughness: 0.14,
    emissive: new THREE.Color(accent),
    emissiveIntensity: 0.28,
  });
  const edgeGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(1.62, 1.62, 1.62));
  const edgeLines = new THREE.LineSegments(
    edgeGeo,
    new THREE.LineBasicMaterial({ color: new THREE.Color(accent) })
  );
  cube.add(edgeLines);

  // Dual orbital neon rings
  const ring1 = new THREE.Mesh(
    new THREE.TorusGeometry(1.65, 0.055, 20, 96),
    wireMat
  );
  ring1.rotation.x = Math.PI * 0.34;
  root.add(ring1);

  const ring2 = new THREE.Mesh(
    new THREE.TorusGeometry(1.92, 0.038, 16, 96),
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(secondary),
      metalness: 0.8,
      roughness: 0.16,
      emissive: new THREE.Color(secondary),
      emissiveIntensity: 0.55,
    })
  );
  ring2.rotation.y = Math.PI * 0.25;
  ring2.rotation.x = -Math.PI * 0.28;
  root.add(ring2);

  // Orbiting diamond shards
  const shards: THREE.Mesh[] = [];
  const shardGeo = new THREE.OctahedronGeometry(0.16, 0);
  for (let i = 0; i < 6; i++) {
    const s = new THREE.Mesh(
      shardGeo,
      new THREE.MeshStandardMaterial({
        color: i % 2 === 0 ? new THREE.Color(accent) : new THREE.Color(secondary),
        metalness: 0.85,
        roughness: 0.1,
        emissive: i % 2 === 0 ? new THREE.Color(accent) : new THREE.Color(secondary),
        emissiveIntensity: 0.45,
      })
    );
    root.add(s);
    shards.push(s);
  }

  return {
    update: ({ timeSec, progress }) => {
      const introT = Math.min(1, progress * 3.8);
      const pop = Math.max(0.01, easeOutBack(introT));
      const floatY = Math.sin(timeSec * 2.8) * 0.1;
      root.scale.setScalar(pop);
      root.position.y = floatY;

      cube.rotation.y = timeSec * 1.1 + (1 - introT) * Math.PI * 1.4;
      cube.rotation.x = Math.sin(timeSec * 1.4) * 0.26;

      ring1.rotation.x = Math.PI * 0.36 + Math.sin(timeSec * 1.1) * 0.1;
      ring1.rotation.y = Math.sin(timeSec * 0.7) * 0.18;
      ring1.rotation.z = timeSec * 1.15;

      ring2.rotation.x = -Math.PI * 0.32 + Math.cos(timeSec * 0.9) * 0.1;
      ring2.rotation.y = 0.58 + Math.sin(timeSec * 0.8) * 0.22;
      ring2.rotation.z = -timeSec * 0.95;

      shards.forEach((s, idx) => {
        const ang = timeSec * 1.7 + (idx * Math.PI * 2) / shards.length;
        const r = 2.05 + Math.sin(timeSec * 3.0 + idx) * 0.12;
        s.position.set(Math.cos(ang) * r, Math.sin(ang * 1.5) * 0.58, Math.sin(ang) * r * 0.72);
        s.rotation.y = timeSec * 2.4 + idx;
        s.rotation.x = timeSec * 1.8;
      });
    },
    dispose: () => textures.forEach((t) => t.dispose()),
  };
}

function buildPlotTwistBolt(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const shape = new THREE.Shape();
  shape.moveTo(0.15, 1.15);
  shape.lineTo(-0.55, 0.08);
  shape.lineTo(0.02, 0.08);
  shape.lineTo(-0.22, -1.15);
  shape.lineTo(0.62, -0.02);
  shape.lineTo(0.06, -0.02);
  shape.closePath();

  const boltGeo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.34,
    bevelEnabled: true,
    bevelThickness: 0.08,
    bevelSize: 0.06,
    bevelSegments: 4,
  });
  boltGeo.center();

  const bolt = new THREE.Mesh(
    boltGeo,
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(accent),
      metalness: 0.72,
      roughness: 0.15,
      emissive: new THREE.Color(accent),
      emissiveIntensity: 0.45,
    })
  );
  root.add(bolt);

  const torus = new THREE.Mesh(
    new THREE.TorusGeometry(1.38, 0.075, 16, 72),
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(secondary),
      metalness: 0.8,
      roughness: 0.2,
      emissive: new THREE.Color(secondary),
      emissiveIntensity: 0.35,
    })
  );
  root.add(torus);

  const sparks: THREE.Mesh[] = [];
  for (let i = 0; i < 8; i++) {
    const sp = new THREE.Mesh(
      new THREE.TetrahedronGeometry(0.13, 0),
      new THREE.MeshStandardMaterial({
        color: i % 2 === 0 ? 0xffffff : new THREE.Color(accent),
        emissive: new THREE.Color(accent),
        emissiveIntensity: 0.8,
        roughness: 0.15,
      })
    );
    root.add(sp);
    sparks.push(sp);
  }

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 4.2)));
      root.scale.setScalar(pop);
      bolt.rotation.y = Math.sin(timeSec * 3.4) * 0.55 + timeSec * 1.4;
      bolt.rotation.z = Math.sin(timeSec * 4.0) * 0.16;
      const pulse = 1 + Math.sin(timeSec * 11) * 0.07;
      bolt.scale.setScalar(pulse);
      torus.rotation.x = Math.PI * 0.32 + Math.sin(timeSec * 1.6) * 0.22;
      torus.rotation.y = Math.sin(timeSec * 1.1) * 0.45;
      torus.rotation.z = timeSec * 1.2;
      sparks.forEach((sp, i) => {
        const a = timeSec * 2.8 + (i * Math.PI * 2) / sparks.length;
        const rad = 1.42 + ((Math.sin(timeSec * 5 + i) + 1) * 0.18);
        sp.position.set(Math.cos(a) * rad, Math.sin(a) * rad, Math.sin(a * 2) * 0.45);
        sp.rotation.set(timeSec * 4, timeSec * 3, 0);
      });
    },
  };
}

function buildGoldTrophy(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const goldMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#fbbf24'),
    metalness: 0.92,
    roughness: 0.16,
    emissive: new THREE.Color(accent),
    emissiveIntensity: 0.14,
  });

  const pts = [
    new THREE.Vector2(0.0, -1.05),
    new THREE.Vector2(0.62, -1.05),
    new THREE.Vector2(0.56, -0.82),
    new THREE.Vector2(0.24, -0.72),
    new THREE.Vector2(0.16, -0.35),
    new THREE.Vector2(0.22, -0.18),
    new THREE.Vector2(0.72, 0.28),
    new THREE.Vector2(0.84, 0.95),
    new THREE.Vector2(0.74, 0.95),
    new THREE.Vector2(0.60, 0.38),
    new THREE.Vector2(0.0, 0.08),
  ];
  const cup = new THREE.Mesh(new THREE.LatheGeometry(pts, 48), goldMat);
  root.add(cup);

  const handleL = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.055, 14, 36, Math.PI), goldMat);
  handleL.position.set(-0.76, 0.56, 0);
  handleL.rotation.z = Math.PI * 0.5;
  root.add(handleL);

  const handleR = handleL.clone();
  handleR.position.x = 0.76;
  handleR.rotation.z = -Math.PI * 0.5;
  root.add(handleR);

  const base = new THREE.Mesh(
    new THREE.CylinderGeometry(0.7, 0.76, 0.26, 32),
    new THREE.MeshStandardMaterial({ color: 0x18181b, metalness: 0.5, roughness: 0.35 })
  );
  base.position.y = -1.18;
  root.add(base);

  const stars: THREE.Mesh[] = [];
  for (let i = 0; i < 5; i++) {
    const st = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.14, 0),
      new THREE.MeshStandardMaterial({
        color: i % 2 === 0 ? 0xfef08a : new THREE.Color(secondary),
        emissive: new THREE.Color(accent),
        emissiveIntensity: 0.6,
        metalness: 0.8,
        roughness: 0.1,
      })
    );
    root.add(st);
    stars.push(st);
  }

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 3.6)));
      root.scale.setScalar(pop * 0.96);
      root.position.y = Math.sin(timeSec * 2.5) * 0.08;
      root.rotation.y = timeSec * 1.5;
      stars.forEach((st, i) => {
        const a = timeSec * 2.2 + (i * Math.PI * 2) / stars.length;
        st.position.set(Math.cos(a) * 1.25, 0.7 + Math.sin(timeSec * 3.6 + i) * 0.28, Math.sin(a) * 1.25);
        st.rotation.y = timeSec * 3 + i;
      });
    },
  };
}

function buildCinemaClapper(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const textures: THREE.Texture[] = [];
  const stripeTex = createClapperStripesTexture(accent);
  const slateTex = createLabelTexture('SCENE 01', {
    bg: '#111827',
    bg2: '#09090b',
    fg: '#FFFFFF',
    sub: 'MiHu · TAKE 01',
    border: accent,
  });
  textures.push(stripeTex, slateTex);

  const body = new THREE.Mesh(
    new THREE.BoxGeometry(2.15, 1.35, 0.18),
    new THREE.MeshStandardMaterial({ map: slateTex, metalness: 0.3, roughness: 0.4 })
  );
  body.position.y = -0.18;
  root.add(body);

  const barMat = new THREE.MeshStandardMaterial({ map: stripeTex, metalness: 0.25, roughness: 0.35 });
  const lowerBar = new THREE.Mesh(new THREE.BoxGeometry(2.15, 0.24, 0.2), barMat);
  lowerBar.position.y = 0.62;
  root.add(lowerBar);

  const hinge = new THREE.Group();
  hinge.position.set(-1.05, 0.75, 0);
  const upperBar = new THREE.Mesh(new THREE.BoxGeometry(2.15, 0.24, 0.2), barMat);
  upperBar.position.set(1.05, 0.12, 0);
  hinge.add(upperBar);
  root.add(hinge);

  const wave = new THREE.Mesh(
    new THREE.RingGeometry(1.15, 1.32, 48),
    new THREE.MeshBasicMaterial({
      color: new THREE.Color(secondary),
      transparent: true,
      opacity: 0,
      side: THREE.DoubleSide,
    })
  );
  wave.position.z = -0.15;
  root.add(wave);

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 3.8)));
      root.scale.setScalar(pop * 0.9);
      root.rotation.y = Math.sin(timeSec * 1.5) * 0.38;
      root.rotation.x = Math.sin(timeSec * 1.2) * 0.14;

      // Crisp clap snap around 28% of timeline
      const clapOpen = progress < 0.28
        ? 0.52
        : Math.max(0, 0.52 * (1 - Math.min(1, (progress - 0.28) * 14)));
      hinge.rotation.z = clapOpen;

      const waveT = progress >= 0.34 ? Math.min(1, (progress - 0.34) * 2.5) : 0;
      const mat = wave.material as THREE.MeshBasicMaterial;
      mat.opacity = waveT > 0 && waveT < 1 ? (1 - waveT) * 0.85 : 0;
      wave.scale.setScalar(0.8 + waveT * 1.5);
    },
    dispose: () => textures.forEach((t) => t.dispose()),
  };
}

function buildCyberMascot(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const shellMat = new THREE.MeshStandardMaterial({
    color: 0xf8fafc,
    metalness: 0.42,
    roughness: 0.22,
  });
  const darkMat = new THREE.MeshStandardMaterial({
    color: 0x0f172a,
    metalness: 0.6,
    roughness: 0.25,
  });
  const visorMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(secondary),
    emissive: new THREE.Color(secondary),
    emissiveIntensity: 0.85,
    roughness: 0.08,
    metalness: 0.3,
  });
  const accentMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(accent),
    emissive: new THREE.Color(accent),
    emissiveIntensity: 0.5,
    metalness: 0.75,
    roughness: 0.18,
  });

  // Head group
  const headGroup = new THREE.Group();
  headGroup.position.y = 0.55;
  const head = new THREE.Mesh(new THREE.BoxGeometry(1.18, 0.88, 0.92), shellMat);
  headGroup.add(head);
  const visor = new THREE.Mesh(new THREE.BoxGeometry(0.96, 0.42, 0.08), darkMat);
  visor.position.z = 0.46;
  headGroup.add(visor);
  const eyeL = new THREE.Mesh(new THREE.SphereGeometry(0.11, 18, 18), visorMat);
  eyeL.position.set(-0.23, 0.02, 0.5);
  const eyeR = eyeL.clone();
  eyeR.position.x = 0.23;
  headGroup.add(eyeL, eyeR);

  const antStem = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.36, 12), darkMat);
  antStem.position.y = 0.6;
  const antTip = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 16), accentMat);
  antTip.position.y = 0.8;
  headGroup.add(antStem, antTip);
  root.add(headGroup);

  // Body
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.52, 0.42, 0.92, 24), darkMat);
  torso.position.y = -0.36;
  const core = new THREE.Mesh(new THREE.TorusGeometry(0.19, 0.048, 12, 32), accentMat);
  core.position.set(0, -0.32, 0.46);
  root.add(torso, core);

  // Waving arms
  const armL = new THREE.Group();
  armL.position.set(-0.68, -0.08, 0);
  const armLMesh = new THREE.Mesh(new THREE.CapsuleGeometry(0.13, 0.46, 8, 14), shellMat);
  armLMesh.position.y = -0.26;
  armL.add(armLMesh);
  root.add(armL);

  const armR = new THREE.Group();
  armR.position.set(0.68, -0.08, 0);
  const armRMesh = armLMesh.clone();
  armR.add(armRMesh);
  root.add(armR);

  // Thruster glow ring underneath
  const thrust = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.06, 12, 32), visorMat);
  thrust.rotation.x = Math.PI * 0.5;
  thrust.position.y = -0.96;
  root.add(thrust);

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 3.8)));
      root.scale.setScalar(pop * 0.95);
      root.position.y = Math.sin(timeSec * 3.5) * 0.14;
      root.rotation.y = Math.sin(timeSec * 1.4) * 0.42;

      headGroup.rotation.z = Math.sin(timeSec * 2.8) * 0.08;
      headGroup.rotation.y = Math.sin(timeSec * 2.1) * 0.18;

      // Cute waving right arm
      armR.rotation.z = 2.3 + Math.sin(timeSec * 9.5) * 0.35;
      armL.rotation.z = -0.35 + Math.sin(timeSec * 3.2) * 0.18;

      const s = 0.85 + Math.sin(timeSec * 14) * 0.18;
      thrust.scale.set(s, s, 1);
    },
  };
}

function buildDealBag3D(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const textures: THREE.Texture[] = [];
  const bagTex = createLabelTexture('SALE!', {
    bg: '#e11d48',
    bg2: '#be123c',
    fg: '#FFFFFF',
    sub: 'DEAL HOT',
    border: accent,
  });
  textures.push(bagTex);

  const bag = new THREE.Mesh(
    new THREE.BoxGeometry(1.55, 1.55, 0.68),
    new THREE.MeshStandardMaterial({
      map: bagTex,
      metalness: 0.25,
      roughness: 0.28,
    })
  );
  bag.position.y = -0.2;
  root.add(bag);

  const handleMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(accent),
    metalness: 0.88,
    roughness: 0.14,
  });
  const handleF = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.06, 14, 36, Math.PI), handleMat);
  handleF.position.set(0, 0.56, 0.22);
  const handleB = handleF.clone();
  handleB.position.z = -0.22;
  root.add(handleF, handleB);

  // Orbiting gold coins
  const coins: THREE.Mesh[] = [];
  const coinGeo = new THREE.CylinderGeometry(0.24, 0.24, 0.07, 28);
  const coinMat = new THREE.MeshStandardMaterial({
    color: 0xfacc15,
    metalness: 0.94,
    roughness: 0.14,
    emissive: new THREE.Color(accent),
    emissiveIntensity: 0.22,
  });
  for (let i = 0; i < 4; i++) {
    const c = new THREE.Mesh(coinGeo, coinMat);
    root.add(c);
    coins.push(c);
  }

  // Price spark gem
  const tagGem = new THREE.Mesh(
    new THREE.OctahedronGeometry(0.26, 0),
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(secondary),
      emissive: new THREE.Color(secondary),
      emissiveIntensity: 0.6,
      metalness: 0.7,
      roughness: 0.15,
    })
  );
  tagGem.position.set(1.05, 0.62, 0.35);
  root.add(tagGem);

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 4.0)));
      root.scale.setScalar(pop * 0.92);
      root.position.y = Math.sin(timeSec * 3.1) * 0.1;
      bag.rotation.y = Math.sin(timeSec * 1.8) * 0.45 + timeSec * 0.55;
      handleF.rotation.y = bag.rotation.y;
      handleB.rotation.y = bag.rotation.y;
      tagGem.rotation.y = timeSec * 3.6;
      tagGem.rotation.x = timeSec * 2.2;
      coins.forEach((c, i) => {
        const a = timeSec * 2.4 + (i * Math.PI * 2) / coins.length;
        c.position.set(Math.cos(a) * 1.48, Math.sin(a * 1.4) * 0.65, Math.sin(a) * 1.15);
        c.rotation.x = Math.PI * 0.5;
        c.rotation.z = timeSec * 3.8 + i;
      });
    },
    dispose: () => textures.forEach((t) => t.dispose()),
  };
}

function buildHeartFireBurst(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const s = new THREE.Shape();
  s.moveTo(0, 0.38);
  s.bezierCurveTo(0, 0.75, -0.58, 1.05, -0.88, 0.58);
  s.bezierCurveTo(-1.12, 0.18, -0.78, -0.35, 0, -0.95);
  s.bezierCurveTo(0.78, -0.35, 1.12, 0.18, 0.88, 0.58);
  s.bezierCurveTo(0.58, 1.05, 0, 0.75, 0, 0.38);

  const geo = new THREE.ExtrudeGeometry(s, {
    depth: 0.44,
    bevelEnabled: true,
    bevelSegments: 5,
    steps: 1,
    bevelSize: 0.12,
    bevelThickness: 0.14,
  });
  geo.center();

  const heart = new THREE.Mesh(
    geo,
    new THREE.MeshStandardMaterial({
      color: 0xf43f5e,
      metalness: 0.45,
      roughness: 0.16,
      emissive: 0xe11d48,
      emissiveIntensity: 0.48,
    })
  );
  root.add(heart);

  const orbitRing = new THREE.Mesh(
    new THREE.TorusGeometry(1.42, 0.048, 14, 72),
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(accent),
      emissive: new THREE.Color(accent),
      emissiveIntensity: 0.55,
      metalness: 0.85,
      roughness: 0.15,
    })
  );
  root.add(orbitRing);

  const embers: THREE.Mesh[] = [];
  for (let i = 0; i < 6; i++) {
    const e = new THREE.Mesh(
      new THREE.SphereGeometry(0.11, 14, 14),
      new THREE.MeshStandardMaterial({
        color: i % 2 === 0 ? new THREE.Color(accent) : new THREE.Color(secondary),
        emissive: new THREE.Color(accent),
        emissiveIntensity: 0.75,
      })
    );
    root.add(e);
    embers.push(e);
  }

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 3.8)));
      const beat = 1 + Math.pow(Math.abs(Math.sin(timeSec * 3.6)), 6) * 0.14;
      root.scale.setScalar(pop * beat * 0.94);
      heart.rotation.y = Math.sin(timeSec * 2.0) * 0.5 + timeSec * 0.7;
      orbitRing.rotation.x = Math.PI * 0.38;
      orbitRing.rotation.z = timeSec * 1.9;
      embers.forEach((e, i) => {
        const a = timeSec * 2.5 + (i * Math.PI * 2) / embers.length;
        e.position.set(Math.cos(a) * 1.42, Math.sin(a * 1.8) * 0.55, Math.sin(a) * 1.0);
      });
    },
  };
}

function buildMysteryLoupe(root: THREE.Group, accent: string, secondary: string): ThreeSceneController {
  const textures: THREE.Texture[] = [];
  const qTex = createLabelTexture('?', {
    bg: '#18181b',
    bg2: '#0f172a',
    fg: accent,
    sub: 'SUS!',
    border: secondary,
  });
  textures.push(qTex);

  const rim = new THREE.Mesh(
    new THREE.TorusGeometry(0.84, 0.11, 20, 64),
    new THREE.MeshStandardMaterial({
      color: new THREE.Color(accent),
      metalness: 0.92,
      roughness: 0.14,
    })
  );
  rim.position.set(-0.18, 0.28, 0);
  root.add(rim);

  const lens = new THREE.Mesh(
    new THREE.CylinderGeometry(0.76, 0.76, 0.08, 48),
    new THREE.MeshPhysicalMaterial({
      color: 0xe0f2fe,
      transparent: true,
      opacity: 0.42,
      roughness: 0.06,
      metalness: 0.15,
    })
  );
  lens.rotation.x = Math.PI * 0.5;
  lens.position.copy(rim.position);
  root.add(lens);

  const handle = new THREE.Mesh(
    new THREE.CylinderGeometry(0.11, 0.14, 1.15, 20),
    new THREE.MeshStandardMaterial({ color: 0x27272a, metalness: 0.65, roughness: 0.28 })
  );
  handle.position.set(0.62, -0.58, 0);
  handle.rotation.z = Math.PI * 0.24;
  root.add(handle);

  const badge = new THREE.Mesh(
    new THREE.BoxGeometry(0.68, 0.68, 0.16),
    new THREE.MeshStandardMaterial({ map: qTex, metalness: 0.4, roughness: 0.25 })
  );
  badge.position.set(-0.18, 0.28, -0.46);
  root.add(badge);

  return {
    update: ({ timeSec, progress }) => {
      const pop = Math.max(0.01, easeOutBack(Math.min(1, progress * 3.8)));
      root.scale.setScalar(pop * 0.96);
      root.rotation.y = Math.sin(timeSec * 1.9) * 0.55;
      root.rotation.z = Math.sin(timeSec * 2.4) * 0.1;
      badge.rotation.y = -Math.sin(timeSec * 2.4) * 0.35;
      badge.position.z = -0.42 + Math.sin(timeSec * 3.0) * 0.16;
    },
    dispose: () => textures.forEach((t) => t.dispose()),
  };
}

export function buildModel3DScene(
  modelId: Model3DId,
  ctx: { root: THREE.Group; accentColor: string; secondaryColor: string }
): ThreeSceneController {
  switch (modelId) {
    case 'mihu_emblem':
      return buildMiHuEmblem(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'plot_twist_bolt':
      return buildPlotTwistBolt(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'gold_trophy':
      return buildGoldTrophy(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'cinema_clapper':
      return buildCinemaClapper(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'cyber_mascot':
      return buildCyberMascot(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'deal_bag_3d':
      return buildDealBag3D(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'heart_fire_burst':
      return buildHeartFireBurst(ctx.root, ctx.accentColor, ctx.secondaryColor);
    case 'mystery_loupe':
      return buildMysteryLoupe(ctx.root, ctx.accentColor, ctx.secondaryColor);
    default:
      return buildMiHuEmblem(ctx.root, ctx.accentColor, ctx.secondaryColor);
  }
}
