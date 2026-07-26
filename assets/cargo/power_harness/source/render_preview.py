"""渲染导能线束预览图：打开 .blend，添加相机与灯光，输出 PNG 到 export/ 目录。

灯光沿用回收站预览的暗调工业方案（日光主光 + 单冷色补光 + 暗世界），
保证青色导能发光条不被打白、暗色橡胶护套与枪金属外壳拉开层次。
"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
BLEND_PATH = SCRIPT_DIR / "power_harness.blend"
OUT_PATH = ASSET_DIR / "export" / "preview.png"

bpy.ops.wm.open_mainfile(filepath=str(BLEND_PATH))

scene = bpy.context.scene
try:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
except TypeError:
    scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = 700
scene.render.resolution_y = 700
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = False
scene.world.color = (0.02, 0.03, 0.05)

# 相机：近距 3/4 视角，正对线束中心
cam_data = bpy.data.cameras.new("Preview_Cam")
cam = bpy.data.objects.new("Preview_Cam", cam_data)
scene.collection.objects.link(cam)
cam.location = (0.42, -0.42, 0.30)
target = Vector((0.01, 0.0, 0.03))
cam.rotation_euler = (target - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
cam_data.lens = 50
scene.camera = cam

# 日光主光 + 冷色补光（小尺寸货物，面积光功率按距离平方折算）
sun_data = bpy.data.lights.new("Key_Sun", type="SUN")
sun_data.energy = 3.5
sun = bpy.data.objects.new("Key_Sun", sun_data)
scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(50), 0, math.radians(35))

fill_data = bpy.data.lights.new("Fill_Area", type="AREA")
fill_data.energy = 5
fill_data.color = (0.35, 0.55, 0.75)
fill_data.size = 0.6
fill = bpy.data.objects.new("Fill_Area", fill_data)
scene.collection.objects.link(fill)
fill.location = (-0.4, 0.4, 0.5)
fill.rotation_euler = ((Vector((0, 0, 0.03)) - Vector(fill.location)).to_track_quat("-Z", "Y").to_euler())

# 地面参考板（节点材质：非节点材质在 EEVEE 下不按 diffuse_color 着色）
bpy.ops.mesh.primitive_plane_add(size=3.0, location=(0, 0, -0.005))
ground = bpy.context.object
ground_mat = bpy.data.materials.new("M_Ground")
ground_mat.use_nodes = True
ground_bsdf = next(node for node in ground_mat.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
ground_bsdf.inputs["Base Color"].default_value = (0.05, 0.06, 0.075, 1.0)
ground_bsdf.inputs["Roughness"].default_value = 0.9
ground.data.materials.append(ground_mat)

scene.render.filepath = str(OUT_PATH)
bpy.ops.render.render(write_still=True)
print(f"PREVIEW_OK {OUT_PATH}")
sys.exit(0)
