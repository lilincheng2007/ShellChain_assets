"""渲染铁质残骸预览图：打开 .blend，添加相机与灯光，输出 PNG 到 export/ 目录。"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
BLEND_PATH = SCRIPT_DIR / "iron_scrap.blend"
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
scene.world.color = (0.06, 0.08, 0.11)

# 相机：近距 3/4 视角，正对残骸堆中心
cam_data = bpy.data.cameras.new("Preview_Cam")
cam = bpy.data.objects.new("Preview_Cam", cam_data)
scene.collection.objects.link(cam)
cam.location = (0.40, -0.40, 0.30)
target = Vector((0.0, 0.0, 0.06))
cam.rotation_euler = (target - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
cam_data.lens = 50
scene.camera = cam

# 主光源 + 暖色主面光（照亮锈铁棱面）+ 冷色补光
sun_data = bpy.data.lights.new("Key_Sun", type="SUN")
sun_data.energy = 1.0
sun = bpy.data.objects.new("Key_Sun", sun_data)
scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(50), 0, math.radians(35))

# 锈面接近非金属，漫反射强，主面光强度低于金属货物避免过曝
key_data = bpy.data.lights.new("Key_Area", type="AREA")
key_data.energy = 20
key_data.color = (1.0, 0.92, 0.82)
key_data.size = 0.5
key = bpy.data.objects.new("Key_Area", key_data)
scene.collection.objects.link(key)
key.location = (0.45, -0.30, 0.55)
key.rotation_euler = ((Vector((0, 0, 0.06)) - Vector(key.location)).to_track_quat("-Z", "Y").to_euler())

fill_data = bpy.data.lights.new("Fill_Area", type="AREA")
fill_data.energy = 15
fill_data.color = (0.35, 0.55, 0.75)
fill_data.size = 0.6
fill = bpy.data.objects.new("Fill_Area", fill_data)
scene.collection.objects.link(fill)
fill.location = (-0.4, 0.4, 0.5)
fill.rotation_euler = ((Vector((0, 0, 0.06)) - Vector(fill.location)).to_track_quat("-Z", "Y").to_euler())

# 地面参考板（节点材质，EEVEE 下才生效）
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
