"""Электросистема DA 40 NG — отдельный слой сайта, заново по AMM 24.

    python3 tools/da40/electrical.py [out.glb]      # CHECK=1 — зазоры и видимость

AMM 6.02.15 Rev. 3: 24-00 (схема рис. 1, описание), 24-30 (генерация),
24-31 (батареи, рис. 1), 24-40 (наземное питание), 24-60 (распределение).

Что стоит где (и чем отличалось в исходнике):
- основная батарея 24 В 13,6 А·ч — в хвостовой части слева, за рамой
  багажного отсека, на поддоне с прижимной лентой (24-00, 24-31); в исходнике
  стояла по оси и пересекала блок AHRS;
- релейная коробка (реле батареи, реле внешнего питания, шина) — на раме
  багажного отсека рядом с батареей; разъём наземного питания — на левом
  борту у коробки (24-40); в исходнике коробка была справа;
- резервная батарея EECU — два блока 12 В 7,2 А·ч последовательно на поддоне
  за первым шпангоутом (24-31); в исходнике — один блок поперёк трассы тяги
  руля высоты;
- регулятор генератора — под креслом пилота (24-30 E); в исходнике — в
  моторном отсеке;
- реле резервной батареи — на полке приборной доски; предохранитель 100 А —
  в моторном отсеке между генератором и шиной EECU (24-30 D);
- автоматы защиты и шины — справа на приборной доске (24-60): шины — полосы
  за панелью автоматов;
- EECU — в отсеке фюзеляжа под креслом пилота, на двух кронштейнах (76-00 2.A,
  рис. 3); его жгут — к двигателю сквозь перегородку, к датчикам рычага POWER и к
  двум разъёмам в кабине за приборной доской (76-00 2.B); в исходнике блок висел
  на перегородке за доской, провод датчика POWER шёл к нему напрямую.
Кабели и жгуты прокладывает route.Router (cabin.setup): под полом, в зазоре
у борта, за доской, в носке крыла — не задевая соседние системы и не видны
из кабины.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
from mathutils import Matrix, Vector as V  # noqa: E402

import lib  # noqa: E402
import ref  # noqa: E402
import cabin  # noqa: E402
import engine_controls  # noqa: E402
import stub  # noqa: E402
from lib import Part, basis, box, cyl, fillet, hexa, p_clamp, ring_tube, screw, sweep  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/da40-electrical-raw.glb'

ref.open_source()
R = ref.Ref()
ref.drop_collection('Electrical system')
COL = lib.collection('DA40 Electrical power (AMM 24)')
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'replaced.json')) as f:
    GONE = set(json.load(f))
TRIM, SYS, RT = cabin.setup(R, 'electrical', step=0.012, extra=GONE)


# стенки «шляпы» (силовой набор), узел молниезащиты под креслами и продольная труба молниеотвода (у неё под
# креслом пилота заданные точки — узкий проход между энергопоглощающими элементами): кабели их обходят.
# Стенки главных шпангоутов — нет: сквозь них кабели проходят, structure.py ставит там вырезы по трассам
RT.solids = list(RT.solids) + cabin.layer_bvh(R, 'structure', ('Top hat profile',)) + \
    cabin.layer_bvh(R, 'bonding', ('Lightning conductor junction', 'Lightning conductor tube (firewall'))
RT.solids += cabin.console_obstacles()   # секция управления двигателем в пульте (AMM 31-10 рис. 2): жгуты идут под ней
CHECKS = []
HEADS = [V(e) for e in ((0, 0.25, 0.78), (0.28, 0.15, 0.78), (-0.28, 0.15, 0.78), (0, 0.6, 0.85))]   # головы пилотов и пассажира


def head_sees(q):
    """Видна ли точка с места пилота, второго пилота или пассажира (сквозь обшивку и отделку — нет)."""
    for e in HEADS:
        d = q - e
        L = d.length - 0.004
        if L > 0 and all(b.ray_cast(e, d.normalized(), L)[0] is None for b in (R.shell, TRIM)):
            return True
    return False


def in_solid(q):
    """Внутри замкнутой детали соседних систем: нечётное число пересечений луча вверх."""
    n, p0, d = 0, V(q), V((0.0, 0.0, 1.0))
    for _ in range(30):
        h = SYS.ray_cast(p0, d, 3.0)
        if h[0] is None:
            break
        n += 1
        p0 = h[0] + d * 0.0005
    return n % 2 == 1


def find_spot(name, pref, size, lo, hi, step=0.01, margin=0.006, under_trim=True):
    """Ближайшее к pref место для коробки size в пределах lo…hi: все точки коробки (сетка 3×3×3) внутри планера и не внутри
    соседних деталей, не ближе margin к ним, к обшивке и к отделке салона, ни одна не видна с мест пилотов и пассажира;
    under_trim — над коробкой отделка (козырёк, пол), а не обшивка: блок за доской, а не над козырьком у стекла."""
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    offs = [V((i * hx, j * hy, k * hz)) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]
    n = [int(round((hi[i] - lo[i]) / step)) + 1 for i in range(3)]
    cands = sorted(((V((lo[0] + i * step, lo[1] + j * step, lo[2] + k * step)) - V(pref)).length,
                    V((lo[0] + i * step, lo[1] + j * step, lo[2] + k * step)))
                   for i in range(n[0]) for j in range(n[1]) for k in range(n[2]))
    for _, c in cands:
        ok = True
        for o in offs:
            q = c + o
            if not RT.inside(q) or RT.free(q) < margin:
                ok = False
                break
            h = TRIM.find_nearest(q, margin)
            if h[0] is not None or head_sees(q):
                ok = False
                break
        if not ok or in_solid(c):
            continue
        if under_trim:
            top = c + V((0, 0, hz))
            ht = TRIM.ray_cast(top, V((0, 0, 1)), 1.0)
            hh = RT.hull.ray_cast(top, V((0, 0, 1)), 1.0)
            if ht[0] is None or (hh[0] is not None and hh[3] < ht[3]):
                continue
        print('SPOT', name, tuple(round(v, 3) for v in c), 'from pref', round((c - V(pref)).length, 3))
        return c
    raise SystemExit(f'нет места для {name}')


def keepout_bvh(boxes):
    """BVH коробок [(центр, размер)] — зоны запрета для одной трассы."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new()
    for c, sz in boxes:
        t = bmesh.new()
        bmesh.ops.create_cube(t, size=1.0)
        for v in t.verts:
            v.co = V((c.x + v.co.x * sz[0], c.y + v.co.y * sz[1], c.z + v.co.z * sz[2]))
        tm = bpy.data.meshes.new('keepout')
        t.to_mesh(tm)
        bm.from_mesh(tm)
        bpy.data.meshes.remove(tm)
        t.free()
    return BVHTree.FromBMesh(bm)

M = dict(
    batt=lib.mat('DA40 sealed battery case (black)', (0.07, 0.07, 0.08), 0.0, 0.6, ru='корпус герметичной батареи'),
    lid=lib.mat('DA40 battery lid (grey)', (0.35, 0.36, 0.38), 0.0, 0.5, ru='крышка батареи'),
    alu=lib.mat('DA40 aluminium', (0.80, 0.81, 0.83), 1.0, 0.32, ru='алюминиевый сплав'),
    steel=lib.mat('DA40 stainless steel', (0.62, 0.63, 0.65), 1.0, 0.28, ru='нержавеющая сталь'),
    black=lib.mat('DA40 black anodised', (0.05, 0.05, 0.06), 0.6, 0.4, ru='алюминий, чёрное анодирование'),
    box=lib.mat('DA40 relay box (grey powder coat)', (0.42, 0.43, 0.45), 0.2, 0.55, ru='корпус, порошковая окраска'),
    strap=lib.mat('DA40 battery hold-down strap', (0.10, 0.10, 0.11), 0.0, 0.8, ru='прижимная лента'),
    red=lib.mat('DA40 terminal boot (red rubber)', (0.72, 0.07, 0.06), 0.0, 0.6, ru='защитный колпачок (+)'),
    blk=lib.mat('DA40 terminal boot (black rubber)', (0.04, 0.04, 0.045), 0.0, 0.6, ru='защитный колпачок (−)'),
    copper=lib.mat('DA40 copper bus bar', (0.78, 0.46, 0.28), 1.0, 0.35, ru='медная шина'),
    power=lib.mat('DA40 power cable (red sleeve)', (0.60, 0.08, 0.06), 0.0, 0.55, ru='силовой кабель, красная оболочка'),
    ground=lib.mat('DA40 ground cable (black)', (0.05, 0.05, 0.055), 0.0, 0.6, ru='кабель массы'),
    harness=lib.mat('DA40 wiring harness (white, laced)', (0.86, 0.86, 0.83), 0.0, 0.7, ru='жгут проводов в оплётке'),
    thin=lib.mat('DA40 signal wire (white)', (0.90, 0.90, 0.88), 0.0, 0.6, ru='провод'),
    braid=lib.mat('DA40 tinned copper braid', (0.70, 0.71, 0.72), 1.0, 0.45, ru='лужёная медная плетёнка'),
    ecu=lib.mat('DA40 EECU housing', (0.18, 0.19, 0.20), 0.3, 0.5, ru='корпус блока EECU'),
    conn=lib.mat('DA40 circular connector', (0.55, 0.52, 0.30), 0.8, 0.4, ru='круглый разъём'),
    cush=lib.mat('DA40 clamp cushion (rubber)', (0.06, 0.06, 0.065), 0.0, 0.7, ru='резиновая подушка хомута'),
    glow=lib.mat('DA40 glow plug supply cable (orange sleeve)', (0.78, 0.36, 0.06), 0.0, 0.55, ru='силовой кабель свечей накаливания'),
)

