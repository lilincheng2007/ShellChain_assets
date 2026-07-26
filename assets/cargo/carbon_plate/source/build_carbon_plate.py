"""碳化甲片（Carbon Plate）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 2 节掉落表：碳化甲片由重甲怪掉落（首只固定掉 2 份），
对应怪物残骸形态 —— 从重甲怪装甲上崩落的板件，经材料处理机
`碳化甲片 x1 -> 碳粉 x2` 磨粉，是破甲分支（硬化弹芯、耐热炮管）的原料。
本资产是传送带上的货物单元，同时肩负"敌人掉落残骸"的战场可读性。

造型：一块崩缺的重甲层压板 —— 金属基板 + 内缩的碳化陶瓷面层，
断面露出分层结构；碳化面上几道余烬裂纹仍在发光（与回收站 M_Heat_Core
同族橙色自发光）；左侧斜靠一小块崩落的同款碎甲，强化"崩落残骸"剪影。

布局约定：
- 底面位于本地 Z=0，游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可平稳落带。
- 水平跨度约 0.30m x 0.18m，远小于带宽 BELT_WIDTH=1.20m。

风格：industrial_military_cyberpunk —— 近黑碳化层 + 暗钛基板 + 橙红余烬。

运行方式：
    blender --background --python build_carbon_plate.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

# 货物整体约束（与传送带资产对齐，校验用）
BELT_WIDTH = 1.20
BELT_TOP_Z = 0.60           # 仅作元数据引用，网格底面在 Z=0
MAX_CARGO_HEIGHT = 0.25     # 传送带净空
TRIANGLE_LIMIT = 800

# 主板不规则七边形崩缺轮廓（俯视，米，逆时针）
PLATE_OUTLINE = [
    (-0.11, -0.06), (-0.04, -0.085), (0.05, -0.07), (0.11, -0.02),
    (0.085, 0.06), (0.0, 0.085), (-0.09, 0.05),
]
METAL_Z1 = 0.018            # 金属基板厚度
CARBON_Z1 = 0.030           # 碳化面层层顶（总厚 0.030）
CARBON_INSET = 0.92         # 碳化面层轮廓内缩比例，断面露出金属基板边缘

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "carbon_plate.blend"
GLB_PATH = EXPORT_DIR / "carbon_plate.glb"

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
# 材质（与货物/设施系列共享调色板，保证场景内视觉统一）
# ---------------------------------------------------------------------------


def set_principled(material, base_color, metallic, roughness, emission=None):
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
    if emission:
        color_input = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
        strength_input = bsdf.inputs.get("Emission Strength")
        if color_input:
            color_input.default_value = (*emission[0], 1.0)
        if strength_input:
            strength_input.default_value = emission[1]


def create_materials():
    definitions = {
        # 碳化陶瓷面层：近黑，微弱半金属光泽
        "M_Carbon_Char": ((0.035, 0.038, 0.042), 0.25, 0.75, None),
        # 装甲金属基板：暗钛，断面分层可读
        "M_Armor_Substrate": ((0.16, 0.17, 0.19), 0.85, 0.42, None),
        # 余烬裂纹：与回收站 M_Heat_Core 同族；压绿通道避免细长件过曝发粉
        "M_Ember_Crack": ((0.50, 0.08, 0.01), 0.10, 0.40, ((1.00, 0.20, 0.02), 3.0)),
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
    obj.empty_display_size = 0.10
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def mesh_spans(mesh):
    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    for vertex in mesh.vertices:
        for axis in range(3):
            mins[axis] = min(mins[axis], vertex.co[axis])
            maxs[axis] = max(maxs[axis], vertex.co[axis])
    return [max(maxs[axis] - mins[axis], 0.001) for axis in range(3)], mins


def project_uv_dominant_axis(mesh, uv_layer):
    """按各面法线主轴做平面投影 UV：纯色材质下无拉伸可见性，保证 UV 非退化。"""
    spans, mins = mesh_spans(mesh)
    for polygon in mesh.polygons:
        normal = polygon.normal
        axis = max((0, 1, 2), key=lambda a: abs(normal[a]))
        for loop_index in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            if axis == 2:
                uv = ((co.x - mins[0]) / spans[0], (co.y - mins[1]) / spans[1])
            elif axis == 1:
                uv = ((co.x - mins[0]) / spans[0], (co.z - mins[2]) / spans[2])
            else:
                uv = ((co.y - mins[1]) / spans[1], (co.z - mins[2]) / spans[2])
            uv_layer.data[loop_index].uv = uv


def add_uv(mesh):
    uv_layer = mesh.uv_layers.new(name="UVMap")
    project_uv_dominant_axis(mesh, uv_layer)


def add_plate_layer(name, outline, z0, z1, material, collection, parent, bevel=0.0):
    """挤出一层不规则轮廓的板件：底面 z0、顶面 z1。"""
    count = len(outline)
    vertices = [(x, y, z0) for x, y in outline] + [(x, y, z1) for x, y in outline]
    faces = [tuple(reversed(range(count))), tuple(range(count, count * 2))]
    for index in range(count):
        nxt = (index + 1) % count
        faces.append((index, nxt, count + nxt, count + index))
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = parent
    mesh.materials.append(material)
    add_uv(mesh)
    if bevel:
        add_bevel(obj, min(bevel, (z1 - z0) * 0.3))
    return obj


def add_ember_crack(name, location, length, width, angle_deg, material, collection, parent):
    """碳化面上的一道余烬裂纹：细长方条，旋转烘入网格（不留未应用旋转）。"""
    bpy.ops.mesh.primitive_cube_add(location=location, rotation=(0.0, 0.0, math.radians(angle_deg)))
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = (length, width, 0.003)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    add_uv(obj.data)
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("CarbonPlate", (0.0, 0.0, 0.0), collection)
    root.empty_display_size = 0.14
    root["module_type"] = "cargo_item"
    root["item_id"] = "carbon_plate"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    return root


def build_plate(collection, materials):
    root = add_root(collection)
    carbon = materials["M_Carbon_Char"]
    substrate = materials["M_Armor_Substrate"]
    ember = materials["M_Ember_Crack"]

    # 主板：金属基板 + 内缩碳化面层，断面分层可读；底面 Z=0
    add_plate_layer("Plate_Substrate", PLATE_OUTLINE, 0.0, METAL_Z1, substrate, collection, root, bevel=0.0025)
    carbon_outline = [(x * CARBON_INSET, y * CARBON_INSET) for x, y in PLATE_OUTLINE]
    add_plate_layer("Plate_Carbon", carbon_outline, METAL_Z1, CARBON_Z1, carbon, collection, root, bevel=0.0025)

    # 碳化面上的余烬裂纹：方向错落、长度不一，读作击穿后的余热
    add_ember_crack("Ember_Crack_0", (0.010, 0.012, CARBON_Z1 + 0.0015), 0.105, 0.007, 18.0, ember, collection, root)
    add_ember_crack("Ember_Crack_1", (0.028, -0.020, CARBON_Z1 + 0.0015), 0.072, 0.006, -32.0, ember, collection, root)
    add_ember_crack("Ember_Crack_2", (-0.038, 0.006, CARBON_Z1 + 0.0015), 0.058, 0.005, 74.0, ember, collection, root)

    # 左侧斜靠的小块崩落碎甲：同款双层结构，倾斜烘入网格后落地
    shard_outline = [(x * 0.45, y * 0.45) for x, y in PLATE_OUTLINE]
    shard_sub = add_plate_layer("Shard_Substrate", shard_outline, 0.0, 0.010, substrate, collection, root, bevel=0.002)
    shard_carbon_outline = [(x * CARBON_INSET, y * CARBON_INSET) for x, y in shard_outline]
    shard_carbon = add_plate_layer("Shard_Carbon", shard_carbon_outline, 0.010, 0.018, carbon, collection, root, bevel=0.002)
    lean = (math.radians(8.0), math.radians(-62.0), math.radians(20.0))
    for index, obj in enumerate((shard_sub, shard_carbon)):
        obj.rotation_euler = lean
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
        min_z = min(vertex.co.z for vertex in obj.data.vertices)
        obj.location = (-0.145, 0.012, -min_z)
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
    assert max_z <= MAX_CARGO_HEIGHT, f"{root.name}: cargo too tall for conveyor clearance: {max_z:.3f}m"
    return min_z, max_x, max_y, max_z


def validate_module(root):
    assert root.location.length < 1e-6, f"{root.name}: root must be at origin"
    assert (root.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{root.name}: root scale must be one"
    for obj in descendants(root):
        if obj.type == "MESH":
            assert (obj.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{obj.name}: unapplied scale"
            assert obj.rotation_euler.to_quaternion().angle < 1e-6, f"{obj.name}: unapplied rotation"
            assert len(obj.data.uv_layers) > 0, f"{obj.name}: missing UV map"
    min_z, max_x, max_y, max_z = validate_cargo_bounds(root)
    triangles = evaluated_triangle_count(root)
    assert triangles <= TRIANGLE_LIMIT, f"{root.name}: {triangles} triangles exceeds {TRIANGLE_LIMIT}"
    return triangles, max_x, max_y, max_z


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
    assert root.name.startswith("CarbonPlate"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "carbon_plate", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Carbon_Char", "M_Armor_Substrate", "M_Ember_Crack"}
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

    cargo_collection = new_collection("10_CARGO_CARBON_PLATE")
    root = build_plate(cargo_collection, materials)

    triangles, max_x, max_y, max_z = validate_module(root)
    root["size_x_m"] = round(max_x * 2.0, 4)
    root["size_y_m"] = round(max_y * 2.0, 4)
    root["size_z_m"] = round(max_z, 4)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("CARBON_PLATE_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
