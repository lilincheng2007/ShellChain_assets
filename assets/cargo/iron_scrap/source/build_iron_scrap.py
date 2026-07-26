"""铁质残骸（Iron Scrap）程序化资产构建脚本。

设计依据《弹链》v0.3 规格：铁质残骸是所有敌人至少掉落 1 份的基础原料，
维持整条生产链运转；经传送带输入战地回收站（配方一 残骸x2 -> 钢锭，
配方二 残骸x1 -> 废铁钉弹x6）。本资产是传送带上的货物单元。

布局约定：
- 底面位于本地 Z=0，游戏侧将根节点放到传送带面（BELT_TOP_Z=0.60）即可平稳落带。
- 水平跨度约 0.30m x 0.20m，远小于带宽 BELT_WIDTH=1.20m，可与护栏、分流器无碰撞通过。
- 造型为一小堆废铁：两块不规则破碎铁块 + 一片撕裂弯折的薄铁板斜靠其上，
  面级随机分配铁/锈材质，在深色皮带面上读作"生锈的金属残骸"。

风格：industrial_military_cyberpunk —— 暗铁 + 锈迹，碎块用平直着色保持棱面感。

运行方式：
    blender --background --python build_iron_scrap.py
"""

import random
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
BLEND_PATH = SCRIPT_DIR / "iron_scrap.blend"
GLB_PATH = EXPORT_DIR / "iron_scrap.glb"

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
        # 暗铁：断面露铁部分
        "M_Scrap_Iron": ((0.24, 0.25, 0.28), 0.85, 0.50),
        # 锈面：与回收站 M_Rust_Scrap 同配色，设施内外废料视觉统一
        "M_Scrap_Rust": ((0.32, 0.16, 0.08), 0.35, 0.80),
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


def finalize_mesh_object(name, mesh, collection, parent):
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    project_uv_dominant_axis(mesh, uv_layer)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = parent
    return obj


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("IronScrap", (0.0, 0.0, 0.0), collection)
    root.empty_display_size = 0.14
    root["module_type"] = "cargo_item"
    root["item_id"] = "iron_scrap"
    root["asset_style"] = "industrial_military_cyberpunk"
    root["base_pivot"] = "bottom_center"      # 底面中心在本地原点，便于落带摆放
    root["belt_surface_z_m"] = BELT_TOP_Z   # 设计落点：传送带面高度
    return root


def add_scrap_chunk(name, radius, z_flatten, seed, location_xy, materials, collection, parent):
    """不规则碎铁块：扰动 ico 球顶点并压扁，平直着色保留棱面；底面贴 Z=0。"""
    rng = random.Random(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=radius)
    obj = bpy.context.object
    obj.name = name
    mesh = obj.data
    mesh.name = f"{name}_Mesh"
    for vertex in mesh.vertices:
        vertex.co *= 1.0 + rng.uniform(-0.22, 0.22)
        vertex.co.z *= z_flatten
    mesh.update()
    # 铁/锈按面随机分配，读作锈蚀不均的废铁
    for material in materials:
        mesh.materials.append(material)
    for polygon in mesh.polygons:
        polygon.material_index = 1 if rng.random() < 0.45 else 0
    move_to_collection(obj, collection)
    obj.parent = parent
    uv_layer = mesh.uv_layers.new(name="UVMap")
    project_uv_dominant_axis(mesh, uv_layer)
    min_z = min(vertex.co.z for vertex in mesh.vertices)
    obj.location = (location_xy[0], location_xy[1], -min_z)
    return obj


def add_torn_plate(name, materials, collection, parent):
    """撕裂弯折的薄铁板：四边形板面带厚度，斜靠在碎块堆前侧，底棱贴 Z=0。"""
    vertices = [
        (-0.12, -0.05, 0.00), (-0.01, -0.04, 0.00),   # 底棱（落地）
        (-0.03, -0.01, 0.10), (-0.13, -0.02, 0.10),   # 顶棱（抬起，斜靠）
    ]
    thickness = Vector((0.0, -0.008, 0.0))
    vertices += [Vector(v) + thickness for v in vertices]
    faces = [
        (0, 1, 2, 3),   # 正面（-Y 侧，迎风面）
        (7, 6, 5, 4),   # 背面
        (0, 1, 5, 4),   # 底棱
        (2, 3, 7, 6),   # 顶棱
        (3, 0, 4, 7),   # -X 侧棱
        (1, 2, 6, 5),   # +X 侧棱
    ]
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    obj = finalize_mesh_object(name, mesh, collection, parent)
    for material in materials:
        mesh.materials.append(material)
    # 板面以锈为主，侧棱露铁
    for polygon in mesh.polygons:
        polygon.material_index = 0 if polygon.index in (2, 3, 4, 5) else 1
    return obj


def build_scrap(collection, materials):
    root = add_root(collection)
    iron = materials["M_Scrap_Iron"]
    rust = materials["M_Scrap_Rust"]
    # 主碎块：最大最沉，压在底层中央偏左
    add_scrap_chunk(
        "Scrap_Chunk_A", 0.085, 0.85, 20260726, (-0.03, -0.015),
        (iron, rust), collection, root,
    )
    # 次碎块：小一号，靠右后方，形成堆叠错落
    add_scrap_chunk(
        "Scrap_Chunk_B", 0.060, 0.90, 19870504, (0.075, 0.015),
        (iron, rust), collection, root,
    )
    # 撕裂薄板斜靠主碎块，增加剪影辨识度
    add_torn_plate("Scrap_Plate", (iron, rust), collection, root)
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
    assert root.name.startswith("IronScrap"), f"{filepath.name}: incorrect root node {root.name}"
    assert root.get("item_id") == "iron_scrap", f"{filepath.name}: item_id lost after import"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    expected_materials = {"M_Scrap_Iron", "M_Scrap_Rust"}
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

    cargo_collection = new_collection("10_CARGO_IRON_SCRAP")
    root = build_scrap(cargo_collection, materials)

    triangles, max_x, max_y, max_z = validate_module(root)
    root["size_x_m"] = round(max_x * 2.0, 4)
    root["size_y_m"] = round(max_y * 2.0, 4)
    root["size_z_m"] = round(max_z, 4)

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)

    print("IRON_SCRAP_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