# места — по AMM и по свободному месту (см. docstring)
# За шпангоутом крепления багажного отсека (structure.py: BAGGAGE_Y 1,745, стенка до y 1,7475, сплошная
# нижняя часть до z 0,231): релейная коробка — на задней стороне стенки слева, основная батарея — рядом за ней,
# клеммами к коробке (AMM 24-31 1.: «relay junction box ... on the baggage compartment frame adjacent to the
# battery»); разъём наземного питания — на левом борту рядом с коробкой (AMM 24-40 1.), ниже и позади статического
# порта (кольцо STATIC PORT MSFS — y 1,80, z 0,22, pitot.py); батарея ниже клемм коробки — кабели идут над ней
BATT, BATT_SIZE = V((0.240, 1.892, 0.035)), V((0.122, 0.162, 0.150))
RELAY, RELAY_SIZE = V((0.240, 1.7795, 0.165)), V((0.12, 0.055, 0.11))
EXT_POWER = V((0.30, 1.860, 0.040))
ECU_BATT = V((0.150, 2.390, 0.055))             # за кольцевым шпангоутом 1 (2,25) слева, под кронштейном GRS 77; два блока 12 В поперёк
ECU_GROUND = V((0.060, 2.2555, 0.045))          # масса резервной батареи — на задней стороне шпангоута 1
REGULATOR = V((0.31, -0.05, -0.02))             # под креслом пилота, за EECU
REG_PLUGS = (0.022, -0.022)                     # разъёмы регулятора (сдвиг по y) на внутренней стороне, к стволу
ECU_RELAY = V((0.0, -0.848, 0.316))            # на полке приборной доски (avionics.py: ECU_RELAY)
# EECU — в отсеке фюзеляжа под креслом пилота, на двух кронштейнах, 4 болта, 3 разъёма (AMM 76-00 2.A, рис. 3):
# между стенкой «шляпы» и влагоотстойниками ПВД, выше шлангов ПВД на полу и впереди регулятора генератора
EECU_C, EECU_S = V((0.255, -0.185, -0.045)), V((0.17, 0.17, 0.06))
# два разъёма жгута в кабине за приборной доской (AMM 76-00, снятие жгута: «two cockpit connectors behind the
# instrument panel»): на кронштейне у противопожарной перегородки слева от консоли, под каналом обдува стекла —
# там, где их не видно из кабины; оси — поперёк. avionics.py: ECU_COCKPIT — ко второму подходит кабель данных GEA 71
ECU_COCKPIT = (V((0.165, -1.12, 0.285)), V((0.165, -1.155, 0.285)))
# датчики Холла рычага POWER — на левой боковой пластине секции управления двигателем в центральном пульте (engine_controls.sensors,
# AMM 76-00 2.D, рис. 2): концы хвостовиков разъёмов датчика ECU A (снаружи пластины) и ECU B (изнутри); провода подходят снизу
POWER_SENSORS = engine_controls.sensor_ends()
FUSE100 = V((0.20, -1.245, 0.08))               # предохранитель 100 А и датчик тока — моторный отсек, слева на перегородке
GROMMET = {1: V((0.20, -1.195, -0.05))}         # проход кабелей генератора и регулятора сквозь перегородку
# огнестойкий проход жгута EECU (экраны и фторопластовые трубки, AMM 76-00) — слева, рядом с блоком: справа у
# перегородки внизу проходят шланги обогрева ног и распределитель воздуха, жгут шёл бы сквозь них
HARNESS_GROMMET = V((0.14, -1.195, -0.04))
STARTER_GROMMET = V((0.252, -1.195, -0.018))      # отдельный проход кабеля стартера (стартер слева, AMM 80-00)
ALT_TERM = V((0.165, -1.507, -0.005))           # клемма B+ генератора (powerplant.py: ALT)
STARTER_TERM = V((0.212, -1.687, 0.310))        # клемма тягового реле стартера (powerplant.py: STARTER, слева спереди)
ENGINE_HARNESS_END = V((-0.125, -1.36, 0.404))  # жгут двигателя: снизу в разъём за головкой справа (powerplant.HARNESS_END)
CB_BACK = V((-0.385, -0.735, 0.455))            # за панелью автоматов защиты
WING_CONN = {1: V((0.45, -0.10, -0.085)), -1: V((-0.45, -0.10, -0.085))}   # P2400 / P2401 под креслами, над поперечным воздуховодом
CB_PANEL = (V((-0.47, -0.70, 0.373)), V((-0.30, -0.70, 0.544)))
CABIN_LIGHT = V((-0.525, -0.79, 0.253))         # разъём освещения кабины у петли фонаря (MSFS)
GLOW_END = V((-0.135, -1.372, 0.452))           # задний конец жгута свечей накаливания на двигателе (powerplant.py: Glow plug harness)
# общий ствол кабелей от релейной коробки (AMM 24-00 2.B(4): у шины коробки три выхода — шина батареи в доске, свечи
# накаливания, стартер; резервная батарея EECU — тоже в хвосте): под полом вперёд до развилки под приборной доской,
# дальше каждый — к своему потребителю. Ствол прокладывается радиусом всего пучка, кабели в нём — со сдвигом
TRUNK_R = 0.019
TRUNK_FORK = V((0.06, -0.93, 0.07))             # развилка под приборной доской, над «шляпой» слева от консоли
LIGHTS = {'LDG': V((4.73, -0.07, 0.195)), 'TAXI': V((4.90, -0.08, 0.208)),
          'NAV_L': V((5.78, 0.34, 0.289)), 'NAV_R': V((-5.78, 0.34, 0.289))}


def P(name, ru, m, doc):
    return Part(name, ru, M[m], COL, True, doc)


def cable(name, ru, pts, r, mat, doc, lugs=True, bend=None):
    p = P(name, ru, mat, doc)
    path = fillet(pts, bend or max(0.02, r * 6))
    Pp, T = sweep(p, path, r, 0, segs=10 if r < 0.004 else 14)
    if lugs:
        for q, t in ((Pp[0], -T[0]), (Pp[-1], T[-1])):
            cyl(p, q, q + t * 0.018, r * 1.25, p.m(M['copper']), segs=10)                 # опрессованный наконечник
    if mat == 'harness':
        L = lib.path_len(path)
        for k in range(1, int(L / 0.08)):
            q, t = lib.along(path, k * 0.08)
            ring_tube(p, q, t, r + 0.0012, r - 0.0005, 0.003, p.m(M['black']), segs=12)  # стяжки
    p.done()
    CHECKS.append((name, path, r))
    RT.set_extra(ref._bvh([o for o in COL.all_objects if o.type == 'MESH']))
    return path


def route(a, da, b, db, r, lo, hi, stub=0.02, relax=(), step=None, hidden=True, stub_b=None):
    a, b, da, db = V(a), V(b), V(da).normalized(), V(db).normalized()
    a0, b0 = a + da * stub, b - db * (stub if stub_b is None else stub_b)
    old = RT.step
    RT.step = step or old
    try:
        for hid in ((True, False) if hidden else (False,)):
            mid = RT.route(a0, b0, r, lo, hi, hidden=hid, relax=relax, max_nodes=900000)
            if mid:
                if hidden and not hid:
                    print(f'ROUTE visible {tuple(round(v, 3) for v in a)} → {tuple(round(v, 3) for v in b)}')
                return [a] + mid + [b]
    finally:
        RT.step = old
    raise SystemExit(f'нет трассы {tuple(round(v, 3) for v in a)} → {tuple(round(v, 3) for v in b)}')


def offset_path(pts, d_side, d_up=0.0):
    """Параллельная трасса: сдвиг вбок (перпендикулярно трассе в горизонтали) и вверх."""
    out = []
    n = len(pts)
    for k, q in enumerate(pts):
        t = (pts[min(k + 1, n - 1)] - pts[max(k - 1, 0)]).normalized()
        side = t.cross(V((0, 0, 1)))
        if side.length < 0.3:
            side = t.cross(V((1, 0, 0)))
        side.normalize()
        up = side.cross(t).normalized()
        out.append(q + side * d_side + up * d_up)
    return out


def trunk_clamps(name, path, r, every=0.28):
    """Хомуты-петли с резиновой подушкой на стволе через every м: лапка — к ближайшей поверхности (отделка, обшивка, силовой набор),
    до которой не дальше 6 см; где опоры рядом нет — хомута нет."""
    c = P(name, 'Хомуты-петли с резиновой подушкой на стволе кабелей (MS21919): держат пучок у стенок и пола через 25–30 см',
          'steel', 'AMM 20-00 (стандартные практики), 24-60')
    L = lib.path_len(path)
    n = 0
    for k in range(1, int(L / every)):
        q, t = lib.along(path, k * every)
        best = None
        for bvh in (TRIM, R.shell):
            h = bvh.find_nearest(q, 0.06 + r)
            if h[0] is not None and (best is None or h[3] < best[3]):
                best = h
        if best is None or best[3] < r + 0.004:
            continue
        tab = (best[0] - q)
        a = q + tab.normalized() * (r + 0.015)
        e = best[0] - tab.normalized() * 0.002                     # стойка до стенки (не насквозь: обшивка бывает гнутой)
        if head_sees(a) or head_sees(e) or head_sees((a + e) / 2):
            continue                                               # лапку видно сквозь щель в отделке салона — здесь хомута нет
        p_clamp(c, q, t, r, tab, 0, c.m(M['cush']), c.m(M['steel']))
        if (e - a).dot(tab) > 0.004:
            box(c, (a + e) / 2, (0.010, 0.003, (e - a).length), basis(tab, up=t), 0)
        n += 1
    if n:
        c.done()
    else:
        c.bm.free()
    return n


