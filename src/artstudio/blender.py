"""Headless, single-job static asset preparation. Run inside a clean Blender process."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def make_object(name, data):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def connected(tree, kind, **inputs):
    node = tree.nodes.new("ShaderNode" + kind)
    for name, value in inputs.items():
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, node.inputs[name])
        else:
            node.inputs[name].default_value = value
    return node


def surface(name, color, roughness):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.roughness = roughness
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    return mat


def observe(obj, mesh):
    """Measure one evaluated object before any destructive edits."""
    world = obj.matrix_world
    bm = bmesh.new()
    bm.from_mesh(mesh)
    try:
        boundary = sum(e.is_boundary for e in bm.edges)
        closed = all(e.is_manifold for e in bm.edges) and all(v.is_manifold for v in bm.verts)
        consistent = all(e.is_contiguous for e in bm.edges if e.is_manifold)
        det = world.to_3x3().determinant()
        volume = None
        if not consistent:
            orientation = "inconsistent"
        elif not closed:
            orientation = "open" if boundary else "non_manifold"
        elif det <= 0 or min(obj.scale) < 0:
            orientation = "mirrored" if det else "indeterminate"
        else:
            # Summing volumes across disconnected shells can hide an inverted part.
            stack = [next(iter(bm.faces))]
            while stack:
                face = stack.pop()
                if not face.tag:
                    face.tag = True
                    stack.extend(f for edge in face.edges for f in edge.link_faces if not f.tag)
            if all(f.tag for f in bm.faces):
                volume = bm.calc_volume(signed=True) * det * 1e6
                orientation = "positive_volume" if volume > 0 else "negative_volume" if volume < 0 else "indeterminate"
            else:
                orientation = "multiple_shells"
        return dict(name=obj.name, pivot_m=list(world.translation), matrix_world=[list(row) for row in world],
                    material_slots=[s.name for s in obj.material_slots], uv_layers=list(mesh.uv_layers.keys()),
                    triangles=len(mesh.loop_triangles), boundary_edges=boundary, closed=closed,
                    consistent_winding=consistent, orientation=orientation, signed_volume_cm3=volume)
    finally:
        bm.free()


def from_file(path):
    if path.suffix.lower() == ".blend":
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            dst.objects = src.objects
        for obj in dst.objects:
            if obj and obj.type == "MESH" and not obj.hide_render:
                bpy.context.collection.objects.link(obj)
    elif path.suffix.lower() == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif path.suffix.lower() == ".fbx":
        bpy.ops.wm.fbx_import(filepath=str(path), use_anim=False)
    else:
        raise ValueError("Supply a .blend, .obj or .fbx source")
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    objects = list(bpy.context.scene.objects)
    non_static = any(o.type in {"ARMATURE", "EMPTY"} or o.animation_data or o.constraints
                     or (o.type == "MESH" and (o.parent or o.data.shape_keys)) for o in bpy.data.objects)
    parts = []
    source_objects = []
    for obj in objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        evaluated = obj.evaluated_get(graph)
        data = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                                depsgraph=graph)
        if not data.polygons:
            continue
        source_objects.append(observe(evaluated, data))
        data.transform(evaluated.matrix_world)
        if evaluated.matrix_world.to_3x3().determinant() < 0:
            data.flip_normals()
        if data.uv_layers.active:
            uv = next((layer for layer in data.uv_layers if layer.active_render), data.uv_layers.active)
            for other in list(data.uv_layers)[::-1]:
                if other.name != uv.name:
                    data.uv_layers.remove(other)
            data.uv_layers[0].name = "SourceUV"
        for index, slot in enumerate(obj.material_slots):
            if slot.link == "OBJECT":
                data.materials[index] = slot.material
        parts.append(make_object("Input", data))
    for obj in objects:
        bpy.data.objects.remove(obj, do_unlink=True)
    if not parts:
        raise ValueError("No renderable static mesh faces")
    return parts, source_objects, non_static


def bounds(mesh):
    coords = np.empty(len(mesh.vertices)*3, dtype='f')
    mesh.vertices.foreach_get("co", coords)
    coords = coords.reshape(-1, 3)
    if not np.isfinite(coords).all():
        raise ValueError("Invalid vertex position")
    return coords.min(0), coords.max(0)


def assemble(parts):
    fallback = None
    for part in parts:
        materials = part.data.materials
        for index in range(max(1, len(materials))):
            if not materials or not materials[index]:
                if not fallback:
                    fallback = surface("Clay", (.34, .32, .29), .51)
                if materials:
                    materials[index] = fallback
                else:
                    materials.append(fallback)
    obj = parts[0]
    activate(obj)
    for part in parts:
        part.select_set(True)
    if len(parts) > 1:
        bpy.ops.object.join()
    obj.name = obj.data.name = "SM_Studio"
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    lo, hi = bounds(mesh)
    centre = (lo + hi)/2
    centre[2] = lo[2]
    mesh.transform(Matrix.Translation(-Vector(centre)))
    bpy.context.view_layer.update()
    minimum = min(p.area for p in mesh.polygons)*1e6
    if minimum <= 0:
        raise ValueError("Source contains a degenerate triangle")
    stats = dict(dimensions_cm=((hi-lo)*100).tolist(), triangles=len(mesh.polygons),
                 min_triangle_area_mm2=minimum,
                 vertices=len(mesh.vertices), components_input=len(parts),
                 source_materials=[mat.name for mat in mesh.materials],
                 origin_shift_m=(-centre).tolist())
    return obj, stats


def atlas(obj, size):
    mesh = obj.data
    layer = mesh.uv_layers.new(name="StudioUV", do_init=False)
    mesh.uv_layers.active = layer
    padding = max(1, round(size/256))
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(64), margin_method="FRACTION",
                             island_margin=(padding+1)/size)
    bpy.ops.uv.select_all(action="DESELECT")
    bpy.ops.uv.select_overlap(extend=False)
    edit_mesh = bmesh.from_edit_mesh(mesh)
    overlap = sum(all(loop.uv_select_vert for loop in face.loops) for face in edit_mesh.faces)
    bpy.ops.object.mode_set(mode="OBJECT")
    uv = np.empty(len(mesh.loops)*2, dtype='f')
    mesh.uv_layers["StudioUV"].data.foreach_get("uv", uv)
    points = uv.reshape(-1, 3, 2).astype(float)
    p, q = points[:, 1]-points[:, 0], points[:, 2]-points[:, 0]
    areas = np.abs(p[:, 0]*q[:, 1]-p[:, 1]*q[:, 0])/2
    if not np.isfinite(points).all() or uv.min() < -.0001 or uv.max() > 1.0001 or areas.sum() <= 0:
        raise ValueError("Invalid or empty UV atlas")
    return dict(layer="StudioUV", padding_px=padding, overlap_faces=overlap,
                bounds=[float(uv.min()), float(uv.max())],
                sum_triangle_area=float(areas.sum()), collapsed_triangles=int((areas<1e-14).sum()),
                subpixel_triangles=int((areas*size*size<1).sum()))


def link_or_value(socket):
    return socket.links[0].from_socket if socket.is_linked else socket.default_value


def prepare(mat):
    tree = mat.node_tree
    out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    socket = out.inputs["Surface"]
    shader = socket.links[0].from_node if socket.is_linked else None
    if not shader or shader.type != "BSDF_PRINCIPLED":
        raise ValueError(f"{mat.name}: expected Principled BSDF wired to Material Output")
    for n in tree.nodes:
        if n.type == "UVMAP" and n.uv_map:
            n.uv_map = "SourceUV"
        if n.type == "TEX_IMAGE" and n.image and not n.image.has_data and not n.image.size[0]:
            raise ValueError(f"{mat.name}: unresolved image {n.image.name}")
    return out, shader, connected(tree, "TexImage")


def bake(obj, size, padding, folder):
    targets = [prepare(m) for m in obj.data.materials]
    maps = {}
    for kind in ("basecolor", "orm", "normal"):
        image = bpy.data.images.new(f"Studio_{kind}", width=size, height=size,
                                    alpha=False, is_data=kind != "basecolor", float_buffer=kind == "normal")
        image.colorspace_settings.name = "sRGB" if kind == "basecolor" else "Non-Color"
        for out, shader, target in targets:
            tree = shader.id_data
            if kind == "normal":
                source = shader
            else:
                if kind == "orm":
                    ao = connected(tree, "AmbientOcclusion", Distance=max(obj.dimensions)*.05)
                    ao.samples = 8
                    color = connected(tree, "CombineXYZ", X=ao.outputs["AO"],
                                      Y=link_or_value(shader.inputs["Roughness"]),
                                      Z=link_or_value(shader.inputs["Metallic"])).outputs[0]
                else:
                    color = link_or_value(shader.inputs["Base Color"])
                source = connected(tree, "Emission", Color=color)
            tree.links.new(source.outputs[0], out.inputs["Surface"])
            target.image = image
            target.select = True
            tree.nodes.active = target
        result = bpy.ops.object.bake(type="NORMAL" if kind == "normal" else "EMIT",
                                     uv_layer="StudioUV", margin=padding, use_clear=True,
                                     normal_space="TANGENT", normal_g="NEG_Y")
        if "FINISHED" not in result:
            raise RuntimeError(f"Baking {kind} failed")
        if kind == "normal":
            # Bake margins interpolate components. Restore direction before RGB8 quantization.
            rgba = np.empty(len(image.pixels), dtype="f")
            image.pixels.foreach_get(rgba)
            vectors = rgba.reshape(-1, 4)[:, :3]
            vectors *= 2
            vectors -= 1
            lengths = np.sqrt(np.einsum("ij,ij->i", vectors, vectors))
            if not np.isfinite(lengths).all() or lengths.min() < .5 or vectors[:,2].min() < -1e-5:
                raise ValueError("Degenerate or back-facing normals in bake")
            vectors /= lengths[:, None]
            vectors += 1
            vectors *= .5
            image = bpy.data.images.new("Studio_NormalDX", width=size, height=size, alpha=False, is_data=True)
            image.colorspace_settings.name = "Non-Color"
            image.pixels.foreach_set(rgba)
            image.update()
            del vectors, lengths, rgba
        image.filepath_raw = str(folder/(kind+".png"))
        image.file_format = "PNG"
        image.save()
        maps[kind] = image
    return maps


def bind(obj, maps):
    data = obj.data
    if "SourceUV" in data.uv_layers:
        data.uv_layers.remove(data.uv_layers["SourceUV"])
    data.uv_layers["StudioUV"].active_render = True
    data.materials.clear()
    mat = surface("StudioSurface", (.5, .5, .5), .5)
    data.materials.append(mat)
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    tex = {}
    for name, image in maps.items():
        node = connected(tree, "TexImage")
        node.image = image
        tex[name] = node.outputs[0]
    tree.links.new(tex["basecolor"], shader.inputs["Base Color"])
    orm = connected(tree, "SeparateXYZ", Vector=tex["orm"])
    tree.links.new(orm.outputs[1], shader.inputs["Roughness"])
    tree.links.new(orm.outputs[2], shader.inputs["Metallic"])
    xyz = connected(tree, "SeparateXYZ", Vector=tex["normal"])
    invert = connected(tree, "Math")
    invert.operation = "SUBTRACT"
    invert.inputs[0].default_value = 1.0
    tree.links.new(xyz.outputs[1], invert.inputs[1])
    gl = connected(tree, "CombineXYZ", X=xyz.outputs[0], Y=invert.outputs[0], Z=xyz.outputs[2])
    normal = connected(tree, "NormalMap", Color=gl.outputs[0])
    tree.links.new(normal.outputs[0], shader.inputs["Normal"])


def normal_quality(image):
    # Evaluate non-color bytes after quantization. Rounding each component can
    # move a unit vector by at most sqrt(3)/255.
    rgba = np.empty(len(image.pixels), dtype='f')
    image.pixels.foreach_get(rgba)
    vectors = rgba.reshape(-1, 4)[:, :3]
    np.multiply(vectors, 255, out=vectors)
    np.rint(vectors, out=vectors)
    lo, hi = vectors.min(axis=0).astype(int), vectors.max(axis=0).astype(int)
    vectors *= 2/255
    vectors -= 1
    lengths = np.sqrt(np.einsum("ij,ij->i", vectors, vectors))
    error = float(np.max(np.abs(lengths-1)))
    if not math.isfinite(error) or error > math.sqrt(3)/255+1e-6:
        raise ValueError(f"Invalid tangent normal lengths (max error {error:.5g})")
    return dict(rgb_min=lo.tolist(), rgb_max=hi.tolist(), max_length_error=error,
                constant=bool(np.array_equal(lo, hi)))


def export(obj, path):
    activate(obj)
    result = bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, object_types={"MESH"},
                                      apply_unit_scale=True, apply_scale_options="FBX_SCALE_NONE",
                                      axis_up="Z", axis_forward="-Y", use_triangles=True,
                                      mesh_smooth_type="FACE", use_tspace=True, bake_anim=False,
                                      path_mode="STRIP", embed_textures=False)
    if "FINISHED" not in result:
        raise RuntimeError("FBX export failed")


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def reopen(path):
    stamp = fingerprint(path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if "FINISHED" not in bpy.ops.wm.fbx_import(filepath=str(path), use_anim=False):
        raise ValueError("Failed to reimport the static FBX")
    bpy.context.view_layer.update()
    objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if len(objects) != 1 or not objects[0].data.polygons:
        raise ValueError("Expected one nonempty static mesh in the exported FBX")
    obj = objects[0]
    record = observe(obj, obj.data)
    obj.data.transform(obj.matrix_world)
    lo, hi = bounds(obj.data)
    record["dimensions_cm"] = ((hi-lo)*100).tolist()
    return dict(fbx_objects=[record], reopened_sha256=stamp)


def photograph(scene, obj, folder, width, ratio, key_rgb):
    scale = max(obj.dimensions)
    if scale <= 0:
        raise ValueError("No measurable dimensions")
    target = Vector((0, 0, obj.dimensions.z*.49))

    def position(name, data, offset):
        item = make_object(name, data)
        item.location = target+Vector(offset)*scale
        item.rotation_euler = (target-item.location).to_track_quat("-Z", "Y").to_euler()
        return item

    bpy.ops.mesh.primitive_plane_add(size=scale*100)
    floor = bpy.context.object
    floor.data.materials.append(surface("Sweep", (.12, .139, .156), .67))
    camera = position("Camera", bpy.data.cameras.new("Camera"), (1.12, -2.32, .98))
    scene.camera = camera
    camera.data.lens = 52
    camera.data.clip_start = scale*.01
    camera.data.clip_end = scale*100
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (.19, .22, .26)
    lights = {}
    for name, offset, power, diameter, color in (
        ("Key", (-1.1, -1.5, 1.8), 103, 1.6, key_rgb),
        ("Fill", (1.7, -.65, .85), 38, 1.3, (.68, .82, 1)),
        ("Rim", (.15, 1.35, 1.48), 91, 1, (1, .89, .77)),
    ):
        light = bpy.data.lights.new(name, "AREA")
        lamp = position(name, light, offset)
        light.size = diameter*scale
        light.energy = power*scale**2
        light.color = color
        lights[name] = dict(location_m=list(lamp.location), size_m=light.size,
                            color=list(light.color), energy_w=light.energy)
        if name == "Key":
            key = light
    scene.render.resolution_x, scene.render.resolution_y = width, round(width*.75)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"
    for state in ("A", "B"):
        key.energy = lights["Key"]["energy_w"]*(1 if state == "A" else ratio)
        scene.render.filepath = str(folder/(state+".png"))
        bpy.ops.render.render(write_still=True)
    view = scene.view_settings
    return dict(camera=dict(location_m=list(camera.location), target_m=list(target), lens_mm=camera.data.lens,
                            rotation_rad=list(camera.rotation_euler), sensor_width_mm=camera.data.sensor_width),
                lights_A=lights, key_ratio=ratio, key_energy_B_w=key.energy, world_color=list(scene.world.color),
                resolution=[scene.render.resolution_x, scene.render.resolution_y],
                view_transform=view.view_transform, look=view.look, exposure=view.exposure, gamma=view.gamma)


def main():
    job = json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text(encoding="utf-8-sig"))
    folder = Path(job["output"])
    if not folder.is_absolute() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("Use an existing, empty, absolute output directory")
    source = Path(job["source"])
    if not source.is_absolute() or not source.is_file():
        raise ValueError("Supply an absolute path to an existing source")
    size = int(job["size"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.engine = "CYCLES"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = min(8, os.cpu_count() or 1)
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(job["samples"])
    scene.cycles.seed = 23
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    source_sha256 = fingerprint(source)
    parts, source_objects, non_static = from_file(source)
    obj, stats = assemble(parts)
    uv = atlas(obj, size)
    maps = bake(obj, size, uv["padding_px"], folder)
    normals = normal_quality(maps["normal"])
    bind(obj, maps)
    stats.update(uv_layers=len(obj.data.uv_layers), material_slots=len(obj.data.materials))
    # STRIP still emits absolute FileName entries. Transfer material channels separately.
    shaded = obj.data.materials[0]
    obj.data.materials[0] = bpy.data.materials.new("StudioSlot")
    export(obj, folder/"asset.fbx")
    obj.data.materials[0] = shaded
    key_rgb = job.get("key_rgb", [1, .871, .71])
    shot = photograph(scene, obj, folder, int(job["width"]), float(job["key_ratio"]), key_rgb)
    inputs = {key: job[key] for key in ("width", "size", "samples", "key_ratio")}
    inputs["key_rgb"] = key_rgb
    inputs["source"] = source.name
    report = dict(blender=bpy.app.version_string, inputs=inputs, mesh=stats, uv=uv, **shot,
                  source_objects=source_objects, non_static_data=non_static, source_sha256=source_sha256,
                  normal_stats=normals,
                  engine="CYCLES_CPU", threads=scene.render.threads, seed=scene.cycles.seed,
                  maps={"basecolor.png":"sRGB", "normal.png":"linear, DirectX tangent -Y",
                        "orm.png":"linear, R occlusion G roughness B metallic"},
                  fbx=dict(forward="-Y", up="Z", units="cm", pivot="bottom center"))
    report.update(reopen(folder/"asset.fbx"))
    (folder/"report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
