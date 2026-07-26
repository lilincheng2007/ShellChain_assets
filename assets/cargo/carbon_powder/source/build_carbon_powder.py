"""碳粉（Carbon Powder）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 3 节半成品表：`碳化甲片 ×1 -> 碳粉 ×2`（材料处理机）。
碳粉用于硬化弹芯（破甲分支）与燃烧剂，是第三波解锁的关键半成品。
本资产是传送带上的货物单元：粉料无法裸放，故作单件敞口料箱 ——
深色钢箱体 + 箱内黑色碳粉堆；底面位于本地 Z=0，
游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可落带。

风格：industrial_military_cyberpunk —— 深色钢箱 + 哑光黑粉。

运行方式：
    blender --background --python build_carbon_powder.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

# 料箱尺寸（米）
BIN_SIZE = 0.072          # 箱体外轮廓（正方形）
BIN_WALL = 0.006          # 壁厚
BIN_BASE = 0.006          # 底板厚
BIN_HEIGHT = 0.022        # 箱壁顶面
# 碳粉堆（压扁的 ico 球）
HEAP_RADII = (0.030, 0.026, 0.013)
HEAP_Z = 0.020            # 粉堆中心高度
TRIANGLE_LIMIT = 1000
BELT_WIDTH = 1.20         # 与传送带资产 BELT_WIDTH 对齐，校验用
BELT_TOP_Z = 0.60         # 仅作元数据引用，网格底面在 Z=0

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "carbon_powder.blend"
GLB_PATH = EXPORT_DIR / "carbon_powder.glb"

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
        "M_Bin_Dark": ((0.115, 0.135, 0.150), 0.82, 0.56),
        # 哑光碳粉：近黑、非金属、全粗糙
        "M_Carbon_Black": ((0.030, 0.030, 0.035), 0.0, 0.95),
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


def add_box(name, location, dimensions, material, collection, parent, bevel=0.003):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    if bevel:
        add_bevel(obj, min(bevel, min(dimensions) * 0.22))
    return obj


def add_powder_heap(name, material, collection, parent):
    """碳粉堆：三轴不等压扁的 ico 球，自然的粉料丘形。"""
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0, location=(0.0, 0.0, HEAP_Z))
    obj = bpy.context.object
    obj.name = name
    obj.scale = HEAP_RADII
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("CarbonPowder", (0.0, 0.0, 0.0), collection)
    root["module_type"] = "cargo_item"
    root["item_id"] = "carbon_powder"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    root["size_x_m"] = BIN_SIZE
    root["size_y_m"] = BIN_SIZE
    root["size_z_m"] = HEAP_Z + HEAP_RADII[2]
    return root


def build_carbon_powder(collection, materials):
    root = add_root(collection)
    bin_steel = materials["M_Bin_Dark"]
    half = BIN_SIZE * 0.5
    wall_inner = half - BIN_WALL * 0.5
    # 底板 + 四壁（敞口）
    add_box("Bin_Base", (0.0, 0.0, BIN_BASE * 0.5), (BIN_SIZE, BIN_SIZE, BIN_BASE), bin_steel, collection, root)
    wall_height = BIN_HEIGHT - BIN_BASE
    wall_center_z = BIN_BASE + wall_height * 0.5
    add_box("Bin_Wall_S", (0.0, -wall_inner, wall_center_z), (BIN_SIZE, BIN_WALL, wall_height), bin_steel, collection, root)
    add_box("Bin_Wall_N", (0.0, wall_inner, wall_center_z), (BIN_SIZE, BIN_WALL, wall_height), bin_steel, collection, root)
    add_box("Bin_Wall_W", (-wall_inner, 0.0, wall_center_z), (BIN_WALL, BIN_SIZE - BIN_WALL * 2.0, wall_height), bin_steel, collection, root)
    add_box("Bin_Wall_E", (wall_inner, 0.0, wall_center_z), (BIN_WALL, BIN_SIZE - BIN_WALL * 2.0, wall_height), bin_steel, collection, root)
    # 碳粉堆（高出箱沿，顶视可见）
    add_powder_heap("Carbon_Heap", materials["M_Carbon_Black"], collection, root)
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
    assert root.name.startswith("CarbonPowder"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "carbon_powder", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Bin_Dark", "M_Carbon_Black"}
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

    cargo_collection = new_collection("10_CARGO_CARBON_POWDER")
    root = build_carbon_powder(cargo_collection, materials)

    triangles, max_z = validate_module(root)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("CARBON_POWDER_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