def batteries():
    c, s = BATT, BATT_SIZE
    p = P('Main battery 24 V 13.6 Ah', 'Основная батарея 24 В, 13,6 А·ч, герметичная: в хвостовой части слева, сразу за шпангоутом крепления багажного отсека, клеммами к релейной коробке',
          'batt', 'AMM 24-00 2.A, 24-31, рис. 1')
    box(p, c, tuple(s), Matrix.Identity(3), 0, bevel=0.004)
    box(p, c + V((0, 0, s.z / 2 + 0.004)), (s.x - 0.01, s.y - 0.01, 0.008), Matrix.Identity(3), p.m(M['lid']), bevel=0.002)
    cyl(p, c + V((0, -s.y / 2 + 0.02, s.z / 2 + 0.008)), c + V((0, s.y / 2 - 0.02, s.z / 2 + 0.008)), 0.004, p.m(M['black']), segs=8)  # ручка
    p.done()
    term = {}
    for sg, key, mat in ((1, '+', 'red'), (-1, '-', 'blk')):
        q = c + V((sg * (s.x / 2 - 0.022), -s.y / 2 + 0.025, s.z / 2 + 0.008))   # у передней кромки: над задней — полка
        t = P(f'Main battery terminal {key}', f'Клемма {key} основной батареи под резиновым колпачком', mat, 'AMM 24-31 2.')
        cyl(t, q, q + V((0, 0, 0.022)), 0.011, 0, segs=16)
        t.done()
        term[key] = q + V((0, 0, 0.022))
    p = P('Main battery tray and hold-down strap', 'Поддон основной батареи и прижимная лента с болтами', 'strap', 'AMM 24-31 рис. 1')
    box(p, c - V((0, 0, s.z / 2 + 0.004)), (s.x + 0.016, s.y + 0.016, 0.006), Matrix.Identity(3), p.m(M['alu']), bevel=0.002)
    for sy in (-0.035, 0.035):
        pts = [c + V((-s.x / 2 - 0.004, sy, -s.z / 2)), c + V((-s.x / 2 - 0.004, sy, s.z / 2 + 0.012)),
               c + V((s.x / 2 + 0.004, sy, s.z / 2 + 0.012)), c + V((s.x / 2 + 0.004, sy, -s.z / 2))]
        for q0, q1 in zip(pts, pts[1:]):
            box(p, (q0 + q1) / 2, (max(abs(q1.x - q0.x), 0.004), 0.025, max(abs(q1.z - q0.z), 0.003)), Matrix.Identity(3), 0)
    p.done()
    # резервная батарея EECU: два блока 12 В 7,2 А·ч последовательно (за первым кольцевым шпангоутом, AMM 24-30 2.B);
    # прежде угол лотка выходил из низа хвостовой части — место по поиску, целиком внутри
    e = find_spot('ECU backup battery', ECU_BATT + V((0, 0, 0.02)), (0.165, 0.170, 0.110), (0.02, 2.29, 0.0), (0.26, 2.56, 0.22),
                  under_trim=False)
    p = P('ECU backup battery (2 × 12 V 7.2 Ah)', 'Резервная батарея EECU: два блока 12 В 7,2 А·ч последовательно на лотке за кольцевым шпангоутом 1; питает ECU B и её топливный насос, возбуждает генератор',
          'batt', 'AMM 24-31 3., 24-00 2.A(3)')
    for sx in (-0.036, 0.036):
        box(p, e + V((sx, 0, 0)), (0.065, 0.151, 0.094), Matrix.Identity(3), 0, bevel=0.003)
    box(p, e - V((0, 0, 0.050)), (0.16, 0.165, 0.006), Matrix.Identity(3), p.m(M['alu']), bevel=0.002)
    box(p, e + V((0, 0, 0.049)), (0.16, 0.025, 0.004), Matrix.Identity(3), p.m(M['strap']))
    cyl(p, e + V((-0.05, 0.06, 0.047)), e + V((0.05, 0.06, 0.047)), 0.004, p.m(M['power']), segs=8)   # перемычка между блоками
    p.done()
    globals()['ECU_BATT_AT'] = e
    return term, e + V((0.05, -0.06, 0.052)), e + V((-0.05, -0.06, 0.052))


def relay_box():
    c, s = RELAY, RELAY_SIZE
    p = P('Relay junction box (battery relay, external power relay, bus bar)', 'Релейная коробка на задней стороне шпангоута крепления багажного отсека рядом с батареей: реле батареи, реле внешнего питания, шина; питание шины батареи, стартера и наземного питания',
          'box', 'AMM 24-00 2.B(4), 24-40')
    box(p, c, tuple(s), Matrix.Identity(3), 0, bevel=0.004)
    box(p, c - V((0, s.y / 2 + 0.003, 0)), (s.x + 0.02, 0.004, s.z + 0.02), Matrix.Identity(3), p.m(M['black']), bevel=0.001)   # фланец на раме
    ports = {}
    for k, (dx, dz) in enumerate(((-0.035, -0.035), (0.0, -0.035), (0.035, -0.035), (-0.035, 0.035), (0.035, 0.035))):
        q = c + V((dx, s.y / 2, dz))
        cyl(p, q, q + V((0, 0.012, 0)), 0.006, p.m(M['steel']), segs=10)
        ports[k] = q + V((0, 0.012, 0))
    p.done()
    # разъём наземного питания
    h, n = R.hit((0, EXT_POWER.y, EXT_POWER.z), (1, 0, 0))
    n = n.normalized()
    p = P('External power receptacle', 'Разъём наземного питания на левом борту у релейной коробки: +, − и управляющий штырь', 'black', 'AMM 24-40')
    cyl(p, h - n * 0.004, h - n * 0.05, 0.024, 0, segs=24)
    for dz in (-0.009, 0.0, 0.009):
        cyl(p, h - n * 0.01 + V((0, 0, dz)), h - n * 0.03 + V((0, 0, dz)), 0.003, p.m(M['copper']), segs=8)
    p.done()
    return ports, h - n * 0.05, -n


def regulator_and_relays():
    p = P('Alternator regulator', 'Регулятор генератора под креслом пилота: широтно-импульсно управляет током возбуждения', 'black', 'AMM 24-30 2.E')
    box(p, REGULATOR, (0.10, 0.08, 0.04), Matrix.Identity(3), 0, bevel=0.004)
    for k in range(6):
        box(p, REGULATOR + V((-0.04 + k * 0.016, 0, 0.022)), (0.004, 0.07, 0.006), Matrix.Identity(3), 0)   # рёбра радиатора
    for dy in REG_PLUGS:                                   # разъёмы на стороне к стволу: управление (сзади) и возбуждение (спереди)
        cyl(p, REGULATOR + V((-0.05, dy, 0)), REGULATOR + V((-0.064, dy, 0)), 0.007, p.m(M['conn']), segs=12)
    p.done()
    p = P('ECU backup relay (instrument panel shelf)', 'Реле резервной батареи EECU на полке приборной доски; цепь защищена предохранителем 32 А', 'black', 'AMM 24-31 3.')
    box(p, ECU_RELAY, (0.05, 0.04, 0.04), Matrix.Identity(3), 0, bevel=0.003)
    p.done()
    p = P('Alternator 100 A fuse and current sensor', 'Предохранитель 100 А и датчик тока генератора между клеммой генератора и шиной EECU', 'black', 'AMM 24-30 2.C, 2.D')
    box(p, FUSE100, (0.07, 0.03, 0.045), Matrix.Identity(3), 0, bevel=0.003)
    cyl(p, FUSE100 + V((0.045, 0, 0)), FUSE100 + V((0.065, 0, 0)), 0.013, p.m(M['alu']), segs=16)
    p.done()
    conns = eecu()
    for tag, g in (('LH', GROMMET[1]), ('engine harness', HARNESS_GROMMET), ('starter cable', STARTER_GROMMET)):
        ru = ('Огнестойкий проход жгута двигателя от EECU сквозь противопожарную перегородку: экраны и фторопластовые трубки' if tag == 'engine harness'
              else 'Огнестойкий проход кабелей сквозь противопожарную перегородку')
        p = P(f'Firewall grommet ({"cables" if len(tag) == 2 else tag}){" " + tag if len(tag) == 2 else ""}', ru, 'steel', 'AMM 24-00, 71-00, 76-00')
        cyl(p, g - V((0, 0.02, 0)), g + V((0, 0.02, 0)), 0.018, 0, segs=20)
        ring_tube(p, g + V((0, 0.012, 0)), V((0, 1, 0)), 0.026, 0.014, 0.004, 0, segs=20)
        p.done()
    return conns


