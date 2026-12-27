"""Synthetic world-format regressions independent of retail data."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase

import worldmovers
import worldstages


class WorldPrograms(TestCase):
    def test_painted_layers_fade_by_vertex(self):
        shader = """{map a}
          {map b
          blendfunc blend
          alphagen vertex}
          {map $lightmap
          blendfunc filter}"""
        plain = worldstages.program(shader,lambda name,alpha=True: name)
        faded = worldstages.program(shader,lambda name,alpha=True: name,True)
        self.assertEqual([p[2][2] & 2048 for p in faded],[2048,2048])
        self.assertEqual((plain[1][2][17],faded[0][2][17],faded[1][2][17]),(0,0,10))
        self.assertEqual([p[2][1] for p in faded],[1,1])

    def test_frame_indices_and_detail_blends(self):
        shader = """{animmap 8 t0 t1
          tcMod scroll -0.5 0.25
          rgbgen wave sin 0.5 0.5 0 2}
          {map $lightmap
          blendfunc filter}
          {map detail
          blendfunc gl_dst_color gl_src_color}
          {map another
          blendfunc gl_src_color gl_dst_color}"""
        stages = worldstages.program(shader.lower(),lambda name,alpha=True: name)
        rows = [('a','light'),('b','white')]
        with TemporaryDirectory() as d:
            worldstages.write(Path(d),rows,{'a':stages},{0:3})
            data = (Path(d)/'stages.bin').read_bytes()
        self.assertEqual(struct.unpack_from('<4sI',data),(b'UST3',3))
        self.assertEqual(len(data),8+worldstages.RECORD.size*3)
        frames = list(worldstages.RECORD.iter_unpack(data[8:]))
        self.assertEqual([v[:4] for v in frames],[(0,2,2,0),(0,4,1,8),(0,5,1,9)])
        self.assertEqual(frames[0][4:7],(8,1,4*4096))
        self.assertEqual(frames[0][10:12],(-.5,.25))
        self.assertEqual(frames[0][16:21],(1,.5,.5,0,2))
        self.assertEqual(rows[2:4],[('t0','light'),('t1','light')])

    def test_no_sidecar_for_still(self):
        with TemporaryDirectory() as d:
            rows = [('a','b')]
            worldstages.write(Path(d),rows,{})
            self.assertEqual(rows,[('a','b')])
            self.assertFalse((Path(d)/'stages.bin').exists())

    def test_mover_geometry_and_links(self):
        button = dict(classname='func_button',model='*2',target='door',mins='0 0 0',maxs='8 8 8')
        door = dict(classname='func_door',model='*7',targetname='door',angle='-1',mins='0 0 0',
                    maxs='8 8 128',speed='64',lip='8')
        entities = [button, door]
        with TemporaryDirectory() as d:
            worldmovers.write(Path(d),'q3',entities,worldmovers.collect(entities))
            data = (Path(d)/'movers.bin').read_bytes()
        self.assertEqual(len(data),8+2*96)
        self.assertEqual(struct.unpack_from('<4sI',data),(b'UMV1',2))
        a,b = worldmovers.RECORD.iter_unpack(data[8:])
        self.assertEqual(a[:4],(7,2,0,1))
        self.assertEqual(b[:4],(1,7,0,0xffffffff))
        self.assertEqual(b[10:13],(0,0,120))
        self.assertEqual(b[19],64)
