"""熔炉（Furnace）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 4.2 节：
- 建造：钢锭 x4。
- 功能：高速生产钢锭（铁质残骸 x2 -> 钢锭 x1，回收站的提速版）。
- 意义：玩家第一次感受到"扩大基础产能"。

布局约定（与战地回收站 v2 一致）：
- 单一整体厂房：一个 3.6m x 3.6m 主体块 + 屋顶设备区。
- 占地 2x2 格，总 footprint 4.0m x 4.0m，X/Y 均落在 [-2, 2]。
- 端口 x2（1 入 1 出），门洞式结构，口框平面贴着占地边缘：
  - 输入：西侧 X=-2.0，Y=0.0（铁质残骸进料，格栅齿条 + 口内废料）。
  - 输出：东侧 X=+2.0，Y=0.0（钢锭出炉，炽热钢锭 + 腔内热辉）。
  - Socket Z=0.6 与传送带 BELT_TOP_Z 对齐；+Y 轴指向外侧法线。
- 本资产不包含任何传送带。
- 单配方设施，输入/输出各一口，居中对齐。

主题识别（与回收站区分剪影）：屋顶坩埚熔池（可见熔融钢水面）、
双烟囱（一大一小）、南立面坩埚观察窗、北立面散热排管、立面熔缝辉光。

风格：industrial_military_cyberpunk。

运行方式：
    blender --background --python build_furnace.py
"""

import math
from pathlib import Path

import bpy
from mathutils import Vector

TILE_SIZE = 2.0
FOOTPRINT_TILES = 2
HALF_FOOTPRINT = TILE_SIZE
SOCKET_Z = 0.60
BEVEL_WIDTH = 0.025
TRIANGLE_LIMIT = 40000

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
EXPORT_DIR = ASSET_DIR / "export"
BLEND_PATH = SCRIPT_DIR / "furnace.blend"
GLB_PATH = EXPORT_DIR / "furnace.glb"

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
        "M_Metal_Dark": ((0.115, 0.135, 0.150), 0.82, 0.56, None),
        "M_Metal_Worn": ((0.255, 0.285, 0.300), 0.68, 0.47, None),
        "M_Status_Cyan": ((0.00, 0.22, 0.28), 0.15, 0.30, ((0.00, 0.85, 1.00), 7.0)),
        "M_Warning_Accent": ((0.45, 0.12, 0.015), 0.30, 0.52, None),
        "M_Heat_Core": ((0.50, 0.08, 0.01), 0.10, 0.40, ((1.00, 0.32, 0.04), 12.0)),
        "M_Holo_Panel": ((0.00, 0.30, 0.38), 0.20, 0.25, ((0.00, 0.90, 1.00), 10.0)),
        "M_Rust_Scrap": ((0.32, 0.16, 0.08), 0.35, 0.80, None),
        # 炽热钢锭：出炉瞬间的高温金属
        "M_Ingot_Hot": ((0.55, 0.25, 0.08), 0.80, 0.35, ((1.00, 0.35, 0.08), 6.0)),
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
    root = add_empty("Furnace", (0.0, 0.0, 0.0), collection, display="PLAIN_AXES")
    root.empty_display_size = 0.5
    root["module_type"] = "facility_furnace"
    root["facility_id"] = "furnace"
    root["tile_size_m"] = TILE_SIZE
    root["footprint_w_tiles"] = FOOTPRINT_TILES
    root["footprint_h_tiles"] = FOOTPRINT_TILES
    root["socket_height_m"] = SOCKET_Z
    root["asset_style"] = "industrial_military_cyberpunk"
    root["layout"] = "unified_single_body"
    root["port_config"] = "1_in_1_out"
    root["recipe_smelt"] = "iron_scrap x2 -> steel_ingot x1 (high_speed)"
    return root