def eecu():
    """EECU под креслом пилота на двух поперечных кронштейнах (ножки — на пол, мимо шлангов ПВД
    и влагоотстойников), 4 лапы с болтами и шайбами, 3 разъёма на переднем торце — к ним подходят
    после снятия кресла (AMM 76-00, рис. 3). Разъёмы: жгут двигателя, ветвь датчиков рычага POWER,
    ветвь к двум разъёмам в кабине за приборной доской. Возвращает концы трёх разъёмов."""
    c, s = EECU_C, EECU_S
    I3 = Matrix.Identity(3)
    p = P('EECU (ECU A + ECU B, VOTER)', 'Электронный блок управления двигателем EECU: каналы ECU A и ECU B и схема выбора в одном корпусе; '
          'в отсеке фюзеляжа под креслом пилота, на двух кронштейнах', 'ecu', 'AMM 76-00 2.A, рис. 3; 24-00')
    box(p, c, tuple(s), I3, 0, bevel=0.005)
    for k in range(7):                                                                      # рёбра корпуса сверху
        box(p, c + V((-0.06 + k * 0.02, 0, s.z / 2 + 0.004)), (0.004, s.y - 0.024, 0.008), I3, 0)
    lugs = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            q = c + V((sx * (s.x / 2 + 0.011), sy * 0.055, -s.z / 2 + 0.003))
            box(p, q, (0.022, 0.024, 0.006), I3, 0, bevel=0.001)                            # лапа крепления
            lugs.append(q)
    conns = []
    for k, (dx, r) in enumerate(((-0.055, 0.019), (0.0, 0.014), (0.055, 0.016))):
        q = c + V((dx, -s.y / 2, 0.0))
        box(p, q - V((0, 0.002, 0)), (2 * r + 0.012, 0.004, 2 * r + 0.012), I3, p.m(M['black']))   # фланец гнезда
        cyl(p, q - V((0, 0.004, 0)), q - V((0, 0.020, 0)), r, p.m(M['conn']), segs=20)               # вилка с накидной гайкой
        cyl(p, q - V((0, 0.020, 0)), q - V((0, 0.028, 0)), r * 0.75, p.m(M['black']), r1=r * 0.55, segs=16)   # хвостовик
        conns.append(q - V((0, 0.028, 0)))
    p.done()
    p = P('EECU mounting brackets', 'Два кронштейна крепления EECU на полу отсека под креслом пилота; 4 болта с шайбами держат лапы блока',
          'alu', 'AMM 76-00, рис. 3')
    zb = lugs[0].z - 0.003                                                                  # низ лап
    for y in (c.y - 0.055, c.y + 0.055):
        box(p, V((c.x, y, zb - 0.003)), (s.x + 0.055, 0.024, 0.006), I3, 0, bevel=0.001)    # полка кронштейна под лапами
        for x in (c.x - 0.07, c.x + 0.07):
            h = TRIM.ray_cast(V((x, y, zb - 0.01)), V((0, 0, -1)), 0.2)
            zf = h[0].z if h[0] is not None else -0.122
            box(p, V((x, y, (zf + zb - 0.006) / 2)), (0.018, 0.020, zb - 0.006 - zf), I3, 0)   # стойка
            box(p, V((x, y, zf + 0.0015)), (0.040, 0.030, 0.003), I3, 0, bevel=0.0005)        # лапка на пол
    for q in lugs:
        lib.hexa(p, q + V((0, 0, 0.003)), q + V((0, 0, 0.0075)), 0.010, p.m(M['steel']))    # головка болта
        ring_tube(p, q + V((0, 0, 0.0035)), V((0, 0, 1)), 0.0085, 0.003, 0.001, p.m(M['steel']), segs=16)   # шайба
    p.done()
    # разъёмы жгута в кабине: пластина на уголке, приклёпанном к перегородке, сквозь неё — два гнезда; снаружи
    # (к борту) — вилки ветви жгута от EECU, внутри (к консоли) — вилки проводов самолёта (шина ECU, реле
    # резервной батареи, GEA 71)
    p = P('EECU harness cockpit connectors (behind the instrument panel)', 'Два разъёма жгута EECU в кабине за приборной доской, '
          'на кронштейне у противопожарной перегородки: через них к блоку подходят питание ECU A и ECU B, кнопки ECU и сигналы для G1000; '
          'разъединяют при снятии жгута', 'black', 'AMM 76-00 2.B')
    a, b = ECU_COCKPIT
    xb, y0, y1 = a.x, -1.174, a.y + 0.022
    box(p, V((xb, (y0 + y1) / 2, a.z)), (0.003, y1 - y0, 0.05), I3, p.m(M['alu']), bevel=0.0005)              # пластина
    box(p, V((xb + 0.015, y0 + 0.0015, a.z)), (0.030, 0.003, 0.05), I3, p.m(M['alu']))                         # полка к перегородке
    for q in ECU_COCKPIT:
        box(p, q + V((0.003, 0, 0)), (0.003, 0.03, 0.03), I3, 0)
        cyl(p, q - V((0.012, 0, 0)), q + V((0.012, 0, 0)), 0.014, p.m(M['conn']), segs=20)
        for sg in (1, -1):
            cyl(p, q + V((sg * 0.012, 0, 0)), q + V((sg * 0.034, 0, 0)), 0.0125, p.m(M['conn']), segs=20)
            cyl(p, q + V((sg * 0.034, 0, 0)), q + V((sg * 0.046, 0, 0)), 0.009, r1=0.007, segs=16)
    p.done()
    return conns


def cb_panel():
    lo, hi = CB_PANEL
    p = P('Circuit-breaker bus bars (rear of the instrument panel)', 'Шины за панелью автоматов защиты справа на приборной доске: металлические полосы, соединяющие ряды автоматов',
          'copper', 'AMM 24-60')
    # по группам автоматов на панели (надписи MSFS): сверху ряд EECU BUS, слева ESSENTIAL BUS (три ряда) и MAIN BUS
    # (два ряда), справа внизу AVIONICS BUS; справа вверху между группами — поворотное сопло вентиляции (air.py),
    # за ним шин и подложки нет
    x0, xm, xe = lo.x, -0.395, -0.435                 # край панели, граница ESSENTIAL/MAIN — AVIONICS, конец ряда EECU
    rows = [(0.536, xe, hi.x), (0.505, xm, hi.x), (0.473, xm, hi.x), (0.441, xm, hi.x), (0.408, x0, hi.x), (0.378, x0, hi.x)]
    for z, xa, xb in rows:
        box(p, V(((xa + xb) / 2, lo.y - 0.012, z)), (xb - xa - 0.01, 0.002, 0.010), Matrix.Identity(3), 0)
    for (xa, xb, za, zb) in ((x0, hi.x, lo.z, 0.425), (xm, hi.x, 0.425, hi.z), (xe, xm, 0.522, hi.z)):
        box(p, V(((xa + xb) / 2, lo.y - 0.004, (za + zb) / 2)), (xb - xa, 0.004, zb - za), Matrix.Identity(3), p.m(M['black']))
    p.done()
    # реле шин за доской под автоматами (AMM 24-60: avionics master relay, essential tie relay)
    for nm, ru, x in (('Avionics master relay', 'Реле шины авионики: включается выключателем AVIONIC MASTER, подаёт питание основной шины на шину авионики', -0.355),
                      ('Essential tie relay', 'Реле связи с шиной ESSENTIAL: выключатель ESSENTIAL BUS отключает основную шину и питает от батареи только необходимых потребителей', -0.295)):
        q = V((x, -0.738, 0.322))
        p = P(nm, ru, 'black', 'AMM 24-00 рис. 1, 24-60')
        box(p, q, (0.034, 0.03, 0.04), Matrix.Identity(3), 0, bevel=0.002)
        for dx in (-0.009, 0.009):
            cyl(p, q + V((dx, 0, 0.02)), q + V((dx, 0, 0.028)), 0.0035, p.m(M['copper']), segs=8)
        p.done()


# Аварийная батарея (AMM 24-32 2.: «behind the instrument panel, on the co-pilot's side») стояла под нижней кромкой доски и
# была видна из кабины — теперь в кармане за верхней частью доски справа: над корпусом MFD и панелью автоматов (их верх
# z 0,577 и 0,544), под козырьком. Место преобразователя AMM не указывает (33-10 2.B: «a solid state inverter») — он за
# доской слева вверху, рядом с регулятором FLOOD (LIGHTING_Knob_Glareshield салона: x 0,297, z 0,618) и концом полосы.
EMERG_BATT = V((-0.385, -0.790, 0.616))
INVERTER = V((0.385, -0.745, 0.620))
EMERG_SWITCH = V((0.165, -0.650, 0.626))          # тыльная сторона выключателя EMERGENCY (салон MSFS: EMERGENCY_switch)
FLOOD_KNOB = V((0.297, -0.652, 0.618))            # тыльная сторона регулятора заливающей подсветки FLOOD
# полоса подсветки — под противобликовым козырьком, на месте светящейся полосы салона (LIGHTING_Glareshield_Emissive:
# x ±0,25, y −0,638…−0,601, z 0,664 по краям … 0,682 посередине), на 1,5 мм выше неё
FLOOD_PTS = [(-0.252, 0.6640), (-0.20, 0.6695), (-0.10, 0.6775), (0.0, 0.6815), (0.10, 0.6775), (0.20, 0.6695), (0.253, 0.6640)]
FLOOD_Y = -0.619


def emergency_and_flood():
    # AMM 24-32 2.: «behind the instrument panel, on the co-pilot's side». Прежде верх батареи и преобразователя выходил над
    # козырьком и был виден сквозь лобовое стекло — теперь место по поиску: целиком под козырьком, за доской, не на виду
    eb = find_spot('Emergency battery', V((-0.38, -0.84, 0.47)), (0.142, 0.058, 0.080), (-0.50, -1.06, 0.30), (-0.26, -0.73, 0.60))
    inv = find_spot('Flood light inverter', V((0.36, -0.80, 0.50)), (0.072, 0.042, 0.052), (0.22, -1.06, 0.30), (0.50, -0.73, 0.62))
    p = P('Emergency battery pack', 'Аварийная батарея: 10 литий-марганцевых элементов по 3 В, за приборной доской со стороны второго пилота; '
          'при отказе всех источников выключатель EMERGENCY подаёт от неё питание на резервный авиагоризонт и заливающую подсветку — не менее 1 ч',
          'black', 'AMM 24-32 2, AFM 7.10')
    box(p, eb, (0.13, 0.05, 0.065), Matrix.Identity(3), 0, bevel=0.004)
    box(p, eb + V((0, 0.0, 0.0355)), (0.14, 0.056, 0.006), Matrix.Identity(3), p.m(M['steel']), bevel=0.001)   # прижимная планка
    for dx in (-0.066, 0.066):
        box(p, eb + V((dx, 0.0, 0.004)), (0.004, 0.056, 0.072), Matrix.Identity(3), p.m(M['steel']), bevel=0.001)  # стойки планки
    cyl(p, eb + V((0.045, 0.025, 0.012)), eb + V((0.045, 0.038, 0.012)), 0.006, p.m(M['conn']), segs=12)
    p.done()
    a = eb + V((0.045, 0.044, 0.012))
    pts = route(a, (0, 1, 0), EMERG_SWITCH, (0, 1, 0), 0.003, (-0.50, -1.06, 0.30), (0.30, -0.655, 0.69), step=0.008,
                relax=[(a, 0.03), (EMERG_SWITCH, 0.05)])
    cable('Emergency battery cable (to EMERGENCY switch)', 'Провод аварийной батареи за доской к выключателю EMERGENCY '
          '(слева на доске) и от него — к шине резервного авиагоризонта и подсветки', pts, 0.003, 'thin', 'AMM 24-32', lugs=False)
    p = P('Flood light inverter', 'Статический преобразователь: вырабатывает переменный ток 115 В для плёночной полосы заливающей подсветки. '
          'Место AMM не указывает — здесь он за доской слева, рядом с регулятором FLOOD и концом полосы', 'black', 'AMM 33-10 2.B')
    box(p, inv, (0.07, 0.04, 0.05), Matrix.Identity(3), 0, bevel=0.003)
    p.done()
    globals()['INVERTER_AT'] = inv
    p = P('Instrument panel flood light strip', 'Плёночная светящаяся полоса заливающей подсветки: под противобликовым козырьком над '
          'приборной доской, на двустороннем скотче; светит вниз на доску, яркость — регулятор FLOOD', 'thin', 'AMM 33-10 2.B')
    band = [V((x, FLOOD_Y, z + 0.0015)) for x, z in FLOOD_PTS]
    for q0, q1 in zip(band, band[1:]):
        d = (q1 - q0)
        box(p, (q0 + q1) / 2, (d.length + 0.002, 0.034, 0.0012), basis(V((-d.z, 0, d.x)).normalized(), up=V((0, 1, 0))), 0)
    p.done()
    # провода: регулятор FLOOD → преобразователь → конец полосы (над верхней кромкой доски, под козырьком)
    inv = INVERTER_AT
    s0 = inv + V((-0.02, 0.021, 0.0))
    pts = route(FLOOD_KNOB, (0, -1, 0), s0, (0, 1, 0), 0.002, (0.20, -1.06, 0.30), (0.50, -0.648, 0.68), step=0.006,
                relax=[(FLOOD_KNOB, 0.03), (s0, 0.03)])
    cable('Flood light dimmer lead', 'Провод от регулятора FLOOD к преобразователю заливающей подсветки', pts, 0.002, 'thin', 'AMM 33-10 2.B',
          lugs=False)
    s1 = inv + V((-0.02, 0.021, 0.018))
    end = band[-1] + V((-0.004, -0.010, -0.0012))
    # над верхней кромкой доски, под козырьком: прежде точка стояла на самой поверхности козырька (z 0,674 при верхе козырька
    # 0,673 у его левого края) и провод выходил наверх на 1–3 мм — теперь ниже, с зазором 6 мм до козырька и доски
    over = None
    for k in range(40):
        q = V((0.252, -0.650, 0.668 - k * 0.001))
        if RT.free(q) >= 0.006 and TRIM.ray_cast(q, V((0, 0, 1)), 0.05)[0] is not None:
            over = q
            break
    if over is None:
        raise SystemExit('нет места для провода над кромкой доски')
    print('FLOOD LEAD over', tuple(round(c, 4) for c in over))
    pts = route(s1, (0, 1, 0), over, (0, 1, 0), 0.002, (0.20, -1.06, 0.30), (0.50, -0.646, 0.672), step=0.006,
                relax=[(s1, 0.03), (over, 0.008)])
    cable('Flood light inverter lead', 'Провод от преобразователя к полосе заливающей подсветки: за доской, над её верхней кромкой под '
          'козырёк', pts + [end], 0.002, 'thin', 'AMM 33-10', lugs=False, bend=0.012)


