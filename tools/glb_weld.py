#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""دمج رؤوس GLB المتطابقة قبل أي فحص مقفولية.

**ليه:** مصدّر GLB (بلندر مثلاً) بيفصل الرأس حسب النورمال/UV، فالحافة المشتركة
بتبقى نسختين — والفحص بيقول «حواف مفتوحة» على جسم مقفول أصلاً. القياس على شبكة
مفصولة مش قياس. الأداة دي بتقرا GLB، بتدمج الرؤوس اللي على نفس الإحداثيات
(بتفاوت صريح)، وبتكتب OBJ — وBob بيقراه وبيحكم على الطوبولوجي الحقيقي.

    python3 tools/glb_weld.py in.glb out.obj [--tol 1e-7] [--report]

كود الخروج: ٠ تمام · ٢ استخدام غلط أو ملف مش GLB.
"""
import json
import struct
import sys


def read_glb(path):
    data = open(path, 'rb').read()
    if data[:4] != b'glTF':
        raise ValueError('مش GLB: %s' % path)
    off = 12
    js, bin_ = None, b''
    while off < len(data):
        ln, typ = struct.unpack_from('<II', data, off)
        chunk = data[off + 8: off + 8 + ln]
        if typ == 0x4E4F534A:
            js = json.loads(chunk.decode('utf-8'))
        elif typ == 0x004E4942:
            bin_ = chunk
        off += 8 + ln + ((4 - ln % 4) % 4 if ln % 4 else 0)
    if js is None:
        raise ValueError('مفيش JSON في GLB')
    return js, bin_


CT = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def accessor(js, bin_, idx):
    acc = js['accessors'][idx]
    n = NC[acc['type']]
    fmt, size = CT[acc['componentType']]
    bv = js['bufferViews'][acc['bufferView']]
    base = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
    stride = bv.get('byteStride') or (size * n)
    out = []
    for i in range(acc['count']):
        vals = struct.unpack_from('<' + fmt * n, bin_, base + i * stride)
        out.append(vals if n > 1 else vals[0])
    return out


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _trs(node):
    if 'matrix' in node:
        m = node['matrix']
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = node.get('translation', [0, 0, 0])
    q = node.get('rotation', [0, 0, 0, 1])
    s = node.get('scale', [1, 1, 1])
    x, y, z, w = q
    R = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[R[0][0] * s[0], R[0][1] * s[1], R[0][2] * s[2], t[0]],
            [R[1][0] * s[0], R[1][1] * s[1], R[1][2] * s[2], t[1]],
            [R[2][0] * s[0], R[2][1] * s[1], R[2][2] * s[2], t[2]],
            [0, 0, 0, 1]]


def _apply(m, p):
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
            m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3])


def world_meshes(js):
    """(اسم الميش، مصفوفة العالم) لكل عقدة بتشاور على ميش.

    **من غير المصفوفات دي القياس بين ملفين غلط**: عقدة فيها scale أو translation
    بتفضل متجاهَلة، والأجزاء بتطلع في مكان غلط — حصل فعلاً: المسافة بين البيستون
    والصباب طلعت ١٨٩ مم بدل ١١٫٦ مم.
    """
    out = []
    nodes = js.get('nodes') or []
    I = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    scene = (js.get('scenes') or [{}])[js.get('scene', 0)] if js.get('scenes') else {}
    roots = scene.get('nodes') or list(range(len(nodes)))

    def walk(i, parent):
        n = nodes[i]
        m = _mul(parent, _trs(n))
        if 'mesh' in n:
            out.append((n['mesh'], m))
        for c in n.get('children', []):
            walk(c, m)

    for r in roots:
        walk(r, I)
    if not out:
        out = [(i, I) for i in range(len(js.get('meshes') or []))]
    return out


def weld(tris, tol):
    """tris: قايمة مثلثات، كل مثلث ٣ إحداثيات. بيرجّع (رؤوس مدمجة، مثلثات بالفهارس)."""
    key = lambda p: (round(p[0] / tol), round(p[1] / tol), round(p[2] / tol))
    verts, index, seen = [], [], {}
    for t in tris:
        f = []
        for p in t:
            k = key(p)
            i = seen.get(k)
            if i is None:
                i = len(verts)
                seen[k] = i
                verts.append(p)
            f.append(i)
        index.append(f)
    return verts, index


def main():
    if len(sys.argv) < 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    tol = 1e-7
    if '--tol' in sys.argv:
        tol = float(sys.argv[sys.argv.index('--tol') + 1])
    try:
        js, bin_ = read_glb(src)
    except Exception as e:  # noqa: BLE001
        print('مش قادر يقرا GLB: %s' % e, file=sys.stderr)
        return 2
    groups = []
    meshes = js.get('meshes') or []
    for mi, M in world_meshes(js):
        mesh = meshes[mi]
        name = (mesh.get('name') or 'mesh%d' % mi).replace(' ', '_')
        tris = []
        for prim in mesh.get('primitives', []):
            pos = accessor(js, bin_, prim['attributes']['POSITION'])
            # GLB بيتقرا Y-up؛ OBJ بيتقرا Z-up. من غير التحويل ده المحاور بتتبدّل
            # والقياس بيطلع على جسم مقلوب.
            pos = [_apply(M, p) for p in pos]
            pos = [(p[0], -p[2], p[1]) for p in pos]   # Y-up → Z-up، بنفس اتجاه Bob
            if 'indices' in prim:
                idx = accessor(js, bin_, prim['indices'])
                for i in range(0, len(idx) - 2, 3):
                    tris.append([pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]])
            else:
                for i in range(0, len(pos) - 2, 3):
                    tris.append([pos[i], pos[i + 1], pos[i + 2]])
        if tris:
            groups.append((name, tris))
    if not groups:
        print('مفيش مثلثات في الملف', file=sys.stderr)
        return 2
    total_before = total_after = 0
    base = dst[:-4] if dst.lower().endswith('.obj') else dst
    written = []
    for name, tris in groups:
        if True:
            verts, index = weld(tris, tol)
            total_before += len(tris) * 3
            total_after += len(verts)
            if '--report' in sys.argv:
                print('%-14s مثلثات %5d · رؤوس قبل %6d · بعد %6d' % (name, len(tris), len(tris) * 3, len(verts)))
            one = '%s__%s.obj' % (base, name)
            with open(one, 'w', encoding='utf-8') as f:
                f.write('o %s\n' % name)
                for v in verts:
                    f.write('v %.9f %.9f %.9f\n' % (v[0], v[1], v[2]))
                for a, b, c in index:
                    f.write('f %d %d %d\n' % (a + 1, b + 1, c + 1))
            written.append(one)
    if '--report' in sys.argv:
        print('الإجمالي: %d رأس قبل الدمج → %d بعده' % (total_before, total_after))
        for w in written:
            print('كتب: %s' % w)
    return 0


if __name__ == '__main__':
    sys.exit(main())
