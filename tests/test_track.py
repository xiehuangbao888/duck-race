import tempfile
import unittest
from pathlib import Path
import mujoco
import numpy as np
from track import bounded_scene, HALF_WIDTH, BACK, FRONT

class WallTests(unittest.TestCase):
    def test_invisible_walls_stop_motion_in_all_directions(self):
        # A floating probe isolates wall collision from ground friction/control.
        with tempfile.TemporaryDirectory() as folder:
            scene=Path(folder)/'probe.xml'
            scene.write_text('<mujoco><option gravity="0 0 0" timestep=".005"/><worldbody><body pos="0 0 .2"><freejoint/><geom name="probe" type="sphere" size=".04" mass="1"/></body></worldbody></mujoco>')
            with bounded_scene(scene) as xml:
                m=mujoco.MjModel.from_xml_path(xml)
            for name, pos, vel, axis, bound, sign in [
                ('left',[0,.4,.2],[0,1,0],1,HALF_WIDTH,1),
                ('right',[0,-.4,.2],[0,-1,0],1,-HALF_WIDTH,-1),
                ('back',[-.7,0,.2],[-1,0,0],0,BACK,-1),
                ('front',[5.4,0,.2],[1,0,0],0,FRONT,1),
            ]:
                with self.subTest(wall=name):
                    d=mujoco.MjData(m); d.qpos[:3]=pos; d.qvel[:3]=vel
                    wall=mujoco.mj_name2id(m,mujoco.mjtObj.mjOBJ_GEOM,'lane_wall_'+name)
                    self.assertEqual(m.geom_rgba[wall,3],0)
                    contacted=False
                    for _ in range(200):
                        mujoco.mj_step(m,d)
                        contacted |= any(wall in (c.geom1,c.geom2) for c in d.contact)
                        self.assertLessEqual(sign*(d.qpos[axis]-bound),.001)
                    self.assertTrue(contacted)
                    self.assertTrue(np.isfinite(d.qpos).all())
                    self.assertLess(sign*d.qvel[axis],.05)