GS_IP = V((-0.282, -0.742, 0.385))               # точка массы приборной доски: шпилька на кронштейне за доской, под панелью автоматов
GS_RP = V((0.130, 1.7515, 0.090))                # точка массы у релейной коробки — на задней стороне стенки шпангоута багажника


def ground_stud():
    p = P('Instrument panel ground stud (GS-IP)', 'Точка массы приборной доски GS-IP: шпилька на кронштейне за доской под панелью '
          'автоматов; к ней сходятся минусовые провода потребителей доски, от неё кабель массы идёт в общем стволе к точке массы '
          'у батареи', 'steel', 'AMM 92, схема D44-9224-30-01: GS-IP')
    box(p, GS_IP + V((0, 0.006, 0)), (0.04, 0.003, 0.03), Matrix.Identity(3), p.m(M['alu']), bevel=0.0008)       # кронштейн
    cyl(p, GS_IP - V((0, 0.002, 0)), GS_IP - V((0, 0.024, 0)), 0.0035, 0, segs=10)                            # шпилька
    for k in range(3):
        hexa(p, GS_IP - V((0, 0.004 + k * 0.006, 0)), GS_IP - V((0, 0.007 + k * 0.006, 0)), 0.010, 0)      # гайки с наконечниками
    p.done()
    return GS_IP - V((0, 0.012, 0))


