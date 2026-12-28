"""Build one editable receiver and an isolated product shot in Blender. Dimensions in mm."""
import json
import math
from pathlib import Path
import re
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector


def material(name, rgb, rough=.4, metal=0.0, grain=0.0):
    def linear(n):
        x = int(rgb[n:n + 2], 16) / 255
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4

    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*(linear(i) for i in (1, 3, 5)), 1)
    mat.roughness, mat.metallic = rough, metal
    tree = mat.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if grain:
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.location = -700, 100
        noise.inputs["Scale"].default_value = 90
        noise.inputs["Detail"].default_value = 2
        bump = tree.nodes.new("ShaderNodeBump")
        bump.location = -410, 100
        bump.inputs["Distance"].default_value = grain * .001
        bump.inputs["Strength"].default_value = .6
        tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        tree.links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat


def place(name, data, loc):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = Vector(loc) * .001
    return obj


def part(name, mat, loc, size, edge=0, axis=None, turn=0, rim=False):
    bm = bmesh.new()
    if axis:
        diameter, depth = size
        sides = 24 if diameter < 18 else 64 if diameter > 48 else 40
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=sides,
                              radius1=diameter / 2, radius2=diameter / 2, depth=depth)
        if axis == "Y":
            bm.transform(Matrix.Rotation(math.pi / 2, 4, "X"))
    else:
        bmesh.ops.create_cube(bm, size=1)
        bm.transform(Matrix.Diagonal((*size, 1)))
    if edge:
        bm.normal_update()
        edges = [e for e in bm.edges if e.calc_face_angle(0) > .55]
        if rim:
            edges = [e for e in edges if e.verts[0].co.y != e.verts[1].co.y]
        segments = 2 if edge < 1 else 6 if edge >= 4 else 3
        bmesh.ops.bevel(bm, geom=edges, offset=edge, segments=segments,
                        affect="EDGES", profile=.5, clamp_overlap=True)
    bm.transform(Matrix.Scale(.001, 4))
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    if data.validate():
        raise ValueError("Invalid mesh " + name)
    data.update()
    data.materials.append(mat)
    obj = place(name, data, loc)
    obj.rotation_euler.y = turn
    return obj


def disc(name, mat, loc, diameter, depth, edge=0):
    return part(name, mat, loc, (diameter, depth), edge, "Y")


def dials(count, x, y, z, width, diameter, depth):
    step = width / count
    d = min(diameter, step * .81)
    for i in range(count):
        cx = x + (i - (count - 1) / 2) * step
        disc("Dial seat", rubber, (cx, y, z), d * 1.15, 3, .65)
        disc("Fixed trim", alloy, (cx, y - 1.5, z), d * 1.04, 2, .55)
        knob = disc("Knob_%02d" % (i + 1), ink, (cx, y - depth / 2 - 2, z), d, depth, 1.1)
        knob.lock_rotation = True, False, True
        knob.rotation_euler.y = (.63, -.86, .15)[i]
        cap = disc("Inset", alloy, (0, -depth / 2, 0), .79 * d, 1.5, .45)
        cap.parent = knob
        pointer = part("Index", accent, (0, -depth / 2 - .8, .27 * d),
                       (.095 * d, 1.1, .29 * d), .18)
        pointer.parent = knob


def home(count):
    part("Cabinet", shell, (0, 0, 74), (266, 91, 134), 13)
    part("Case joint", rubber, (0, -32, 74), (266.6, 1.3, 134.6), 13.3, rim=True)
    part("Champagne bezel", alloy, (0, -44, 74), (251, 6, 119), 2.7)
    part("Fascia", shell, (0, -47, 74), (247, 5, 115), 2.3)
    for x in (-100, 100):
        part("Foot", rubber, (x, 0, 5), (36, 68, 10), 3)
    disc("Speaker flange", alloy, (-61, -49, 74), 105, 5, 1.7)
    disc("Speaker cloth", rubber, (-61, -51, 74), 99, 3, .9)
    for i in range(-7, 8):
        chord = 2 * math.sqrt(50 ** 2 - (i * 6.3) ** 2)
        part("Grille rib", shell, (-61, -53, 74 + i * 6.3), (chord, 3, 2.9), .7)
    part("Band trim", alloy, (57, -49, 100), (111, 5, 36), 2)
    part("Frequency scale", ink, (57, -51, 100), (107, 4, 32), 1.5)
    for i in range(25):
        h = 10 if i % 4 == 0 else 4
        part("Scale tick", ivory, (9 + i * 4, -53, 108 - h / 2), (1, .8, h))
    part("Scale line", ivory, (57, -53, 95), (98, .9, 1))
    part("Tuner needle", accent, (75, -53.6, 100), (2.5, 1.5, 27), .35)
    for i in range(5):
        part("Preset", accent if i == 0 else ink, (17 + 20 * i, -15, 142),
             (17, 15, 6), 1.6)
    dials(count, 57, -50, 49, 110, 44, 12)


