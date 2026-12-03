/* ═══════════════════════════════════════════════════════
   AE300 по скану: настоящий двигатель E4-A УИ ГА (фотограмметрия, текстура с фотографий)
   в самолёте DA 40 NG — вживую, по кнопкам: рабочий цикл, воздух и выхлоп, топливо, масло, охлаждение,
   редуктор, разборка.
   ═══════════════════════════════════════════════════════
   Файлы (сборка: ae300_scan/web/*.py):
   models/ae300scan/engine.glb (-lite) — скан по частям, Draco; базовый атлас + атлас деталей (бирки, таблички,
     штрихкоды в полном разрешении: в файле уменьшенный, полный engine-detail.jpg догружается при приближении);
   models/ae300scan/internals.glb (-lite) — механизм и объёмы жидкостей из FreeCAD по методичке E4.08.04
     (узел INT_FC: координаты двигателя FreeCAD, мм; x — вдоль вала к редуктору, z — вдоль оси цилиндра);
   models/ae300scan/ae300scan.json — кинематика, оси шкивов, направления разлёта, трассы жидкостей и газов
     по настоящим трубам скана и каналам FreeCAD (AE300 ROOT, мм, оси glTF: X влево, Y вверх, Z вперёд).
   Скорости потоков: v = Q/A на каждом участке (Q на взлётном режиме), на экране замедлено в S раз.
   opts: { mode: 'none' | 'cycle' | 'air' | 'fuel' | 'oil' | 'coolant' | 'gearbox' | 'explode' } */