def build():
    term, ecu_p, ecu_n = batteries()
    ports, ext_in, ext_d = relay_box()
    conns = regulator_and_relays()
    cb_panel()
    gs_ip = ground_stud()
    emergency_and_flood()
    rear = ((-0.30, 1.75, -0.14), (0.45, 2.15, 0.32))
    # короткие силовые кабели у батареи
    pts = route(term['+'], (0, 0, 1), ports[0], (0, -1, 0), 0.006, *rear, stub=0.015, relax=[(term['+'], 0.03), (ports[0], 0.03)], step=0.008)
    cable('Battery (+) cable to battery relay', 'Кабель + основной батареи к реле батареи в релейной коробке', pts, 0.006, 'power', 'AMM 24-00 2.A(1)')
    stud = V((0.130, 1.7515, 0.090))              # точка массы на задней стороне стенки шпангоута
    pts = route(term['-'], (0, 0, 1), stud, (0, -1, 0), 0.005, *rear, stub=0.015, relax=[(term['-'], 0.03), (stud, 0.03)], step=0.008)
    cable('Battery (−) ground strap', 'Перемычка − основной батареи на точку массы на шпангоуте крепления багажного отсека', pts, 0.005, 'braid', 'AMM 24-00 2.A(1)', lugs=True)
    # от разъёма вверх у борта, снаружи от батареи, к верхней наружной клемме реле — в стороне от
    # кабеля батареи (+), который уходит над клеммой + внутрь, и кабеля стартера под ней
    p_ext = ports[4]
    wp = V((BATT.x + BATT_SIZE.x / 2 + 0.016, p_ext.y + 0.024, BATT.z + BATT_SIZE.z / 2 + 0.032))
    pts = route(ext_in, ext_d, wp, (0, 0, 1), 0.005, *rear, stub=0.02, relax=[(ext_in, 0.03)], step=0.008)
    # от точки над батареей к клемме — тоже планировщиком: здесь же проходит кабель грозопеленгатора (avionics.py)
    pts = pts + route(wp, (0, 0, 1), p_ext + V((0, 0.026, 0)), (0, -1, 0), 0.005, *rear, stub=0.012, relax=[(p_ext, 0.03)], step=0.006)[1:] + [p_ext]
    cable('External power cable to external power relay', 'Кабель от разъёма наземного питания к реле внешнего питания', pts, 0.005, 'power', 'AMM 24-40')
    # ── общий ствол от релейной коробки до развилки под доской (радиусом всего пучка), кабели в нём — со сдвигом.
    # Корпуса под креслом пилота (EECU, регулятор, разъёмы жгутов крыла) — с запасом: прежде ствол лёг прямо на рёбра EECU
    fwd = ((-0.50, -1.19, -0.27), (0.50, 2.40, 0.70))
    eng = ((-0.45, -1.80, -0.25), (0.45, -1.20, 0.60))
    ko = keepout_bvh([(EECU_C + V((0, 0, 0.035)), EECU_S + V((0.07, 0.07, 0.10))),
                      (REGULATOR + V((0, 0, 0.02)), V((0.15, 0.13, 0.10))),
                      (WING_CONN[1], V((0.08, 0.11, 0.07))), (WING_CONN[-1], V((0.08, 0.11, 0.07)))])
    keep = RT.solids
    RT.solids = list(keep) + [ko]
    RT._free = {}
    try:
        # передний главный шпангоут (стенки y 0,015 и 0,115) ствол проходит поперёк, прямо, рядом с вырезом промежуточной качалки
        # руля высоты (x 0,08…0,12, z −0,23…−0,10), но не сливаясь с ним (зазор между вырезами 6 мм). Прежде планировщик вёл
        # ствол у стенки наискось прямо над вырезом качалки, и вырезы слились в один 18×17 см. Скрытый путь вперёд есть только в
        # коридоре x 0,085…0,10 (между пультом и креслом ствол виден сверху): сразу за стенкой — короткий отвод в этот коридор,
        # дальше — по точкам скрытой трассы, найденной планировщиком (под полом у пульта, под доской к развилке). Сзади к проходу
        # ствол подводит планировщик — там скрыто
        W1, W2 = V((0.045, 0.165, -0.095)), V((0.045, -0.010, -0.095))
        FWD = [V(q) for q in ((0.095, -0.065, -0.068), (0.085, -0.266, -0.027), (0.065, -0.341, -0.02), (0.065, -0.561, -0.02))]
        chain = [W1, W2] + FWD
        for a_, b_ in zip(chain[:-1], chain[1:]):
            n = max(2, int((b_ - a_).length / 0.005))
            fr = min(RT.free(a_.lerp(b_, i / n)) for i in range(n + 1))
            print('TRUNK SEG', tuple(round(c, 3) for c in a_), '→', tuple(round(c, 3) for c in b_), 'free', round(fr * 1000, 1), 'mm')
            if fr < TRUNK_R + 0.002:
                raise SystemExit(f'ствол задевает соседей: {tuple(round(c, 3) for c in a_)} → {tuple(round(c, 3) for c in b_)}')
        # под доской к развилке — планировщиком, мелким шагом в небольшой области (точки скрытой трассы там шли впритирку)
        trunk = (route(ports[3], (0, 1, 0), W1, (0, -1, 0), TRUNK_R, *fwd, step=0.02, relax=[(ports[3], 0.05)]) + chain[1:] +
                 route(FWD[-1], (0, -1, 0), TRUNK_FORK, (0, -1, 0.2), TRUNK_R, (-0.20, -1.00, -0.12), (0.25, -0.50, 0.25), step=0.01,
                       relax=[(TRUNK_FORK, 0.04)])[1:])
    finally:
        RT.solids = keep
        RT._free = {}
    print('TRUNK PTS', [tuple(round(c, 3) for c in q) for q in trunk])
    body = trunk[1:-1]                                     # без концов: у коробки и у развилки кабели расходятся
    lanes = {'main': (0.0, 0.002), 'starter': (0.0145, -0.004), 'glow': (-0.0135, -0.005), 'ecu': (-0.003, -0.0135),
             'reg_ctl': (0.0065, -0.0145), 'reg_fld': (-0.0105, -0.0130), 'gnd': (-0.012, 0.010)}

    def lane(key):
        return offset_path(body, *lanes[key])
    # ── пучок к панели автоматов: от развилки вверх за доской к низу панели автоматов — основной жгут, провода управления
    # регулятора, кабель генератора, питание шины ECU к разъёму жгута EECU, кабель массы; прежде каждый шёл своей дорогой
    PB_A = TRUNK_FORK + V((0.0, -0.02, 0.045))
    PB_B = CB_BACK + V((0.04, -0.035, -0.09))
    pbun = route(PB_A, (0, -0.2, 1), PB_B, (-0.3, 0, 1), 0.017, (-0.50, -1.19, 0.0), (0.30, -0.70, 0.62), step=0.015,
                 relax=[(PB_A, 0.05), (PB_B, 0.05)])
    pb = pbun[1:-1]
    plane = {'main': (0.0, 0.0), 'reg_ctl': (0.0095, -0.0075), 'alt': (-0.0105, -0.004), 'gnd': (-0.003, 0.0125), 'ecubus': (0.0105, 0.007)}

    def pl(key):
        return offset_path(pb, *plane[key])
    # ── пучок к перегородке: от развилки вниз-вперёд к проходам в перегородке — стартер, свечи, возбуждение генератора
    FB_A = TRUNK_FORK + V((0.015, -0.03, -0.035))
    FB_B = V((0.215, -1.135, -0.030))
    fbun = route(FB_A, (0.2, -1, -0.4), FB_B, (0.15, -1, 0.0), 0.013, (-0.20, -1.19, -0.20), (0.40, -0.80, 0.30), step=0.012,
                 relax=[(FB_A, 0.04), (FB_B, 0.04)])
    fb = fbun[1:-1]
    flan = {'starter': (0.0, 0.0), 'glow': (0.0115, 0.0), 'reg_fld': (-0.009, 0.0)}

    def fl(key):
        return offset_path(fb, *flan[key])
    for nm, ru, path, r in (('Panel harness bundle ties', 'Стяжки пучка от развилки к панели автоматов: основной жгут, провода регулятора, '
                             'кабель генератора, питание шины ECU, кабель массы', pb, 0.017),
                            ('Firewall harness bundle ties', 'Стяжки пучка от развилки к проходам в перегородке: кабели стартера и свечей '
                             'накаливания, провода возбуждения генератора', fb, 0.013)):
        tie = P(nm, ru, 'black', 'AMM 20-00, 24-60')
        pf = fillet(path, 0.03)
        L = lib.path_len(pf)
        for k in range(1, max(2, int(L / 0.10))):
            q, t = lib.along(pf, L * k / max(2, int(L / 0.10)))
            ring_tube(tie, q, t, r + 0.0018, r + 0.0002, 0.004, 0, segs=18)
        tie.done()
    # основной жгут: коробка → ствол → пучок → панель автоматов
    end = pl('main')[-1]
    cable('Main wiring harness (relay junction box → circuit-breaker panel)', 'Основной жгут: шина релейной коробки — в общем стволе под полом — '
          'пучком за доской — шина батареи и автоматы защиты справа на приборной доске',
          [ports[3]] + lane('main') + pl('main') + [V((CB_BACK.x + 0.03, CB_BACK.y - 0.01, end.z + 0.03)), CB_BACK], 0.010, 'harness',
          'AMM 24-00 2.B(4), 24-60')
    # стартер: коробка → ствол → пучок к перегородке → проход в перегородке → тяговое реле стартера
    g = STARTER_GROMMET
    st = lane('starter') + fl('starter')
    pts = route(st[-1], (0.1, -1, 0), g + V((0, 0.03, 0)), (0, -1, 0), 0.007, (-0.10, -1.19, -0.20), (0.40, -0.90, 0.30), step=0.01,
                relax=[(st[-1], 0.04), (g, 0.05)])
    pts2 = route(g - V((0, 0.03, 0)), (0, -1, 0), STARTER_TERM, (0, -1, 0), 0.007, *eng, step=0.012, hidden=False,
                 relax=[(STARTER_TERM, 0.03)])
    cable('Starter cable (relay junction box → starter relay)', 'Кабель стартера: от реле стартера в релейной коробке — в общем стволе под '
          'полом и пучком к перегородке — огнестойкий проход в перегородке — тяговое реле стартера', [ports[2]] + st + pts[1:] + pts2, 0.007,
          'power', 'AMM 24-00 2.B(4), 80-10')
    # свечи накаливания: рядом со стартерным кабелем, сквозь тот же проход
    gl = lane('glow') + fl('glow')
    pts = route(gl[-1], (0.1, -1, 0), g + V((-0.012, 0.03, 0.012)), (0, -1, 0), 0.005, (-0.10, -1.19, -0.20), (0.40, -0.90, 0.30), step=0.01,
                relax=[(gl[-1], 0.04), (g, 0.05)])
    pts2 = route(g - V((-0.012, 0.03, -0.012)), (0, -1, 0), GLOW_END, (0, -1, 0), 0.005, *eng, step=0.012, hidden=False,
                 relax=[(GLOW_END, 0.04), (g, 0.05)])
    cable('Glow plug supply cable (relay junction box → glow plugs)', 'Кабель свечей накаливания: от шины релейной коробки — в общем стволе со '
          'стартерным кабелем — сквозь проход в перегородке к жгуту свечей на двигателе (GLOW ON — свечи греются перед запуском)',
          [ports[1]] + gl + pts[1:] + pts2, 0.005, 'glow', 'AMM 24-00 2.B(4), 80-00')
    # резервная батарея EECU → ствол → реле на полке доски
    ec = lane('ecu')
    head = route(ecu_p, (0, 0, 1), ec[0], (0, -1, 0), 0.004, (-0.10, 1.70, -0.14), (0.45, 2.60, 0.40), step=0.008,
                 relax=[(ecu_p, 0.04), (ec[0], 0.04)])
    pts = route(ec[-1], (0, -1, 0.3), ECU_RELAY + V((0, 0.02, 0)), (0, -1, 0), 0.004, (-0.45, -1.19, -0.10), (0.45, -0.70, 0.62), step=0.012,
                relax=[(ec[-1], 0.05), (ECU_RELAY, 0.05)])
    cable('ECU backup battery cable → ECU backup relay', 'Кабель резервной батареи EECU: в общем стволе под полом — к реле на полке приборной доски',
          head[:-1] + ec + pts[1:], 0.004, 'power', 'AMM 24-31 3.')
    # кабель массы: точка массы у релейной коробки — ствол — пучок — точка массы приборной доски GS-IP
    gn = lane('gnd') + pl('gnd')
    head = route(GS_RP + V((0, 0.02, 0)), (0, 1, 0), gn[0], (body[1] - body[0]).normalized(), 0.0045, *rear, step=0.008,
                 relax=[(GS_RP, 0.03), (gn[0], 0.04)])
    cable('Ground cable (GS-RP → instrument panel ground stud GS-IP)', 'Кабель массы: от точки массы у батареи на шпангоуте багажника — в общем '
          'стволе и пучком за доской — к точке массы приборной доски GS-IP', head[:-1] + gn + [gs_ip + V((0, 0.0, -0.02)), gs_ip],
          0.0045, 'ground', 'AMM 92, схема D44-9224-30-01: GS-RP, GS-IP')
    nclamp = trunk_clamps('Main cable trunk clamps', fillet(body, 0.05), 0.0215)
    print('TRUNK', len(body), 'points', round(lib.path_len(body), 2), 'm, clamps', nclamp, 'panel bundle', round(lib.path_len(pb), 2),
          'firewall bundle', round(lib.path_len(fb), 2))
    # генератор → предохранитель 100 А → проход → пучок → шина EECU
    gL = GROMMET[1]
    alt1 = route(ALT_TERM, (0, -1, 0), FUSE100 + V((-0.045, 0, 0)), (1, 0, 0), 0.005, *eng, step=0.012, hidden=False,
                 relax=[(ALT_TERM, 0.03), (FUSE100, 0.06)])
    cable('Alternator output cable → 100 A fuse', 'Кабель генератора к предохранителю 100 А', alt1, 0.005, 'power', 'AMM 24-30')
    alt2 = route(FUSE100 + V((0.065, 0, 0)), (1, 0, 0), gL - V((0, 0.03, 0)), (0, 1, 0), 0.005, *eng, step=0.012, hidden=False,
                 relax=[(FUSE100, 0.07), (gL, 0.04)])
    al = pl('alt')
    pa = route(gL + V((0, 0.03, 0)), (0, 1, 0), al[0], (pb[1] - pb[0]).normalized(), 0.005, (-0.10, -1.19, -0.20), (0.40, -0.80, 0.40),
               step=0.012, relax=[(gL, 0.05), (al[0], 0.04)])
    cable('Alternator cable → ECU bus (instrument panel)', 'Кабель от предохранителя 100 А сквозь перегородку и пучком за доской к шине EECU '
          'за панелью автоматов', alt2 + pa[:-1] + al + [CB_BACK + V((0.02, -0.01, -0.035)), CB_BACK + V((0.02, 0, -0.02))], 0.005, 'power',
          'AMM 24-00, 24-30')
    # регулятор под креслом пилота: обе пары проводов — в общем стволе под полом; провода управления — пучком к панели
    # автоматов (ENGINE MASTER, предохранитель 10 А), провода возбуждения и контроля — пучком к проходу генератора и дальше
    # вдоль силового кабеля генератора одним пучком
    k0 = min(range(len(body)), key=lambda k: (body[k] - REGULATOR).length)
    k0 = min(max(k0, 1), len(body) - 4)

    def reg_lane(key):
        return offset_path(body, *lanes[key])[k0:]
    rc = reg_lane('reg_ctl')
    # от разъёма на внутренней стороне регулятора — прямо к стволу (прежде провода выходили наружу и петлёй огибали корпус)
    head = route(REGULATOR + V((-0.064, REG_PLUGS[0], 0)), (-1, 0, 0), rc[0], (body[k0 + 1] - body[k0]).normalized(), 0.0025, *fwd,
                 step=0.010, relax=[(REGULATOR, 0.075), (rc[0], 0.05)])
    cable('Alternator regulator control wires (ENGINE MASTER)', 'Провода регулятора к выключателю ENGINE MASTER и предохранителю 10 А: '
          'от регулятора под креслом пилота — в общем стволе под полом и пучком за доской — к панели автоматов',
          head[:-1] + rc + pl('reg_ctl') + [CB_BACK + V((0.04, -0.01, 0.0)), CB_BACK + V((0.04, 0, 0.02))], 0.0025, 'thin',
          'AMM 24-30, 24-31 3.', lugs=False)
    rf = reg_lane('reg_fld') + fl('reg_fld')
    head = route(REGULATOR + V((-0.064, REG_PLUGS[1], 0)), (-1, 0, 0), rf[0], (body[k0 + 1] - body[k0]).normalized(), 0.0025, *fwd,
                 step=0.010, relax=[(REGULATOR, 0.075), (rf[0], 0.05)])
    tail = route(rf[-1], (0.1, -1, 0), gL + V((0.012, 0.03, 0.01)), (0, -1, 0), 0.0025, (-0.10, -1.19, -0.20), (0.40, -0.90, 0.30), step=0.01,
                 relax=[(rf[-1], 0.05), (gL, 0.05)])
    bay = list(reversed(alt2)) + list(reversed(alt1))
    along_alt = offset_path(fillet(bay, 0.02), 0.0085, 0.0)[2:-2]
    end = ALT_TERM + V((0, 0.0, 0.04))
    cable('Alternator field and sense wires (regulator)', 'Провода регулятора: возбуждение генератора и контроль напряжения — в общем '
          'стволе под полом, пучком к перегородке, сквозь проход в ней и вдоль силового кабеля генератора к генератору', head[:-1] + rf + tail[1:] +
          [gL - V((-0.012, 0.03, -0.01))] + along_alt + [end], 0.0025, 'thin', 'AMM 24-30 2.E', lugs=False)
    tie = P('Alternator cable bundle ties', 'Стяжки пучка в моторном отсеке: силовой кабель генератора и провода регулятора', 'steel', 'AMM 20-00, 24-30')
    Lb = lib.path_len(fillet(bay, 0.02))
    for f in (0.25, 0.5, 0.75):
        q, t = lib.along(fillet(bay, 0.02), f * Lb)
        ring_tube(tie, q + offset_path([q - t * 0.01, q, q + t * 0.01], 0.0042, 0.0)[1] - q, t, 0.011, 0.0095, 0.006, 0, segs=18)
    tie.done()
    pts = route(ecu_n, (0, 0, 1), ECU_GROUND, (0, -1, 0), 0.004, (-0.1, 2.20, -0.06), (0.32, 2.62, 0.30), step=0.008,
                relax=[(ecu_n, 0.04), (ECU_GROUND, 0.02)])
    cable('ECU backup battery ground', 'Масса резервной батареи EECU на кольцевой шпангоут 1', pts, 0.004, 'ground', 'AMM 24-31 3.')
    # жгут EECU (AMM 76-00 2.B): от трёх разъёмов блока под креслом пилота — к двигателю сквозь перегородку,
    # к датчикам рычага POWER и к двум разъёмам в кабине за приборной доской
    seat = ((-0.45, -1.19, -0.27), (0.45, -0.10, 0.40))
    hg = HARNESS_GROMMET
    pts = route(conns[0], (0, -1, 0), hg + V((0, 0.03, 0)), (0, -1, 0), 0.008, *seat, stub=0.006, stub_b=0.03, step=0.012,
                relax=[(conns[0], 0.03), (hg, 0.04)])
    pts2 = route(hg - V((0, 0.03, 0)), (0, -1, 0), ENGINE_HARNESS_END, (0, 0, 1), 0.008, *eng, step=0.012, hidden=False,
                 relax=[(ENGINE_HARNESS_END, 0.04)])
    cable('Engine harness (EECU → firewall → sensors and injectors)', 'Жгут двигателя: EECU под креслом пилота — под полом — огнестойкий проход в перегородке — датчики, форсунки, клапаны',
          pts + pts2, 0.008, 'harness', 'AMM 76-00 2.B, 73-00')
    sa, sb = POWER_SENSORS
    pts = route(conns[1], (0, -1, 0), sa, (0, 0, 1), 0.004, (-0.12, -0.62, -0.25), (0.40, -0.10, 0.05), stub=0.006, stub_b=0.012,
                step=0.008, relax=[(conns[1], 0.03), (sa, 0.03)])
    path = cable('EECU harness: power lever branch (→ power lever sensors)', 'Ветвь жгута EECU к двум датчикам Холла угла поворота рычага '
                 'POWER на левой пластине секции управления двигателем в центральном пульте: по полу отсека под креслом пилота — в '
                 'основание пульта и снизу к разъёму датчика ECU A', pts, 0.004, 'harness', 'AMM 76-00 2.B, 2.D, рис. 2', lugs=False)
    q, t = lib.along(path, lib.path_len(path) - 0.05)
    pts = route(q, t, sb, (0, 0, 1), 0.003, (-0.045, -0.62, -0.20), (0.15, -0.40, 0.0), stub=0.004, stub_b=0.010, step=0.005,
                relax=[(q, 0.03), (sb, 0.03)])
    cable('EECU harness: power lever branch, sensor B lead', 'Отвод ветви жгута EECU к разъёму второго датчика Холла рычага POWER — '
          'канал ECU B', pts, 0.003, 'harness', 'AMM 76-00 2.D, рис. 2', lugs=False)
    A = [q + V((0.046, 0, 0)) for q in ECU_COCKPIT]          # наружные вилки — ветвь от EECU
    F = [q - V((0.046, 0, 0)) for q in ECU_COCKPIT]          # внутренние вилки — провода самолёта
    pts = route(conns[2], (0, -1, 0), A[0], (-1, 0, 0), 0.006, *seat, stub=0.006, step=0.012, relax=[(conns[2], 0.03), (A[0], 0.03)])
    path = cable('EECU harness: cockpit branch (→ cockpit connectors)', 'Ветвь жгута EECU от блока под креслом пилота к двум разъёмам в кабине за приборной доской',
                 pts, 0.006, 'harness', 'AMM 76-00 2.B', lugs=False)
    q, t = lib.along(path, lib.path_len(path) - 0.09)
    pts = route(q, t, A[1], (-1, 0, 0), 0.0045, (0.0, -1.19, 0.10), (0.35, -0.90, 0.40), stub=0.004, step=0.006, relax=[(q, 0.03), (A[1], 0.03)])
    cable('EECU harness: cockpit branch, second connector', 'Отвод ветви жгута EECU ко второму разъёму в кабине', pts, 0.0045, 'harness', 'AMM 76-00 2.B', lugs=False)
    eb_ = list(reversed(pl('ecubus')))
    pts = route(eb_[-1], (pb[0] - pb[1]).normalized(), F[0], (1, 0, 0), 0.004, (-0.10, -1.19, -0.10), (0.35, -0.80, 0.45), step=0.01,
                relax=[(eb_[-1], 0.04), (F[0], 0.03)])
    cable('ECU bus → EECU cockpit connector (ECU A, ECU B)', 'Питание ECU A и ECU B от шины ECU через автоматы EECU A и EECU B — пучком за доской '
          'к разъёму жгута EECU в кабине', [CB_BACK + V((0.07, 0, -0.03)), CB_BACK + V((0.07, -0.01, -0.06))] + eb_ + pts[1:], 0.004, 'power',
          'AMM 24-00 2.B(5), 24-60')
    pts = route(ECU_RELAY + V((0.03, 0, 0)), (0.4, -1, 0), F[1] + V((0, -0.004, -0.004)), (1, 0, 0), 0.004, (-0.50, -1.19, 0.12), (0.30, -0.70, 0.60), step=0.01,
                relax=[(ECU_RELAY, 0.035), (F[1], 0.03)])
    cable('ECU backup relay → EECU cockpit connector (ECU B)', 'Питание ECU B от реле резервной батареи — через разъём жгута EECU в кабине', pts, 0.004, 'power', 'AMM 24-31 3.')
    # освещение кабины
    pts = route(CB_BACK + V((-0.06, 0, 0.04)), (0, -1, 0), CABIN_LIGHT, (-1, 0, 0), 0.003, (-0.56, -1.0, 0.2), (-0.2, -0.70, 0.6), step=0.008,
                relax=[(CB_BACK, 0.07), (CABIN_LIGHT, 0.03)])
    cable('Cabin light feed (circuit-breaker panel → canopy hinge connector)', 'Питание освещения кабины: панель автоматов — разъём у петли фонаря', pts, 0.003, 'thin', 'AMM 33-10', lugs=False)
    p = P('Cabin light connector (canopy hinge)', 'Разъём освещения кабины у петли фонаря', 'black', 'AMM 33-10')
    box(p, CABIN_LIGHT, (0.02, 0.02, 0.016), Matrix.Identity(3), 0, bevel=0.002)
    p.done()
    # жгуты крыльев: от шин за доской в носок центроплана, под креслом — разъём P2400 / P2401 (его разъединяют при снятии
    # крыла, AMM 57-10 2.B(8)), дальше сквозь нервюры центроплана — в трубу молниеотвода и в ней по носку крыла до концевой
    # нервюры (AMM 51-80 2.: трубы молниеотвода служат и кабелепроводами), сквозь втулку в ней — к огням законцовки
    for s in (1, -1):
        tag = 'LH' if s > 0 else 'RH'
        gen = 'левой' if s > 0 else 'правой'
        root = V((s * 0.60, -0.26, -0.03))
        lo, hi = (min(-0.50, s * 0.62), -1.0, -0.25), (max(-0.25, s * 0.62), -0.10, 0.60)
        pts = route(CB_BACK + V((0, 0, -0.03)), (0, 1, 0), root, (s, 0, 0), 0.005, lo, hi, step=0.015, relax=[(CB_BACK, 0.07)])
        con = WING_CONN[s]
        front, rear = con - V((0, 0.028, 0)), con + V((0, 0.028, 0))
        pts += [V((s * 0.47, -0.185, -0.072)), front - V((0, 0.03, 0)), front]
        num = 'P2400' if s > 0 else 'P2401'
        p = P(f'Wing harness connector {num}', f'Разъём {num} жгута {"левого" if s > 0 else "правого"} крыла под креслом {"пилота" if s > 0 else "второго пилота"}: '
              'его разъединяют при снятии крыла' + ('; в нём же провода обогрева ПВД' if s > 0 else ''), 'black', 'AMM 57-10 2.B(8)')
        cyl(p, front, con - V((0, 0.003, 0)), 0.011, 0, segs=20)
        cyl(p, con + V((0, 0.003, 0)), rear, 0.0105, 0, segs=20)
        ring_tube(p, con, (0, 1, 0), 0.0135, 0.0105, 0.008, 0, segs=20)             # накидная гайка
        p.done()
        cable(f'Wing lighting harness {tag}', f'Жгут {"левого" if s > 0 else "правого"} крыла: за доской — носок центроплана — разъём {num} под креслом',
              pts, 0.005, 'harness', 'AMM 33-40, 24-60, 57-10 2.B(8)', lugs=False)
        pts2 = [rear, rear + V((0, 0.03, 0)), V((s * 0.56, -0.05, -0.068))] + wing_run(s, rear)[1:]
        cable(f'Wing lighting harness {tag} (wing side)', f'Жгут {"левого" if s > 0 else "правого"} крыла от разъёма {num}: сквозь нервюры центроплана '
              'во втулках — в трубе молниеотвода по носку крыла до концевой нервюры — сквозь втулку в ней в законцовку',
              pts2, 0.005, 'harness', 'AMM 33-40, 51-80 2., 57-10 2.B(8)', lugs=False)
        wing_tip(s, pts2[-1], tag, gen)
        if s > 0:
            # фары в носке левого крыла (AMM 33-40 рис. 4): провода выходят из трубы к задней стороне кронштейна фар
            for key, ru, ru_to, x, zc in (('LDG', 'посадочной фары', 'посадочной фаре', 4.732, 0.195),
                                          ('TAXI', 'рулёжной фары', 'рулёжной фаре', 4.903, 0.208)):
                lo_, hi_ = R.wing_section(x, stub.LIGHT_JOG[2])
                zt = (lo_ + hi_) / 2 + 0.01
                a_ = V((x, stub.LIGHT_JOG[2] - 0.004, zt))
                b_ = V((x, -0.038, zc))
                cable(f'Light feed → {key}', f'Отвод жгута к {ru_to}: из трубы молниеотвода к разъёму на задней стороне фары в носке левого крыла',
                      [a_, a_ - V((0, 0.018, 0)), b_ + V((0, 0.014, 0)), b_], 0.0025, 'thin', 'AMM 33-40 рис. 4', lugs=False, bend=0.008)
                c = P(f'Light connector ({key})', f'Разъём {ru} на задней стороне кронштейна фар', 'conn', 'AMM 33-40 рис. 4')
                box(c, b_ - V((0, 0.004, 0)), (0.016, 0.008, 0.012), Matrix.Identity(3), 0, bevel=0.0015)
                c.done()


