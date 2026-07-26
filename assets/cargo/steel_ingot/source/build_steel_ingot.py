"""钢锭（Steel Ingot）程序化资产构建脚本。

设计依据《弹链》v0.3 规格：钢锭是回收站配方一（铁质残骸 x2 -> 钢锭 x1）
产出的基础中间产物，经传送带输往机械加工设施。本资产是传送带上的货物单元。

布局约定：
- 底面位于本地 Z=0，游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可平稳落带。
- 水平尺寸 0.26m x 0.15m，远小于带宽 BELT_WIDTH=1.20m，可与传送带护栏、
  分流器无碰撞通过。
- 造型为经典梯形铸锭（下宽上窄），顶部深色铸造面表现冷凝收缩纹理，
  在深色皮带面上具有高可读性。

风格：industrial_military_cyberpunk —— 高金属度亮钢 + 粗糙铸造面。

运行方式：
    blender --background --python build_steel_ingot.py
"""

from pathlib import Path

import bpy
from mathutils import Vector

# 锭体尺寸（米）
BOTTOM_X = 0.26
BOTTOM_Y = 0.15
TOP_X = 0.20
TOP_Y = 0.104
HEIGHT = 0.10
BEVEL_WIDTH = 0.012
TRIANGLE_LIMIT = 800
BELT_WIDTH = 1.20       # 与传送带资产 BELT_WIDTH 对齐，校验用
BELT_TOP_Z = 0.60       # 仅作元数据引用，网格底面在 Z=0

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "steel_ingot.blend"
GLB_PATH = EXPORT_DIR / "steel_ingot.glb"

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
# 材质（与传送带/回收站共享调色板，保证场景内视觉统一）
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
        # 与回收站 M_Ingot_Bright 一致：亮钢锭体
        "M_Ingot_Bright": ((0.62, 0.66, 0.70), 0.95, 0.25),
        # 铸造冷凝面：更暗更粗糙，顶视可读性
        "M_Ingot_Cast": ((0.36, 0.40, 0.44), 0.85, 0.55),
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


def add_bevel(obj, width=BEVEL_WIDTH, segments=2):
    modifier = obj.modifiers.new("Edge_Bevel", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = "ANGLE"


def add_box(name, location, dimensions, material, collection, parent, bevel=BEVEL_WIDTH):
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


def add_empty(name, location, collection, parent=None, display="PLAIN_AXES"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = 0.10
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def project_uv_dominant_axis(mesh, uv_layer):
    """按各面法线主轴做平面投影 UV：纯色材质下无拉伸可见性，保证 UV 非退化。"""
    spans = {
        "x": max(BOTTOM_X, 0.001),
        "y": max(BOTTOM_Y, 0.001),
        "z": max(HEIGHT, 0.001),
    }
    for polygon in mesh.polygons:
        normal = polygon.normal
        axis = max(("x", "y", "z"), key=lambda a: abs(getattr(normal, a)))
        for loop_index in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            if axis == "z":
                uv = ((co.x + BOTTOM_X * 0.5) / spans["x"], (co.y + BOTTOM_Y * 0.5) / spans["y"])
            elif axis == "y":
                uv = ((co.x + BOTTOM_X * 0.5) / spans["x"], co.z / spans["z"])
            else:
                uv = ((co.y + BOTTOM_Y * 0.5) / spans["y"], co.z / spans["z"])
            uv_layer.data[loop_index].uv = uv


def add_ingot_body(name, material, collection, parent):
    """梯形铸锭实体：底面 8 顶点截锥，底面在 Z=0。"""
    hx0, hy0 = BOTTOM_X * 0.5, BOTTOM_Y * 0.5
    hx1, hy1 = TOP_X * 0.5, TOP_Y * 0.5
    vertices = [
        (-hx0, -hy0, 0.0), (hx0, -hy0, 0.0), (hx0, hy0, 0.0), (-hx0, hy0, 0.0),
        (-hx1, -hy1, HEIGHT), (hx1, -hy1, HEIGHT), (hx1, hy1, HEIGHT), (-hx1, hy1, HEIGHT),
    ]
    faces = [
        (3, 2, 1, 0),           # 底面（-Z）
        (4, 5, 6, 7),           # 顶面（+Z）
        (0, 1, 5, 4),           # -Y 侧
        (1, 2, 6, 5),           # +X 侧
        (2, 3, 7, 6),           # +Y 侧
        (3, 0, 4, 7),           # -X 侧
    ]
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    project_uv_dominant_axis(mesh, uv_layer)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = parent
    obj.data.materials.append(material)
    add_bevel(obj, BEVEL_WIDTH, 2)
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("SteelIngot", (0.0, 0.0, 0.0), collection)
    root.empty_display_size = 0.14
    root["module_type"] = "cargo_item"
    root["item_id"] = "steel_ingot"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    root["size_x_m"] = BOTTOM_X
    root["size_y_m"] = BOTTOM_Y
    root["size_z_m"] = HEIGHT
    return root


def build_ingot(collection, materials):
    root = add_root(collection)
    add_ingot_body("Ingot_Body", materials["M_Ingot_Bright"], collection, root)
    # 顶部铸造冷凝面：浅凹槽式暗色垫，略凸出顶面，读作铸锭收缩纹
    add_box(
        "Ingot_Cast_Top",
        (0.0, 0.0, HEIGHT + 0.004),
        (0.15, 0.062, 0.014),
        materials["M_Ingot_Cast"],
        collection,
        root,
        bevel=0.005,
    )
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
    assert root.name.startswith("SteelIngot"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "steel_ingot", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Ingot_Bright", "M_Ingot_Cast"}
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

    cargo_collection = new_collection("10_CARGO_STEEL_INGOT")
    root = build_ingot(cargo_collection, materials)

    triangles, max_z = validate_module(root)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("STEEL_INGOT_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
