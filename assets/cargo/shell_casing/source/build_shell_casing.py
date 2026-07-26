"""弹壳（Shell Casing）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 3 节半成品表：`钢锭 ×1 -> 弹壳 ×4`（机械加工台），
弹壳是所有实体弹药（标准钢芯弹/燃烧弹/破甲弹/子母弹）的外壳。
本资产是传送带上的货物单元：单支弹壳直立居中，
底面位于本地 Z=0，游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可落带。

造型：经典瓶口弹壳 —— 底缘凸圈、直筒壳体、肩部收口、壳口内唇（空心可见），
由车削轮廓（旋绕 12 段）生成，轮廓自带倒角环，全局平滑着色。

风格：industrial_military_cyberpunk —— 高金属度机加钢。

运行方式：
    blender --background --python build_shell_casing.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

# 单支弹壳尺寸（米）
CASING_RADIUS = 0.016
CASING_HEIGHT = 0.048
SEGMENTS = 12
TRIANGLE_LIMIT = 600
BELT_WIDTH = 1.20          # 与传送带资产 BELT_WIDTH 对齐，校验用
BELT_TOP_Z = 0.60          # 仅作元数据引用，网格底面在 Z=0

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "shell_casing.blend"
GLB_PATH = EXPORT_DIR / "shell_casing.glb"

# 车削轮廓 (半径, 高度)：底面中心极点开始，沿外壁上行，越过壳口，沿内壁下行，
# 止于壳内底中心极点。相邻环之间的台阶即倒角。
PROFILE = [
    (0.0000, 0.0000),   # 底面中心极点
    (0.0110, 0.0000),   # 底面
    (0.0148, 0.0000),   # 底缘下沿
    (0.0160, 0.0012),   # 底缘下倒角
    (0.0160, 0.0036),   # 底缘外壁
    (0.0140, 0.0048),   # 底缘到壳体倒角
    (0.0130, 0.0060),   # 壳体根部
    (0.0130, 0.0340),   # 壳体直壁
    (0.0122, 0.0400),   # 肩部收口
    (0.0114, 0.0440),   # 颈部
    (0.0114, 0.0468),   # 壳口外壁
    (0.0106, 0.0480),   # 壳口外唇倒角
    (0.0094, 0.0480),   # 壳口内唇
    (0.0094, 0.0100),   # 壳内壁
    (0.0000, 0.0100),   # 壳内底中心极点
]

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
# 材质（与回收站/钢锭共享调色板方向，保证场景内视觉统一）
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
        # 机加钢壳体：比钢锭略暗，避免传送带上与钢锭混淆
        "M_Casing_Steel": ((0.50, 0.54, 0.58), 0.95, 0.30),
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


def add_empty(name, location, collection, parent=None, display="PLAIN_AXES"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = 0.05
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def unwrap_casing(mesh, uv_layer):
    """平顶面做平面投影，回转壁做柱面展开，保证 UV 非退化。"""
    diameter = CASING_RADIUS * 2.0
    for polygon in mesh.polygons:
        planar = abs(polygon.normal.z) > 0.5
        for loop_index in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            if planar:
                uv = (co.x / diameter + 0.5, co.y / diameter + 0.5)
            else:
                uv = (math.atan2(co.y, co.x) / (math.pi * 2.0) + 0.5, co.z / CASING_HEIGHT)
            uv_layer.data[loop_index].uv = uv


def add_casing(name, location, material, collection, parent):
    """车削轮廓生成空心弹壳：首尾为极点（三角扇），中间为四边环带。"""
    vertices = [(0.0, 0.0, PROFILE[0][1])]
    rings = []
    for radius, z in PROFILE[1:-1]:
        ring = []
        for index in range(SEGMENTS):
            angle = math.pi * 2.0 * index / SEGMENTS
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), z))
            ring.append(len(vertices) - 1)
        rings.append(ring)
    top_pole = len(vertices)
    vertices.append((0.0, 0.0, PROFILE[-1][1]))

    faces = []
    first = rings[0]
    for index in range(SEGMENTS):
        faces.append((0, first[(index + 1) % SEGMENTS], first[index]))
    for lower, upper in zip(rings, rings[1:]):
        for index in range(SEGMENTS):
            ni = (index + 1) % SEGMENTS
            faces.append((lower[index], lower[ni], upper[ni], upper[index]))
    last = rings[-1]
    for index in range(SEGMENTS):
        faces.append((last[index], last[(index + 1) % SEGMENTS], top_pole))

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    unwrap_casing(mesh, uv_layer)
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    obj.data.materials.append(material)
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("ShellCasing", (0.0, 0.0, 0.0), collection)
    root["module_type"] = "cargo_item"
    root["item_id"] = "shell_casing"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    root["size_x_m"] = CASING_RADIUS * 2.0
    root["size_y_m"] = CASING_RADIUS * 2.0
    root["size_z_m"] = CASING_HEIGHT
    return root


def build_casing(collection, materials):
    root = add_root(collection)
    add_casing("Casing", (0.0, 0.0, 0.0), materials["M_Casing_Steel"], collection, root)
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
    assert root.name.startswith("ShellCasing"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "shell_casing", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Casing_Steel"}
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

    cargo_collection = new_collection("10_CARGO_SHELL_CASING")
    root = build_casing(cargo_collection, materials)

    triangles, max_z = validate_module(root)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("SHELL_CASING_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