def wing_run(s, root):
    """Жгут крыла: сквозь нервюры центроплана во втулках, у корня — в трубу молниеотвода и в ней по носку крыла (stub.wing_stations —
    те же точки, что у трубы в bonding.py) до концевой нервюры, сквозь втулку в ней — в законцовку."""
    st = stub.wing_stations(R, s)
    e = st[-1]
    return [root] + stub.run('harness', s) + [V((s * 1.33, -0.075, -0.045))] + st + [V((s * (stub.END_RIB_X + 0.010), e.y, e.z))]


def wing_tip(s, start, tag, gen):
    """Законцовка (AMM 33-40 рис. 1): втулка жгута в концевой нервюре, основание блока огней с разъёмом в линии на проводах жгута,
    блок питания строба на наружной стороне концевой нервюры — от него высоковольтный кабель к лампе-вспышке."""
    I3 = Matrix.Identity(3)
    xr = s * stub.END_RIB_X
    g = P(f'Wing tip harness grommet {tag}', f'Резиновая втулка жгута в концевой нервюре {gen} законцовки: здесь жгут выходит из трубы '
          'молниеотвода в законцовку', 'blk', 'AMM 33-40, 57-10')
    ring_tube(g, V((xr, start.y, start.z)), V((1, 0, 0)), 0.011, 0.0055, 0.010, 0, segs=18)
    g.done()
    base, conn, su = stub.TIP_LIGHT_BASE[s], stub.TIP_CONN[s], stub.STROBE_UNIT[s]
    p = P(f'Wing-tip light unit base {tag}', f'Основание блока огней {gen} законцовки: рамка за стёклами — лампы переднего (цветного) и '
          'заднего (белого) огней и лампа-вспышка строба посередине; основание соединено перемычкой с трубой молниеотвода',
          'alu', 'AMM 33-40 рис. 1; 51-80')
    box(p, base, (0.010, 0.11, 0.034), I3, 0, bevel=0.004)
    for dy in (-0.035, 0.0, 0.035):
        cyl(p, base + V((s * 0.005, dy, 0)), base + V((s * 0.013, dy, 0)), 0.008, p.m(M['black']), segs=14)    # гнёзда ламп
    p.done()
    p = P(f'Wing-tip light unit in-line connector {tag}', 'Разъём в линии на проводах жгута у блока огней законцовки: питание переднего и '
          'заднего огней, масса', 'conn', 'AMM 33-40 рис. 1')
    box(p, conn, (0.018, 0.012, 0.010), basis(V((s * 0.5, 0.86, 0)), up=V((0, 0, 1))), 0, bevel=0.0015)
    p.done()
    p = P(f'Strobe power unit {tag}', f'Блок питания проблескового огня в {gen} законцовке, на наружной стороне концевой нервюры: вырабатывает '
          'импульс около 600 В — по высоковольтному кабелю на лампу-вспышку', 'black', 'AMM 33-40 2.B, рис. 1')
    box(p, su, (0.034, 0.085, 0.048), I3, 0, bevel=0.003)
    fx = s * (stub.END_RIB_X + 0.0055)
    box(p, V((fx, su.y, su.z)), (0.003, 0.100, 0.060), I3, p.m(M['alu']), bevel=0.001)          # фланец на нервюре
    for dy in (-0.044, 0.044):
        for dz in (-0.024, 0.024):
            screw(p, V((fx + s * 0.0015, su.y + dy, su.z + dz)), V((s, 0, 0)), 0.004, p.m(M['steel']))
    p.done()
    z0 = start.z
    a = V((xr + s * 0.008, start.y, z0))
    tipline = [a, V((s * 5.585, 0.045, z0)), V((s * 5.630, 0.150, z0 + 0.004)), V((s * 5.680, 0.240, 0.276)),
               conn - V((s * 0.009, 0.016, 0))]
    cable(f'Wing lighting harness {tag} (wing tip)', f'Жгут в {gen} законцовке: от втулки в концевой нервюре к разъёму блока огней; '
          'отвод — к блоку питания строба', tipline, 0.004, 'harness', 'AMM 33-40', lugs=False, bend=0.02)
    q = V((s * 5.630, 0.150, z0 + 0.004))
    cable(f'Strobe power unit supply {tag}', 'Питание блока строба от жгута законцовки (выключатель STROBE, свой автомат защиты)',
          [q, V((s * 5.600, 0.172, z0 + 0.003)), V((s * (5.548 + 0.017 + 0.004), 0.178, su.z + 0.010))], 0.0022, 'thin', 'AMM 33-40 2.B',
          lugs=False, bend=0.01)
    cable(f'Strobe high-voltage cable {tag}', 'Высоковольтный кабель от блока питания к лампе-вспышке в блоке огней законцовки',
          [V((s * (5.548 + 0.017 + 0.004), 0.228, su.z)), V((s * 5.640, 0.272, su.z + 0.012)), V((s * 5.715, 0.335, 0.290)),
           V((s * (base.x * s - 0.007), base.y + 0.004, base.z - 0.004))], 0.0028, 'power', 'AMM 33-40 2.B, рис. 1', lugs=False, bend=0.015)
    cable(f'Wing-tip light unit leads {tag}', 'Провода от разъёма в линии к лампам переднего и заднего огней в основании блока',
          [conn + V((s * 0.009, 0.006, 0)), V((s * (base.x * s - 0.008), base.y - 0.030, base.z))], 0.0022, 'thin', 'AMM 33-40 рис. 1',
          lugs=False, bend=0.008)


