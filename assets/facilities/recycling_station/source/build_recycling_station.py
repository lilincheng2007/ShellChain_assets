"""战地回收站（Field Recycling Station）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 4.1 节：
- 开局免费、不可拆除的保底设施。
- 自动吸附附近掉落物（顶部吸附料斗 + 全息扫描框表现）。
- 配方一：铁质残骸 x2 -> 钢锭 x1（熔炼，慢速）。
- 配方二：铁质残骸 x1 -> 废铁钉弹 x6（压钉）。

布局约定（v2 整体式）：
- 单一整体厂房：一个 3.6m x 3.6m 主体块 + 屋顶设备区，不再拆分独立机厂房。
- 占地 2x2 格，每格 TILE_SIZE=2.0m，总 footprint 4.0m x 4.0m，X/Y 均落在 [-2, 2]。
- 端口 x4（2 入 2 出），全部为门洞式结构，口框平面贴着占地边缘：
  - 输入：西侧 X=-2.0，Y=-1.0 / Y=+1.0（样式完全一致：破碎进料门洞，格栅齿条）。
  - 输出：东侧 X=+2.0，Y=-1.0（钢锭，口内展示）/ Y=+1.0（废铁钉弹，钉盒展示）。
  - Socket Z=0.6 与传送带 BELT_TOP_Z 对齐；+Y 轴指向外侧法线（同传送带约定）：
    西侧法线 -X -> rotation.z = +pi/2；东侧法线 +X -> rotation.z = -pi/2。
- 本资产不包含任何传送带（皮带/滚轮/流向箭头），传送带由独立传送带资产提供。

风格：industrial_military_cyberpunk —— 深色装甲、磨损金属、青色霓虹、
橙色警示条纹、熔炉热辉光、全息状态面板。

运行方式：
    blender --background --python build_recycling_station.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

TILE_SIZE = 2.0
FOOTPRINT_TILES = 2
HALF_FOOTPRINT = TILE_SIZE  # 2.0m，半占地
SOCKET_Z = 0.60             # 与传送带 BELT_TOP_Z 对齐
BEVEL_WIDTH = 0.025
TRIANGLE_LIMIT = 40000

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "recycling_station.blend"
GLB_PATH = EXPORT_DIR / "recycling_station.glb"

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
# 材质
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
        # 与传送带资产共享的主调色板，保证场景内视觉统一
        "M_Metal_Dark": ((0.115, 0.135, 0.150), 0.82, 0.56, None),
        "M_Metal_Worn": ((0.255, 0.285, 0.300), 0.68, 0.47, None),
        "M_Status_Cyan": ((0.00, 0.22, 0.28), 0.15, 0.30, ((0.00, 0.85, 1.00), 7.0)),
        "M_Warning_Accent": ((0.45, 0.12, 0.015), 0.30, 0.52, None),
        # 回收站专用
        "M_Heat_Core": ((0.50, 0.08, 0.01), 0.10, 0.40, ((1.00, 0.32, 0.04), 12.0)),
        "M_Holo_Panel": ((0.00, 0.30, 0.38), 0.20, 0.25, ((0.00, 0.90, 1.00), 10.0)),
        "M_Rust_Scrap": ((0.32, 0.16, 0.08), 0.35, 0.80, None),
        "M_Ingot_Bright": ((0.62, 0.66, 0.70), 0.95, 0.25, None),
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
    add_bevel(obj, min(0.012, depth * 0.2), 1)
    return obj


def add_empty(name, location, collection, parent=None, display="ARROWS"):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = 0.22
    obj.location = location
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def add_frustum(name, center_xy, half_bottom, half_top, z_bottom, z_top, lip_inset, material, collection, parent):
    """方形开口料斗：外壁 + 底面 + 顶部内唇，表现容器厚度。"""
    cx, cy = center_xy
    hb, ht = half_bottom, half_top
    hl = ht - lip_inset
    zl = z_top - 0.07
    vertices = []
    for half, z in ((hb, z_bottom), (ht, z_top), (hl, zl)):
        vertices.extend((
            (cx - half, cy - half, z),
            (cx + half, cy - half, z),
            (cx + half, cy + half, z),
            (cx - half, cy + half, z),
        ))
    faces = [
        (3, 2, 1, 0),                       # 底面（朝下）
        (0, 1, 5, 4), (1, 2, 6, 5),         # 外壁
        (2, 3, 7, 6), (3, 0, 4, 7),
        (4, 5, 9, 8), (5, 6, 10, 9),        # 顶部内唇
        (6, 7, 11, 10), (7, 4, 8, 11),
    ]
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    span = max(ht * 2.0, 0.001)
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop_index].vertex_index].co
            uv_layer.data[loop_index].uv = ((co.x - cx + ht) / span, (co.y - cy + ht) / span)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = parent
    obj.data.materials.append(material)
    add_bevel(obj, 0.015, 1)
    return obj


def add_socket(name, role, location, rotation_z, cargo, collection, root):
    socket = add_empty(name, location, collection, root)
    socket["socket_role"] = role
    socket["cargo"] = cargo
    socket.rotation_euler.z = rotation_z
    return socket


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("RecyclingStation", (0.0, 0.0, 0.0), collection, display="PLAIN_AXES")
    root.empty_display_size = 0.5
    root["module_type"] = "facility_recycling_station"
    root["facility_id"] = "field_recycling_station"
    root["tile_size_m"] = TILE_SIZE
    root["footprint_w_tiles"] = FOOTPRINT_TILES
    root["footprint_h_tiles"] = FOOTPRINT_TILES
    root["socket_height_m"] = SOCKET_Z
    root["asset_style"] = "industrial_military_cyberpunk"
    root["layout"] = "unified_single_body"
    root["recipe_smelt"] = "iron_scrap x2 -> steel_ingot x1"
    root["recipe_nail"] = "iron_scrap x1 -> scrap_nail_ammo x6"
    return root


def build_base(collection, root, m):
    """基座：抬升钢板 + 支脚 + 霓虹包边 + 输入侧警示条纹。"""
    add_box("Base_Slab", (0.0, 0.0, 0.27), (3.96, 3.96, 0.26), m["M_Metal_Dark"], collection, root, 0.04)
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_box(f"Foot_{sx:+d}_{sy:+d}", (sx * 1.72, sy * 1.72, 0.10), (0.42, 0.42, 0.20), m["M_Metal_Dark"], collection, root)
            add_cylinder(f"Foot_Bolt_{sx:+d}_{sy:+d}", (sx * 1.72, sy * 1.72, 0.205), 0.05, 0.03, (0, 0, 1), m["M_Metal_Worn"], collection, root, 8)
    # 青色霓虹包边（基座四缘顶面）
    add_box("Neon_Edge_W", (-1.94, 0.0, 0.41), (0.05, 3.80, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_E", (1.94, 0.0, 0.41), (0.05, 3.80, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_S", (0.0, -1.94, 0.41), (3.80, 0.05, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_N", (0.0, 1.94, 0.41), (3.80, 0.05, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    # 输入侧（西缘）警示条纹，夹住两个输入门洞
    for y in (-1.72, -0.28, 0.28, 1.72):
        add_box(f"Hazard_W_{y:+.2f}", (-1.95, y, 0.415), (0.09, 0.55, 0.035), m["M_Warning_Accent"], collection, root, 0.008)
    # 角落霓虹柱（东南角留空给全息面板走线）
    for x, y in ((-1.90, -1.90), (-1.90, 1.90), (1.90, 1.90)):
        add_box(f"Corner_Post_{x:+.2f}_{y:+.2f}", (x, y, 0.62), (0.07, 0.07, 0.46), m["M_Status_Cyan"], collection, root, 0.01)


def build_main_body(collection, root, m):
    """单一整体厂房主体：一个完整体块 + 屋顶盖板 + 统一霓虹檐口。"""
    # 主体块（唯一体块，z 0.4..2.0）
    add_box("Main_Body", (0.0, 0.0, 1.20), (3.60, 3.60, 1.60), m["M_Metal_Dark"], collection, root, 0.05)
    # 屋顶盖板（整体一片）
    add_box("Roof_Cap", (0.0, 0.0, 2.045), (3.56, 3.56, 0.09), m["M_Metal_Worn"], collection, root, 0.02)
    # 统一霓虹檐口（屋顶四缘，整体感）
    add_box("Roof_Neon_W", (-1.76, 0.0, 2.10), (0.045, 3.50, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_E", (1.76, 0.0, 2.10), (0.045, 3.50, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_S", (0.0, -1.76, 2.10), (3.50, 0.045, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_N", (0.0, 1.76, 2.10), (3.50, 0.045, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    # 立面装甲板（南磨损 / 北深色）与北面警示条
    add_box("Plate_South", (0.35, -1.815, 1.30), (2.30, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Plate_North", (-0.45, 1.815, 1.30), (1.90, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Hazard_North", (0.95, 1.83, 0.62), (1.40, 0.04, 0.14), m["M_Warning_Accent"], collection, root, 0.01)
    # 西立面中部通风格栅（两个输入口之间）
    for i, gz in enumerate((1.30, 1.44, 1.58)):
        add_box(f"Vent_W_{i}", (-1.815, 0.0, gz), (0.05, 0.60, 0.07), m["M_Metal_Worn"], collection, root, 0.008)
    # 东立面中部管线（两个输出口之间）：双立管 + 顶部横管 + 数据线
    add_cylinder("Riser_A", (1.83, -0.32, 1.10), 0.05, 1.40, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    add_cylinder("Riser_B", (1.83, 0.32, 1.10), 0.05, 1.40, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    add_cylinder("Riser_Cross", (1.83, 0.0, 1.78), 0.05, 0.69, (0, 1, 0), m["M_Metal_Worn"], collection, root)
    add_cylinder("Data_Line", (1.90, 0.0, 1.10), 0.018, 1.30, (0, 0, 1), m["M_Status_Cyan"], collection, root)
    for i, cy in enumerate((-0.32, 0.32)):
        add_box(f"Riser_Clamp_{i}", (1.84, cy, 0.70), (0.16, 0.14, 0.10), m["M_Metal_Dark"], collection, root, 0.015)
    # 南面控制面板：屏幕 + 按钮
    add_box("Ctrl_Panel", (-0.30, -1.85, 1.20), (0.80, 0.08, 0.70), m["M_Metal_Dark"], collection, root, 0.015)
    add_box("Ctrl_Screen", (-0.30, -1.90, 1.33), (0.52, 0.03, 0.32), m["M_Holo_Panel"], collection, root, 0.008)
    for i, mat_name in enumerate(("M_Warning_Accent", "M_Status_Cyan", "M_Metal_Worn")):
        add_box(f"Ctrl_Btn_{i}", (-0.50 + i * 0.20, -1.90, 1.02), (0.09, 0.03, 0.09), m[mat_name], collection, root, 0.008)
    # 南面散热风扇：外环 + 轮毂 + 四叶
    fan_center = Vector((0.95, -1.87, 1.15))
    add_cylinder("Fan_Ring", fan_center, 0.33, 0.12, (0, 1, 0), m["M_Metal_Dark"], collection, root, 24)
    add_cylinder("Fan_Hub", fan_center + Vector((0, -0.03, 0)), 0.09, 0.14, (0, 1, 0), m["M_Metal_Worn"], collection, root, 16)
    for i in range(4):
        angle = i * math.pi * 0.5 + math.radians(20)
        offset = Vector((0.17 * math.cos(angle), 0.0, -0.17 * math.sin(angle)))
        blade = add_box(f"Fan_Blade_{i}", fan_center + Vector((0, -0.05, 0)) + offset, (0.10, 0.03, 0.26), m["M_Metal_Worn"], collection, root, 0.008)
        blade.rotation_euler.y = angle
        apply_rotation(blade)
    # 南面墙挂全息面板（东南角）
    add_box("Holo_Bracket", (1.35, -1.83, 1.50), (0.20, 0.06, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("Holo_Panel", (1.35, -1.87, 1.78), (0.55, 0.04, 0.45), m["M_Holo_Panel"], collection, root, 0.01)
    add_box("Holo_Panel_Tag", (1.35, -1.87, 2.04), (0.28, 0.03, 0.05), m["M_Status_Cyan"], collection, root, 0.008)


def build_roof_equipment(collection, root, m):
    """屋顶设备区：散热槽、烟囱、压钉龙门、角灯（全部附着于同一屋顶）。"""
    # 南侧散热槽（热辉光，熔炼区在屋顶的南半）
    for i, vx in enumerate((-0.70, 0.05, 0.80)):
        add_box(f"Heat_Vent_{i}", (vx, -1.00, 2.10), (0.48, 0.90, 0.035), m["M_Heat_Core"], collection, root, 0.008)
    # 烟囱（东南）+ 顶部热辉
    add_cylinder("Chimney", (1.30, -1.35, 2.50), 0.22, 1.00, (0, 0, 1), m["M_Metal_Worn"], collection, root, 20)
    add_cylinder("Chimney_Ring", (1.30, -1.35, 3.02), 0.28, 0.12, (0, 0, 1), m["M_Metal_Dark"], collection, root, 20)
    add_cylinder("Chimney_Glow", (1.30, -1.35, 3.09), 0.17, 0.03, (0, 0, 1), m["M_Heat_Core"], collection, root, 20)
    # 压钉龙门（屋顶北半）：模具板 + 钉槽 + 立柱 + 顶梁 + 活塞 + 压头
    add_box("Mold_Plate", (0.15, 1.00, 2.12), (1.30, 0.90, 0.06), m["M_Metal_Dark"], collection, root, 0.012)
    for i in range(4):
        add_box(f"Mold_Slot_{i}", (-0.30 + i * 0.30, 1.00, 2.156), (0.07, 0.70, 0.02), m["M_Metal_Worn"], collection, root, 0.006)
    for i, px in enumerate((-0.40, 0.70)):
        add_box(f"Press_Post_{i}", (px, 1.00, 2.48), (0.13, 0.13, 0.80), m["M_Metal_Dark"], collection, root, 0.015)
    add_box("Press_Beam", (0.15, 1.00, 2.90), (1.36, 0.17, 0.13), m["M_Metal_Dark"], collection, root, 0.015)
    add_cylinder("Press_Piston", (0.15, 1.00, 2.55), 0.16, 0.50, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 20)
    add_box("Press_Head", (0.15, 1.00, 2.32), (0.72, 0.72, 0.20), m["M_Metal_Dark"], collection, root, 0.02)
    # 屋顶四角状态灯
    for i, (x, y, mat_name) in enumerate((
        (-1.60, -1.60, "M_Status_Cyan"), (-1.60, 1.60, "M_Status_Cyan"),
        (1.60, 1.60, "M_Status_Cyan"), (1.60, -1.60, "M_Warning_Accent"),
    )):
        add_box(f"Roof_Status_{i}", (x, y, 2.12), (0.08, 0.08, 0.05), m[mat_name], collection, root, 0.01)


def build_hopper(collection, root, m):
    """中央吸附料斗：直接坐落于屋顶（整体厂房的一部分）。"""
    cx, cy = 0.15, 0.0
    # 料斗本体（开口方锥，立于屋顶盖板之上）
    add_frustum("Hopper_Funnel", (cx, cy), 0.28, 0.72, 2.09, 2.91, 0.09, m["M_Metal_Dark"], collection, root)
    # 斗内阴影腔 + 残骸堆
    add_box("Hopper_Pit", (cx, cy, 2.62), (1.00, 1.00, 0.12), m["M_Metal_Dark"], collection, root, 0.01)
    scrap_specs = (
        ((0.00, -0.18, 2.72), (0.30, 0.20, 0.12), 0.4),
        ((-0.22, 0.12, 2.70), (0.24, 0.16, 0.14), 1.1),
        ((0.20, 0.18, 2.73), (0.26, 0.22, 0.10), 2.0),
        ((0.05, 0.02, 2.78), (0.20, 0.14, 0.12), 2.8),
        ((-0.15, -0.10, 2.76), (0.18, 0.22, 0.10), 0.9),
    )
    for i, (loc, dim, rot) in enumerate(scrap_specs):
        scrap = add_box(f"Scrap_Chunk_{i}", (cx + loc[0], cy + loc[1], loc[2]), dim, m["M_Rust_Scrap"], collection, root, 0.02)
        scrap.rotation_euler.z = rot
        apply_rotation(scrap)
    # 斗口霓虹包边
    add_box("Hopper_Rim_S", (cx, cy - 0.72, 2.925), (1.50, 0.06, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Hopper_Rim_N", (cx, cy + 0.72, 2.925), (1.50, 0.06, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Hopper_Rim_W", (cx - 0.72, cy, 2.925), (0.06, 1.38, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Hopper_Rim_E", (cx + 0.72, cy, 2.925), (0.06, 1.38, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    # 悬浮吸附扫描框（全息）
    scan = 0.50
    add_box("Scanner_S", (cx, cy - scan, 3.06), (1.04, 0.05, 0.05), m["M_Holo_Panel"], collection, root, 0.008)
    add_box("Scanner_N", (cx, cy + scan, 3.06), (1.04, 0.05, 0.05), m["M_Holo_Panel"], collection, root, 0.008)
    add_box("Scanner_W", (cx - scan, cy, 3.06), (0.05, 0.96, 0.05), m["M_Holo_Panel"], collection, root, 0.008)
    add_box("Scanner_E", (cx + scan, cy, 3.06), (0.05, 0.96, 0.05), m["M_Holo_Panel"], collection, root, 0.008)
    for i, (dx, dy) in enumerate(((-scan, -scan), (-scan, scan), (scan, -scan), (scan, scan))):
        add_box(f"Scanner_Tick_{i}", (cx + dx, cy + dy, 3.13), (0.06, 0.06, 0.18), m["M_Holo_Panel"], collection, root, 0.008)


def build_port(prefix, side, lane_y, kind, collection, root, m):
    """门洞式端口：口框平面贴占地边缘（X=±2.0），无传送带。

    side=-1 西侧输入 / side=+1 东侧输出。
    kind: shred_in（进料口，格栅齿条）/ ingot_out（钢锭产出展示）/ nail_out（钉盒产出展示）。
    两个输入口货物同为铁质残骸，外观完全一致。
    """
    fx = side * 1.97   # 口框中心（框厚 0.06，外表面恰好落在 ±2.0）
    sx = side * 1.87   # 套筒段中心（连接主立面 ±1.8 与口框）
    cx = side * 1.88   # 腔内中心（所有口内细节不超过 ±2.0）
    # 口框（贴边）+ 套筒壁
    add_box(f"{prefix}_Frame_Top", (fx, lane_y, 1.06), (0.06, 1.14, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box(f"{prefix}_Frame_Sill", (fx, lane_y, 0.46), (0.06, 1.14, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    for sy in (-1, 1):
        add_box(f"{prefix}_Frame_Side_{sy:+d}", (fx, lane_y + sy * 0.52, 0.76), (0.06, 0.10, 0.72), m["M_Metal_Worn"], collection, root, 0.012)
        add_box(f"{prefix}_Sleeve_Side_{sy:+d}", (sx, lane_y + sy * 0.52, 0.76), (0.16, 0.10, 0.72), m["M_Metal_Dark"], collection, root, 0.012)
    add_box(f"{prefix}_Sleeve_Top", (sx, lane_y, 1.06), (0.16, 1.14, 0.10), m["M_Metal_Dark"], collection, root, 0.012)
    # 腔体（暗， recessed 于口框内侧）
    add_box(f"{prefix}_Cavity", (cx, lane_y, 0.76), (0.16, 0.96, 0.56), m["M_Metal_Dark"], collection, root, 0.01)
    # 门楣标识：输入橙色警示 / 输出青色状态
    sign_mat = m["M_Warning_Accent"] if side < 0 else m["M_Status_Cyan"]
    add_box(f"{prefix}_Lintel_Sign", (side * 1.82, lane_y, 1.24), (0.05, 1.10, 0.10), sign_mat, collection, root, 0.01)
    add_box(f"{prefix}_Status_Dot", (side * 1.82, lane_y + 0.64, 1.24), (0.05, 0.08, 0.08), m["M_Status_Cyan"], collection, root, 0.01)
    # 口内功能细节
    if kind == "shred_in":
        for i, off in enumerate((-0.26, 0.0, 0.26)):
            add_cylinder(f"{prefix}_Grind_Bar_{i}", (side * 1.93, lane_y + off, 0.76), 0.035, 0.50, (0, 0, 1), m["M_Metal_Worn"], collection, root, 12)
    elif kind == "ingot_out":
        add_box(f"{prefix}_Shelf", (cx, lane_y, 0.55), (0.18, 0.90, 0.05), m["M_Metal_Worn"], collection, root, 0.01)
        for i, off in enumerate((-0.22, 0.18)):
            ingot = add_box(f"{prefix}_Ingot_{i}", (cx, lane_y + off, 0.625), (0.14, 0.24, 0.09), m["M_Ingot_Bright"], collection, root, 0.015)
            ingot.rotation_euler.z = (-0.10, 0.08)[i]
            apply_rotation(ingot)
    elif kind == "nail_out":
        add_box(f"{prefix}_Bin_Base", (cx, lane_y, 0.555), (0.20, 0.50, 0.05), m["M_Metal_Worn"], collection, root, 0.01)
        for i in range(5):
            angle = i * 1.256
            nail = add_cylinder(
                f"{prefix}_Nail_{i}",
                (cx + 0.05 * math.cos(angle), lane_y + 0.13 * math.sin(angle), 0.66),
                0.018, 0.15, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 8,
            )
            nail.rotation_euler.x = 0.12 * math.cos(angle)
            nail.rotation_euler.y = 0.12 * math.sin(angle)
            apply_rotation(nail)


def build_sockets(collection, root):
    west = math.pi * 0.5   # 外侧法线 -X
    east = -math.pi * 0.5  # 外侧法线 +X
    add_socket("Socket_In_A", "in", (-HALF_FOOTPRINT, -1.0, SOCKET_Z), west, "iron_scrap", collection, root)
    add_socket("Socket_In_B", "in", (-HALF_FOOTPRINT, 1.0, SOCKET_Z), west, "iron_scrap", collection, root)
    add_socket("Socket_Out_A", "out", (HALF_FOOTPRINT, -1.0, SOCKET_Z), east, "steel_ingot", collection, root)
    add_socket("Socket_Out_B", "out", (HALF_FOOTPRINT, 1.0, SOCKET_Z), east, "scrap_nail_ammo", collection, root)


def build_station(collection, materials):
    root = add_root(collection)
    build_base(collection, root, materials)
    build_main_body(collection, root, materials)
    build_roof_equipment(collection, root, materials)
    build_hopper(collection, root, materials)
    build_port("In_A", -1, -1.0, "shred_in", collection, root, materials)
    build_port("In_B", -1, 1.0, "shred_in", collection, root, materials)
    build_port("Out_A", 1, -1.0, "ingot_out", collection, root, materials)
    build_port("Out_B", 1, 1.0, "nail_out", collection, root, materials)
    build_sockets(collection, root)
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


EXPECTED_SOCKETS = {
    "in": [
        (Vector((-HALF_FOOTPRINT, -1.0, SOCKET_Z)), math.pi * 0.5),
        (Vector((-HALF_FOOTPRINT, 1.0, SOCKET_Z)), math.pi * 0.5),
    ],
    "out": [
        (Vector((HALF_FOOTPRINT, -1.0, SOCKET_Z)), -math.pi * 0.5),
        (Vector((HALF_FOOTPRINT, 1.0, SOCKET_Z)), -math.pi * 0.5),
    ],
}


def validate_sockets(root, check_orientation=True):
    sockets = [obj for obj in descendants(root) if "socket_role" in obj]
    assert len(sockets) == 4, f"{root.name}: expected exactly four sockets, got {len(sockets)}"
    for role, expectations in EXPECTED_SOCKETS.items():
        matched = [s for s in sockets if s["socket_role"] == role]
        assert len(matched) == 2, f"{root.name}: expected two '{role}' sockets"
        locations = sorted((tuple(round(c, 6) for c in s.location) for s in matched))
        expected_locations = sorted(tuple(round(c, 6) for c in loc) for loc, _ in expectations)
        assert locations == expected_locations, f"{root.name}: '{role}' socket locations mismatch: {locations}"
        if check_orientation:
            for socket in matched:
                expected = next(rot for loc, rot in expectations if (socket.location - loc).length < 1e-6)
                delta = (socket.rotation_euler.z - expected + math.pi) % (math.pi * 2.0) - math.pi
                assert abs(delta) < 1e-6, f"{socket.name}: incorrect orientation"
        for socket in matched:
            assert socket.parent == root, f"{socket.name}: socket must be parented to root"
            assert (socket.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{socket.name}: incorrect scale"


def validate_footprint(root):
    dependency_graph = bpy.context.evaluated_depsgraph_get()
    limit = HALF_FOOTPRINT + 1e-3
    max_z = 0.0
    for obj in descendants(root):
        if obj.type != "MESH":
            continue
        evaluated = obj.evaluated_get(dependency_graph)
        for corner in evaluated.bound_box:
            world = evaluated.matrix_world @ Vector(corner)
            assert abs(world.x) <= limit, f"{obj.name}: X={world.x:.3f} exceeds 2x2 footprint"
            assert abs(world.y) <= limit, f"{obj.name}: Y={world.y:.3f} exceeds 2x2 footprint"
            assert world.z >= -1e-3, f"{obj.name}: Z={world.z:.3f} below ground"
            max_z = max(max_z, world.z)
    assert max_z <= 3.25, f"facility too tall: {max_z:.2f}m"
    return max_z


def validate_module(root):
    assert root.location.length < 1e-6, f"{root.name}: root must be at origin"
    assert (root.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{root.name}: root scale must be one"
    validate_sockets(root)
    for obj in descendants(root):
        if obj.type == "MESH":
            assert (obj.scale - Vector((1.0, 1.0, 1.0))).length < 1e-6, f"{obj.name}: unapplied scale"
            assert obj.rotation_euler.to_quaternion().angle < 1e-6, f"{obj.name}: unapplied rotation"
            assert len(obj.data.uv_layers) > 0, f"{obj.name}: missing UV map"
    max_z = validate_footprint(root)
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
    roots = [obj for obj in imported if obj.get("module_type") == "facility_recycling_station"]
    assert len(roots) == 1, f"{filepath.name}: expected one facility root"
    root = roots[0]
    assert root.name.startswith("RecyclingStation"), f"{filepath.name}: incorrect root node {root.name}"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    validate_sockets(root, check_orientation=False)
    expected_materials = {
        "M_Metal_Dark", "M_Metal_Worn", "M_Status_Cyan", "M_Warning_Accent",
        "M_Heat_Core", "M_Holo_Panel", "M_Rust_Scrap", "M_Ingot_Bright",
    }
    imported_materials = {
        slot.material.name.split(".")[0]
        for obj in imported if obj.type == "MESH"
        for slot in obj.material_slots if slot.material
    }
    assert imported_materials == expected_materials, f"{filepath.name}: material mismatch {sorted(imported_materials)}"
    for obj in imported:
        bpy.data.objects.remove(obj, do_unlink=True)


def hide_helper_empties(root):
    """在 .blend 视图中隐藏 Empty 辅助标记（根节点坐标轴 + Socket 箭头）。

    须在 GLB 导出与 round-trip 验证之后调用：节点与其 socket_role/cargo
    元数据完整保留在导出资产中，仅在源文件视图里不再显示坐标轴。
    """
    for obj in descendants(root):
        if obj.type == "EMPTY":
            obj.hide_set(True)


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

    station_collection = new_collection("10_FACILITY_RECYCLING_STATION")
    root = build_station(station_collection, materials)

    triangles, max_z = validate_module(root)

    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)
    hide_helper_empties(root)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    print("RECYCLING_STATION_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
