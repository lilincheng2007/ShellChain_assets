import math
from pathlib import Path

import bpy
from mathutils import Vector

TILE_SIZE = 2.0
OUTER_WIDTH = 1.60
BELT_WIDTH = 1.20
BELT_TOP_Z = 0.60
CORNER_SEGMENTS = 12
BEVEL_WIDTH = 0.025
FPS = 24
LOOP_FRAMES = 24
TREAD_HIDDEN_Z = 0.58
TREAD_TOP_Z = BELT_TOP_Z + 0.01
STRAIGHT_TREAD_COUNT = 8
CORNER_FLOW_MARKER_COUNT = 3

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "conveyor_kit.blend"
STRAIGHT_BLEND = SCRIPT_DIR / "conveyor_straight.blend"
CORNER_BLEND = SCRIPT_DIR / "conveyor_corner_90.blend"
STRAIGHT_GLB = EXPORT_DIR / "conveyor_straight.glb"
CORNER_GLB = EXPORT_DIR / "conveyor_corner_90.glb"

def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for datablocks in (
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.curves,
        bpy.data.actions,
    ):
        for datablock in list(datablocks):
            datablocks.remove(datablock)


def new_collection(name):
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    return collection


def move_to_collection(obj, collection):
    for current in list(obj.users_collection):
        current.objects.unlink(obj)
    collection.objects.link(obj)


def set_principled(material, base_color, metallic, roughness, emission=None):
    material.use_nodes = True
    nodes = material.node_tree.nodes
    bsdf = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    if material.name == "M_Belt_Scroll":
        material["scroll_axis_hint"] = "uv"
        material["scroll_speed_default"] = 0.0
    output = next((node for node in nodes if node.type == "OUTPUT_MATERIAL"), None)
    if output is None:
        output = nodes.new("ShaderNodeOutputMaterial")
    if not output.inputs["Surface"].is_linked:
        material.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission:
        color_input = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
        strength_input = bsdf.inputs.get("Emission Strength")
        if color_input:
            color_input.default_value = (*emission[0], 1.0)
        if strength_input:
            strength_input.default_value = emission[1]


def create_materials():
    definitions = {
        "M_Metal_Dark": ((0.115, 0.135, 0.150), 0.82, 0.56, None),
        "M_Metal_Worn": ((0.255, 0.285, 0.300), 0.68, 0.47, None),
        "M_Belt_Scroll": ((0.145, 0.155, 0.165), 0.18, 0.68, None),
        "M_Status_Cyan": ((0.00, 0.22, 0.28), 0.15, 0.30, ((0.00, 0.85, 1.00), 7.0)),
        "M_Warning_Accent": ((0.45, 0.12, 0.015), 0.30, 0.52, None),
    }
    materials = {}
    for name, values in definitions.items():
        material = bpy.data.materials.new(name)
        set_principled(material, *values)
        materials[name] = material
    return materials


