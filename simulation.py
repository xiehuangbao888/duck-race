"""One isolated MuJoCo + ONNX runtime per contestant. No robot hardware access."""
import os
import sys
from pathlib import Path
from track import bounded_scene


def worker(conn, runtime, policy_path):
    try:
        # Upstream rehearsal prints each control command; keep server logs bounded.
        sys.stdout = open(os.devnull, 'w')
        # Bound numerical-library concurrency before loading native libraries.
        for variable in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
            os.environ[variable] = '1'
        import numpy as np
        import mujoco
        import onnx
        import onnxruntime as ort
        model_proto = onnx.load(policy_path, load_external_data=False)
        def check_graph(graph):
            for tensor in graph.initializer:
                if tensor.data_location == onnx.TensorProto.EXTERNAL:
                    raise ValueError('不支持引用外部文件的 ONNX')
            for node in graph.node:
                if node.domain not in ('', 'ai.onnx'):
                    raise ValueError('仅支持标准 ONNX 算子')
                for attr in node.attribute:
                    if attr.type == onnx.AttributeProto.GRAPH:
                        check_graph(attr.g)
        check_graph(model_proto.graph)
        onnx.checker.check_model(model_proto)
        original_session = ort.InferenceSession
        def session(path, **kwargs):
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            return original_session(path, sess_options=opts, providers=['CPUExecutionProvider'])
        ort.InferenceSession = session
        sys.path.insert(0, str(Path(runtime) / 'scripts'))
        import infer_policy as ip
        xml = str(Path(runtime) / ip.MICRODUCK_XML)
        with bounded_scene(xml) as race_xml:
            m, d, bam, _ = ip.load_mujoco_with_bam(race_xml, ip.load_bam_model(200, 7.4, None), .005, .1, 6.)
        def reset():
            nonlocal p
            mujoco.mj_resetData(m, d)
            p = ip.PolicyInference(m, d, walking_onnx_path=policy_path, bam_ctrl=bam,
                                   use_projected_gravity=True, new_cmd_obs=True,
                                   delay_min_lag=1, delay_max_lag=1)
            ins, outs = p.walking_session.get_inputs(), p.walking_session.get_outputs()
            if len(ins) != 1 or ins[0].shape not in ([1, 61], [1, 64]) or ins[0].type != 'tensor(float)' or len(outs) != 1 or outs[0].shape != [1, 14]:
                raise ValueError('需要 float32 [1,61] 或 [1,64] 输入和 [1,14] 输出的统一步行策略')
            p.include_base_lin_vel = (ins[0].shape == [1, 64])
            d.qpos[:3] = [0, 0, .125]
            d.qpos[3:7] = [1, 0, 0, 0]
            d.qpos[p.joint_qpos_indices] = p.default_pose
            bam.reset(d.qpos)
            p.set_position_targets(p.default_pose)
            mujoco.mj_forward(m, d)
            if not np.isfinite(p.infer()).all():
                raise ValueError('策略输出非有限数值')
            p.last_action[:] = 0
        p = None
        reset()
        ids = [i for i in range(m.ngeom) if m.geom_group[i] == 2 and m.geom_type[i] == mujoco.mjtGeom.mjGEOM_MESH]
        geometries, meshes = [], {}
        for i in ids:
            mid = int(m.geom_dataid[i])
            key = str(mid)
            if key not in meshes:
                va, vn = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
                fa, fn = m.mesh_faceadr[mid], m.mesh_facenum[mid]
                meshes[key] = {'vertices': m.mesh_vert[va:va+vn].flatten().tolist(), 'faces': m.mesh_face[fa:fa+fn].flatten().tolist()}
            mat = int(m.geom_matid[i])
            rgba = m.mat_rgba[mat] if mat >= 0 else m.geom_rgba[i]
            geometries.append({'mesh': key, 'color': rgba[:3].tolist()})
        def snapshot():
            # Derived transforms must describe post-integration state.
            mujoco.mj_forward(m, d)
            if not np.isfinite(d.qpos).all() or not np.isfinite(d.qvel).all():
                raise ValueError('仿真状态异常')
            return {'pos': d.qpos[:3].tolist(), 'speed': float(d.qvel[0]),
                    'fallen': bool(d.qpos[2] < .075 or -p.get_projected_gravity()[2] < .5),
                    'transforms': np.concatenate((d.geom_xpos[ids], d.geom_xmat[ids]), axis=1).round(6).tolist()}
        # Optional explicit metadata; network weights do not encode a discoverable speed limit.
        metadata = p.walking_session.get_modelmeta().custom_metadata_map
        try:
            max_speed = float(metadata.get('max_forward_speed_mps', 'nan'))
            max_speed = round(max_speed, 2) if np.isfinite(max_speed) and .05 <= max_speed <= 5 else None
        except (ValueError, TypeError):
            max_speed = None
        conn.send({'geometry': {'meshes': meshes, 'geoms': geometries}, 'state': snapshot(), 'max_speed': max_speed})
        while True:
            command = conn.recv()
            if command['op'] == 'reset':
                reset()
            elif command['op'] == 'step':
                p.set_vel_cmd(command['vx'], 0, command['yaw'])
                action = p.infer()
                if not np.isfinite(action).all():
                    raise ValueError('策略输出异常')
                p.apply_action(action)
                for _ in range(4):
                    bam.update()
                    mujoco.mj_step(m, d)
            elif command['op'] == 'close':
                break
            conn.send({'state': snapshot()})
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            conn.send({'error': str(exc)[:300]})
        except (EOFError, BrokenPipeError):
            pass
    finally:
        conn.close()