def field(count):
    part("Grip", shell, (0, 0, 71), (77, 48, 138), 7)
    for z in (10, 131):
        part("Bumper", rubber, (0, 0, z), (82, 52, 20), 4)
    for side in (-1, 1):
        part("Shoulder", ink, (side * 36, 0, 77), (12, 51, 118), 3)
        for z in range(29, 84, 10):
            part("Grip tooth", rubber, (side * 41, 0, z), (5, 45, 6), 1.4)
        for z in (11, 130):
            disc("Fastener", alloy, (side * 33, -26, z), 5, 1.3, .35)
            part("Screw slot", ink, (side * 33, -26.7, z), (3.5, .6, .9), turn=.7)
    part("Transmit key", accent, (42, -3, 105), (7, 28, 26), 3)
    for name, mat, z, diameter, depth in (
            ("Socket", alloy, 143, 17, 8), ("Antenna base", rubber, 152, 14, 13),
            ("Sleeve", accent, 159, 12, 4), ("Whip", ink, 192, 7, 64),
            ("End cap", rubber, 223, 9, 8)):
        part(name, mat, (-23, 0, z), (diameter, depth), .8, "Z")
    part("Channel surround", rubber, (0, -25, 104), (57, 7, 28), 3)
    part("LCD", ink, (0, -28, 104), (49, 3, 20), 1)
    for i in range(7):
        h = 4 + i * 1.4
        part("Signal bar", accent if i < 5 else shell, (-18 + i * 6, -29.6, 97 + h / 2),
             (4, 1, h), .25)
    for i in range(6):
        part("Speaker port", rubber, (0, -24, 57 + 5 * i), (49 - abs(i - 2) * 3, 2, 3), .8)
    part("ID strip", accent, (0, -26, 10), (37, 1.5, 4), .45)
    dials(count, 0, -24, 37, 56, 26, 10)


def graphic(count):
    part("Transceiver", shell, (21, 0, 51), (121, 35, 76), 15)
    part("Side rail", accent, (78, 0, 51), (11, 24, 49), 5)
    disc("Orbit", ink, (-30, 0, 51), 102, 42, 6)
    part("Stand", ink, (54, 0, 8), (21, 16, 16), 4)
    disc("Porcelain halo", shell, (-30, -19, 51), 96, 11, 4)
    disc("Signal halo", accent, (-30, -24, 51), 82, 8, 3)
    disc("Resonator", ink, (-30, -27, 51), 68, 6, 2)
    disc("Inner ring", alloy, (-30, -30, 51), 54, 3, 1)
    disc("Night sky", ink, (-30, -32, 51), 50, 4, 1)
    for i in range(4):
        a = i * math.pi / 2 + math.pi / 4
        part("Orbit stud", ivory, (-30 + 37 * math.sin(a), -28, 51 + 37 * math.cos(a)),
             (5, 2, 5), .6, turn=a)
    part("Star setting", accent, (-30, -34, 51), (29, 5, 29), 1.8, turn=math.pi / 4)
    part("Star core", ivory, (-30, -36, 51), (17, 4, 17), 1.5, turn=math.pi / 4)
    part("Wave display", ink, (47, -17, 66), (48, 5, 22), 2)
    for i, h in enumerate((3, 6, 10, 5, 16, 9, 4, 7, 3)):
        part("Pulse", accent, (31 + i * 4, -19.6, 66), (2, 1, h), .4)
    for i in range(3):
        part("Wing", accent if i == 0 else ivory, (23 + i * 13, 0, 91 - 2 * i),
             (9, 14, 28 - i * 6), 3, turn=.44)
    dials(count, 46, -17.5, 36, 47, 24, 7)