def add_bevel(obj, width=BEVEL_WIDTH, segments=2):
    modifier = obj.modifiers.new("Edge_Bevel", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = "ANGLE"


def apply_rotation(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)


def add_box(name, location, dimensions, material, collection, parent, bevel=BEVEL_WIDTH):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    if material.name == "M_Belt_Scroll":
        obj["belt_scroll_surface"] = True
        obj["belt_scroll_axis"] = "v"
        obj["belt_scroll_speed"] = 0.0
    if bevel:
        add_bevel(obj, min(bevel, min(dimensions) * 0.22))
    return obj


def add_cylinder(name, location, radius, depth, direction, material, collection, parent, vertices=16):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector((0.0, 0.0, 1.0)).rotation_difference(Vector(direction).normalized())
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    add_bevel(obj, 0.012, 1)
    return obj


def add_empty(name, location, collection, parent=None, display="ARROWS"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = 0.22
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def add_annular_prism(name, center, inner_radius, outer_radius, z_bottom, z_top, material, collection, parent, segments=CORNER_SEGMENTS):
    vertices = []
    for z in (z_bottom, z_top):
        for radius in (inner_radius, outer_radius):
            for index in range(segments + 1):
                angle = math.pi - (math.pi * 0.5) * index / segments
                vertices.append((
                    center[0] + math.cos(angle) * radius,
                    center[1] + math.sin(angle) * radius,
                    z,
                ))

    ring = segments + 1
    bottom_inner = 0
    bottom_outer = ring
    top_inner = ring * 2
    top_outer = ring * 3
    faces = []
    for index in range(segments):
        ni = index + 1
        faces.extend((
            (top_inner + index, top_inner + ni, top_outer + ni, top_outer + index),
            (bottom_outer + index, bottom_outer + ni, bottom_inner + ni, bottom_inner + index),
            (bottom_inner + index, bottom_inner + ni, top_inner + ni, top_inner + index),
            (bottom_outer + ni, bottom_outer + index, top_outer + index, top_outer + ni),
        ))
    faces.extend((
        (bottom_inner, top_inner, top_outer, bottom_outer),
        (bottom_inner + segments, bottom_outer + segments, top_outer + segments, top_inner + segments),
    ))

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    span = max(outer_radius * 2.0, 0.001)
    radial_span = max(outer_radius - inner_radius, 0.001)
    height = max(z_top - z_bottom, 0.001)
    for polygon in mesh.polygons:
        coordinates = [mesh.vertices[mesh.loops[index].vertex_index].co for index in polygon.loop_indices]
        angles = [math.atan2(coordinate.y - center[1], coordinate.x - center[0]) for coordinate in coordinates]
        is_horizontal = abs(polygon.normal.z) > 0.5
        is_end_face = max(angles) - min(angles) < 1e-5
        for loop_index, coordinate, angle in zip(polygon.loop_indices, coordinates, angles):
            if is_horizontal:
                uv = (
                    (coordinate.x - center[0] + outer_radius) / span,
                    (coordinate.y - center[1] + outer_radius) / span,
                )
            elif is_end_face:
                radius = math.hypot(coordinate.x - center[0], coordinate.y - center[1])
                uv = ((radius - inner_radius) / radial_span, (coordinate.z - z_bottom) / height)
            else:
                uv = ((math.pi - angle) / (math.pi * 0.5), (coordinate.z - z_bottom) / height)
            uv_layer.data[loop_index].uv = uv

    obj = bpy.data.objects.new(name, mesh)
    obj["annular_prism"] = True
    if material.name == "M_Belt_Scroll":
        obj["belt_scroll_surface"] = True
        obj["belt_scroll_axis"] = "u"
        obj["belt_scroll_speed"] = 0.0
    collection.objects.link(obj)
    obj.parent = parent
    obj.data.materials.append(material)
    add_bevel(obj, min(BEVEL_WIDTH, (z_top - z_bottom) * 0.20), 1)
    return obj


def add_root(name, module_type, collection):
    root = add_empty(name, (0.0, 0.0, 0.0), collection, display="PLAIN_AXES")
    root.empty_display_size = 0.35
    root["module_type"] = module_type
    root["tile_size_m"] = TILE_SIZE
    root["cargo_surface_z_m"] = BELT_TOP_Z
    root["asset_style"] = "industrial_military_cyberpunk"
    root["belt_animation_name"] = "Belt_Loop"
    root["belt_loop_seconds"] = LOOP_FRAMES / FPS
    return root


def add_tread(name, location, dimensions, material, collection, root, phase):
    tread = add_box(name, location, dimensions, material, collection, root, 0.006)
    tread["conveyor_tread"] = True
    tread["tread_phase"] = phase
    return tread


def action_fcurves(action):
    if hasattr(action, "fcurves"):
        return action.fcurves
    curves = []
    for layer in action.layers:
        for strip in layer.strips:
            channelbag = strip.channelbag(action.slots[0]) if action.slots else None
            if channelbag:
                curves.extend(channelbag.fcurves)
    return curves


def keyframe_tread(tread, frame, location, rotation_z=None, interpolation="LINEAR"):
    tread.location = location
    if rotation_z is not None:
        tread.rotation_euler.z = rotation_z
    tread.keyframe_insert(data_path="location", frame=frame)
    if rotation_z is not None:
        tread.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)
    action = tread.animation_data.action
    for fcurve in action_fcurves(action):
        for keyframe in fcurve.keyframe_points:
            if abs(keyframe.co.x - frame) < 0.001:
                keyframe.interpolation = interpolation


def add_straight_treads(collection, root, materials):
    phase_frames = LOOP_FRAMES / STRAIGHT_TREAD_COUNT
    for index in range(STRAIGHT_TREAD_COUNT):
        tread = add_tread(
            f"Tread_{index:02d}",
            (0.0, -0.98, TREAD_HIDDEN_Z),
            (BELT_WIDTH, 0.06, 0.02),
            materials["M_Belt_Scroll"],
            collection,
            root,
            index,
        )
        tread.animation_data_create()
        tread.animation_data.action = bpy.data.actions.new(f"{tread.name}_Belt_Loop")
        shift = index * phase_frames
        keys = [
            (1.0, (0.0, -0.98, TREAD_HIDDEN_Z), "CONSTANT"),
            (3.0, (0.0, -0.92, TREAD_TOP_Z), "LINEAR"),
            (20.0, (0.0, 0.92, TREAD_TOP_Z), "LINEAR"),
            (22.0, (0.0, 0.98, TREAD_HIDDEN_Z), "LINEAR"),
            (25.0, (0.0, 0.98, TREAD_HIDDEN_Z), "CONSTANT"),
        ]
        wrapped_keys = []
        for frame, location, interpolation in keys:
            wrapped_frame = frame - shift
            if wrapped_frame < 1.0:
                wrapped_frame += LOOP_FRAMES
            if wrapped_frame == 25.0:
                continue
            wrapped_keys.append((wrapped_frame, location, interpolation))
        wrapped_keys.sort(key=lambda item: item[0])
        wrapped_keys.append((25.0, wrapped_keys[0][1], "CONSTANT"))
        for frame, location, interpolation in wrapped_keys:
            keyframe_tread(tread, frame, location, None, interpolation)


def animate_corner_flow_markers(root):
    center = Vector((1.0, -1.0))
    markers = sorted(
        (obj for obj in descendants(root) if obj.name.startswith("Flow_Marker_")),
        key=lambda obj: obj.name,
    )
    assert len(markers) == CORNER_FLOW_MARKER_COUNT, f"{root.name}: incorrect corner flow marker count"
    phase_frames = LOOP_FRAMES / CORNER_FLOW_MARKER_COUNT
    samples = 12
    for index, marker in enumerate(markers):
        marker["conveyor_flow_marker"] = True
        marker["flow_phase"] = index
        marker.animation_data_create()
        marker.animation_data.action = bpy.data.actions.new(f"{marker.name}_Belt_Loop")
        shift = index * phase_frames
        keys = []
        for sample in range(samples + 1):
            progress = sample / samples
            frame = 1.0 + progress * 20.0
            angle = math.pi - progress * math.pi * 0.5
            radial = Vector((math.cos(angle), math.sin(angle)))
            z = BELT_TOP_Z + 0.011 if 0.08 < progress < 0.92 else TREAD_HIDDEN_Z
            location = center + radial * 1.0
            keys.append((frame, Vector((location.x, location.y, z)), angle - math.pi * 0.5, "LINEAR"))
        keys.append((25.0, keys[-1][1], keys[-1][2], "CONSTANT"))
        wrapped_keys = []
        for frame, location, rotation, interpolation in keys:
            wrapped_frame = frame - shift
            if wrapped_frame < 1.0:
                wrapped_frame += LOOP_FRAMES
            if wrapped_frame == 25.0:
                continue
            wrapped_keys.append((wrapped_frame, location, rotation, interpolation))
        wrapped_keys.sort(key=lambda item: item[0])
        wrapped_keys.append((25.0, wrapped_keys[0][1], wrapped_keys[0][2], "CONSTANT"))
        for frame, location, rotation, interpolation in wrapped_keys:
            keyframe_tread(marker, frame, location, rotation, interpolation)


def add_straight_direction_markers(collection, root, materials):
    for y in (-0.48, 0.0, 0.48):
        marker = add_box(
            f"Flow_Marker_{y:+.2f}",
            (0.0, y, BELT_TOP_Z + 0.011),
            (0.34, 0.055, 0.018),
            materials["M_Status_Cyan"],
            collection,
            root,
            bevel=0.006,
        )
        marker.rotation_euler.z = 0.0


def build_straight(collection, materials):
    root = add_root("Conveyor_Straight", "straight", collection)

    for side in (-1, 1):
        x = side * 0.70
        add_box(f"Chassis_Side_{side:+d}", (x, 0.0, 0.41), (0.20, 1.94, 0.30), materials["M_Metal_Dark"], collection, root)
        add_box(f"Guard_{side:+d}", (side * 0.77, 0.0, 0.72), (0.08, 1.88, 0.28), materials["M_Metal_Worn"], collection, root, 0.018)
        add_box(f"Status_Light_{side:+d}", (side * 0.813, 0.0, 0.73), (0.018, 1.56, 0.055), materials["M_Status_Cyan"], collection, root, 0.006)
        for y in (-0.72, 0.72):
            add_box(f"Foot_{side:+d}_{y:+.2f}", (side * 0.64, y, 0.10), (0.30, 0.30, 0.20), materials["M_Metal_Dark"], collection, root)

    for y in (-0.74, 0.0, 0.74):
        add_box(f"Cross_Brace_{y:+.2f}", (0.0, y, 0.28), (1.38, 0.13, 0.16), materials["M_Metal_Worn"], collection, root)

    add_box("Cargo_Surface", (0.0, 0.0, 0.555), (BELT_WIDTH, 1.98, 0.09), materials["M_Belt_Scroll"], collection, root, 0.012)
    for index, y in enumerate((-0.78, -0.52, -0.26, 0.0, 0.26, 0.52, 0.78)):
        add_cylinder(f"Roller_{index:02d}", (0.0, y, 0.49), 0.085, 1.30, (1.0, 0.0, 0.0), materials["M_Metal_Worn"], collection, root)

    for y in (-0.93, 0.93):
        add_box(f"Warning_Cap_{y:+.2f}", (0.0, y, 0.34), (1.18, 0.07, 0.11), materials["M_Warning_Accent"], collection, root, 0.012)

    add_straight_direction_markers(collection, root, materials)
    add_straight_treads(collection, root, materials)
    socket_in = add_empty("Socket_In_Straight", (0.0, -1.0, BELT_TOP_Z), collection, root)
    socket_in["socket_role"] = "in"
    socket_in.rotation_euler.z = math.pi
    socket_out = add_empty("Socket_Out_Straight", (0.0, 1.0, BELT_TOP_Z), collection, root)
    socket_out["socket_role"] = "out"
    return root


def add_corner_foot(name, angle, radius, collection, root, material):
    center = Vector((1.0, -1.0, 0.10))
    position = center + Vector((math.cos(angle) * radius, math.sin(angle) * radius, 0.0))
    foot = add_box(name, position, (0.30, 0.30, 0.20), material, collection, root)
    foot.rotation_euler.z = angle - math.pi * 0.5
    apply_rotation(foot)
    return foot


def build_corner(collection, materials):
    root = add_root("Conveyor_Corner_90", "corner_90", collection)
    center = (1.0, -1.0)

    add_annular_prism("Cargo_Surface", center, 0.40, 1.60, 0.51, 0.60, materials["M_Belt_Scroll"], collection, root)
    add_annular_prism("Chassis_Inner", center, 0.20, 0.40, 0.26, 0.56, materials["M_Metal_Dark"], collection, root)
    add_annular_prism("Chassis_Outer", center, 1.60, 1.80, 0.26, 0.56, materials["M_Metal_Dark"], collection, root)
    add_annular_prism("Guard_Inner", center, 0.20, 0.28, 0.58, 0.86, materials["M_Metal_Worn"], collection, root)
    add_annular_prism("Guard_Outer", center, 1.72, 1.80, 0.58, 0.90, materials["M_Metal_Worn"], collection, root)
    add_annular_prism("Status_Light_Inner", center, 0.282, 0.30, 0.70, 0.76, materials["M_Status_Cyan"], collection, root, 16)
    add_annular_prism("Status_Light_Outer", center, 1.70, 1.718, 0.72, 0.78, materials["M_Status_Cyan"], collection, root, 16)
    add_annular_prism("Warning_Outer", center, 1.802, 1.83, 0.62, 0.74, materials["M_Warning_Accent"], collection, root, 12)

    for index in range(9):
        angle = math.pi - (math.pi * 0.5) * index / 8
        radial = Vector((math.cos(angle), math.sin(angle), 0.0))
        location = Vector((center[0], center[1], 0.49)) + radial * 1.0
        add_cylinder(f"Roller_{index:02d}", location, 0.075, 1.28, radial, materials["M_Metal_Worn"], collection, root)

    for index, angle in enumerate((math.pi, math.pi * 0.75, math.pi * 0.5)):
        add_corner_foot(f"Foot_Inner_{index:02d}", angle, 0.28, collection, root, materials["M_Metal_Dark"])
        add_corner_foot(f"Foot_Outer_{index:02d}", angle, 1.72, collection, root, materials["M_Metal_Dark"])

    for index, angle in enumerate((math.pi * 0.88, math.pi * 0.75, math.pi * 0.62)):
        radial = Vector((math.cos(angle), math.sin(angle), 0.0))
        location = Vector((center[0], center[1], BELT_TOP_Z + 0.011)) + radial * 1.0
        marker = add_box(f"Flow_Marker_{index:02d}", location, (0.34, 0.055, 0.018), materials["M_Status_Cyan"], collection, root, 0.006)
        marker.rotation_euler.z = angle - math.pi * 0.5

    animate_corner_flow_markers(root)
    socket_in = add_empty("Socket_In_Corner", (0.0, -1.0, BELT_TOP_Z), collection, root)
    socket_in["socket_role"] = "in"
    socket_in.rotation_euler.z = math.pi
    socket_out = add_empty("Socket_Out_Corner", (1.0, 0.0, BELT_TOP_Z), collection, root)
    socket_out["socket_role"] = "out"
    socket_out.rotation_euler.z = -math.pi * 0.5
    return root


def create_presentation(collection, straight_collection, corner_collection):
    placements = (
        ("Preview_Straight_A", straight_collection, (4.0, -2.0, 0.0), 0.0),
        ("Preview_Corner", corner_collection, (4.0, 0.0, 0.0), 0.0),
        ("Preview_Straight_B", straight_collection, (6.0, 0.0, 0.0), -math.pi * 0.5),
    )
    for name, source, location, rotation in placements:
        instance = bpy.data.objects.new(name, None)
        instance.instance_type = "COLLECTION"
        instance.instance_collection = source
        instance.location = location
        instance.rotation_euler.z = rotation
        collection.objects.link(instance)


def descendants(root):
    result = []
    stack = [root]
    while stack:
        obj = stack.pop()
        result.append(obj)
        stack.extend(obj.children)
    return result


def evaluated_triangle_count(root):
    dependency_graph = bpy.context.evaluated_depsgraph_get()
    triangles = 0
    for obj in descendants(root):
        if obj.type != "MESH":
            continue
        evaluated = obj.evaluated_get(dependency_graph)
        mesh = evaluated.to_mesh()
        mesh.calc_loop_triangles()
        triangles += len(mesh.loop_triangles)
        evaluated.to_mesh_clear()
    return triangles


def expected_sockets(module_type):
    if module_type == "straight":
        return {
            "in": (Vector((0.0, -1.0, BELT_TOP_Z)), math.pi),
            "out": (Vector((0.0, 1.0, BELT_TOP_Z)), 0.0),
        }
    return {
        "in": (Vector((0.0, -1.0, BELT_TOP_Z)), math.pi),
        "out": (Vector((1.0, 0.0, BELT_TOP_Z)), -math.pi * 0.5),
    }


def validate_socket_nodes(root, check_orientation=True):
    sockets = [obj for obj in descendants(root) if "socket_role" in obj]
    expectations = expected_sockets(root["module_type"])
    assert len(sockets) == 2, f"{root.name}: expected exactly two sockets"
    assert {socket["socket_role"] for socket in sockets} == set(expectations), f"{root.name}: invalid socket roles"
    for socket in sockets:
        expected_location, expected_rotation = expectations[socket["socket_role"]]
        assert socket.parent == root, f"{socket.name}: socket must be parented to module root"
        assert (socket.location - expected_location).length < 1e-6, f"{socket.name}: incorrect location"
        if check_orientation:
            rotation_delta = (socket.rotation_euler.z - expected_rotation + math.pi) % (math.pi * 2.0) - math.pi
            assert abs(rotation_delta) < 1e-6, f"{socket.name}: incorrect orientation"
        assert (socket.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{socket.name}: incorrect scale"


def validate_uv_area(obj):
    if not obj.get("annular_prism"):
        return
    mesh = obj.data
    mesh.calc_loop_triangles()
    uv_data = mesh.uv_layers.active.data
    for triangle in mesh.loop_triangles:
        uv0, uv1, uv2 = (Vector(uv_data[index].uv) for index in triangle.loops)
        signed_area = (uv1.x - uv0.x) * (uv2.y - uv0.y) - (uv1.y - uv0.y) * (uv2.x - uv0.x)
        assert abs(signed_area) > 1e-8, f"{obj.name}: zero-area UV triangle"


def animated_flow_objects(root):
    return [obj for obj in descendants(root) if obj.get("conveyor_tread") or obj.get("conveyor_flow_marker")]


def validate_tread_loop(root):
    flow_objects = animated_flow_objects(root)
    expected_count = STRAIGHT_TREAD_COUNT if root["module_type"] == "straight" else CORNER_FLOW_MARKER_COUNT
    assert len(flow_objects) == expected_count, f"{root.name}: incorrect animated flow object count"
    assert bpy.context.scene.render.fps == FPS, f"{root.name}: incorrect animation fps"
    assert bpy.context.scene.frame_start == 1, f"{root.name}: incorrect frame start"
    assert bpy.context.scene.frame_end == 1 + LOOP_FRAMES, f"{root.name}: incorrect frame end"

    first_positions = []
    last_positions = []
    for frame in range(1, 1 + LOOP_FRAMES + 1):
        bpy.context.scene.frame_set(frame)
        positions = []
        for tread in flow_objects:
            location = tread.matrix_world.translation
            positions.append(tuple(round(value, 5) for value in location))
            assert abs(location.x) <= TILE_SIZE * 0.5 + 0.02, f"{tread.name}: outside tile X at frame {frame}"
            assert -1.02 <= location.y <= 1.02, f"{tread.name}: outside tile Y at frame {frame}"
            assert 0.50 <= location.z <= 0.65, f"{tread.name}: outside tread Z range at frame {frame}"
            if frame == 1:
                first_positions.append(tuple(round(value, 5) for value in location))
            if frame == 1 + LOOP_FRAMES:
                last_positions.append(tuple(round(value, 5) for value in location))
    assert sorted(first_positions) == sorted(last_positions), f"{root.name}: tread loop seam mismatch"
    bpy.context.scene.frame_set(1)


def validate_module(root, triangle_limit):
    assert root.location.length < 1e-6, f"{root.name}: root must be at origin"
    assert (root.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{root.name}: root scale must be one"
    validate_socket_nodes(root)
    for obj in descendants(root):
        if obj.type == "MESH":
            assert (obj.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{obj.name}: unapplied scale"
            if not (obj.get("conveyor_tread") or obj.get("conveyor_flow_marker")):
                assert obj.rotation_euler.to_quaternion().angle < 1e-6, f"{obj.name}: unapplied rotation"
            assert len(obj.data.uv_layers) > 0, f"{obj.name}: missing UV map"
            validate_uv_area(obj)
    validate_tread_loop(root)
    triangles = evaluated_triangle_count(root)
    assert triangles <= triangle_limit, f"{root.name}: {triangles} triangles exceeds {triangle_limit}"
    return triangles


def export_module(root, filepath):
    bpy.ops.object.select_all(action="DESELECT")
    module_objects = descendants(root)
    for obj in module_objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root

    sockets = [obj for obj in bpy.data.objects if "socket_role" in obj]
    original_names = {obj: obj.name for obj in sockets}
    for index, socket in enumerate(sockets):
        socket.name = f"__Socket_Export_Temp_{index:02d}"
    for socket in module_objects:
        role = socket.get("socket_role")
        if role:
            socket.name = "Socket_In" if role == "in" else "Socket_Out"

    requested = {
        "filepath": str(filepath),
        "export_format": "GLB",
        "use_selection": True,
        "export_extras": True,
        "export_cameras": False,
        "export_lights": False,
        "export_animations": True,
        "export_animation_mode": "SCENE",
        "export_force_sampling": True,
        "export_apply": True,
        "export_yup": True,
    }
    supported = {property.identifier for property in bpy.ops.export_scene.gltf.get_rna_type().properties}
    missing_options = set(requested) - supported
    assert not missing_options, f"Blender glTF exporter is missing required options: {sorted(missing_options)}"
    kwargs = {key: value for key, value in requested.items() if key in supported}
    try:
        bpy.ops.export_scene.gltf(**kwargs)
    finally:
        for index, socket in enumerate(sockets):
            socket.name = f"__Socket_Restore_Temp_{index:02d}"
        for socket, original_name in original_names.items():
            socket.name = original_name


def verify_round_trip(filepath, expected_root, expected_module_type):
    before_objects = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    imported = [obj for obj in bpy.data.objects if obj not in before_objects]
    imported_actions = [action for action in bpy.data.actions if action not in before_actions]
    roots = [obj for obj in imported if obj.get("module_type") == expected_module_type]
    assert len(roots) == 1, f"{filepath.name}: expected one module root"
    root = roots[0]
    assert root.name.startswith(expected_root), f"{filepath.name}: incorrect root node"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    imported_names = {obj.name for obj in imported}
    assert "Socket_In" in imported_names and "Socket_Out" in imported_names, f"{filepath.name}: sockets missing after import"
    validate_socket_nodes(root, check_orientation=False)
    expected_materials = {
        "M_Metal_Dark",
        "M_Metal_Worn",
        "M_Belt_Scroll",
        "M_Status_Cyan",
        "M_Warning_Accent",
    }
    imported_materials = {slot.material.name.split(".")[0] for obj in imported if obj.type == "MESH" for slot in obj.material_slots if slot.material}
    assert imported_materials == expected_materials, f"{filepath.name}: material set changed after import"
    expected_flow_objects = STRAIGHT_TREAD_COUNT if expected_module_type == "straight" else CORNER_FLOW_MARKER_COUNT
    imported_flow_objects = [obj for obj in imported if obj.get("conveyor_tread") or obj.get("conveyor_flow_marker")]
    assert len(imported_flow_objects) == expected_flow_objects, f"{filepath.name}: animated flow object count changed after import"
    assert imported_actions, f"{filepath.name}: Belt_Loop animation missing after import"
    assert all(action.frame_range.y - action.frame_range.x >= LOOP_FRAMES - 0.01 for action in imported_actions), f"{filepath.name}: Belt_Loop duration is incorrect"
    for obj in imported:
        bpy.data.objects.remove(obj, do_unlink=True)
    for action in imported_actions:
        bpy.data.actions.remove(action)


def configure_scene():
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = 1 + LOOP_FRAMES
    scene.frame_set(1)
    scene.world.color = (0.008, 0.012, 0.018)


def build_module_scene(module_type):
    reset_scene()
    configure_scene()
    materials = create_materials()
    if module_type == "straight":
        collection = new_collection("10_CONVEYOR_STRAIGHT")
        root = build_straight(collection, materials)
        return root, STRAIGHT_BLEND, STRAIGHT_GLB, 3800, "Conveyor_Straight"
    collection = new_collection("20_CONVEYOR_CORNER_90")
    root = build_corner(collection, materials)
    return root, CORNER_BLEND, CORNER_GLB, 4700, "Conveyor_Corner_90"


def build_combined_scene():
    reset_scene()
    configure_scene()
    materials = create_materials()
    straight_collection = new_collection("10_CONVEYOR_STRAIGHT")
    corner_collection = new_collection("20_CONVEYOR_CORNER_90")
    presentation_collection = new_collection("90_PRESENTATION")
    straight_root = build_straight(straight_collection, materials)
    corner_root = build_corner(corner_collection, materials)
    create_presentation(presentation_collection, straight_collection, corner_collection)
    validate_module(straight_root, 3800)
    validate_module(corner_root, 4700)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))


def main():
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    for module_type in ("straight", "corner_90"):
        root, blend_path, glb_path, triangle_limit, root_name = build_module_scene(module_type)
        results[module_type] = validate_module(root, triangle_limit)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        export_module(root, glb_path)
        verify_round_trip(glb_path, root_name, module_type)

    build_combined_scene()

    print("CONVEYOR_BUILD_OK")
    print(f"straight_triangles={results['straight']}")
    print(f"corner_triangles={results['corner_90']}")
    print(f"kit_blend={BLEND_PATH}")
    print(f"straight_blend={STRAIGHT_BLEND}")
    print(f"corner_blend={CORNER_BLEND}")
    print(f"straight_glb={STRAIGHT_GLB}")
    print(f"corner_glb={CORNER_GLB}")


if __name__ == "__main__":
    main()
