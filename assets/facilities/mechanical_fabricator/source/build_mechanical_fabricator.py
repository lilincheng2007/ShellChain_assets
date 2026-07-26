"""机械加工台（Mechanical Fabricator）程序化资产构建脚本。

设计依据《弹链》v0.3 规格 4.3 节：
- 建造：钢锭 x6。
- 功能：制造机械件（钢锭 x1 -> 机械件 x2）、弹壳（钢锭 x1 -> 弹壳 x4）、
  简易控制器（机械件 x1 + 导线 x2 -> 简易控制器 x1）。
- 意义：承担首版大部分机械配方，避免设备过多。

布局约定（与战地回收站 / 熔炉一致）：
- 单一整体厂房：一个 3.6m x 3.6m 主体块 + 屋顶设备区。
- 占地 2x2 格，总 footprint 4.0m x 4.0m，X/Y 均落在 [-2, 2]。
- 端口 x4（2 入 2 出），门洞式结构，口框平面贴着占地边缘：
  - 输入：西侧 X=-2.0，Y=-1.0（钢锭主料）/ Y=+1.0（机械件+导线回料）。
  - 输出：东侧 X=+2.0，Y=-1.0（机械件+弹壳）/ Y=+1.0（简易控制器）。
  - Socket Z=0.6 与传送带 BELT_TOP_Z 对齐；+Y 轴指向外侧法线。
- 本资产不包含任何传送带。

主题识别（精密加工，与回收站/熔炉的"热"主题区分，走"冷"色调）：
屋顶龙门机械臂（立柱+横梁+滑台+两节机械臂+夹爪）、加工床（台钳+工件）、
刀具转盘、冷却罐与管路；南立面 CNC 观察窗（扫描线辉光）+ 控制台 + 全息面板。

风格：industrial_military_cyberpunk。

运行方式：
    blender --background --python build_mechanical_fabricator.py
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
BLEND_PATH = SCRIPT_DIR / "mechanical_fabricator.blend"
GLB_PATH = EXPORT_DIR / "mechanical_fabricator.glb"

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
        "M_Holo_Panel": ((0.00, 0.30, 0.38), 0.20, 0.25, ((0.00, 0.90, 1.00), 10.0)),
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


def add_socket(name, role, location, rotation_z, cargo, collection, root):
    socket = add_empty(name, location, collection, root)
    socket["socket_role"] = role
    socket["cargo"] = cargo
    socket.rotation_euler.z = rotation_z
    return socket


def add_gear(name, location, radius, depth, material, collection, parent, teeth=6):
    """小齿轮：轮毂 + 均布齿。"""
    add_cylinder(f"{name}_Hub", location, radius, depth, (0, 0, 1), material, collection, parent, 16)
    for i in range(teeth):
        angle = i * math.tau / teeth
        tooth = add_box(
            f"{name}_Tooth_{i}",
            (location[0] + math.cos(angle) * (radius + 0.02), location[1] + math.sin(angle) * (radius + 0.02), location[2]),
            (0.045, 0.04, depth),
            material, collection, parent, 0.008,
        )
        tooth.rotation_euler.z = angle
        apply_rotation(tooth)


# ---------------------------------------------------------------------------
# 部件构建
# ---------------------------------------------------------------------------


def add_root(collection):
    root = add_empty("MechanicalFabricator", (0.0, 0.0, 0.0), collection, display="PLAIN_AXES")
    root.empty_display_size = 0.5
    root["module_type"] = "facility_mechanical_fabricator"
    root["facility_id"] = "mechanical_fabricator"
    root["tile_size_m"] = TILE_SIZE
    root["footprint_w_tiles"] = FOOTPRINT_TILES
    root["footprint_h_tiles"] = FOOTPRINT_TILES
    root["socket_height_m"] = SOCKET_Z
    root["asset_style"] = "industrial_military_cyberpunk"
    root["layout"] = "unified_single_body"
    root["port_config"] = "2_in_2_out"
    root["recipe_parts"] = "steel_ingot x1 -> mechanical_part x2"
    root["recipe_casing"] = "steel_ingot x1 -> shell_casing x4"
    root["recipe_controller"] = "mechanical_part x1 + wire x2 -> simple_controller x1"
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
    for y in (-1.72, -0.28, 0.28, 1.72):
        add_box(f"Hazard_W_{y:+.2f}", (-1.95, y, 0.415), (0.09, 0.55, 0.035), m["M_Warning_Accent"], collection, root, 0.008)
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
    # 立面装甲板与警示条
    add_box("Plate_South", (1.10, -1.815, 1.30), (0.95, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Plate_North", (-0.55, 1.815, 1.30), (1.90, 0.05, 0.90), m["M_Metal_Worn"], collection, root, 0.02)
    add_box("Hazard_North", (0.95, 1.83, 0.62), (1.40, 0.04, 0.14), m["M_Warning_Accent"], collection, root, 0.01)
    # 南立面 CNC 观察窗：暗窗 + 三条青色扫描线 + 窗框 + 警示条
    add_box("CNC_Window", (-0.45, -1.83, 1.20), (1.30, 0.06, 0.75), m["M_Metal_Dark"], collection, root, 0.012)
    for i, wz in enumerate((1.00, 1.20, 1.40)):
        add_box(f"CNC_Scan_{i}", (-0.45, -1.87, wz), (1.20, 0.03, 0.05), m["M_Status_Cyan"], collection, root, 0.006)
    add_box("CNC_Frame_Top", (-0.45, -1.85, 1.62), (1.45, 0.08, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("CNC_Frame_Bottom", (-0.45, -1.85, 0.78), (1.45, 0.08, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("CNC_Hazard", (-0.45, -1.83, 1.76), (1.45, 0.04, 0.09), m["M_Warning_Accent"], collection, root, 0.01)
    # 南立面控制台（观察窗东侧，精密加工读数）
    add_box("Ctrl_Panel", (1.05, -1.85, 1.15), (0.75, 0.08, 0.70), m["M_Metal_Dark"], collection, root, 0.015)
    add_box("Ctrl_Screen", (1.05, -1.90, 1.30), (0.50, 0.03, 0.30), m["M_Holo_Panel"], collection, root, 0.008)
    for i, mat_name in enumerate(("M_Status_Cyan", "M_Status_Cyan", "M_Warning_Accent")):
        add_box(f"Ctrl_Btn_{i}", (0.85 + i * 0.20, -1.90, 1.00), (0.09, 0.03, 0.09), m[mat_name], collection, root, 0.008)
    # 南立面墙挂全息面板（观察窗西侧）
    add_box("Holo_Bracket", (-1.45, -1.83, 1.50), (0.20, 0.06, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    add_box("Holo_Panel", (-1.45, -1.87, 1.78), (0.55, 0.04, 0.45), m["M_Holo_Panel"], collection, root, 0.01)
    add_box("Holo_Panel_Tag", (-1.45, -1.87, 2.04), (0.28, 0.03, 0.05), m["M_Status_Cyan"], collection, root, 0.008)
    # 北立面动力管线：双立管 + 顶部横管 + 数据线
    add_cylinder("Power_Riser_A", (-0.60, 1.83, 1.15), 0.05, 1.40, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    add_cylinder("Power_Riser_B", (0.60, 1.83, 1.15), 0.05, 1.40, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    add_cylinder("Power_Cross", (0.0, 1.83, 1.82), 0.05, 1.26, (1, 0, 0), m["M_Metal_Worn"], collection, root)
    add_cylinder("Power_Data", (0.75, 1.83, 1.15), 0.018, 1.30, (0, 0, 1), m["M_Status_Cyan"], collection, root)
    for i, px in enumerate((-0.60, 0.60)):
        add_box(f"Power_Clamp_{i}", (px, 1.84, 0.70), (0.16, 0.10, 0.10), m["M_Metal_Dark"], collection, root, 0.015)
    # 西立面通风格栅（两个输入口之间）
    for i, gz in enumerate((1.20, 1.34, 1.48)):
        add_box(f"Vent_W_{i}", (-1.815, 0.0, gz), (0.05, 0.60, 0.07), m["M_Metal_Worn"], collection, root, 0.008)
    # 东立面中部状态条 + 接线盒（两个输出口之间）
    add_box("East_Status_Bar", (1.82, 0.0, 1.35), (0.04, 0.08, 0.45), m["M_Status_Cyan"], collection, root, 0.008)
    add_box("East_Junction", (1.83, 0.0, 0.80), (0.08, 0.30, 0.25), m["M_Metal_Worn"], collection, root, 0.012)


def build_roof_equipment(collection, root, m):
    """屋顶设备区：龙门机械臂 + 加工床 + 刀具转盘 + 冷却罐 + 角灯。"""
    # 龙门：双立柱 + 横梁 + 滑台
    for i, px in enumerate((-1.0, 1.0)):
        add_box(f"Gantry_Post_{i}", (px, 0.60, 2.515), (0.14, 0.14, 0.85), m["M_Metal_Dark"], collection, root, 0.015)
    add_box("Gantry_Rail", (0.0, 0.60, 2.90), (2.20, 0.18, 0.14), m["M_Metal_Worn"], collection, root, 0.015)
    add_box("Gantry_Carriage", (0.15, 0.60, 2.86), (0.30, 0.26, 0.22), m["M_Metal_Dark"], collection, root, 0.02)
    # 两节机械臂 + 肘部 + 腕部 + 夹爪（下探至加工床）
    arm1 = add_box("Arm_Segment_1", (0.15, 0.35, 2.66), (0.12, 0.12, 0.55), m["M_Metal_Worn"], collection, root, 0.015)
    arm1.rotation_euler.y = 0.5
    apply_rotation(arm1)
    add_cylinder("Arm_Elbow", (0.15, 0.20, 2.46), 0.075, 0.16, (1, 0, 0), m["M_Metal_Dark"], collection, root, 16)
    arm2 = add_box("Arm_Segment_2", (0.15, 0.06, 2.34), (0.10, 0.10, 0.34), m["M_Metal_Worn"], collection, root, 0.012)
    arm2.rotation_euler.y = -0.4
    apply_rotation(arm2)
    add_cylinder("Arm_Wrist", (0.15, -0.02, 2.24), 0.05, 0.14, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 16)
    for i, fx in enumerate((-0.055, 0.055)):
        add_box(f"Gripper_Finger_{i}", (0.15 + fx, -0.02, 2.16), (0.035, 0.07, 0.12), m["M_Metal_Dark"], collection, root, 0.008)
    # 加工床：床身 + 台钳 + 工件
    add_box("Work_Bed", (0.15, -0.05, 2.125), (0.95, 0.75, 0.09), m["M_Metal_Dark"], collection, root, 0.015)
    for i, jx in enumerate((-0.13, 0.13)):
        add_box(f"Vice_Jaw_{i}", (0.15 + jx, -0.05, 2.215), (0.06, 0.24, 0.10), m["M_Metal_Worn"], collection, root, 0.01)
    add_box("Workpiece", (0.15, -0.05, 2.21), (0.18, 0.14, 0.09), m["M_Ingot_Bright"], collection, root, 0.012)
    # 刀具转盘：盘体 + 六支刀柄
    add_cylinder("Tool_Carousel", (-0.75, -0.35, 2.16), 0.22, 0.10, (0, 0, 1), m["M_Metal_Worn"], collection, root, 20)
    for i in range(6):
        angle = i * math.tau / 6
        add_cylinder(
            f"Tool_Bit_{i}",
            (-0.75 + math.cos(angle) * 0.16, -0.35 + math.sin(angle) * 0.16, 2.24),
            0.02, 0.12, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 8,
        )
    # 冷却罐 + 输送管路（指向加工床）
    add_cylinder("Coolant_Tank", (-1.25, 0.90, 2.35), 0.18, 0.50, (0, 0, 1), m["M_Metal_Worn"], collection, root, 20)
    add_cylinder("Coolant_Cap", (-1.25, 0.90, 2.64), 0.10, 0.08, (0, 0, 1), m["M_Metal_Dark"], collection, root, 16)
    add_cylinder("Coolant_Pipe_A", (-0.775, 0.90, 2.14), 0.03, 0.95, (1, 0, 0), m["M_Status_Cyan"], collection, root)
    add_cylinder("Coolant_Pipe_B", (-0.30, 0.50, 2.14), 0.03, 0.80, (0, 1, 0), m["M_Status_Cyan"], collection, root)
    add_cylinder("Coolant_Nozzle", (-0.30, 0.12, 2.17), 0.025, 0.10, (0, 0, 1), m["M_Metal_Worn"], collection, root)
    # 屋顶四角状态灯
    for i, (x, y, mat_name) in enumerate((
        (-1.60, -1.60, "M_Status_Cyan"), (-1.60, 1.60, "M_Status_Cyan"),
        (1.60, 1.60, "M_Status_Cyan"), (1.60, -1.60, "M_Warning_Accent"),
    )):
        add_box(f"Roof_Status_{i}", (x, y, 2.12), (0.08, 0.08, 0.05), m[mat_name], collection, root, 0.01)


def build_port(prefix, side, lane_y, kind, collection, root, m):
    """门洞式端口：口框平面贴占地边缘（X=±2.0），无传送带。

    side=-1 西侧输入 / side=+1 东侧输出。
    kind: ingot_in（钢锭主料）/ parts_in（回料：齿轮+线轴）
          goods_out（机械件+弹壳）/ ctrl_out（简易控制器）。
    """
    fx = side * 1.97
    sx = side * 1.87
    cx = side * 1.88
    add_box(f"{prefix}_Frame_Top", (fx, lane_y, 1.06), (0.06, 1.14, 0.10), m["M_Metal_Worn"], collection, root, 0.012)
    add_box(f"{prefix}_Frame_Sill", (fx, lane_y, 0.46), (0.06, 1.14, 0.12), m["M_Metal_Worn"], collection, root, 0.012)
    for sy in (-1, 1):
        add_box(f"{prefix}_Frame_Side_{sy:+d}", (fx, lane_y + sy * 0.52, 0.76), (0.06, 0.10, 0.72), m["M_Metal_Worn"], collection, root, 0.012)
        add_box(f"{prefix}_Sleeve_Side_{sy:+d}", (sx, lane_y + sy * 0.52, 0.76), (0.16, 0.10, 0.72), m["M_Metal_Dark"], collection, root, 0.012)
    add_box(f"{prefix}_Sleeve_Top", (sx, lane_y, 1.06), (0.16, 1.14, 0.10), m["M_Metal_Dark"], collection, root, 0.012)
    add_box(f"{prefix}_Cavity", (cx, lane_y, 0.76), (0.16, 0.96, 0.56), m["M_Metal_Dark"], collection, root, 0.01)
    sign_mat = m["M_Warning_Accent"] if side < 0 else m["M_Status_Cyan"]
    add_box(f"{prefix}_Lintel_Sign", (side * 1.82, lane_y, 1.24), (0.05, 1.10, 0.10), sign_mat, collection, root, 0.01)
    add_box(f"{prefix}_Status_Dot", (side * 1.82, lane_y + 0.64, 1.24), (0.05, 0.08, 0.08), m["M_Status_Cyan"], collection, root, 0.01)
    add_box(f"{prefix}_Shelf", (cx, lane_y, 0.55), (0.18, 0.90, 0.05), m["M_Metal_Worn"], collection, root, 0.01)
    # 口内货物展示
    if kind == "ingot_in":
        for i, (off, rot) in enumerate(((-0.20, -0.08), (0.18, 0.10))):
            ingot = add_box(f"{prefix}_Ingot_{i}", (cx, lane_y + off, 0.625), (0.14, 0.24, 0.09), m["M_Ingot_Bright"], collection, root, 0.015)
            ingot.rotation_euler.z = rot
            apply_rotation(ingot)
    elif kind == "parts_in":
        add_gear(f"{prefix}_Gear", (cx, lane_y - 0.18, 0.625), 0.07, 0.05, m["M_Ingot_Bright"], collection, root)
        add_cylinder(f"{prefix}_Spool", (cx, lane_y + 0.20, 0.615), 0.075, 0.07, (0, 0, 1), m["M_Metal_Worn"], collection, root, 16)
        add_cylinder(f"{prefix}_Spool_Top", (cx, lane_y + 0.20, 0.655), 0.095, 0.015, (0, 0, 1), m["M_Metal_Dark"], collection, root, 16)
    elif kind == "goods_out":
        add_gear(f"{prefix}_Gear", (cx, lane_y - 0.24, 0.625), 0.07, 0.05, m["M_Ingot_Bright"], collection, root)
        for i in range(3):
            casing = add_cylinder(
                f"{prefix}_Casing_{i}",
                (cx, lane_y + 0.05 + i * 0.13, 0.635),
                0.025, 0.12, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 12,
            )
            casing.rotation_euler.x = 0.08 * (i - 1)
            apply_rotation(casing)
    elif kind == "ctrl_out":
        add_box(f"{prefix}_Ctrl_Body", (cx, lane_y, 0.61), (0.14, 0.22, 0.07), m["M_Metal_Dark"], collection, root, 0.012)
        add_box(f"{prefix}_Ctrl_Chip", (cx, lane_y, 0.652), (0.08, 0.12, 0.02), m["M_Status_Cyan"], collection, root, 0.006)
        add_cylinder(f"{prefix}_Ctrl_Antenna", (cx, lane_y + 0.08, 0.70), 0.008, 0.10, (0, 0, 1), m["M_Ingot_Bright"], collection, root, 8)


def build_sockets(collection, root):
    west = math.pi * 0.5
    east = -math.pi * 0.5
    add_socket("Socket_In_A", "in", (-HALF_FOOTPRINT, -1.0, SOCKET_Z), west, "steel_ingot", collection, root)
    add_socket("Socket_In_B", "in", (-HALF_FOOTPRINT, 1.0, SOCKET_Z), west, "mechanical_part,wire", collection, root)
    add_socket("Socket_Out_A", "out", (HALF_FOOTPRINT, -1.0, SOCKET_Z), east, "mechanical_part,shell_casing", collection, root)
    add_socket("Socket_Out_B", "out", (HALF_FOOTPRINT, 1.0, SOCKET_Z), east, "simple_controller", collection, root)


def build_fabricator(collection, materials):
    root = add_root(collection)
    build_base(collection, root, materials)
    build_main_body(collection, root, materials)
    build_roof_equipment(collection, root, materials)
    build_port("In_A", -1, -1.0, "ingot_in", collection, root, materials)
    build_port("In_B", -1, 1.0, "parts_in", collection, root, materials)
    build_port("Out_A", 1, -1.0, "goods_out", collection, root, materials)
    build_port("Out_B", 1, 1.0, "ctrl_out", collection, root, materials)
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
    roots = [obj for obj in imported if obj.get("module_type") == "facility_mechanical_fabricator"]
    assert len(roots) == 1, f"{filepath.name}: expected one facility root"
    root = roots[0]
    assert root.name.startswith("MechanicalFabricator"), f"{filepath.name}: incorrect root node {root.name}"
    assert set(imported) == set(descendants(root)), f"{filepath.name}: unrelated or detached nodes found"
    validate_sockets(root, check_orientation=False)
    expected_materials = {
        "M_Metal_Dark", "M_Metal_Worn", "M_Status_Cyan",
        "M_Warning_Accent", "M_Holo_Panel", "M_Ingot_Bright",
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

    fab_collection = new_collection("10_FACILITY_MECHANICAL_FABRICATOR")
    root = build_fabricator(fab_collection, materials)

    triangles, max_z = validate_module(root)

    export_module(root, GLB_PATH)
    verify_round_trip(GLB_PATH)
    hide_helper_empties(root)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    print("MECHANICAL_FABRICATOR_BUILD_OK")
    print(f"triangles={triangles}")
    print(f"height_m={max_z:.3f}")
    print(f"blend={BLEND_PATH}")
    print(f"glb={GLB_PATH}")


if __name__ == "__main__":
    main()