def build_base(collection, root, m):
    """基座：抬升钢板 + 支脚 + 霓虹包边 + 输入侧警示条纹。"""
    add_box("Base_Slab", (0.0, 0.0, 0.27), (3.96, 3.96, 0.26), m["M_Metal_Dark"], collection, root, 0.04)
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_box(f"Foot_{sx:+d}_{sy:+d}", (sx * 1.72, sy * 1.72, 0.10), (0.42, 0.42, 0.20), m["M_Metal_Dark"], collection, root)
            add_cylinder(f"Foot_Bolt_{sx:+d}_{sy:+d}", (sx * 1.72, sy * 1.72, 0.205), 0.05, 0.03, (0, 0, 1), m["M_Metal_Worn"], collection, root, 8)
    add_box("Neon_Edge_W", (-1.94, 0.0, 0.41), (0.05, 3.80, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_E", (1.94, 0.0, 0.41), (0.05, 3.80, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_S", (0.0, -1.94, 0.41), (3.80, 0.05, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Neon_Edge_N", (0.0, 1.94, 0.41), (3.80, 0.05, 0.03), m["M_Status_Cyan"], collection, root, 0.008)
    # 输入侧（西缘）警示条纹，夹住居中的输入门洞
    for y in (-1.60, -0.72, 0.72, 1.60):
        add_box(f"Hazard_W_{y:+.2f}", (-1.95, y, 0.415), (0.09, 0.50, 0.035), m["M_Warning_Accent"], collection, root, 0.008)
    # 角落霓虹柱
    for x, y in ((-1.90, -1.90), (-1.90, 1.90), (1.90, -1.90), (1.90, 1.90)):
        add_box(f"Corner_Post_{x:+.2f}_{y:+.2f}", (x, y, 0.62), (0.07, 0.07, 0.46), m["M_Status_Cyan"], collection, root, 0.01)


def build_main_body(collection, root, m):
    """单一整体厂房主体 + 立面细节。"""
    add_box("Main_Body", (0.0, 0.0, 1.20), (3.60, 3.60, 1.60), m["M_Metal_Dark"], collection, root, 0.05)
    add_box("Roof_Cap", (0.0, 0.0, 2.045), (3.56, 3.56, 0.09), m["M_Metal_Worn"], collection, root, 0.02)
    # 统一霓虹檐口
    add_box("Roof_Neon_W", (-1.76, 0.0, 2.10), (0.045, 3.50, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_E", (1.76, 0.0, 2.10), (0.045, 3.50, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_S", (0.0, -1.76, 2.10), (3.50, 0.045, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("Roof_Neon_N", (0.0, 1.76, 2.10), (3.50, 0.045, 0.04), m["M_Status_Cyan"], collection, root, 0.008)
    # 立面装甲板
    add_box("Plate_South", (1.025, -1.815, 1.30), (1.05, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Plate_North", (-0.55, 1.815, 1.30), (1.90, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Hazard_North", (0.95, 1.83, 0.62), (1.40, 0.04, 0.14), m["M_Warning_Accent"], collection, root, 0.01)
    # 立面熔缝辉光（高温设施的签名细节）
    add_box("Heat_Seam_S", (-0.75, -1.815, 1.15), (0.035, 0.02, 0.75), m["M_Heat_Core"], collection, root, 0.006)
    add_box("Heat_Seam_W", (-1.815, -0.90, 1.50), (0.02, 0.70, 0.035), m["M_Heat_Core"], collection, root, 0.006)
    add_box("Heat_Seam_E", (1.815, 0.90, 1.20), (0.02, 0.035, 0.60), m["M_Heat_Core"], collection, root, 0.006)
    # 南立面坩埚观察窗：辉光窗口 + 格栅 + 窗框 + 警示条
    add_box("View_Glow", (-0.05, -1.83, 1.15), (0.95, 0.06, 0.62), m["M_Heat_Core"], collection, root, 0.012)
    for i, bx in enumerate((-0.33, -0.05, 0.23)):
        add_box(f"View_Grate_{i}", (bx, -1.875, 1.15), (0.07, 0.04, 0.62), m["M_Metal_Dark"], collection, root, 0.008)
    add_box("View_Frame_Top", (-0.05, -1.85, 1.52), (1.10, 0.08, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("View_Frame_Bottom", (-0.05, -1.85, 0.78), (1.10, 0.08, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("View_Hazard", (-0.05, -1.83, 1.66), (1.10, 0.04, 0.09), m["M_Warning_Accent"], collection, root, 0.01)
    # 南立面控制面板（观察窗东侧）
    add_box("Ctrl_Panel", (1.25, -1.85, 1.15), (0.70, 0.08, 0.65), m["M_Metal_Dark"], collection, root, 0.015)
    add_box("Ctrl_Screen", (1.25, -1.90, 1.28), (0.45, 0.03, 0.28), m["M_Holo_Panel"], collection, root, 0.008)
    for i, mat_name in enumerate(("M_Warning_Accent", "M_Status_Cyan", "M_Metal_Worn")):
        add_box(f"Ctrl_Btn_{i}", (1.08 + i * 0.17, -1.90, 0.98), (0.09, 0.03, 0.09), m[mat_name], collection, root, 0.008)
    # 南立面墙挂全息面板（观察窗西侧）
    add_box("Holo_Bracket", (-1.30, -1.83, 1.50), (0.20, 0.06, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("Holo_Panel", (-1.30, -1.87, 1.78), (0.55, 0.04, 0.45), m["M_Holo_Panel"], collection, root, 0.01)
    add_box("Holo_Panel_Tag", (-1.30, -1.87, 2.04), (0.28, 0.03, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    # 北立面散热排管：三立管 + 顶部横管 + 数据线
    for i, px in enumerate((-1.0, 0.0, 1.0)):
        add_cylinder(f"Cool_Riser_{i}", (px, 1.85, 1.20), 0.06, 1.40, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    add_cylinder("Cool_Header", (0.0, 1.85, 1.88), 0.06, 2.06, (1, 0, 0), m["M_Metal_Worn"], collection, root)
    add_cylinder("Cool_Data", (1.15, 1.85, 1.20), 0.018, 1.30, (0, 0, 1), m["M_Status_Cyan"], collection, root)
    for i, px in enumerate((-1.0, 0.0, 1.0)):
        add_box(f"Cool_Clamp_{i}", (px, 1.84, 0.72), (0.16, 0.10, 0.10), m["M_Metal_Dark"], collection, root, 0.015)
    # 西立面通风格栅（输入口两侧）
    for side_y in (-1.10, 1.10):
        for i, gz in enumerate((1.20, 1.34, 1.48)):
            add_box(f"Vent_W_{side_y:+.2f}_{i}", (-1.815, side_y, gz), (0.05, 0.60, 0.07), m["M_Metal_Worn"], collection, root, 0.008)


def build_roof_equipment(collection, root, m):
    """屋顶设备区：坩埚熔池、双烟囱、散热槽、角灯。"""
    # 中央坩埚：锅体 + 锅沿 + 熔融钢水面 + 侧耳 + 腰部热圈
    cx, cy = 0.0, -0.35
    add_cylinder("Crucible_Body", (cx, cy, 2.45), 0.70, 0.75, (0, 0, 1), m["M_Metal_Dark"], collection, root, 24)
    add_cylinder("Crucible_Rim", (cx, cy, 2.80), 0.78, 0.10, (0, 0, 1), m["M_Metal_Worn"], collection, root, 24)
    add_cylinder("Molten_Pool", (cx, cy, 2.78), 0.56, 0.05, (0, 0, 1), m["M_Heat_Core"], collection, root, 24)
    add_cylinder("Crucible_Heat_Band", (cx, cy, 2.25), 0.71, 0.08, (0, 0, 1), m["M_Heat_Core"], collection, root, 24)
    for side_x in (-1, 1):
        add_box(f"Crucible_Lug_{side_x:+d}", (cx + side_x * 0.80, cy, 2.80), (0.14, 0.14, 0.12), m["M_Metal_Worn"], collection, root, 0.015)
    # 双烟囱（东北大 / 东南小）
    add_cylinder("Stack_Main", (1.30, 1.30, 2.52), 0.22, 1.05, (0, 0, 1), m["M_Metal_Worn"], collection, root, 20)
    add_cylinder("Stack_Main_Ring", (1.30, 1.30, 3.06), 0.28, 0.12, (0, 0, 1), m["M_Metal_Dark"], collection, root, 20)
    add_cylinder("Stack_Main_Glow", (1.30, 1.30, 3.13), 0.17, 0.03, (0, 0, 1), m["M_Heat_Core"], collection, root, 20)
    add_cylinder("Stack_Sub", (1.30, -1.35, 2.42), 0.15, 0.75, (0, 0, 1), m["M_Metal_Worn"], collection, root, 16)
    add_cylinder("Stack_Sub_Ring", (1.30, -1.35, 2.81), 0.20, 0.10, (0, 0, 1), m["M_Metal_Dark"], collection, root, 16)
    # 屋顶散热槽（西侧，热辉光）
    for i, vy in enumerate((0.85, -0.95)):
        add_box(f"Heat_Vent_{i}", (-1.25, vy, 2.10), (0.50, 0.85, 0.035), m["M_Heat_Core"], collection, root, 0.008)
    # 屋顶四角状态灯
    for i, (x, y, mat_name) in enumerate((
        (-1.60, -1.60, "M_Status_Cyan"), (-1.60, 1.60, "M_Status_Cyan"),
        (1.60, 1.60, "M_Status_Cyan"), (1.60, -1.60, "M_Warning_Accent"),
    )):
        add_box(f"Roof_Status_{i}", (x, y, 2.12), (0.08, 0.08, 0.05), m[mat_name], collection, root, 0.01)


def build_input_port(collection, root, m):
    """西侧输入口：门洞贴边 + 格栅齿条 + 口内废料可见。"""
    lane_y = 0.0
    fx, sx, cx = -1.97, -1.87, -1.88
    add_box("In_Frame_Top", (fx, lane_y, 1.06), (0.06, 1.14, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("In_Frame_Sill", (fx, lane_y, 0.46), (0.06, 1.14, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    for sy in (-1, 1):
        add_box(f"In_Frame_Side_{sy:+d}", (fx, lane_y + sy * 0.52, 0.76), (0.06, 0.10, 0.72), m["M_Metal_Worn"], collection, root, 0.012)
        add_box(f"In_Sleeve_Side_{sy:+d}", (sx, lane_y + sy * 0.52, 0.76), (0.16, 0.10, 0.72), m["M_Metal_Dark"], collection, root, 0.012)
    add_box("In_Sleeve_Top", (sx, lane_y, 1.06), (0.16, 1.14, 0.10), m["M_Metal_Dark"], collection, root, 0.012)
    add_box("In_Cavity", (cx, lane_y, 0.76), (0.16, 0.96, 0.56), m["M_Metal_Dark"], collection, root, 0.01)
    add_box("In_Lintel_Sign", (-1.82, lane_y, 1.24), (0.05, 1.10, 0.10), m["M_Warning_Accent"], collection, root, 0.01)
    add_box("In_Status_Dot", (-1.82, lane_y + 0.64, 1.24), (0.05, 0.08, 0.08), m["M_Status_Cyan"], collection, root, 0.01)
    for i, off in enumerate((-0.26, 0.0, 0.26)):
        add_cylinder(f"In_Grind_Bar_{i}", (-1.93, lane_y + off, 0.76), 0.035, 0.50, (0, 0, 1), m["M_Metal_Worn"], collection, root, 12)
    # 口内待熔废料（进料语义可见）
    for i, (off, rot) in enumerate(((-0.18, 0.5), (0.16, 1.9))):
        scrap = add_box(f"In_Scrap_{i}", (-1.90, lane_y + off, 0.58), (0.16, 0.14, 0.10), m["M_Rust_Scrap"], collection, root, 0.015)
        scrap.rotation_euler.z = rot
        apply_rotation(scrap)


def build_output_port(collection, root, m):
    """东侧输出口：门洞贴边 + 腔内余热 + 货架上炽热钢锭。"""
    lane_y = 0.0
    fx, sx, cx = 1.97, 1.87, 1.88
    add_box("Out_Frame_Top", (fx, lane_y, 1.06), (0.06, 1.14, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("Out_Frame_Sill", (fx, lane_y, 0.46), (0.06, 1.14, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    for sy in (-1, 1):
        add_box(f"Out_Frame_Side_{sy:+d}", (fx, lane_y + sy * 0.52, 0.76), (0.06, 0.10, 0.72), m["M_Metal_Worn"], collection, root, 0.012)
        add_box(f"Out_Sleeve_Side_{sy:+d}", (sx, lane_y + sy * 0.52, 0.76), (0.16, 0.10, 0.72), m["M_Metal_Dark"], collection, root, 0.012)
    add_box("Out_Sleeve_Top", (sx, lane_y, 1.06), (0.16, 1.14, 0.10), m["M_Metal_Dark"], collection, root, 0.012)
    add_box("Out_Cavity", (cx, lane_y, 0.76), (0.16, 0.96, 0.56), m["M_Metal_Dark"], collection, root, 0.01)
    add_box("Out_Lintel_Sign", (1.82, lane_y, 1.24), (0.05, 1.10, 0.10), m["M_Status_Cyan"], collection, root, 0.01)
    add_box("Out_Status_Dot", (1.82, lane_y + 0.64, 1.24), (0.05, 0.08, 0.08), m["M_Status_Cyan"], collection, root, 0.01)
    # 腔内余热背板
    add_box("Out_Heat_Back", (1.93, lane_y, 0.76), (0.05, 0.86, 0.46), m["M_Heat_Core"], collection, root, 0.01)
    # 货架 + 三块炽热钢锭（出炉语义）
    add_box("Out_Shelf", (cx, lane_y, 0.55), (0.18, 0.90, 0.05), m["M_Metal_Worn"], collection, root, 0.01)
    for i, (off, rot) in enumerate(((-0.26, -0.10), (0.0, 0.05), (0.26, 0.12))):
        ingot = add_box(f"Out_Ingot_{i}", (cx, lane_y + off, 0.625), (0.14, 0.24, 0.09), m["M_Ingot_Hot"], collection, root, 0.015)
        ingot.rotation_euler.z = rot
        apply_rotation(ingot)


def build_sockets(collection, root):
    add_socket("Socket_In", "in", (-HALF_FOOTPRINT, 0.0, SOCKET_Z), math.pi * 0.5, "iron_scrap", collection, root)
    add_socket("Socket_Out", "out", (HALF_FOOTPRINT, 0.0, SOCKET_Z), -math.pi * 0.5, "steel_ingot", collection, root)


def build_furnace(collection, materials):
    root = add_root(collection)
    build_base(collection, root, materials)
    build_main_body(collection, root, materials)
    build_roof_equipment(collection, root, materials)
    build_input_port(collection, root, materials)
    build_output_port(collection, root, materials)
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
    "in": [(Vector((-HALF_FOOTPRINT, 0.0, SOCKET_Z)), math.pi * 0.5)],
    "out": [(Vector((HALF_FOOTPRINT, 0.0, SOCKET_Z)), -math.pi * 0.5)],
}


def validate_sockets(root, check_orientation=True):
    sockets = [obj for obj in descendants(root) if "socket_role" in obj]
    total = sum(len(v) for v in EXPECTED_SOCKETS.values())
    assert len(sockets) == total, f"{root.name}: expected {total} sockets, got {len(sockets)}"
    for role, expectations in EXPECTED_SOCKETS.items():
        matched = [s for s in sockets if s["socket_role"] == role]
        assert len(matched) == len(expectations), f"{root.name}: expected {len(expectations)} '{role}' sockets"
        locations = sorted(tuple(round(c, 6) for c in s.location) for s in matched)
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
    roots = [obj for obj in imported if obj.get("module_type") == "facility_furnace"]
    assert len(roots) == 1, f"{filepath.name}: expected one facility root"
    root = roots[0]
    assert root.name.startswith("Furnace"), f"{filepath.name}: incorrect root node {root.name}"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    validate_sockets(root, check_orientation=False)
    expected_materials = {
        "M_Metal_Dark", "M_Metal_Worn", "M_Status_Cyan", "M_Warning_Accent",
        "M_Heat_Core", "M_Holo_Panel", "M_Rust_Scrap", "M_Ingot_Hot",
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
    """在 .blend 视图中隐藏 Empty 辅助标记（须在 GLB 导出与验证之后调用）。"""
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

    furnace_collection = new_collection("10_FACILITY_FURNACE")
    root = build_furnace(furnace_collection, materials)

    triangles, max_z = validate_module(root)

    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)
    hide_helper_empties(root)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    print("FURNACE_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
