"""Render an original pantry asset lineup directly with MuJoCo lighting."""

import argparse
from math import cos, sin
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, fromstring, tostring

import mujoco
from PIL import Image

from roboscenario.kitchen_cookware import number_list
from roboscenario.kitchen_pantry import package_scene, pantry_packages


def render(names, output, *, printed=False):
    packages = pantry_packages()
    model = Element("mujoco",{"model":"RoboScenario original pantry"})
    SubElement(model,"visual")
    assets = SubElement(model,"asset")
    SubElement(assets,"texture",{"type":"skybox","builtin":"gradient","rgb1":".23 .26 .29",
                                 "rgb2":".42 .42 .39","width":"128","height":"128"})
    world = SubElement(model,"worldbody")
    SubElement(world,"light",{"pos":"-.24 -.26 1.5","dir":".24 .26 -1.5","diffuse":".76 .73 .69"})
    SubElement(world,"light",{"pos":".75 .53 .71","dir":"-.75 -.53 -.71","diffuse":".28 .33 .39","castshadow":"false"})
    SubElement(world,"geom",{"name":"table","type":"plane","size":".70 .65 .04","rgba":".32 .29 .25 1"})
    files = {}
    for i,name in enumerate(names):
        xml,meshes = package_scene(packages[name],printed=printed)
        tree = fromstring(xml)
        for asset in tree.find("asset"):
            asset.set("name",name+"_"+asset.get("name"))
            if "file" in asset.attrib:
                asset.set("file",name+"_"+asset.get("file"))
            if "texture" in asset.attrib:
                asset.set("texture",name+"_"+asset.get("texture"))
            assets.append(asset)
        body = tree.find("worldbody/body")
        body.set("pos",number_list(((i%4-1.5)*.15,((len(names)-1)//4*.55-i//4)*.173,.008)))
        angle = (i%4-1)*.22
        body.set("quat",number_list((cos(angle/2),0.,0.,sin(angle/2))))
        body.find("freejoint").set("name",name+"_free")
        for geom in body.findall("geom"):
            geom.set("name",name+"_"+geom.get("name"))
            for key in ("mesh","material"):
                if key in geom.attrib:
                    geom.set(key,name+"_"+geom.get(key))
        world.append(body)
        files.update({name+"_"+key:value for key,value in meshes.items()})
    physics = mujoco.MjModel.from_xml_string(tostring(model,encoding="unicode"),files)
    state = mujoco.MjData(physics)
    for _ in range(220):
        mujoco.mj_step(physics,state)
    width,height = 1200,760
    physics.vis.global_.offwidth,physics.vis.global_.offheight = width,height
    cam = mujoco.MjvCamera()
    cam.lookat[:] = [0.,.015,.078]
    cam.distance,cam.azimuth,cam.elevation = .78,-84.,-34.
    option = mujoco.MjvOption()
    option.geomgroup[3] = 0
    with mujoco.Renderer(physics,width=width,height=height) as renderer:
        renderer.update_scene(state,camera=cam,scene_option=option)
        with output.open("xb") as file:
            Image.fromarray(renderer.render()).save(file,format="PNG")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--package",choices=pantry_packages(),action="append")
    p.add_argument("--printed",action="store_true")
    args = p.parse_args()
    names = args.package or ["tomato_can","olives_can","corn_can","tuna_can",
                             "cocoa_carton","oat_milk_carton","crackers_carton","pasta_carton"]
    if len(set(names))!=len(names) or not 4<=len(names)<=8:
        raise ValueError("Choose four to eight distinct packages for the native lineup")
    render(names,args.output,printed=args.printed)


if __name__=="__main__":
    main()
