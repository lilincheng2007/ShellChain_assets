"""导能线束（Power Harness）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 2 节掉落表：导能线束由迅捷怪、工程怪必掉，
对应怪物残骸形态 —— 一截从敌体内拆出的线束组件，经材料处理机
`导能线束 x1 -> 导线 x3` 拆解为导线，是自动化分支的原料。
本资产是传送带上的货物单元，同时肩负"敌人掉落残骸"的战场可读性。

造型：枪金属连接器外壳 + 三根蛇形电缆（两粗一细）+ 一根撕断的电缆
露出铜芯，外壳顶部一条青色导能发光条 —— 与回收站 M_Status_Cyan 同族，
在深色皮带面上一眼可辨"这是带能量的自动化残骸"。

布局约定：
- 底面位于本地 Z=0，游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可平稳落带。
- 水平跨度约 0.29m x 0.13m，远小于带宽 BELT_WIDTH=1.20m。

风格：industrial_military_cyberpunk —— 深色橡胶护套 + 枪金属 + 青光自发光。

运行方式：
    blender --background --python build_power_harness.py
"""

from pathlib import Path

import bpy
from mathutils import Vector

# 货物整体约束（与传送带资产对齐，校验用）
BELT_WIDTH = 1.20
BELT_TOP_Z = 0.60           # 仅作元数据引用，网格底面在 Z=0
MAX_CARGO_HEIGHT = 0.25     # 传送带净空
TRIANGLE_LIMIT = 800

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "power_harness.blend"
GLB_PATH = EXPORT_DIR / "power_harness.glb"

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
        # 连接器枪金属外壳：与回收站 M_Metal_Worn 同族
        "M_Harness_Shell": ((0.255, 0.285, 0.300), 0.85, 0.40, None),
        # 电缆橡胶护套：近黑深蓝
        "M_Cable_Jacket": ((0.055, 0.065, 0.085), 0.0, 0.90, None),
        # 撕断处露铜：与导线资产 M_Wire_Copper 一致
        "M_Wire_Copper": ((0.55, 0.28, 0.10), 0.95, 0.28, None),
        # 导能发光条：与回收站 M_Status_Cyan 同配色
        "M_Energy_Cyan": ((0.00, 0.22, 0.28), 0.15, 0.30, ((0.00, 0.85, 1.00), 7.0)),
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


def smooth_mesh(mesh):
    for polygon in mesh.polygons:
        polygon.use_smooth = True


def add_box(name, location, dimensions, material, collection, parent, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    add_uv(obj.data)
    if bevel:
        add_bevel(obj, min(bevel, min(dimensions) * 0.22))
    return obj


def add_cable(name, points, radius, material, collection, parent):
    """一根蛇形电缆：POLY 样条 + 圆形倒角，转网格后平滑着色；z 坐标即贴地高度。"""
    curve_data = bpy.data.curves.new(f"{name}_Curve", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = radius
    curve_data.bevel_resolution = 1
    curve_data.use_fill_caps = True
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for spline_point, co in zip(spline.points, points):
        spline_point.co = (*co, 1.0)
    obj = bpy.data.objects.new(name, curve_data)
    collection.objects.link(obj)
    obj.parent = parent
    curve_data.materials.append(material)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")
    smooth_mesh(obj.data)
    add_uv(obj.data)
    return obj


def add_copper_fray(name, location, radius, material, collection, parent):
    """撕断电缆端部露出的铜芯团：小 ico 球，平滑着色读作绞线断头。"""
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=radius, location=location)
    obj = bpy.context.object
    obj.name = name
    move_to_collection(obj, collection)
    obj.parent = parent
    obj.data.materials.append(material)
    smooth_mesh(obj.data)
    add_uv(obj.data)
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("PowerHarness", (0.0, 0.0, 0.0), collection)
    root.empty_display_size = 0.14
    root["module_type"] = "cargo_item"
    root["item_id"] = "power_harness"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    return root


def build_harness(collection, materials):
    root = add_root(collection)
    shell = materials["M_Harness_Shell"]
    jacket = materials["M_Cable_Jacket"]
    copper = materials["M_Wire_Copper"]
    energy = materials["M_Energy_Cyan"]

    # 连接器外壳：底面 Z=0 的方壳 + 出线颈 + 顶部加强筋
    add_box("Connector_Shell", (-0.08, 0.0, 0.025), (0.10, 0.07, 0.05), shell, collection, root, bevel=0.002)
    add_box("Connector_Neck", (-0.015, 0.0, 0.016), (0.03, 0.056, 0.032), shell, collection, root, bevel=0.002)
    add_box("Connector_Rib", (-0.08, 0.0, 0.053), (0.06, 0.05, 0.006), shell, collection, root, bevel=0.002)
    # 顶部导能发光条：残骸"仍带能量"的核心识别点
    add_box("Energy_Strip", (-0.08, 0.0, 0.058), (0.07, 0.014, 0.004), energy, collection, root)

    # 电缆 A：主 trunk，S 形甩向右前方
    add_cable(
        "Cable_A",
        [
            (0.0, 0.010, 0.012), (0.02, 0.028, 0.012), (0.05, 0.036, 0.012),
            (0.08, 0.030, 0.012), (0.11, 0.010, 0.012), (0.135, -0.012, 0.012),
            (0.150, -0.006, 0.012),
        ],
        0.012, jacket, collection, root,
    )
    # 电缆 B：次缆，向后下方甩出
    add_cable(
        "Cable_B",
        [
            (0.0, -0.012, 0.010), (0.025, -0.030, 0.010), (0.055, -0.048, 0.010),
            (0.090, -0.052, 0.010), (0.115, -0.038, 0.010),
        ],
        0.010, jacket, collection, root,
    )
    # 电缆 C：细缆，沿 +X 直出被撕断，断头朝向前方，端部露铜芯
    add_cable(
        "Cable_C",
        [
            (0.0, -0.002, 0.008), (0.018, -0.010, 0.008), (0.038, -0.012, 0.008),
            (0.055, -0.008, 0.008),
        ],
        0.008, jacket, collection, root,
    )
    add_copper_fray("Copper_Fray_0", (0.060, -0.008, 0.007), 0.0070, copper, collection, root)
    add_copper_fray("Copper_Fray_1", (0.066, -0.009, 0.0055), 0.0055, copper, collection, root)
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
    assert root.name.startswith("PowerHarness"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "power_harness", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Harness_Shell", "M_Cable_Jacket", "M_Wire_Copper", "M_Energy_Cyan"}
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

    cargo_collection = new_collection("10_CARGO_POWER_HARNESS")
    root = build_harness(cargo_collection, materials)

    triangles, max_x, max_y, max_z = validate_module(root)
    root["size_x_m"] = round(max_x * 2.0, 4)
    root["size_y_m"] = round(max_y * 2.0, 4)
    root["size_z_m"] = round(max_z, 4)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("POWER_HARNESS_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