(function () {
  if (!window.Figures) return;
  var U = Figures.util;
  var BASE3 = 'https://cdn.jsdelivr.net/npm/three@0.128.0/';
  var DIR = 'models/ae300scan/';
  var MM = 0.001, CRANK_DPS = 90, SLOW_ROT = 3880 * 6 / CRANK_DPS, T0 = 0.8;
  var dracoP = null;
  function ensureDraco() {
    if (window.THREE && THREE.DRACOLoader) return Promise.resolve();
    if (!dracoP) dracoP = new Promise(function (res, rej) {
      var s = document.createElement('script'); s.src = BASE3 + 'examples/js/loaders/DRACOLoader.js';
      s.onload = res; s.onerror = function () { rej(new Error('DRACOLoader')); }; document.head.appendChild(s);
    });
    return dracoP;
  }
  var dataP = null;
  function getData() {
    if (!dataP) dataP = fetch(U.withV(DIR + 'ae300scan.json')).then(function (r) { if (!r.ok) throw new Error('ae300scan.json'); return r.json(); });
    return dataP;
  }
  function ss(a, b, x) { var t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); }

  /* ---------------- режимы ---------------- */
  var MODES = {
    none:    { t: 'Двигатель', title: 'Austro Engine E4-A', ghost: false, internals: false,
               sub: 'Скан настоящего двигателя УИ ГА: форма и цвет — с фотографий. Приблизьте — читаются бирки, таблички и штрихкоды.' },
    cycle:   { t: 'Рабочий цикл', title: 'Рабочий цикл', ghost: true, internals: true, S: SLOW_ROT, gas: true, spray: true, stroke: true, fit: 'cyl', sys: [],
               sub: 'Четыре такта за два оборота вала, порядок работы цилиндров 1-3-4-2. Замедлено в 259 раз.' },
    air:     { t: 'Воздух и выхлоп', title: 'Воздух и выхлоп', ghost: true, internals: true, S: SLOW_ROT, gas: true, sys: ['air', 'exhaust'], turbo: true,
               sub: 'Воздух — через рукав в компрессор турбины, по трубам наддува в интеркулер и во впускной коллектор. Выхлоп крутит турбину.' },
    fuel:    { t: 'Топливо', title: 'Топливо', ghost: true, internals: true, S: 0.4, fill: true, spray: true, sys: ['fuel'],
               sub: 'ТНВД нагнетает топливо в рампу Common Rail — до 1600 бар; форсунка впрыскивает дважды за цикл.' },
    oil:     { t: 'Масло', title: 'Масло', ghost: true, internals: true, S: 18, fill: true, sys: ['oil'], vols: ['FV_oil_sump'],
               sub: 'Насос забирает масло из поддона — через фильтр в главную магистраль: к коренным подшипникам и распредвалам.' },
    coolant: { t: 'Охлаждение', title: 'Охлаждение', ghost: true, internals: true, onlyGroups: [], S: 9, fill: true, warm: [20, 96], warmDur: 26, sys: ['coolant'],
               vols: ['FV_cool_block_jacket', 'FV_cool_transfer', 'FV_cool_head_jacket'],
               sub: 'Насос гонит жидкость по рубашке блока и головки; термостат открывает радиатор при 80–94 °C.' },
    gearbox: { t: 'Редуктор', title: 'Редуктор', ghost: true, internals: true, onlyGroups: ['gearbox', 'crank', 'timing'], S: SLOW_ROT, sys: [], fit: 'gearbox',
               sub: 'Шестерня на валу (29 зубьев) крутит шестерню винта (49): винт вращается в 1,69 раза медленнее вала и в обратную сторону.' },
    explode: { t: 'Разборка', title: 'Разборка', ghost: false, internals: true, explode: true, sys: [],
               sub: 'Навесное снимается по порядку обслуживания, затем — механизм: головка с распредвалами, поршни с шатунами, коленвал, редуктор.' }
  };
  var ORDER = ['none', 'cycle', 'air', 'fuel', 'oil', 'coolant', 'gearbox', 'explode'];
  var COL = { oil: 0xffb21a, coolant: 0xaaf03c, fuel: 0xe6f05c, air: 0x45dccf, exhaust: 0xff6b3d, chamber: 0x8fd0ff };
  var STROKE4 = [{ n: 1, t: 'впуск', c: '#3ad6c6' }, { n: 2, t: 'сжатие', c: '#f4d23c' }, { n: 3, t: 'рабочий ход', c: '#ff3b36' }, { n: 4, t: 'выпуск', c: '#ff8a2a' }];

  function run(env, gEng, DATA) {
    var THREE = env.THREE, cam = env.cam, ctrl = env.ctrl, renderer = env.renderer;
    var box = env.box, bar = env.bar, ttl = env.title, stk = env.stroke, frame = env.frame, LITE = U.LITE;
    var mode = MODES[env.mode] ? env.mode : 'none', cfg = MODES[mode], W = 1, H = 1;
    var K = DATA.kin;
    var tags = document.createElement('div'); tags.className = 'l3-spots af-tags'; box.appendChild(tags);
    /* AE300 ROOT в DA40_ROOT: торец фланца винта; дальше всё в его осях */
    var hold = new THREE.Group(); hold.name = 'AE300 scan'; hold.position.fromArray(DATA.root).multiplyScalar(MM);
    /* скан длиннее носа планера: двигатель (≈1 м от фланца до задней кромки блока) уходил за противопожарную перегородку
       на 12 см — сдвиг вперёд вдоль оси винта, передний край редуктора прячется в коке, ось винта прежняя */
    var SHIFT = 0.12; hold.position.z += SHIFT; var H0 = hold.position.clone();
    env.parent.add(hold);
    /* Нос планера взят от DA 40 с Lycoming — у NG капот длиннее. Капот (обшивка впереди перегородки) растягивается
       вперёд на SHIFT, винт с коком переносится на SHIFT: двигатель встаёт целиком, фланец — у задней плоскости кока */
    (function () {
      var hp = env.parent; hp.updateMatrixWorld(true);
      var inv = new THREE.Matrix4().copy(hp.matrixWorld).invert(), fwz = null, cowl = [], prop = [], zc = -1e9, p = new THREE.Vector3();
      (env.scene || hp).traverse(function (o) {
        if (!o.isMesh || inHold(o)) return;
        if (/^Firewall_GFRP_panel/.test(o.name)) fwz = new THREE.Box3().setFromObject(o).applyMatrix4(inv).max.z;
        if (/^(Cube074|Cube042|Cube086|Cylinder145)$/.test(o.name)) cowl.push(o);
        for (var q = o; q; q = q.parent) if (/^(ENGINE_PROPELLER|Prop_Cone|Cube059)/.test(q.name)) { prop.push(o); break; }
      });
      if (fwz == null || !cowl.length) return;
      cowl.forEach(function (o) { zc = Math.max(zc, new THREE.Box3().setFromObject(o).applyMatrix4(inv).max.z); });
      var k = (zc - fwz + SHIFT) / (zc - fwz);
      cowl.forEach(function (o) {
        var M = new THREE.Matrix4().multiplyMatrices(inv, o.matrixWorld), Mi = M.clone().invert(), pa = o.geometry.attributes.position;
        o.geometry = o.geometry.clone(); pa = o.geometry.attributes.position;
        var HL = DATA.hull, rx = DATA.root[0] * MM, ry = DATA.root[1] * MM, rz = DATA.root[2] * MM + SHIFT, fwR = fwz - rz;
        function need(zr, th) {                      // радиус оболочки двигателя (ROOT), билинейно по длине и углу
          var fz = (zr - HL.z0) / HL.dz, ft = (th + Math.PI) / (2 * Math.PI) * HL.nt, z0 = Math.floor(fz), t0 = Math.floor(ft), a = fz - z0, b = ft - t0, v = 0;
          for (var dz = 0; dz < 2; dz++) for (var dt = 0; dt < 2; dt++) {
            var zi = z0 + dz, ti = ((t0 + dt) % HL.nt + HL.nt) % HL.nt;
            var r = zi < 0 || zi >= HL.nz ? 0 : HL.r[zi * HL.nt + ti]; v += r * (dz ? a : 1 - a) * (dt ? b : 1 - b);
          }
          return v;
        }
        for (var i = 0; i < pa.count; i++) {
          p.fromBufferAttribute(pa, i).applyMatrix4(M);
          if (p.z > fwz) {
            p.z = fwz + (p.z - fwz) * k;
            if (HL) {                                    // капот NG: раздуть до оболочки двигателя + 25 мм, у перегородки плавно в ноль
              var X = p.x - rx, Y = p.y - ry - HL.cy, Zr = p.z - rz, r = Math.hypot(X, Y), th = Math.atan2(Y, X);
              var nd = need(Zr, th), fade = ss(fwR, fwR + 0.06, Zr);
              if (nd > 0 && r > 1e-4 && r < nd + 0.025) { var r2 = r + (nd + 0.025 - r) * fade; p.x = rx + X / r * r2; p.y = ry + HL.cy + Y / r * r2; }
            }
            p.applyMatrix4(Mi); pa.setXYZ(i, p.x, p.y, p.z);
          }
        }
        pa.needsUpdate = true; o.geometry.computeBoundingBox(); o.geometry.computeBoundingSphere();
      });
      var dW = new THREE.Vector3(0, 0, 1).transformDirection(hp.matrixWorld).multiplyScalar(SHIFT);
      prop.forEach(function (o) { var w = o.getWorldPosition(new THREE.Vector3()).add(dW); o.position.copy(o.parent.worldToLocal(w)); o.updateMatrixWorld(true); });
    })();
    var eng = gEng.scene; eng.name = 'AE300 scan engine'; hold.add(eng); hold.updateMatrixWorld(true);
    function v3(a) { return new THREE.Vector3(a[0] * MM, a[1] * MM, a[2] * MM); }
    var FCM = new THREE.Matrix4(); (function (m) { FCM.set(m[0][0], m[0][1], m[0][2], m[0][3], m[1][0], m[1][1], m[1][2], m[1][3], m[2][0], m[2][1], m[2][2], m[2][3], 0, 0, 0, 1); })(DATA.fc_to_root);
    function fc2root(x, y, z) { return new THREE.Vector3(x, y, z).applyMatrix4(FCM); }

    /* ---------- части скана ---------- */
    var PARTS = {}, ALLM = [], DET = [];
    eng.children.slice().forEach(function (n) {
      var m = /^SCAN_(.+)$/.exec(n.name); if (!m) return;
      var nm = m[1], d = DATA.scan[nm] || { kind: 'part' }, meshes = [];
      n.traverse(function (o) { if (o.isMesh) meshes.push(o); });
      meshes.forEach(function (o) {
        var mt = o.material;
        mt.roughness = 0.88; mt.metalness = 0.04; if (mt.map) { mt.map.anisotropy = renderer.capabilities.getMaxAnisotropy(); mt.map.needsUpdate = true; } if (mt.envMapIntensity != null) mt.envMapIntensity = 0.75;
        if (/detail/i.test(mt.name || '') && DET.indexOf(mt) < 0) DET.push(mt);
        o.castShadow = o.receiveShadow = true; o.userData.orig = mt; ALLM.push(o);
      });
      var e = { name: nm, node: n, d: d, meshes: meshes, base: new THREE.Vector3() };
      if (d.kind === 'rot' && d.pivot) {                     // вращение вокруг своей оси: узел-шарнир в точке оси
        var piv = new THREE.Group(); piv.name = 'PIV_' + nm; piv.position.copy(v3(d.pivot)); eng.add(piv);
        piv.add(n); n.position.copy(v3(d.pivot)).negate(); e.piv = piv; e.axis = new THREE.Vector3().fromArray(d.axis).normalize();
        e.base.copy(piv.position);
      }
      PARTS[nm] = e;
    });
    /* ремень привода агрегатов (новый, по шкивам): текстура бежит со скоростью обода коленвала —
       сдвиг u = −θ·R/L (R — радиус средней линии ремня на шкиве коленвала, L — длина плитки текстуры; из extras узла) */
    var BELT = null;
    if (PARTS.belt) PARTS.belt.meshes.forEach(function (o) { var b = o.userData && o.userData.belt; if (b && b.L && o.material && o.material.map) BELT = { map: o.material.map, k: b.R / b.L }; });
    hold.updateMatrixWorld(true);
    Object.keys(PARTS).forEach(function (nm) {
      var e = PARTS[nm], c = new THREE.Box3().setFromObject(e.node).getCenter(new THREE.Vector3()), best = null, bd = 1e9, v = new THREE.Vector3();
      e.meshes.forEach(function (o) {
        var pa = o.geometry.attributes.position, st = Math.max(1, Math.floor(pa.count / 4000));
        for (var i = 0; i < pa.count; i += st) { v.fromBufferAttribute(pa, i).applyMatrix4(o.matrixWorld); var d = v.distanceToSquared(c); if (d < bd) { bd = d; best = v.clone(); } }
      });
      e.c = hold.worldToLocal(best || c);
    });
    var ENG_BB = new THREE.Box3(); ALLM.forEach(function (o) { ENG_BB.expandByObject(o); });
    var ENG_C = ENG_BB.getCenter(new THREE.Vector3());          // мир

    /* ---------- материалы подачи (как у Animagraffs): стекло, светящиеся жидкости ---------- */
    renderer.localClippingEnabled = true;
    var VS = 'varying vec3 vN; varying vec3 vV; varying vec2 vUv; varying vec3 vP; void main(){ vUv = uv; vP = position; vec4 mv = modelViewMatrix*vec4(position,1.0); vN = normalize(normalMatrix*normal); vV = -mv.xyz; gl_Position = projectionMatrix*mv; }';
    function glassMat(tint, k) {
      return new THREE.ShaderMaterial({
        uniforms: { uT: { value: new THREE.Color(tint || 0xdfe6ee) }, uK: { value: k || 0 }, uA: { value: 1 } }, transparent: true, depthWrite: false, side: THREE.DoubleSide, vertexShader: VS,
        fragmentShader: 'uniform vec3 uT; uniform float uK; uniform float uA; varying vec3 vN; varying vec3 vV; void main(){ vec3 n = normalize(vN), v = normalize(vV);' +
          ' float c = abs(dot(n, v)), e = pow(1.0 - c, 2.4), l = 0.55 + 0.45 * max(dot(n, normalize(vec3(0.3, 0.8, 0.5))), 0.0);' +
          ' vec3 col = mix(vec3(0.82, 0.86, 0.9) * l, uT, uK) + vec3(e) * 0.55; gl_FragColor = vec4(col, (0.03 + 0.09 * uK + 0.30 * e) * uA); }'
      });
    }
    var GLASS = glassMat();
    function glowMat(hex, a) {                                   // трубка потока: заполнение по длине (uv.x) и бегущая пульсация
      return new THREE.ShaderMaterial({
        uniforms: { uC: { value: new THREE.Color(hex) }, uA: { value: a }, uFill: { value: 1 }, uK: { value: 0 }, uOff: { value: 0 } }, transparent: true, depthWrite: false, vertexShader: VS,
        fragmentShader: 'uniform vec3 uC; uniform float uA; uniform float uFill; uniform float uK; uniform float uOff; varying vec3 vN; varying vec3 vV; varying vec2 vUv;' +
          ' void main(){ if (vUv.x > uFill) discard; float c = abs(dot(normalize(vN), normalize(vV)));' +
          ' vec3 col = uC * (0.5 + 0.7 * c) + vec3(pow(1.0 - c, 3.0) * 0.2);' +
          ' if (uK > 0.0) { float ph = fract(vUv.x * uK - uOff); col *= 0.85 + 0.3 * ph * ph; }' +
          ' gl_FragColor = vec4(col, uA * (0.6 + 0.4 * c)); }'
      });
    }
    function volMat(hex, a) {                                    // объём (рубашка, поддон): заполнение вдоль оси uD
      return new THREE.ShaderMaterial({
        uniforms: { uC: { value: new THREE.Color(hex) }, uA: { value: a }, uP: { value: new THREE.Vector3() }, uD: { value: new THREE.Vector3(1, 0, 0) }, uL: { value: 1 }, uFill: { value: 1 } },
        transparent: true, depthWrite: false, side: THREE.DoubleSide, vertexShader: VS,
        fragmentShader: 'uniform vec3 uC; uniform float uA; uniform vec3 uP; uniform vec3 uD; uniform float uL; uniform float uFill; varying vec3 vN; varying vec3 vV; varying vec3 vP;' +
          ' void main(){ if (dot(vP - uP, uD) > uFill * uL) discard; float c = abs(dot(normalize(vN), normalize(vV)));' +
          ' vec3 col = uC * (0.45 + 0.6 * c) + vec3(pow(1.0 - c, 3.0) * 0.18); gl_FragColor = vec4(col, uA * (0.5 + 0.5 * c)); }'
      });
    }
    var ARW = (function () {
      var sh = new THREE.Shape(); sh.moveTo(-0.5, -0.11); sh.lineTo(0.08, -0.11); sh.lineTo(0.08, -0.3); sh.lineTo(0.5, 0); sh.lineTo(0.08, 0.3); sh.lineTo(0.08, 0.11); sh.lineTo(-0.5, 0.11);
      return new THREE.ShapeGeometry(sh);
    })();
    var ARW_MAT = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.92, depthWrite: false, side: THREE.DoubleSide });

    /* ---------- самолёт: верхний капот снят (обшивка впереди перегородки выше оси вала), винт и перегородка ---------- */
    var SCN = hold; while (SCN.parent) SCN = SCN.parent;
    var CTX = [], AIRM = [], FW = null, BG0;
    function inHold(o) { for (var p = o; p; p = p.parent) if (p === hold) return true; return false; }
    (env.scene || env.parent).traverse(function (o) {
      if (!o.isMesh || inHold(o)) return;
      var p = o, hit = false;
      while (p) { if (/PROPELLER|Prop_Cone|Firewall|firewall/.test(p.name)) hit = true; p = p.parent; }
      if (!FW && /^Firewall_GFRP_panel/.test(o.name)) FW = new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3());
      if (hit) { CTX.push(o); return; }
      [].concat(o.material).forEach(function (mt) { if (mt && AIRM.indexOf(mt) < 0) AIRM.push(mt); });
    });
    var CRANK_W = new THREE.Vector3().fromArray(DATA.crank_axis).transformDirection(hold.matrixWorld);
    var CEN = v3(DATA.center).applyMatrix4(hold.matrixWorld);
    var CUT = { fire: new THREE.Plane(), top: new THREE.Plane() };
    if (FW) {
      var FWD = new THREE.Vector3(0, 0, 1).transformDirection(hold.matrixWorld);
      CUT.fire.setFromNormalAndCoplanarPoint(FWD.clone().negate(), FW);
      var CR = fc2root(135, 0, 0).applyMatrix4(hold.matrixWorld);
      CUT.top.setFromNormalAndCoplanarPoint(new THREE.Vector3(0, -1, 0), new THREE.Vector3(0, CR.y, 0));
      AIRM.forEach(function (mt) { mt.clippingPlanes = [CUT.fire, CUT.top]; mt.clipIntersection = true; mt.clipShadows = true; mt.needsUpdate = true; });
      var lamp = new THREE.SpotLight(0xfff3e6, 1.5, 4, 0.8, 0.6, 1.2);
      lamp.position.copy(CEN).add(new THREE.Vector3(0, 1.3, 0)).addScaledVector(FWD, -0.2); lamp.target.position.copy(CEN);
      (env.scene || env.parent).add(lamp, lamp.target);
      U.onUnmount(frame, function () { if (lamp.parent) lamp.parent.remove(lamp, lamp.target); });
    }
    function fadeCtx(on) {
      CTX.forEach(function (o) {
        [].concat(o.material).forEach(function (mt) {
          if (!mt) return;
          if (!mt.userData.asOrig) mt.userData.asOrig = [mt.transparent, mt.opacity, mt.depthWrite];
          var a = mt.userData.asOrig;
          mt.transparent = on ? true : a[0]; mt.opacity = on ? 0.07 : a[1]; mt.depthWrite = on ? false : a[2]; mt.needsUpdate = true;
        });
        if (o.__op != null) { if (o.userData.asOp == null) o.userData.asOp = o.__op; o.__op = on ? 0.07 : o.userData.asOp; }
      });
    }
    /* самолёт контурами на тёмном фоне в режимах систем */
    var ART = null;
    function lineArt(on) {
      if (on && !ART) {
        ART = [];
        var lm = new THREE.LineBasicMaterial({ color: 0x9aa6b6, transparent: true, opacity: 0.24, depthWrite: false });
        (env.scene || env.parent).traverse(function (o) {
          if (!o.isMesh || !o.visible || !o.geometry || inHold(o)) return;
          var ls = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry, LITE ? 40 : 30), lm);
          ls.renderOrder = 1; ls.raycast = function () {}; o.add(ls); ART.push({ o: o, ls: ls });
        });
      }
      if (!ART) return;
      ART.forEach(function (a) { a.ls.visible = on; [].concat(a.o.material).forEach(function (m) { if (m) m.visible = !on; }); });
      if (on) { if (BG0 === undefined) BG0 = SCN.background; SCN.background = new THREE.Color(0x1b1d20); }
      else if (BG0 !== undefined) SCN.background = BG0;
    }
    /* винт самолёта — на оси фланца скана (ось Z ROOT через начало), вместе с фланцем */
    var PROP = null;
    (function () {
      var blades = [];
      (env.scene || env.parent).traverse(function (o) {
        if (!o.isMesh || o.isSkinnedMesh || inHold(o)) return;
        if (/^(ENGINE_PROPELLER|Prop_Cone)/.test(o.name)) blades.push(o);
      });
      var fl = PARTS.prop_flange; if (!blades.length || !fl) return;
      var hp = env.parent; hp.updateMatrixWorld(true);
      var wp = hold.localToWorld(new THREE.Vector3()), wa = fl.axis.clone().transformDirection(hold.matrixWorld);
      var rotor = new THREE.Group(); rotor.name = 'AE300 scan prop rotor'; hp.add(rotor); rotor.position.copy(hp.worldToLocal(wp.clone())); rotor.updateMatrixWorld(true);
      blades.forEach(function (b) { rotor.attach(b); });
      PROP = { r: rotor, ax: wa.transformDirection(new THREE.Matrix4().copy(hp.matrixWorld).invert()), k: fl.d.ratio };
      U.onUnmount(frame, function () { blades.forEach(function (b) { hp.attach(b); }); hp.remove(rotor); });
    })();

    /* ---------- внутренности FreeCAD (грузятся при первом показе) ---------- */
    var INT = null, intP = null;
    function loadInt() {
      if (intP) return intP;
      intP = new Promise(function (res, rej) {
        env.loader.load(U.withV(DIR + (LITE ? 'internals-lite.glb' : 'internals.glb')), function (g) {
          if (!frame.isConnected) return;
          var sc = g.scene; sc.name = 'AE300 scan internals'; hold.add(sc); sc.visible = false;
          var I = { scene: sc, nodes: {}, fv: {}, wheels: [] };
          sc.traverse(function (o) {
            if (DATA.parts[o.name]) { I.nodes[o.name] = o; o.userData.p0 = o.position.clone(); }
            if (/^FV_/.test(o.name) && o.isMesh) I.fv[o.name] = o;
            if (/^turbo_(compressor|turbine)_wheel$/.test(o.name)) I.wheels.push(o);
            if (o.isMesh) { o.castShadow = true; if (o.material && o.material.isMeshStandardMaterial && o.material.envMapIntensity != null) o.material.envMapIntensity = 1.4; }
          });
          I.fc = sc.getObjectByName('INT_FC'); I.timing = sc.getObjectByName('timing_chain');
          /* объёмы: свой светящийся материал, заполнение вдоль длинной оси (поддон — снизу вверх) */
          Object.keys(I.fv).forEach(function (k) {
            var o = I.fv[k], fs = (DATA.fluids[k] || {}).sys || 'oil';
            var pipe = /_(pickup|to_filter|gallery|main_feeds|head_riser|hp_line|injector_lines)$|^FV_(air|exh)_port/.test(k);
            if (pipe) { o.visible = false; o.userData.pipe = true; return; }
            o.geometry.computeBoundingBox(); var b = o.geometry.boundingBox, sz = b.getSize(new THREE.Vector3());
            var mt = volMat(COL[fs] || 0xffffff, fs === 'chamber' ? 0.66 : 0.55), ax = sz.x >= sz.y && sz.x >= sz.z ? 'x' : sz.y >= sz.z ? 'y' : 'z';
            if (/oil_sump/.test(k)) ax = 'z';
            mt.uniforms.uD.value.set(ax === 'x' ? 1 : 0, ax === 'y' ? 1 : 0, ax === 'z' ? 1 : 0); mt.uniforms.uP.value.copy(b.min); mt.uniforms.uL.value = Math.max(1e-3, sz[ax]);
            o.material = mt; o.renderOrder = 6; o.visible = false; o.userData.sys = fs; o.castShadow = false;
          });
          /* струя впрыска и пламя: конусы от распылителя форсунки (их нет в FreeCAD — рисуем здесь) */
          I.spray = []; I.flame = [];
          for (var i = 0; i < 4; i++) {
            var x = i * K.PITCH, tip = new THREE.Vector3(x, 0, K.DECK + 1.5);
            var sg = new THREE.ConeGeometry(16, 26, 18, 1, true); sg.translate(0, -13, 0); sg.rotateX(Math.PI / 2);
            var sm = new THREE.MeshBasicMaterial({ color: 0xf6f0c8, transparent: true, opacity: 0.6, depthWrite: false, side: THREE.DoubleSide });
            var sp = new THREE.Mesh(sg, sm); sp.position.copy(tip); sp.visible = false; sp.renderOrder = 7; I.fc.add(sp); I.spray.push(sp);
            var fg = new THREE.SphereGeometry(30, 18, 10); fg.scale(1.2, 1.2, 0.45);
            var fm = new THREE.MeshBasicMaterial({ color: 0xff9a30, transparent: true, opacity: 0.8, depthWrite: false, blending: THREE.AdditiveBlending });
            var fl = new THREE.Mesh(fg, fm); fl.position.set(x, 0, K.DECK - 10); fl.visible = false; fl.renderOrder = 7; I.fc.add(fl); I.flame.push(fl);
          }
          INT = I; res(I);
        }, null, function (e) { rej(e); });
      });
      return intP;
    }

    /* ---------- трассы: трубка, фронт заполнения, стрелки ---------- */
    var built = {};
    function samplePath(pts, M) {
      var curve = pts.length > 2 ? new THREE.CatmullRomCurve3(pts, false, 'centripetal') : new THREE.LineCurve3(pts[0], pts[1]);
      var P = [];
      for (var i = 0; i <= M; i++) P.push(curve.getPointAt(i / M));
      return { curve: curve, L: curve.getLength(), P: P, M: M };
    }
    function buildFlows(id) {
      if (built[id]) return built[id];
      var F = { segs: [], byName: {}, group: new THREE.Group() };
      var sys = MODES[id].sys || [];
      DATA.flows.forEach(function (f) {
        if (sys.indexOf(f.sys) < 0) return;
        var pts = f.pts.map(v3);
        var len = 0; for (var i = 1; i < pts.length; i++) len += pts[i].distanceTo(pts[i - 1]);
        var M = Math.max(8, Math.min(LITE ? 90 : 200, Math.round(len / (LITE ? 0.008 : 0.004))));
        var s = samplePath(pts, M); s.f = f; s.R = f.R * MM; s.gas = f.sys === 'air' || f.sys === 'exhaust';
        s.D = 0; s.F = 0; s.start = null;
        s.mat = glowMat(COL[f.sys], s.gas ? 0.34 : 0.85);
        s.tube = new THREE.Mesh(new THREE.TubeGeometry(s.curve, M, s.R * (s.gas ? 0.95 : 0.9), LITE ? 6 : 10, false), s.mat);
        s.tube.renderOrder = 6; s.tube.visible = false; F.group.add(s.tube);
        if (!s.gas) {
          s.cap = new THREE.Mesh(new THREE.SphereGeometry(s.R * 0.85, 12, 8), glowMat(COL[f.sys], 0.85));
          s.cap.renderOrder = 6; s.cap.visible = false; F.group.add(s.cap);
        }
        F.segs.push(s); F.byName[f.name] = s;
      });
      F.arrows = [];
      F.segs.forEach(function (s) {
        var n = Math.max(1, Math.floor(s.L / Math.max(0.04, s.R * 10)));
        for (var i = 0; i < n; i++) F.arrows.push({ s: s, ph: i / n });
      });
      F.am = new THREE.InstancedMesh(ARW, ARW_MAT, Math.max(1, F.arrows.length)); F.am.renderOrder = 8; F.am.frustumCulled = false; F.group.add(F.am);
      var seen = {}, order = [];
      function visit(s) { if (seen[s.f.name]) return; var p = s.f.parent && F.byName[s.f.parent]; if (p) visit(p); seen[s.f.name] = 1; order.push(s); }
      F.segs.forEach(visit); F.order = order;
      F.liquid = F.segs.filter(function (s) { return !s.gas; });
      var bb = new THREE.Box3(); F.segs.forEach(function (s) { s.P.forEach(function (p) { bb.expandByPoint(p); }); }); F.bb = bb;
      hold.add(F.group); F.group.visible = false;
      return (built[id] = F);
    }

    /* ---------- время, цикл, заполнение ---------- */
    var F = null, t = 0, tFull = null, playing = true, TH = 0, Tnow = 20, thVel = 1;
    function phase(i) { return ((TH - K.START[i]) % 720 + 720) % 720; }           // 0 — начало впуска цилиндра i
    function strokeOf(ph) { return STROKE4[Math.min(3, Math.floor(ph / 180))]; }
    function liftOf(i, intake) {
      var peak = K.START[i] + (intake ? 110 : -110), d = ((TH - peak + 360) % 720 + 720) % 720 - 360;
      return Math.abs(d) >= 120 ? 0 : K.LIFT * (0.5 + 0.5 * Math.cos(Math.PI * d / 120));
    }
    function sprayK(ph) {                                        // предвпрыск и основной впрыск у ВМТ сжатия
      if (ph >= 342 && ph < 346) return 0.45 * Math.sin(Math.PI * (ph - 342) / 4);
      if (ph >= 352 && ph < 375) return Math.min(1, (ph - 352) / 5) * (1 - ss(369, 375, ph));
      return 0;
    }
    function flameK(ph) { return ph < 356 || ph > 460 ? 0 : ss(356, 368, ph) * (1 - ss(385, 460, ph)); }
    function thermo(T) { return Math.min(1, Math.max(0, (T - 80) / 14)); }
    function tempAt() { if (!cfg.warm) return 90; return cfg.warm[0] + (cfg.warm[1] - cfg.warm[0]) * ss(T0 + 1, T0 + 1 + cfg.warmDur, t); }
    function mult(s) {
      var tg = s.f.tags;
      if (mode === 'coolant') { if (tg.indexOf('radiator') >= 0) return thermo(Tnow); return 1; }
      if (mode === 'air') for (var i = 0; i < 4; i++) {
        if (tg.indexOf('in' + (i + 1)) >= 0) return liftOf(i, true) / K.LIFT * 4;
        if (tg.indexOf('ex' + (i + 1)) >= 0) return liftOf(i, false) / K.LIFT * 4;
      }
      return 1;
    }
    function speed(s) { if (t < T0) return 0; return Math.max(s.f.v, 0.02) / cfg.S * mult(s); }
    function reset() {
      t = 0; tFull = null; TH = 0; EXP.t = 0; EXP.chained = false;
      if (F) F.segs.forEach(function (s) { s.D = 0; s.F = cfg.fill && !s.gas ? 0 : 1; s.start = null; });
    }
    function step(dt) {
      t += dt; Tnow = tempAt();
      if (!cfg.explode) TH += CRANK_DPS * dt * thVel; else TH += CRANK_DPS * dt * Math.max(0, 1 - t / 1.2);
      if (cfg.explode) EXP.t += dt;
      if (!F) return;
      F.order.forEach(function (s) {
        if (s.start == null) {
          if (!cfg.fill || s.gas) s.start = 0;
          else if (!s.f.parent || !F.byName[s.f.parent]) { if (t >= T0 + (s.f.delay || 0)) { s.start = t; s.Ds = s.D; } }
          else { var p = F.byName[s.f.parent]; if (p.F >= 0.999) { s.start = t + (s.f.delay || 0); s.Ds = s.D; } }
        }
        var v = speed(s);
        if (mode === 'coolant' && s.f.tags.indexOf('radiator') >= 0 && thermo(Tnow) <= 0) v = 0;
        s.D += v * dt;
        if (cfg.fill && !s.gas) s.F = s.start != null && t >= s.start ? Math.min(1, (s.D - s.Ds) / Math.max(0.02, s.L)) : 0;
      });
      if (cfg.fill && tFull == null && F.liquid.every(function (s) { return s.F >= 1 || (mode === 'coolant' && s.f.tags.indexOf('radiator') >= 0); })) tFull = t;
    }

    /* ---------- кадр: трубки, стрелки, объёмы ---------- */
    var tmp = new THREE.Vector3(), camL = new THREE.Vector3(), aP = new THREE.Vector3(), aT = new THREE.Vector3(), aY = new THREE.Vector3(), aZ = new THREE.Vector3();
    var m4 = new THREE.Matrix4(), ZERO4 = new THREE.Matrix4().makeScale(0, 0, 0);
    function drawFlows() {
      if (!F) return;
      F.segs.forEach(function (s) {
        s.tube.visible = s.F > 0.001; s.mat.uniforms.uFill.value = s.F;
        var lam = Math.max(0.008, 4 * s.R); s.mat.uniforms.uK.value = s.L / lam; s.mat.uniforms.uOff.value = (s.D / lam) % 1;
        var fill = s.F > 0.002 && s.F < 0.998;
        if (s.cap) { s.cap.visible = fill; if (fill) s.cap.position.copy(s.curve.getPointAt(s.F)); }
      });
      camL.copy(cam.position); hold.worldToLocal(camL);
      F.arrows.forEach(function (a, k) {
        var s = a.s, f = a.ph + s.D / s.L; f -= Math.floor(f);
        if (s.F <= 0.001 || f > s.F || (s.gas && mult(s) < 0.05 && mode === 'air' && /port/.test(s.f.name))) { F.am.setMatrixAt(k, ZERO4); return; }
        var x = f * s.M, i0 = Math.min(s.M - 1, Math.floor(x)), u = x - i0, P0 = s.P[i0], P1 = s.P[i0 + 1];
        aP.copy(P0).lerp(P1, u); aT.copy(P1).sub(P0).normalize();
        aZ.copy(camL).sub(aP); aZ.addScaledVector(aT, -aZ.dot(aT)).normalize(); aY.crossVectors(aZ, aT);
        var sz = Math.min(0.028, Math.max(0.007, s.R * 2.4));
        m4.makeBasis(aT.multiplyScalar(sz), aY.multiplyScalar(sz), aZ.multiplyScalar(sz)).setPosition(aP);
        F.am.setMatrixAt(k, m4);
      });
      F.am.instanceMatrix.needsUpdate = true;
    }
    function drawVols() {
      if (!INT) return;
      var want = cfg.vols || [];
      Object.keys(INT.fv).forEach(function (k) {
        var o = INT.fv[k]; if (o.userData.pipe) return;
        if (/chamber/.test(k)) return;
        var on = want.indexOf(k) >= 0; o.visible = on && INT.scene.visible;
        if (!on) return;
        var u = o.material.uniforms;
        if (mode === 'coolant') {                      // рубашка заполняется с началом прокачки, цвет — по температуре
          u.uFill.value = ss(T0, T0 + 3.5, t);
          u.uC.value.setHex(COL.coolant).lerp(tmpC.setHex(0xffc23a), ss(70, 96, Tnow) * 0.55);
        } else if (mode === 'oil') { u.uFill.value = 1 - 0.18 * (F ? fillFrac() : 0); }
        else u.uFill.value = 1;
      });
    }
    var tmpC = new THREE.Color();
    function fillFrac() {
      var a = 0, b = 0; F.liquid.forEach(function (s) { a += Math.min(1, s.F) * s.L; b += s.L; }); return b ? a / b : 0;
    }

    /* ---------- механизм: коленвал, шатуны, поршни, клапаны, распредвалы, шестерни; шкивы и винт скана ---------- */
    var XA = new THREE.Vector3(1, 0, 0), q = new THREE.Quaternion();
    function rotX(o, ang, py, pz) {
      var c = Math.cos(ang), s = Math.sin(ang), p0 = o.userData.p0;
      o.quaternion.setFromAxisAngle(XA, ang);
      o.position.set(p0.x, p0.y + py - (c * py - s * pz), p0.z + pz - (s * py + c * pz));
    }
    function drawEngine() {
      var th = TH * Math.PI / 180;
      Object.keys(PARTS).forEach(function (n) { var e = PARTS[n]; if (e.piv) e.piv.quaternion.setFromAxisAngle(e.axis, th * e.d.ratio); });
      if (BELT) BELT.map.offset.x = -th * BELT.k;
      if (PROP) PROP.r.quaternion.setFromAxisAngle(PROP.ax, th * PROP.k);
      if (!INT || !INT.scene.visible) return;
      var N = INT.nodes, P = DATA.parts;
      Object.keys(N).forEach(function (n) { N[n].position.copy(N[n].userData.p0); });
      ['crankshaft', 'chain_sprocket_crank', 'damper', 'gear_pinion'].forEach(function (n) { if (N[n]) rotX(N[n], th, 0, 0); });
      ['gear_prop', 'prop_shaft'].forEach(function (n) { if (N[n]) rotX(N[n], -th * K.Z1 / K.Z2, K.PY, K.PZ); });
      if (N.camshaft_exhaust) rotX(N.camshaft_exhaust, Math.PI + th / 2, -K.CAM_Y, K.CAM_Z);
      if (N.camshaft_intake) rotX(N.camshaft_intake, Math.PI - th / 2, K.CAM_Y, K.CAM_Z);
      for (var i = 0; i < 4; i++) {
        var phi = th + K.CRANK_PH[i] * Math.PI / 180, yb = -K.R * Math.sin(phi), zb = K.R * Math.cos(phi);
        var zp = zb + Math.sqrt(K.ROD * K.ROD - yb * yb);
        ['piston_', 'rings_', 'pin_'].forEach(function (p) { var o = N[p + (i + 1)]; if (o) o.position.set(o.userData.p0.x, o.userData.p0.y, o.userData.p0.z + zp); });
        var cr = N['conrod_' + (i + 1)];
        if (cr) { cr.quaternion.setFromAxisAngle(XA, Math.asin(yb / K.ROD)); cr.position.set(cr.userData.p0.x, cr.userData.p0.y + yb, cr.userData.p0.z + zb); }
        var ph = phase(i), ch = INT.fv['FV_chamber_' + (i + 1)];
        if (ch) {
          var top = zp + K.CH; ch.visible = !!cfg.gas && INT.scene.visible;
          ch.position.set(0, 0, top); ch.scale.set(1, 1, Math.max(K.DECK + 2 - top, 0.4));
          var st = strokeOf(ph); ch.material.uniforms.uC.value.set(st.c); ch.material.uniforms.uFill.value = 1;
        }
        var injOk = cfg.spray && (mode !== 'fuel' || injReady(i)), sk = injOk ? sprayK(ph) : 0, fk = injOk ? flameK(ph) : 0;
        var sp = INT.spray[i]; sp.visible = sk > 0.01; sp.scale.setScalar(Math.max(sk, 0.001));
        var fl = INT.flame[i]; fl.visible = fk > 0.01 && mode !== 'fuel';
        if (fl.visible) { fl.scale.setScalar(Math.max(fk, 0.05)); fl.position.z = Math.max(top, K.DECK - 60) + (K.DECK - top) * 0.45; fl.material.opacity = Math.min(1, fk * 1.3); fl.material.color.setRGB(1, 0.55 + 0.35 * (1 - fk), 0.18); }
      }
      Object.keys(N).forEach(function (n) {
        var p = P[n]; if (p.group !== 'valve') return;
        var o = N[n], lf = liftOf(p.cyl, p.intake), sg = p.intake ? 1 : -1;
        if (p.spring) { var s = (K.SPRING_H - lf) / K.SPRING_H; o.scale.set(1, 1, s); o.position.set(o.userData.p0.x, o.userData.p0.y, o.userData.p0.z + K.SPRING_BASE * (1 - s)); }
        else if (p.finger) rotX(o, sg * Math.asin(Math.min(0.99, lf / (K.PIVOT_Y - K.VALVE_Y))), sg * K.PIVOT_Y, K.TIP_Z);
        else if (!p.hla) o.position.set(o.userData.p0.x, o.userData.p0.y, o.userData.p0.z - lf);
      });
      if (cfg.turbo || mode === 'none') INT.wheels.forEach(function (w) { w.rotation.z = TH * 6 * Math.PI / 180; });
    }
    function injReady(i) { var s = F && F.byName['fuel_inj_' + (i + 1)]; return s && s.F >= 1; }

    /* ---------- разборка ---------- */
    var EXP = { t: 0 }, OUT = false;               // OUT — двигатель остаётся снаружи (после разборки идёт охлаждение)
    var INT_GROUPS = [                                            // [группа FreeCAD, сдвиг мм в системе двигателя, начало, подпись]
      ['head', [0, 0, 330], 0, 'Распредвалы и клапаны'], ['fuel', [0, 0, 260], 0.35, 'Рампа и форсунки'], ['glow', [0, 0, 230], 0.35, null],
      ['piston', [0, 0, 175], 0.9, 'Поршни'], ['conrod', [0, 0, 120], 1.05, 'Шатуны'], ['crank', [0, 0, -230], 1.5, 'Коленчатый вал'],
      ['timing', [0, 0, -230], 1.5, null], ['gearbox', [260, 0, 0], 2.0, 'Шестерни редуктора']];
    function groupOf(p) { return p.group === 'valve' || p.group === 'cam' ? 'head' : p.group; }
    function drawExplode() {
      /* сначала двигатель выезжает: вверх из открытого капота, затем в сторону, к зрителю */
      var e = EXP.t, n = DATA.explode_order.length, tA = 3.4, dT = 0.32, tB = tA + n * dT + 0.8;
      var up = cfg.explode ? ss(0.3, 1.6, e) : OUT ? 1 : 0, side = cfg.explode ? ss(1.3, 3.0, e) : OUT ? 1 : 0;
      /* разобран — пауза — собирается обратно (то же время назад), затем охлаждение на стоящем снаружи двигателе */
      var T1 = tB + 7.5, eS = e;
      if (cfg.explode && e > T1) e = Math.max(tA - 0.1, 2 * T1 - e);
      if (cfg.explode && eS > 2 * T1 - tA + 0.6 && !EXP.chained) { EXP.chained = true; setTimeout(function () { OUT = true; setMode('coolant'); }, 0); }
      hold.position.set(H0.x + 0.95 * side * (VIEW ? -1 : 1), H0.y + 0.6 * up, H0.z + 0.25 * side);
      hold.updateMatrixWorld(true);
      DATA.explode_order.forEach(function (nm, k) {
        var P = PARTS[nm]; if (!P) return;
        var a = cfg.explode ? ss(tA + k * dT, tA + k * dT + 1.1, e) : 0, d = P.d.explode || [0, 1, 0], dist = (P.d.dist || 300) * MM * a;
        var obj = P.piv || P.node;
        if (P.piv) obj.position.copy(P.base).addScaledVector(tmp.fromArray(d), dist);
        else obj.position.set(d[0] * dist, d[1] * dist, d[2] * dist);
        P.ex = a;
      });
      var g = cfg.explode ? ss(tB, tB + 0.8, e) : 0;              // блок становится стеклом, видно механизм
      EXP.ghost = g;
      if (INT) {
        var N = INT.nodes, P = DATA.parts;
        Object.keys(N).forEach(function (nm) {
          var gr = groupOf(P[nm]), row = INT_GROUPS.filter(function (r) { return r[0] === gr; })[0]; if (!row) return;
          var a = cfg.explode ? ss(tB + 0.9 + row[2], tB + 2.2 + row[2], e) : 0, o = N[nm];
          if (a > 0) o.position.set(o.position.x + row[1][0] * a, o.position.y + row[1][1] * a, o.position.z + row[1][2] * a);
        });
      }
      return tB;
    }
    function explodeTags() {
      var out = [];
      DATA.explode_order.forEach(function (nm) {
        var P = PARTS[nm]; if (!P || !(P.ex > 0.6)) return;
        if (/pulley_(idler|tensioner)/.test(nm)) return;
        var c = P.c.clone(), d = P.d.explode || [0, 1, 0]; c.addScaledVector(tmp.fromArray(d), (P.d.dist || 300) * MM * P.ex);
        out.push({ t: P.d.label, p: c });
      });
      if (INT && EXP.ghost > 0.5) INT_GROUPS.forEach(function (r) {
        if (!r[3]) return;
        var c = new THREE.Vector3(), n = 0;
        Object.keys(INT.nodes).forEach(function (nm) { if (groupOf(DATA.parts[nm]) === r[0]) { var o = INT.nodes[nm]; tmp.copy(o.position); c.add(tmp); n++; } });
        if (!n) return; c.multiplyScalar(1 / n); INT.fc.updateMatrix(); c.applyMatrix4(INT.fc.matrix);
        out.push({ t: r[3], p: c });
      });
      return out;
    }

    /* ---------- вид: двигатель как в жизни или стекло со светящимися системами ---------- */
    /* SOLID — кнопка «Непрозрачный двигатель»: в режиме систем двигатель снова как в жизни (механизм внутри
       не показывается, трубы и потоки снаружи видны); при смене режима сбрасывается */
    var SOLID = false, solidBtn = bar.querySelector('.af-solid');
    function applyLook() {
      var ghostAll = !SOLID && (cfg.ghost || (cfg.explode && EXP.ghost > 0.5));
      Object.keys(PARTS).forEach(function (n) {
        var P = PARTS[n], rot = P.d.kind === 'rot';
        var gh = ghostAll && !(cfg.explode && P.ex > 0.6) && !(rot && !cfg.explode && mode !== 'gearbox');
        if (mode === 'gearbox' && n === 'gearbox' && !SOLID) gh = true;
        P.meshes.forEach(function (o) { o.material = gh ? GLASS : o.userData.orig; o.renderOrder = gh ? 2 : 0; o.castShadow = !gh; });
      });
      if (solidBtn) {                                  // кнопка видна, пока двигатель стеклянный (или уже нажата)
        var can = cfg.ghost || (cfg.explode && (EXP.ghost > 0.5 || SOLID));
        if (solidBtn.hidden === can) solidBtn.hidden = !can;
        solidBtn.classList.toggle('is-on', SOLID); solidBtn.setAttribute('aria-pressed', SOLID ? 'true' : 'false');
      }
      if (INT) {
        var vis = !!cfg.internals && !SOLID && (!cfg.explode || EXP.ghost > 0.02);
        INT.scene.visible = vis;
        Object.keys(INT.nodes).forEach(function (nm) {
          var gr = groupOf(DATA.parts[nm]);
          INT.nodes[nm].visible = !cfg.onlyGroups || cfg.onlyGroups.indexOf(gr) >= 0;
        });
        if (INT.timing) INT.timing.visible = !cfg.onlyGroups || cfg.onlyGroups.indexOf('timing') >= 0;
        INT.wheels.forEach(function (w) { w.visible = !!cfg.turbo || mode === 'cycle'; });
      }
    }

    /* ---------- виды: кадр по габаритам системы, сбоку через открытый капот ---------- */
    var VIEW = 0;
    function view(i) {
      VIEW = i;
      var bb = new THREE.Box3();
      if (cfg.fit === 'cyl') { DATA.cyl_mid.forEach(function (p) { bb.expandByPoint(v3(p)); }); bb.expandByScalar(0.14); bb.applyMatrix4(hold.matrixWorld); }
      else if (cfg.fit === 'gearbox' && PARTS.gearbox) { bb.setFromObject(PARTS.gearbox.node); bb.expandByScalar(0.05); }
      else if (F && !F.bb.isEmpty()) { bb.copy(F.bb).applyMatrix4(hold.matrixWorld); }
      else if (cfg.explode) {                          // кадр — на итоговое место разобранного двигателя (он въезжает в кадр)
        bb.setFromObject(eng); var hp = hold.parent;
        var d1 = hp.localToWorld(new THREE.Vector3(H0.x + 0.95 * (i ? -1 : 1), H0.y + 0.6, H0.z + 0.25)).sub(hp.localToWorld(H0.clone()));
        bb.translate(d1); bb.expandByScalar(0.3);
      } else bb.setFromObject(eng);
      var c = bb.getCenter(new THREE.Vector3()), r = bb.getSize(new THREE.Vector3()).length() / 2;
      var d = new THREE.Vector3(i ? -1 : 1, 0.45, mode === 'gearbox' ? -0.1 : -0.45).transformDirection(hold.matrixWorld);
      var fov = cam.fov * Math.PI / 180, fh = 2 * Math.atan(Math.tan(fov / 2) * Math.min(1, cam.aspect));
      var dist = r / Math.sin(fh / 2) * (mode === 'none' ? 1.05 : cfg.explode ? 0.62 : 0.72);
      cam.position.copy(c).add(d.multiplyScalar(dist)); ctrl.target.copy(c); cam.updateProjectionMatrix(); ctrl.update();
      renderer.shadowMap.needsUpdate = true; env.render();
      [].forEach.call(bar.querySelectorAll('.fig-cam'), function (b, j) { b.classList.toggle('is-on', j === i); });
    }

    /* ---------- подписи: белый текст и тонкая выноска ---------- */
    var TAGS = [], NS = 'http://www.w3.org/2000/svg', TAG_KEY = '';
    function listTags() {
      if (cfg.explode) return explodeTags();
      var L = DATA.landmarks, out = [];
      function add(t, p) { if (p) out.push({ t: t, p: p }); }
      function pc(n) { return PARTS[n] && PARTS[n].c; }
      if (mode === 'none') {
        add('турбокомпрессор', v3(DATA.turbo.c)); add('интеркулер', pc('intercooler')); add('редуктор', pc('gearbox'));
        add('генератор', pc('alternator')); add('расширительный бачок', pc('exp_tank')); add('радиатор', pc('radiator'));
        add('шкив коленвала', PARTS.pulley_crank && v3(PARTS.pulley_crank.d.pivot)); add('фланец винта', new THREE.Vector3(0, 0, 0.01));
        return out;
      }
      if (mode === 'cycle') { DATA.cyl_mid.forEach(function (p, i) { add('цилиндр ' + (i + 1), v3(p)); }); return out; }
      if (mode === 'gearbox') {
        if (INT) { var g = INT.nodes.gear_prop, p = INT.nodes.gear_pinion; INT.fc.updateMatrix();
          if (g) add('шестерня винта, 49 зубьев', new THREE.Vector3(470, K.PY, K.PZ).applyMatrix4(INT.fc.matrix));
          if (p) add('шестерня вала, 29 зубьев', new THREE.Vector3(470, 0, 0).applyMatrix4(INT.fc.matrix)); }
        add('фланец винта', new THREE.Vector3(0, 0, 0.01));
        return out;
      }
      if (F) F.segs.forEach(function (s) { if (s.f.title) add(s.f.title.toLowerCase(), s.P[Math.round(s.M / 2)]); });
      if (mode === 'air') { add('турбокомпрессор', v3(DATA.turbo.c)); }
      if (mode === 'coolant') { add('радиатор', pc('radiator')); add('расширительный бачок', pc('exp_tank')); }
      return out;
    }
    function buildTags() {
      tags.innerHTML = '';
      var svg = document.createElementNS(NS, 'svg'); tags.appendChild(svg);
      TAGS = listTags().map(function (l) {
        var el = document.createElement('div'); el.className = 'af-tag'; el.textContent = l.t; tags.appendChild(el);
        var ln = document.createElementNS(NS, 'polyline'); ln.setAttribute('class', 'af-lead'); svg.appendChild(ln);
        var dot = document.createElementNS(NS, 'circle'); dot.setAttribute('r', '2.6'); dot.setAttribute('class', 'af-dot'); svg.appendChild(dot);
        var best = null, bd = 1e9;
        if (F && cfg.fill) F.segs.forEach(function (s) { s.P.forEach(function (q2) { var d = q2.distanceTo(l.p); if (d < bd) { bd = d; best = s; } }); });
        return { el: el, ln: ln, dot: dot, p: l.p, s: best };
      });
    }
    var RC = new THREE.Raycaster(), occM = new THREE.Matrix4(), occT = 0, occKey = '';
    function clippedAway(hit) {
      var m = hit.object.material; m = Array.isArray(m) ? m[hit.face ? hit.face.materialIndex : 0] : m;
      if (!m || !m.visible || m.transparent && m.opacity < 0.3 || m.isShaderMaterial) return true;
      var pl = m.clippingPlanes; if (!pl || !pl.length) return false;
      return pl.every(function (P) { return P.distanceToPoint(hit.point) < 0; });
    }
    function checkOcc(now) {
      var key = cam.matrixWorld.elements.map(function (x) { return x.toFixed(3); }).join(',') + TAGS.length + mode + SOLID;
      if (key !== occKey) { occKey = key; occT = now; return; }       // камера движется — ждём
      if (occT < 0 || now - occT < 250) return; occT = -1;
      var o = cam.getWorldPosition(new THREE.Vector3());
      TAGS.forEach(function (g) {
        var p = g.p.clone().applyMatrix4(hold.matrixWorld), d = p.clone().sub(o), L = d.length();
        RC.set(o, d.normalize()); RC.near = 0.01; RC.far = L - 0.025;
        var hits = RC.intersectObject(SCN, true), hid = false;
        for (var i = 0; i < hits.length; i++) {
          var h = hits[i];
          /* стеклянный двигатель подписи не закрывает, непрозрачный — закрывает то, что внутри */
          if (!h.object.isMesh || !h.object.visible || (inHold(h.object) && !(SOLID && h.object.userData.orig && h.object.material === h.object.userData.orig))) continue;
          if (clippedAway(h)) continue; hid = true; break;
        }
        g.occ = hid;
      });
    }
    function drawTags() {
      layout();
      if (cfg.explode) {                                          // подписи разборки появляются по мере разлёта
        var key = DATA.explode_order.map(function (n) { return PARTS[n] && PARTS[n].ex > 0.6 ? 1 : 0; }).join('') + (EXP.ghost > 0.5 ? 'g' : '');
        if (key !== TAG_KEY) { TAG_KEY = key; buildTags(); }
      }
      var placed = [], top = (ttl ? ttl.offsetTop + ttl.offsetHeight : 60) + 6, room = Math.max(3, Math.floor(W / (cfg.explode ? 95 : 110)));
      TAGS.forEach(function (g, gi) {
        var show = (!cfg.fill || !g.s || g.s.F > 0) && !g.occ;
        tmp.copy(g.p).applyMatrix4(hold.matrixWorld).project(cam);
        var x = (tmp.x * 0.5 + 0.5) * W, y = (-tmp.y * 0.5 + 0.5) * H;
        show = show && gi < room && tmp.z < 1 && x > 20 && x < W - 20 && y > top && y < H - 16;
        g.el.style.display = g.ln.style.display = g.dot.style.display = show ? '' : 'none';
        if (!show) return;
        var left = x > W * 0.62, w = g.el.offsetWidth || 80, h = g.el.offsetHeight || 18;
        var lx = left ? x - 40 - w : x + 40, ly = Math.max(top, y - 30 - h);
        for (var k = 0, guard = 0; k < placed.length && guard < 40; k++) {
          var qq = placed[k];
          if (lx < qq[0] + qq[2] + 8 && lx + w + 8 > qq[0] && ly < qq[1] + qq[3] + 4 && ly + h + 4 > qq[1]) {
            ly = qq[1] - h - 6 >= top && ly <= qq[1] ? qq[1] - h - 6 : qq[1] + qq[3] + 6; k = -1; guard++;
          }
        }
        if (ly + h > H - 8) { g.el.style.display = g.ln.style.display = g.dot.style.display = 'none'; return; }
        placed.push([lx, ly, w, h]);
        g.el.style.transform = 'translate(' + Math.round(lx) + 'px,' + Math.round(ly) + 'px)';
        var ex = left ? lx + w : lx;
        g.ln.setAttribute('points', x.toFixed(1) + ',' + y.toFixed(1) + ' ' + ex.toFixed(1) + ',' + (ly + h + 2).toFixed(1) + ' ' + (left ? lx : lx + w).toFixed(1) + ',' + (ly + h + 2).toFixed(1));
        g.dot.setAttribute('cx', x.toFixed(1)); g.dot.setAttribute('cy', y.toFixed(1));
      });
    }
    var lastW = 0;
    function layout() {
      if (!ttl) return;
      var bw = box.clientWidth || W;
      ttl.style.top = (bar.offsetTop + bar.offsetHeight + 14) + 'px';
      if (bw === lastW) return; lastW = bw;
      ttl.style.setProperty('--tw', Math.round(Math.max(22, Math.min(46, bw * 0.062))) + 'px');
      ttl.classList.toggle('is-narrow', bw < 560);
      if (stk) stk.style.setProperty('--sw', Math.round(Math.max(40, Math.min(86, bw * 0.11))) + 'px');
    }
    var lastStroke = null;
    function drawStroke() {
      if (!stk) return;
      var on = !!cfg.stroke; stk.hidden = !on;
      if (!on) { lastStroke = null; return; }
      var st = strokeOf(phase(0));
      if (st === lastStroke) return; lastStroke = st;
      stk.style.setProperty('--sc', st.c); stk.innerHTML = '<small>ЦИЛИНДР 1 · ТАКТ</small><b>' + st.n + '</b><span>' + st.t + '</span>';
    }
    function setSub() {
      if (!ttl) return;
      var s = cfg.sub;
      if (mode === 'coolant') s += ' Сейчас ' + Math.round(Tnow) + ' °C' + (thermo(Tnow) > 0 ? ', радиатор открыт.' : '.');
      ttl.innerHTML = '<b>' + cfg.title + '</b><span>' + s + '</span>';
    }

    /* ---------- атлас деталей в полном разрешении: при приближении к двигателю ---------- */
    var detReq = false;
    function maybeDetail() {
      if (detReq || !DET.length || cam.position.distanceTo(ENG_C) > (LITE ? 0.8 : 1.15)) return;
      detReq = true;
      new THREE.TextureLoader().load(U.withV(DIR + (LITE ? 'engine-lite-detail.jpg' : 'engine-detail.jpg')), function (tx) {
        if (!frame.isConnected) return;
        tx.flipY = false; tx.encoding = THREE.sRGBEncoding; tx.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
        DET.forEach(function (m) { var old = m.map; if (old) { tx.wrapS = old.wrapS; tx.wrapT = old.wrapT; } m.map = tx; m.needsUpdate = true; if (old) old.dispose(); });
        env.render();
      });
    }

    /* кнопки в одну строку (телефон во весь экран): включённый режим — в поле зрения, справа от закреплённой «Непрозрачный» */
    var barW = 0;
    function showOn() {
      barW = bar.clientWidth;
      var onB = bar.querySelector('[data-mode].is-on');
      if (!onB || bar.scrollWidth <= bar.clientWidth + 2) return;
      var pin = solidBtn && !solidBtn.hidden && getComputedStyle(solidBtn).position === 'sticky' ? solidBtn.offsetWidth + 4 : 0;
      bar.scrollLeft = Math.max(0, onB.offsetLeft - 10 - pin);
    }

    /* ---------- переключение режима ---------- */
    var seq = 0;
    function setMode(id) {
      mode = id; cfg = MODES[id]; var my = ++seq; SOLID = false;
      fadeCtx(id !== 'none' && id !== 'explode'); lineArt(id !== 'none' && id !== 'explode');
      Object.keys(built).forEach(function (k) { built[k].group.visible = false; });
      F = cfg.sys && cfg.sys.length ? buildFlows(id) : null; if (F) F.group.visible = true;
      thVel = cfg.explode ? 0 : 1;
      reset(); drawExplode(); setSub(); applyLook(); view(VIEW);
      [].forEach.call(bar.querySelectorAll('[data-mode]'), function (b) { b.classList.toggle('is-on', b.dataset.mode === id); });
      /* кнопки в одну строку (телефон во весь экран): включённый режим — в поле зрения, в т. ч. после разборки → охлаждение */
      showOn();
      buildTags(); TAG_KEY = '';
      if (cfg.internals && !INT) {
        if (ttl) ttl.querySelector('span').textContent = 'Загрузка механизма…';
        loadInt().then(function () { if (my !== seq) return; setSub(); applyLook(); buildTags(); }).catch(function () { if (ttl) ttl.querySelector('span').textContent = 'Механизм не загрузился'; });
      }
    }

    /* ---------- кнопки ---------- */
    bar.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      if (b.dataset.mode) { OUT = false; setMode(b.dataset.mode); }
      else if (b.classList.contains('af-solid')) { SOLID = !SOLID; applyLook(); occKey = ''; renderer.shadowMap.needsUpdate = true; showOn(); }
      else if (b.dataset.v != null) view(+b.dataset.v);
      else if (b.classList.contains('af-play')) { playing = !playing; b.textContent = playing ? 'Пауза' : 'Пуск'; }
      else if (b.classList.contains('af-again')) { reset(); applyLook(); }
      else if (b.classList.contains('af-cowl')) {                  // капот закрыт / открыт (обшивка без выреза)
        var shut = b.textContent === 'Закрыть капот'; b.textContent = shut ? 'Открыть капот' : 'Закрыть капот';
        AIRM.forEach(function (mt) { mt.clippingPlanes = shut ? [] : [CUT.fire, CUT.top]; mt.needsUpdate = true; });
        renderer.shadowMap.needsUpdate = true;
      }
    });
    setMode(mode);
    /* механизм догружается заранее, когда двигатель уже на экране */
    setTimeout(function () { if (frame.isConnected) loadInt().then(function () { applyLook(); }).catch(function () {}); }, LITE ? 4000 : 1500);
    var lastT = performance.now(), subT = 0, lookT = 0;
    var lastH = null;
    function follow() {
      var w = hold.getWorldPosition(new THREE.Vector3());
      if (lastH && false) { var d = w.clone().sub(lastH); if (d.lengthSq() > 0) { cam.position.add(d); ctrl.target.add(d); ctrl.update(); } }
      lastH = w;
    }
    function frameStep(now) {
      W = renderer.domElement.clientWidth || 1; H = renderer.domElement.clientHeight || 1;
      drawEngine(); if (cfg.explode || EXP.t) drawExplode(); follow(); drawFlows(); drawVols(); env.render(); drawTags(); drawStroke(); maybeDetail(); checkOcc(now);
      if (bar.clientWidth !== barW) showOn();             // вошли во весь экран / вышли, повернули телефон
    }
    U.loop(frame, function () {
      var now = performance.now(), dt = Math.min(0.05, (now - lastT) / 1000); lastT = now;
      if (playing) step(dt);
      if (cfg.explode && now - lookT > 120) { lookT = now; applyLook(); }
      if (mode === 'coolant' && now - subT > 500) { subT = now; setSub(); }
      frameStep(now);
    });
    window.__ae300scan = { state: function () { return { mode: mode, t: t, theta: TH, T: Tnow, fill: F ? fillFrac() : null, internals: !!INT, detail: detReq, occ: TAGS.map(function (g) { return g.occ; }), occT: occT }; },
      set: setMode, step: step, frame: function () { frameStep(performance.now()); }, view: view };
  }

  window.AE300Scan = {
    attach: function (frame, env) {
      var bar = document.createElement('div'); bar.className = 'af-ov';
      bar.innerHTML = ORDER.map(function (k) {
          return '<button type="button" data-mode="' + k + '"' + (k === 'none' ? ' title="Обычный вид: двигатель как в жизни, на своём месте"' : '') + '>' + MODES[k].t + '</button>';
        }).join('') +
        /* в режимах систем двигатель — стекло; эта кнопка возвращает ему обычный, непрозрачный вид */
        '<button type="button" class="af-solid" aria-pressed="false" hidden title="Показать двигатель непрозрачным, как в жизни; нажать ещё раз — снова полупрозрачный">Непрозрачный<span class="af-w"> двигатель</span></button>' +
        '<span class="af-sep"></span><button type="button" class="fig-cam is-on" data-v="0">Вид 1</button><button type="button" class="fig-cam" data-v="1">Вид 2</button>' +
        '<button type="button" class="af-play">Пауза</button><button type="button" class="af-again">Сначала</button><button type="button" class="af-cowl">Закрыть капот</button>';
      env.box.appendChild(bar);
      var title = document.createElement('div'); title.className = 'af-title'; env.box.appendChild(title);
      var stroke = document.createElement('div'); stroke.className = 'af-stroke'; stroke.hidden = true; env.box.appendChild(stroke);
      var note = document.createElement('div'); note.className = 'af-note'; note.textContent = 'Загрузка двигателя AE300…'; env.box.appendChild(note);
      Promise.all([ensureDraco(), getData()]).then(function (res) {
        if (!frame.isConnected) return;
        var THREE = env.THREE, loader = new THREE.GLTFLoader(), draco = new THREE.DRACOLoader();
        draco.setDecoderPath(BASE3 + 'examples/js/libs/draco/'); loader.setDRACOLoader(draco);
        U.onUnmount(frame, function () { draco.dispose(); });
        var big = !U.LITE && env.renderer.capabilities.maxTextureSize >= 8192;      // атлас 8192 — полное разрешение скана
        loader.load(U.withV(DIR + (big ? 'engine.glb' : 'engine-lite.glb')), function (gltf) {
          if (!frame.isConnected) return;
          note.remove();
          var parent = env.root.getObjectByName('DA40_ROOT') || env.root;
          /* старая топливная обвязка прежнего двигателя из файла планера: у AE300 своя */
          var stale = [];
          env.root.traverse(function (o) { if (/^(Fine_fuel_filter|Fire-sleeved_hose|Fuel_pressure_pulsation_damper)/.test(o.name)) stale.push(o); });
          stale.forEach(function (o) { if (o.parent) o.parent.remove(o); });
          /* детали прежнего двигателя в файле планера (выхлопная труба, поддон, патрубки): у скана свои — иначе их по две */
          var dropRe = (env.opts && env.opts.drop) ? new RegExp(env.opts.drop) : /^(Cube0(28|32|34|36|38|40|51|99)|Cube100|Cylinder0(17|18|23)|Cylinder173|Plane0(11|17|18|22|25|26)|BezierCurve)$/;
          env.root.traverse(function (o) { if (o.isMesh && dropRe.test(o.name)) o.visible = false; });
          run({ THREE: THREE, cam: env.camera, ctrl: env.ctrl, renderer: env.renderer, box: env.box, bar: bar, title: title, stroke: stroke, frame: frame,
                scene: env.root, parent: parent, render: env.render, mode: (env.opts || {}).mode || (env.opts || {}).film, loader: loader }, gltf, res[1]);
        }, function (ev) {
          if (ev && ev.total) note.textContent = 'Загрузка двигателя AE300… ' + Math.round(ev.loaded / ev.total * 100) + '%';
        }, function () { note.textContent = 'Не удалось загрузить двигатель AE300'; });
      }).catch(function (e) { note.textContent = 'Не удалось загрузить: ' + (e && e.message || e); });
    }
  };
})();
