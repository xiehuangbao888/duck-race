"""Race-only MJCF wrapper; never edits the training robot or its assets."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

# Match the rendered 1.02 m lane. Planes face inward and cannot be jumped over.
HALF_WIDTH = .51
BACK = -.8
FRONT = 5.6  # Beyond the finish line; does not prevent finishing.

@contextmanager
def bounded_scene(scene_path):
    import mujoco
    source = Path(scene_path).resolve()
    spec = mujoco.MjSpec.from_file(str(source))
    # Flatten includes before relocating the XML and preserve asset directories.
    spec.meshdir = str(source.parent / spec.meshdir)
    spec.texturedir = str(source.parent / spec.texturedir)
    root = ET.fromstring(spec.to_xml())
    world = root.find('worldbody')
    if world is None:
        world = ET.SubElement(root, 'worldbody')
    for name, pos, quat in [
        ('left', f'0 {HALF_WIDTH} 0', '1 1 0 0'),
        ('right', f'0 {-HALF_WIDTH} 0', '1 -1 0 0'),
        ('back', f'{BACK} 0 0', '1 0 1 0'),
        ('front', f'{FRONT} 0 0', '1 0 -1 0'),
    ]:
        ET.SubElement(world, 'geom', name=f'lane_wall_{name}', type='plane',
            pos=pos, quat=quat, size='0 0 .1', rgba='0 0 0 0', group='5',
            contype='1', conaffinity='3', condim='1', priority='1',
            friction='0 0 0', solref='.01 1', solimp='.99 .99 .001')
    with TemporaryDirectory(prefix='duck-race-scene-') as directory:
        path = Path(directory)/'scene.xml'
        ET.ElementTree(root).write(path, encoding='utf-8')
        yield str(path)
