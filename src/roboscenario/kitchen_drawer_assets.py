"""Original articulated drawer cartridges with dimensioned, physically open storage."""

from dataclasses import dataclass
from xml.etree.ElementTree import Element, SubElement, tostring

from robogogogo.workbench.robocasa_hardware import pull_profile

from .kitchen_cookware import number_list


@dataclass(frozen=True)
class DrawerCartridge:
    name: str
    width_m: float
    depth_m: float
    wall_height_m: float
    pull_form: str
    pull_span_m: float
    pull_standoff_m: float

    def __post_init__(self):
        if not self.name.replace("_","").isalnum() or self.pull_form not in ("rail","bow","bridge"):
            raise ValueError("Choose an original rail, bow or bridge drawer pull")
        if not (.35<=self.width_m<=.78 and .32<=self.depth_m<=.65 and .095<=self.wall_height_m<=.24):
            raise ValueError("Drawer cartridge dimensions are outside the furniture envelope")
        if not (.095<=self.pull_span_m<self.width_m-.13 and .026<=self.pull_standoff_m<=.058):
            raise ValueError("The handle must leave usable finger clearance inside its face")

    @property
    def stroke_m(self):
        return self.depth_m*.79


def drawer_cartridges():
    sizes = (("condiment",.37,.34,.107), ("utility",.46,.42,.139),
             ("serveware",.58,.50,.174), ("cookware",.72,.59,.218))
    return tuple(DrawerCartridge(f"{name}_{form}",width,depth,height,form,width*fraction,reach)
                 for name,width,depth,height in sizes
                 for form,fraction,reach in (("rail",.43,.035),("bow",.50,.048),("bridge",.59,.043)))


def pull_axis(spec):
    return pull_profile(spec.pull_form,spec.pull_span_m,spec.pull_standoff_m)


def drawer_scene(spec, *, bench=False):
    x,d,h = spec.width_m/2,spec.depth_m/2,spec.wall_height_m
    model = Element("mujoco",{"model":spec.name})
    SubElement(model,"option",{"timestep":".002","integrator":"implicitfast"})
    world = SubElement(model,"worldbody")
    SubElement(world,"geom",{"name":"floor","type":"plane","size":".85 .85 .04","rgba":".39 .37 .32 1"})
    outer = SubElement(world,"body",{"name":"cartridge","pos":"0 0 .70"})

    def box(body,name,center,half,rgba,*,density=660):
        SubElement(body,"geom",{"name":name,"type":"box","pos":number_list(center),"size":number_list(half),
                                "rgba":number_list(rgba),"density":str(density),"condim":"4","friction":".55 .006 .0005"})

    sheet,grain,panel = (.66,.57,.44,1),(.43,.34,.24,1),(.35,.43,.36,1)
    box(outer,"frame_bottom",(0,0,-.021),(x+.025,d+.015,.014),grain)
    box(outer,"frame_top",(0,0,h+.040),(x+.025,d+.015,.016),grain)
    box(outer,"frame_back",(0,d+.025,h/2),(x+.025,.016,h/2+.032),grain)
    for i,side in enumerate((-1.,1.)):
        box(outer,f"frame_side_{i}",(side*(x+.017),0,h/2),( .014,d+.012,h/2+.034),grain)
        box(outer,f"track_{i}",(side*(x-.009),.012,-.009),(.007,d-.022,.005),(.44,.48,.51,1),density=1880)
    drawer = SubElement(outer,"body",{"name":"drawer"})
    SubElement(drawer,"joint",{"name":"drawer_slide","type":"slide","axis":"0 -1 0","limited":"true",
                               "range":number_list((0,spec.stroke_m)),"damping":"3.4","frictionloss":".25","armature":".038"})
    box(drawer,"drawer_floor",(0,0,.008),(x-.016,d-.014,.008),sheet)
    for i,side in enumerate((-1.,1.)):
        box(drawer,f"bin_side_{i}",(side*(x-.016),0,h/2),(.008,d-.014,h/2),sheet)
    box(drawer,"bin_back",(0,d-.018,h/2),(x-.009,.008,h/2),sheet)
    box(drawer,"bin_inner_front",(0,-d+.012,h/2),(x-.014,.009,h/2),sheet)
    y_front = -d-.030
    box(drawer,"bin_front",(0,y_front,h/2),(x+.027,.011,h/2+.006),panel)
    points = [(px,y_front-.011+py,h*.62) for px,py in pull_axis(spec)]
    finish = (.57,.51,.37,1) if spec.pull_form=="bow" else (.48,.51,.54,1)
    for i,(a,b) in enumerate(zip(points,points[1:])):
        SubElement(drawer,"geom",{"name":f"drawer_pull_{i}","type":"capsule","fromto":number_list((*a,*b)),
                                  "size":".0085","density":"1880","rgba":number_list(finish),
                                  "friction":".72 .007 .0005"})
    SubElement(drawer,"site",{"name":"centred_drawer_pull","pos":number_list((0,y_front-.011-spec.pull_standoff_m,h*.62)),
                              "size":".002","rgba":"0 0 0 0"})
    if bench:
        actuator = SubElement(model,"actuator")
        SubElement(actuator,"position",{"name":"test_only_driver","joint":"drawer_slide","kp":"195","kv":"25",
                                         "ctrllimited":"true","ctrlrange":number_list((0,spec.stroke_m))})
        payload = SubElement(world,"body",{"name":"payload","pos":"0 0 .746"})
        SubElement(payload,"freejoint",{"name":"payload_joint"})
        SubElement(payload,"geom",{"name":"payload_contact","type":"cylinder","size":".018 .013","mass":".041",
                                     "rgba":".64 .37 .17 1","friction":".55 .008 .0005","condim":"4"})
    return tostring(model,encoding="unicode")