def studio(scene, form):
    centre, size = {"home": ((0, -5, 73), 336), "field": ((0, 0, 113), 265),
                    "graphic": ((0, -8, 53), 211)}[form]
    target = Vector(centre)
    world = scene.world = bpy.data.worlds.new("Studio")
    world.color = (.26, .29, .34)
    camera = scene.camera = place("Camera", bpy.data.cameras.new("Camera"),
                                  target + Vector((.94, -2.64, .91)) * size)
    camera.rotation_euler = (target * .001 - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = size * .001
    camera.data.clip_start = .001
    for name, pos, power, color in (
            ("Silk", (-1, -1.4, 1.7), 87, (1, .88, .75)),
            ("Bounce", (1.4, -.7, .65), 36, (.69, .81, 1)),
            ("Rim", (.5, 1.1, 1.5), 93, (1, .92, .79))):
        lamp = place(name, bpy.data.lights.new(name, "AREA"), target + Vector(pos) * size)
        lamp.rotation_euler = (target * .001 - lamp.location).to_track_quat("-Z", "Y").to_euler()
        lamp.data.size = .001 * size
        lamp.data.energy = power * (.001 * size) ** 2
        lamp.data.color = color
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.clip_start = .001
            space.shading.color_type = "MATERIAL"
            space.overlay.show_extras = False
            space.region_3d.view_distance = size * .0015
            space.region_3d.view_location = target * .001
            space.region_3d.view_rotation = camera.rotation_euler.to_quaternion()
    scene.render.engine = "CYCLES"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 6
    scene.cycles.samples = 12
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = (960, 720) if form != "field" else (720, 960)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.look = "AgX - Medium High Contrast"


if __name__ == "__main__":
    job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8-sig"))
    folder = Path(job["output"])
    if not folder.is_absolute() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("Use an empty absolute directory")
    form, count = job["form"], job["knobs"]
    builders = {"home": home, "field": field, "graphic": graphic}
    if form not in builders or type(count) is not int or not 1 <= count <= 3:
        raise ValueError("Unknown form or invalid knob count")
    if not all(re.fullmatch("#[0-9a-fA-F]{6}", job[k]) for k in ("body", "accent")):
        raise ValueError("Expected #RRGGBB colors")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    shell = material("Housing", job["body"], .34, .09, .24 if form != "graphic" else 0)
    accent = material("Signal", job["accent"], .29, .13)
    ink = material("Obsidian", "#202431", .31, .17)
    rubber = material("Elastomer", "#141923", .68, grain=.32)
    alloy = material("Alloy", "#d6b78b" if form == "home" else "#9aa8b9", .31, .81)
    ivory = material("Ceramic", "#fff3d7", .32)
    builders[form](count)
    bpy.context.view_layer.update()
    parts = [o for o in scene.objects if o.type == "MESH"]
    controls = sorted(o.name for o in parts if o.name.startswith("Knob_"))
    assert len(controls) == count and all(len(scene.objects[k].children) == 2 for k in controls)
    bounds = [o.matrix_world @ v.co for o in parts for v in o.data.vertices]
    dimensions = [round((max(v) - min(v)) * 1000, 2) for v in zip(*bounds)]
    design = dict(form=form, knobs=len(controls), parts=len(parts), controls=controls,
                  body=job["body"], accent=job["accent"], axis="Y", dimensions_mm=dimensions)
    studio(scene, form)
    scene.render.filepath = "//preview.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "source.blend"), relative_remap=False)
    # The static importer loads every renderable mesh, so add the sweep after saving.
    part("Sweep", material("Slate", "#48576a", .73), (0, 0, -5), (5000, 5000, 10))
    bpy.ops.render.render(write_still=True)
    (folder / "design.json").write_text(json.dumps(design, indent=2), encoding="utf-8")
