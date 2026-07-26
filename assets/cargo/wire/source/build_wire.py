"""导线（Wire）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 3 节半成品表：`导能线束 ×1 -> 导线 ×3`（材料处理机）。
导线用于简易控制器、装填器与物流设备，是自动化分支的基础半成品。
本资产是传送带上的货物单元：单件立式线轴 —— 深色钢法兰 + 轴筒 + 铜线绕组，
剪影即"导线"的图标化表达；底面位于本地 Z=0，
游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可落带。

风格：industrial_military_cyberpunk —— 深色钢结构 + 亮铜导线。

运行方式：
    blender --background --python build_wire.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

# 线轴尺寸（米）
FLANGE_RADIUS = 0.032
FLANGE_THICKNESS = 0.006
BARREL_RADIUS = 0.016
BARREL_TOP_Z = 0.062      # 轴筒顶面（上法兰底面），加高以容纳 8 层绕组
WIRE_RADIUS = 0.0035      # 铜线截面半径
WIRE_TURNS = 8            # 绕组层数
CYLINDER_SEGMENTS = 16
TORUS_MAJOR_SEGMENTS = 20
TORUS_MINOR_SEGMENTS = 6
TRIANGLE_LIMIT = 2600
BELT_WIDTH = 1.20         # 与传送带资产 BELT_WIDTH 对齐，校验用
BELT_TOP_Z = 0.60         # 仅作元数据引用，网格底面在 Z=0

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "wire.blend"
GLB_PATH = EXPORT_DIR / "wire.glb"

# ---------------------------------------------------------------------------
# 场景与集合工具
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# 材质（与货物系列共享调色板方向，保证场景内视觉统一）
# ---------------------------------------------------------------------------


def set_principled(material, base_color, metallic, roughness):
    material.use_nodes = True
    nodes = material.node_tree.nodes
    bsdf = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    output = next((node for node in nodes if node.type == "OUTPUT_MATERIAL"), None)
    if output is None:
        output = nodes.new("ShaderNodeOutputMaterial")
    if not output.inputs["Surface"].is_linked:
        material.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness


def create_materials():
    definitions = {
        # 与设施共享的深色结构钢
        "M_Spool_Dark": ((0.115, 0.135, 0.150), 0.82, 0.56),
        # 亮铜导线
        "M_Wire_Copper": ((0.55, 0.28, 0.10), 0.95, 0.28),
    }
    materials = {}
    for name, values in definitions.items():
        material = bpy.data.materials.new(name)
        set_principled(material, *values)
        materials[name] = material
    return materials


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------


def add_bevel(obj, width, segments=2):
    modifier = obj.modifiers.new("Edge_Bevel", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = "ANGLE"


def add_empty(name, location, collection, parent=None, display="PLAIN_AXES"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = 0.05
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def smooth_mesh(obj):
    for polygon in obj.data.polygons:
        polygon.use_smooth = True


def add_cylinder(name, location, radius, depth, material, collection, parent, vertices=CYLINDER_SEGMENTS):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    smooth_mesh(obj)
    add_bevel(obj, min(0.0025, depth * 0.2), 2)
    return obj


def add_wire_turn(name, z, material, collection, parent):
    """一圈铜线绕组：环体贴合轴筒外壁。"""
    major = BARREL_RADIUS + WIRE_RADIUS
    bpy.ops.mesh.primitive_torus_add(
        major_radius=major,
        minor_radius=WIRE_RADIUS,
        major_segments=TORUS_MAJOR_SEGMENTS,
        minor_segments=TORUS_MINOR_SEGMENTS,
        location=(0.0, 0.0, z),
    )
    obj = bpy.context.object
    obj.name = name
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    smooth_mesh(obj)
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("WireSpool", (0.0, 0.0, 0.0), collection)
    root["module_type"] = "cargo_item"
    root["item_id"] = "wire"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    root["size_x_m"] = FLANGE_RADIUS * 2.0
    root["size_y_m"] = FLANGE_RADIUS * 2.0
    root["size_z_m"] = BARREL_TOP_Z + FLANGE_THICKNESS
    return root


def build_wire_spool(collection, materials):
    root = add_root(collection)
    spool = materials["M_Spool_Dark"]
    copper = materials["M_Wire_Copper"]
    # 下法兰（底面 Z=0）+ 轴筒 + 上法兰
    add_cylinder("Flange_Bottom", (0.0, 0.0, FLANGE_THICKNESS * 0.5), FLANGE_RADIUS, FLANGE_THICKNESS, spool, collection, root)
    add_cylinder("Barrel", (0.0, 0.0, (FLANGE_THICKNESS + BARREL_TOP_Z) * 0.5), BARREL_RADIUS, BARREL_TOP_Z - FLANGE_THICKNESS, spool, collection, root)
    add_cylinder("Flange_Top", (0.0, 0.0, BARREL_TOP_Z + FLANGE_THICKNESS * 0.5), FLANGE_RADIUS, FLANGE_THICKNESS, spool, collection, root)
    # 铜线绕组：均匀分布在两法兰之间
    span = BARREL_TOP_Z - FLANGE_THICKNESS - WIRE_RADIUS * 2.0
    for index in range(WIRE_TURNS):
        z = FLANGE_THICKNESS + WIRE_RADIUS + span * index / max(WIRE_TURNS - 1, 1)
        add_wire_turn(f"Wire_Turn_{index}", z, copper, collection, root)
    return root


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------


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


def validate_cargo_bounds(root):
    """底面贴 Z=0、水平尺寸落在带宽内，确保可平稳放上传送带。"""
    dependency_graph = bpy.context.evaluated_depsgraph_get()
    min_z = float("inf")
    max_z = 0.0
    max_x = 0.0
    max_y = 0.0
    for obj in descendants(root):
        if obj.type != "MESH":
            continue
        evaluated = obj.evaluated_get(dependency_graph)
        for corner in evaluated.bound_box:
            world = evaluated.matrix_world @ Vector(corner)
            min_z = min(min_z, world.z)
            max_z = max(max_z, world.z)
            max_x = max(max_x, abs(world.x))
            max_y = max(max_y, abs(world.y))
    assert abs(min_z) <= 1e-3, f"{root.name}: cargo base must sit at Z=0, got {min_z:.4f}"
    assert max_x * 2.0 <= BELT_WIDTH, f"{root.name}: X span {max_x * 2.0:.3f}m exceeds belt width"
    assert max_y * 2.0 <= BELT_WIDTH, f"{root.name}: Y span {max_y * 2.0:.3f}m exceeds belt width"
    assert max_z <= 0.25, f"{root.name}: cargo too tall for conveyor clearance: {max_z:.3f}m"
    return max_z


def validate_module(root):
    assert root.location.length < 1e-6, f"{root.name}: root must be at origin"
    assert (root.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{root.name}: root scale must be one"
    for obj in descendants(root):
        if obj.type == "MESH":
            assert (obj.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{obj.name}: unapplied scale"
            assert obj.rotation_euler.to_quaternion().angle < 1e-6, f"{obj.name}: unapplied rotation"
            assert len(obj.data.uv_layers) > 0, f"{obj.name}: missing UV map"
    max_z = validate_cargo_bounds(root)
    triangles = evaluated_triangle_count(root)
    assert triangles <= TRIANGLE_LIMIT, f"{root.name}: {triangles} triangles exceeds {TRIANGLE_LIMIT}"
    return triangles, max_z


# ---------------------------------------------------------------------------
# 导出与回环验证
# ---------------------------------------------------------------------------


def export_module(root, filepath):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in descendants(root):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    requested = {
        "filepath": str(filepath),
        "export_format": "GLB",
        "use_selection": True,
        "export_extras": True,
        "export_cameras": False,
        "export_lights": False,
        "export_animations": False,
        "export_apply": True,
        "export_yup": True,
    }
    supported = {prop.identifier for prop in bpy.ops.export_scene.gltf.get_rna_type().properties}
    missing = set(requested) - supported
    if missing:
        print(f"WARNING: glTF exporter options not supported, skipped: {sorted(missing)}")
    kwargs = {key: value for key, value in requested.items() if key in supported}
    bpy.ops.export_scene.gltf(**kwargs)


def verify_round_trip(filepath):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    imported = [obj for obj in bpy.data.objects if obj not in before]
    roots = [obj for obj in imported if obj.get("module_type") == "cargo_item"]
    assert len(roots) == 1, f"{filepath.name}: expected one cargo root"
    root = roots[0]
    assert root.name.startswith("WireSpool"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "wire", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Spool_Dark", "M_Wire_Copper"}
    imported_materials = {
        slot.material.name.split(".")[0]
        for obj in imported if obj.type == "MESH"
        for slot in obj.material_slots if slot.material
    }
    assert imported_materials == expected_materials, f"{filepath.name}: material mismatch {sorted(imported_materials)}"
    for obj in imported:
        bpy.data.objects.remove(obj, do_unlink=True)


def configure_scene():
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine
            break
        except TypeError:
            continue
    scene.world.color = (0.008, 0.012, 0.018)


def main():
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    reset_scene()
    configure_scene()
    materials = create_materials()

    cargo_collection = new_collection("10_CARGO_WIRE")
    root = build_wire_spool(cargo_collection, materials)

    triangles, max_z = validate_module(root)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("WIRE_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
