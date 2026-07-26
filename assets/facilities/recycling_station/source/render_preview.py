"""渲染回收站预览图：打开 .blend，添加相机与灯光，输出 PNG 到 export/ 目录。"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = Path(__file__).resolve().parent
ASSET_DIR = SCRIPT_DIR.parent
BLEND_PATH = SCRIPT_DIR / "recycling_station.blend"
OUT_PATH = ASSET_DIR / "export" / "preview.png"

bpy.ops.wm.open_mainfile(filepath=str(BLEND_PATH))

scene = bpy.context.scene
try:
    scene.render.engine = "BLENDER_EEVEE_NEXT"
except TypeError:
    scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = 900
scene.render.resolution_y = 900
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = False
scene.world.color = (0.02, 0.03, 0.05)

# 相机：西南高位 3/4 视角，正对厂房中心
cam_data = bpy.data.cameras.new("Preview_Cam")
cam = bpy.data.objects.new("Preview_Cam", cam_data)
scene.collection.objects.link(cam)
cam.location = (7.2, -7.2, 6.0)
target = Vector((0.0, 0.0, 1.2))
cam.rotation_euler = (target - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
cam_data.lens = 52
scene.camera = cam

# 主光源 + 冷色补光
sun_data = bpy.data.lights.new("Key_Sun", type="SUN")
sun_data.energy = 3.5
sun = bpy.data.objects.new("Key_Sun", sun_data)
scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(50), 0, math.radians(35))

fill_data = bpy.data.lights.new("Fill_Area", type="AREA")
fill_data.energy = 600
fill_data.color = (0.35, 0.55, 0.75)
fill_data.size = 6.0
fill = bpy.data.objects.new("Fill_Area", fill_data)
scene.collection.objects.link(fill)
fill.location = (-4.0, 5.0, 5.5)
fill.rotation_euler = ((Vector((0, 0, 1.0)) - Vector(fill.location)).to_track_quat("-Z", "Y").to_euler())

# 地面参考板
bpy.ops.mesh.primitive_plane_add(size=30.0, location=(0, 0, -0.01))
ground = bpy.context.object
ground_mat = bpy.data.materials.new("M_Ground")
ground_mat.diffuse_color = (0.03, 0.035, 0.045, 1.0)
ground.data.materials.append(ground_mat)

for suffix, cam_pos in (("preview", (7.2, -7.2, 6.0)), ("preview_east", (7.2, 7.2, 6.0)), ("preview_west", (-7.2, -7.2, 6.0))):
    cam.location = cam_pos
    cam.rotation_euler = (target - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(ASSET_DIR / "export" / f"{suffix}.png")
    bpy.ops.render.render(write_still=True)
    print(f"PREVIEW_OK {scene.render.filepath}")
sys.exit(0)