def check():
    for name, path, r in CHECKS:
        L = lib.path_len(path)
        n = max(8, int(L / 0.03))
        vis, worst = [], (9.0, None)
        for k in range(n + 1):
            q, _ = lib.along(path, L * k / n)
            if RT.seen(q, r):
                vis.append(round(L * k / n, 2))
            for tag, bvh in (('shell', R.shell), ('trim', TRIM), ('sys', SYS)):
                h = bvh.find_nearest(q, 0.5)
                if h[0] is not None and h[3] - r < worst[0]:
                    worst = (h[3] - r, (tag, tuple(round(v, 3) for v in q)))
        print(f'CHECK {name[:60]}: {len(vis)}/{n + 1} visible {vis[:5]}; min gap {worst[0] * 1000:.1f} mm {worst[1]}')
    for o in COL.all_objects:
        if o.type != 'MESH' or any(o.name == c[0] for c in CHECKS):
            continue
        vs = [o.matrix_world @ v.co for v in o.data.vertices][::2]
        worst = (9.0, None)
        for tag, bvh in (('shell', R.shell), ('trim', TRIM), ('sys', SYS)):
            for q in vs:
                h = bvh.find_nearest(q, 0.1)
                if h[0] is not None and h[3] < worst[0]:
                    worst = (h[3], tag)
        vis = sum(1 for q in vs[::4] if RT.seen(q, 0.0))
        print(f'PART {o.name[:60]}: min gap {worst[0] * 1000:.1f} mm ({worst[1]}), visible verts {vis}/{len(vs[::4])}')


build()
if os.environ.get('CHECK'):
    check()
dup = [o.name for o in COL.all_objects if '.0' in o.name[-4:]]
assert not dup, dup
size = ref.export(COL, OUT, R.lift)
with open(os.path.splitext(OUT)[0] + '.labels.json', 'w') as f:
    json.dump({'labels': lib.LABELS, 'materials': lib.MAT_RU}, f, ensure_ascii=False, indent=1)
print(f'ELECTRICAL_OK {OUT} {size / 1e6:.2f} MB, parts {len(COL.all_objects) - 1}')
